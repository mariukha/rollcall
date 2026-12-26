"""Opens any recording: a voice memo, a call, a video. Only the sound is taken from it."""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import av
import numpy as np
import soundfile

RATE = 16_000  # what every model here listens at


class Unreadable(ValueError):
    pass


def take_sound(source: Path, target: Path, progress: Callable[[float], None] = lambda _: None) -> tuple[float, str | None]:
    """Writes the sound of a file as one 16 kHz channel. Returns its length and when it was recorded, if the file says so."""
    try:
        with av.open(str(source)) as box:
            if not box.streams.audio:
                raise Unreadable("There is no sound in this file")
            stream = box.streams.audio[0]
            total = float(box.duration / av.time_base) if box.duration else 0.0
            when = box.metadata.get("creation_time") or stream.metadata.get("creation_time")
            turner = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            written = 0
            with soundfile.SoundFile(target, "w", RATE, 1, format="FLAC", subtype="PCM_16") as out:
                for packet in box.demux(stream):
                    try:
                        frames = packet.decode()
                    except av.error.InvalidDataError:
                        continue  # one damaged packet is not a reason to lose an hour
                    for frame in frames:
                        for piece in turner.resample(frame):
                            samples = piece.to_ndarray().reshape(-1)
                            out.write(samples)
                            written += len(samples)
                    if total:
                        progress(min(1.0, written / RATE / total))
                for piece in turner.resample(None):
                    out.write(piece.to_ndarray().reshape(-1))
                    written += piece.samples
    except av.error.FFmpegError as error:
        raise Unreadable("This file could not be opened as a recording") from error
    if written < RATE // 2:
        raise Unreadable("There is no sound in this file")
    return written / RATE, _local(when)


def _local(when: str | None) -> str | None:
    """Phones write the time in UTC. Some programs write 1904 or 1970 when they do not know it."""
    try:
        found = datetime.fromisoformat((when or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return found.astimezone().replace(tzinfo=None).isoformat(timespec="minutes") if found.year > 1990 else None


def read(path: Path | str) -> np.ndarray:
    return soundfile.read(path, dtype="float32")[0]
