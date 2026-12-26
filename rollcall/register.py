"""The register: recordings, the names people gave, and voiceprints of named voices only."""
from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import replace
from pathlib import Path

import numpy as np
import soundfile

from . import voices
from .transcripts import is_numbered, markdown
from .voices import Line

SCHEMA = """
CREATE TABLE IF NOT EXISTS recordings (id TEXT PRIMARY KEY, title TEXT, day TEXT, audio TEXT, file TEXT, lines TEXT, language TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS names (recording TEXT, who TEXT, person TEXT, PRIMARY KEY (recording, who));
CREATE TABLE IF NOT EXISTS settings (what TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS people (number INTEGER PRIMARY KEY, person TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS refused (recording TEXT, who TEXT, person TEXT, PRIMARY KEY (recording, who, person));
CREATE TABLE IF NOT EXISTS prints (recording TEXT, who TEXT, person TEXT, print BLOB, PRIMARY KEY (recording, who));
"""


class Register:
    def __init__(self, folder: Path, listener: voices.Listener):
        folder.mkdir(parents=True, exist_ok=True)
        self.folder, self.listener = folder, listener
        self.lock = threading.RLock()
        self.db = sqlite3.connect(folder / "register.sqlite3", check_same_thread=False, isolation_level=None)
        self.db.executescript("PRAGMA secure_delete=ON;" + SCHEMA)
        if "language" not in {c[1] for c in self.db.execute("PRAGMA table_info(recordings)")}:
            self.db.execute("ALTER TABLE recordings ADD COLUMN language TEXT DEFAULT ''")
        # Prints of voices nobody named are kept only while the program runs.
        self.heard: dict[tuple[str, str], tuple[np.ndarray, float] | None] = {}

    def close(self) -> None:
        with self.lock:
            self.db.close()

    # ---- recordings

    def add(self, id_: str, title: str, day: str, audio: Path, lines: list[Line], file: str = "", language: str = "") -> None:
        with self.lock:
            rows = self._rows(lines)
            if rows != next(iter(self.db.execute("SELECT lines FROM recordings WHERE id=?", (id_,)).fetchone() or [rows])):
                self._clear(id_)  # another text: "Speaker 1" may be somebody else now
            self.db.execute("INSERT OR REPLACE INTO recordings VALUES (?,?,?,?,?,?,?)", (id_, title, day, str(audio), file, rows, language))

    def rewrite(self, id_: str, lines: list[Line], language: str) -> None:
        """The same sound listened to again. People keep their names: a voice is found by when it speaks."""
        with self.lock:
            before = self.recording(id_)["lines"]
            named = dict(self.db.execute("SELECT who, person FROM names WHERE recording=?", (id_,)))
            learned = {w: (p, b) for w, p, b in self.db.execute("SELECT who, person, print FROM prints WHERE recording=?", (id_,))}
            self._clear(id_)
            self.db.execute("UPDATE recordings SET lines=?, language=? WHERE id=?", (self._rows(lines), language, id_))
            for who, person in named.items():
                shared: dict[str, float] = {}
                for x in (x for x in before if x.who == who):
                    for y in lines:
                        shared[y.who] = shared.get(y.who, 0.0) + max(0.0, min(x.end, y.end) - max(x.start, y.start))
                now = max(shared, key=shared.get, default="")
                if now and shared[now] > 0:
                    self.db.execute("INSERT OR IGNORE INTO names VALUES (?,?,?)", (id_, now, person))
                    if who in learned:
                        self.db.execute("INSERT OR IGNORE INTO prints VALUES (?,?,?,?)", (id_, now, *learned[who]))

    def has(self, id_: str) -> bool:
        return bool(self.db.execute("SELECT 1 FROM recordings WHERE id=?", (id_,)).fetchone())

    def remove(self, id_: str) -> None:
        """Deletes a recording and its text. The original file, wherever it is, is not touched."""
        with self.lock:
            rec = self.recording(id_)
            self._clear(id_)
            self.db.execute("DELETE FROM recordings WHERE id=?", (id_,))
            if Path(rec["audio"]).parent == self.folder / "sounds":
                Path(rec["audio"]).unlink(missing_ok=True)

    def _clear(self, id_: str) -> None:
        for table in ("names", "refused", "prints"):
            self.db.execute(f"DELETE FROM {table} WHERE recording=?", (id_,))
        self.heard = {k: v for k, v in self.heard.items() if k[0] != id_}

    def rename(self, id_: str, title: str) -> None:
        title = " ".join(title.split())[:120]
        if not title:
            raise ValueError("A title is needed")
        with self.lock:
            self.recording(id_)
            self.db.execute("UPDATE recordings SET title=? WHERE id=?", (title, id_))

    def recordings(self) -> list[dict]:
        rows = self.db.execute("SELECT id, title, day, audio, file, lines, language FROM recordings ORDER BY day DESC, id").fetchall()
        return [{"id": i, "title": t, "day": d, "audio": a, "file": f, "language": g, "lines": [Line(*x) for x in json.loads(j)]} for i, t, d, a, f, j, g in rows]

    def recording(self, id_: str) -> dict:
        found = next((r for r in self.recordings() if r["id"] == id_), None)
        if not found:
            raise KeyError(id_)
        return found

    # ---- voices

    def sound(self, path: str, lines: list[Line]) -> tuple[list[np.ndarray], int]:
        with soundfile.SoundFile(path) as f:
            pieces = []
            for x in lines:
                f.seek(min(f.frames, int(x.start * f.samplerate)))
                piece = f.read(int(x.spoken * f.samplerate), dtype="float32", always_2d=True).mean(axis=1)
                if len(piece):
                    pieces.append(piece)
            return pieces, f.samplerate

    def voice(self, rec: dict, who: str) -> tuple[np.ndarray, float] | None:
        key = (rec["id"], who)
        if key not in self.heard:
            lines = [x for x in rec["lines"] if x.who == who]
            v = None
            try:
                v = self.listener.print_of(*self.sound(rec["audio"], voices.pick(lines)))
            except (OSError, soundfile.LibsndfileError):
                pass  # the sound is gone: names already given stay
            self.heard[key] = (v, voices.usable(lines)) if v is not None else None
        return self.heard[key]

    def people(self) -> dict[str, np.ndarray]:
        found: dict[str, list[np.ndarray]] = {}
        for person, blob in self.db.execute("SELECT person, print FROM prints ORDER BY rowid"):
            found.setdefault(person, []).append(np.frombuffer(blob, np.float32))
        return {p: voices.unit(np.mean(v, axis=0)) for p, v in found.items()}

    def speaks(self, language: str | None = None) -> str:
        """The language of new recordings, or nothing if they differ."""
        if language is not None:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES ('language', ?)", (language,))
        found = self.db.execute("SELECT value FROM settings WHERE what='language'").fetchone()
        return found[0] if found else ""

    def state(self) -> dict:
        with self.lock:
            people = self.people()
            given: dict[str, dict[str, str]] = {}
            for rec, who, person in self.db.execute("SELECT * FROM names"):
                given.setdefault(rec, {})[who] = person
            refused: dict[str, dict[str, set[str]]] = {}
            for rec, who, person in self.db.execute("SELECT * FROM refused"):
                refused.setdefault(rec, {}).setdefault(who, set()).add(person)
            shown = [self._show(r, given.get(r["id"], {}), refused.get(r["id"], {}), people) for r in self.recordings()]
            present = {v["name"] for r in reversed(shown) for v in r["voices"].values() if "name" in v}
            for person in sorted(present):  # everybody keeps the same colour
                self.db.execute("INSERT OR IGNORE INTO people (person) VALUES (?)", (person,))
            return {"known": sorted(people), "speaks": self.speaks(), "colours": {p: n - 1 for n, p in self.db.execute("SELECT number, person FROM people") if p in present or p in people}, "recordings": shown}

    def _show(self, rec: dict, given: dict, refused: dict, people: dict) -> dict:
        order = list(dict.fromkeys(x.who for x in rec["lines"]))
        shown = {}
        for who in order:
            if who in given:
                shown[who] = {"name": given[who], "by": "you"}
            elif not is_numbered(who):
                shown[who] = {"name": who, "by": "file"}
        open_ = {w: v for w in order if w not in shown and people and (v := self.voice(rec, w))}
        for who, (person, sure) in voices.call_roll(open_, people, refused, {v["name"] for v in shown.values()}).items():
            shown[who] = {"name": person, "by": "voice"} if sure else {"guess": person}
        return {
            "id": rec["id"], "title": rec["title"], "day": rec["day"], "file": rec["file"], "language": rec["language"], "length": round(max(x.end for x in rec["lines"]), 1),
            "lines": [[round(x.start, 2), round(x.start + x.spoken, 2), x.who, x.text] for x in rec["lines"]],
            "voices": {w: {**shown.get(w, {}), "seconds": round(voices.usable([x for x in rec["lines"] if x.who == w]), 1)} for w in order},
        }

    # ---- what people do

    def name(self, id_: str, who: str, person: str, remember: bool = True, only: tuple[int, int] | None = None) -> bool:
        """Writes a name down. Returns whether the voice will be recognised from now on."""
        person = " ".join(person.split())[:60]
        if not person:
            raise ValueError("A name is needed")
        with self.lock:
            rec = self.recording(id_)
            if who not in {x.who for x in rec["lines"]}:
                raise KeyError(who)
            if only:
                who = self._move(rec, who, person, *only)
                rec = self.recording(id_)
            self.db.execute("INSERT OR REPLACE INTO names VALUES (?,?,?)", (id_, who, person))
            self.db.execute("DELETE FROM prints WHERE recording=? AND who=?", (id_, who))
            if not remember or not (v := self._clean(rec, who)) or not voices.fits(v[0], person, self.people()):
                return False
            self.db.execute("INSERT INTO prints VALUES (?,?,?,?)", (id_, who, person, v[0].tobytes()))
            return True

    def _move(self, rec: dict, who: str, person: str, first: int, last: int) -> str:
        """Lines given to the wrong voice go to the right one: that person's voice in this recording, or a new one."""
        id_, labels = rec["id"], {x.who for x in rec["lines"]}
        there = [w for w, in self.db.execute("SELECT who FROM names WHERE recording=? AND person=?", (id_, person)) if w != who]
        to = there[0] if there else next(w for n in range(1, len(labels) + 2) if (w := f"Speaker {n}") not in labels)
        lines = [replace(x, who=to) if first <= i <= last and x.who == who else x for i, x in enumerate(rec["lines"])]
        self.db.execute("UPDATE recordings SET lines=? WHERE id=?", (self._rows(lines), id_))
        self.heard = {k: v for k, v in self.heard.items() if k[0] != id_}
        learned = self.db.execute("SELECT person FROM prints WHERE recording=? AND who=?", (id_, who)).fetchone()
        if learned:  # the voice was learned with somebody else in it, so it is learned again
            self.db.execute("DELETE FROM prints WHERE recording=? AND who=?", (id_, who))
            if any(x.who == who for x in lines) and (v := self._clean({**rec, "lines": lines}, who)):
                self.db.execute("INSERT INTO prints VALUES (?,?,?,?)", (id_, who, learned[0], v[0].tobytes()))
        return to

    @staticmethod
    def _rows(lines: list[Line]) -> str:
        return json.dumps([[x.start, x.end, x.who, x.text] for x in lines], ensure_ascii=False)

    def _clean(self, rec: dict, who: str) -> tuple[np.ndarray, float] | None:
        """Only a clear voice is worth remembering: long enough, and the same person in both halves."""
        lines = voices.pick([x for x in rec["lines"] if x.who == who])
        whole = self.voice(rec, who)
        if not whole or whole[1] < voices.LEARN or len(lines) < 2:
            return None
        halves = [self.listener.print_of(*self.sound(rec["audio"], half)) for half in (lines[::2], lines[1::2])]
        if any(h is None for h in halves) or halves[0] @ halves[1] < voices.STEADY:
            return None
        return whole

    def refuse(self, id_: str, who: str, person: str) -> None:
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO refused VALUES (?,?,?)", (id_, who, person))

    def forget(self, person: str) -> None:
        """Deletes the voiceprint. Names already written in transcripts stay."""
        with self.lock:
            self.db.execute("DELETE FROM prints WHERE person=?", (person,))

    def export(self, id_: str) -> tuple[str, str]:
        shown = next(r for r in self.state()["recordings"] if r["id"] == id_)
        names = {w: v["name"] for w, v in shown["voices"].items() if "name" in v}
        rec = self.recording(id_)
        return rec["title"], markdown(rec["title"], rec["day"], rec["lines"], names)
