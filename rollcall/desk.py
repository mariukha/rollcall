"""New recordings wait here in a line and are worked through one by one."""
from __future__ import annotations

import hashlib
import itertools
import queue
import shutil
import threading
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import media, models, transcripts
from .hearing import Scribe
from .register import Register


@dataclass
class Job:
    number: int
    file: str  # as the owner calls it
    source: Path
    transcript: str | None
    day: str
    ours: bool  # a copy made by the page, deleted afterwards
    stage: str = "waiting"
    part: float = 0.0
    error: str = ""
    recording: str = ""
    language: str = ""
    again: bool = False  # a recording that is already here, in another language


class Desk:
    def __init__(self, register: Register, folder: Path, tools: Path):
        self.register, self.tools = register, tools
        self.sounds, self.inbox = folder / "sounds", folder / "inbox"
        shutil.rmtree(self.inbox, ignore_errors=True)
        for f in (self.sounds, self.inbox):
            f.mkdir(parents=True, exist_ok=True)
        self.jobs: dict[int, Job] = {}
        self.numbers = itertools.count(1)
        self.line: queue.Queue[Job] = queue.Queue()
        self.scribe: Scribe | None = None
        threading.Thread(target=self._work, daemon=True).start()

    def add(self, source: Path, file: str = "", transcript: str | None = None, day: str = "", ours: bool = False) -> Job:
        job = Job(next(self.numbers), file or source.name, source, transcript, day or _day(source), ours)
        self.jobs[job.number] = job
        self.line.put(job)
        return job

    def again(self, id_: str, language: str) -> Job:
        rec = self.register.recording(id_)
        job = Job(next(self.numbers), rec["title"], Path(rec["audio"]), None, rec["day"], ours=False, recording=id_, language=language, again=True)
        self.jobs[job.number] = job
        self.line.put(job)
        return job

    def dismiss(self, number: int) -> None:
        if number in self.jobs and self.jobs[number].stage == "failed":
            del self.jobs[number]

    def state(self) -> list[dict]:
        return [{"number": j.number, "file": j.file, "stage": j.stage, "part": round(j.part, 3), "error": j.error} for j in list(self.jobs.values()) if j.stage != "done"]

    def _work(self) -> None:
        while True:
            job = self.line.get()
            try:
                self.listen(job)
                job.stage = "done"
            except (ValueError, OSError) as error:
                job.stage, job.error = "failed", str(error)
            except Exception:  # the next recording in the line must still get its turn
                traceback.print_exc()
                job.stage, job.error = "failed", "Something went wrong with this file"
            finally:
                if job.ours:
                    job.source.unlink(missing_ok=True)

    def listen(self, job: Job) -> None:
        def at(stage: str):
            job.stage, job.part = stage, 0.0
            return lambda part: setattr(job, "part", part)

        if job.again:
            lines, _ = self.hear(job, job.source, at)
            if not lines:
                raise ValueError("Nothing was understood in this language, so the text was left as it was")
            return self.register.rewrite(job.recording, lines, job.language)
        lines, language = None, ""
        if job.transcript is not None and not (lines := transcripts.parse(job.transcript)):
            raise ValueError("No lines with a time were found in the text that came with it")
        told = at("opening")
        with job.source.open("rb") as f:
            id_ = hashlib.file_digest(f, "sha256").hexdigest()[:16]
        job.recording = id_
        sound = self.sounds / f"{id_}.flac"
        part = sound.with_suffix(".part")
        try:
            _, when = media.take_sound(job.source, part, told)
            part.replace(sound)
        finally:
            part.unlink(missing_ok=True)
        if lines is None:
            job.language = self.register.speaks()
            lines, language = self.hear(job, sound, at)
        if not lines:
            if not self.register.has(id_):
                sound.unlink()
            raise ValueError("Nobody is speaking in this recording")
        self.register.add(id_, Path(job.file).stem, when or job.day, sound, lines, job.file, language)
        return None

    def hear(self, job: Job, sound: Path, at) -> tuple[list, str]:
        if not self.scribe:
            models.fetch(self.tools, *models.LISTENING, progress=at("preparing"))
            self.scribe = Scribe(self.tools, self.register.listener)
        return self.scribe.write(media.read(sound), job.language, at("listening"))


def _day(source: Path) -> str:
    return datetime.fromtimestamp(source.stat().st_mtime).isoformat(timespec="minutes")
