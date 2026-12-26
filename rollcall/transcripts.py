"""Reads text that came with a recording (Plaud, subtitles), and writes it back with names."""
from __future__ import annotations

import json
import re

from .voices import Line

NUMBERED = re.compile(r"^(speaker|sprecher|locuteur|hablante|mówca|спікер|说话人|發言人)[\s_-]*\d+$", re.IGNORECASE)
CLOCK = r"(\d{1,2}):(\d{2})(?::(\d{2}))?(?:[.,](\d{1,3}))?"
HEAD = re.compile(rf"^\[?{CLOCK}(?:\s*(?:-->|-|–)\s*{CLOCK})?\]?\s*(.*)$")


def is_numbered(who: str) -> bool:
    """"Speaker 2" is a label. Anything else is a name that somebody already gave."""
    return bool(NUMBERED.match(who.strip())) or not who.strip()


def _seconds(h, m, s, ms) -> float:
    whole = int(h) * 3600 + int(m) * 60 + int(s) if s else int(h) * 60 + int(m)
    return whole + (int(ms.ljust(3, "0")) / 1000 if ms else 0.0)


def _first(row: dict, *names: str):
    return next((row[n] for n in names if row.get(n) not in (None, "")), None)


def from_json(rows: list[dict]) -> list[Line]:
    """Segments from the Plaud command-line tool: milliseconds, speaker, content."""
    found = []
    for row in rows:
        start = _first(row, "start_time", "start_ms", "start_time_ms", "start")
        text = _first(row, "content", "text")
        if start is None or not text:
            continue
        end = _first(row, "end_time", "end_ms", "end_time_ms", "end") or start
        who = str(_first(row, "speaker", "speaker_name", "original_speaker") or "")
        found.append((float(start) / 1000, float(end) / 1000, who, str(text).strip()))
    return _finish(found)


def from_text(text: str) -> list[Line]:
    """Exported .txt and .srt files. A line with a time starts a new piece of speech."""
    found: list[list] = []
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        head = HEAD.match(line)
        if head:
            g = head.groups()
            end = _seconds(*g[4:8]) if g[4] else None
            found.append([_seconds(*g[:4]), end, "", ""])
            line = re.sub(r"\b(align|position|line|size):\S+", "", g[8]).strip()  # settings in .vtt files
            if line and ":" not in line and (is_numbered(line) or len(line.split()) <= 3):
                found[-1][2], line = line, ""
        if not found or not line or line.isdigit():
            continue
        name, colon, rest = line.partition(":")
        if colon and not found[-1][2] and not found[-1][3] and len(name) <= 40 and rest.strip():
            found[-1][2], line = name.strip(), rest.strip()
        found[-1][3] = f"{found[-1][3]} {line}".strip()
    return _finish([(s, e if e is not None else s, w, t) for s, e, w, t in found if t])


def _finish(rows: list[tuple[float, float, str, str]]) -> list[Line]:
    rows = sorted(rows, key=lambda r: r[0])
    lines = []
    for i, (start, end, who, text) in enumerate(rows):
        if end <= start:  # no end given: speech lasts until the next line at most
            end = rows[i + 1][0] if i + 1 < len(rows) else start + 0.6 * len(text.split()) + 0.5
        lines.append(Line(start, max(start, end), who or "Speaker 0", text))
    return lines


def parse(data: str) -> list[Line]:
    if data.lstrip()[:1] in "[{":
        try:
            value = json.loads(data)
        except ValueError:
            return from_text(data)
        rows = value if isinstance(value, list) else next((v for v in value.values() if isinstance(v, list)), [])
        return from_json([r for r in rows if isinstance(r, dict)])
    return from_text(data)


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def markdown(title: str, day: str, lines: list[Line], names: dict[str, str]) -> str:
    """One heading per turn, so the file reads well anywhere, Obsidian included."""
    people = list(dict.fromkeys(names.get(x.who, x.who) for x in lines))
    listed = "".join(f"\n  - {json.dumps(p, ensure_ascii=False)}" for p in people)
    out = [f"---\ndate: {day}\npeople:{listed}\n---\n\n# {title}\n"]
    last = None
    for line in lines:
        who = names.get(line.who, line.who)
        out.append(f"**{who}** ({clock(line.start)})  \n{line.text}\n" if who != last else f"{line.text}\n")
        last = who
    return "\n".join(out)
