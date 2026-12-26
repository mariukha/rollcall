"""Who is speaking: a voiceprint per voice, compared with the voices that were given a name.

The numbers were chosen on real recordings, some from a noisy street. Between recordings one person
against themselves usually scores 0.65 to 0.76, two different people at most 0.63. The gap is small,
so there is a middle zone in which the program asks instead of deciding.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SURE = 0.70  # name without asking: a wrong name is worse than one more question
MAYBE = 0.50  # ask "is this Anna?"
MARGIN = 0.10  # how far ahead of the second best the first must be
ENOUGH = 8.0  # seconds of speech needed to name without asking
LEARN = 12.0  # seconds of speech needed to remember a voice
STEADY = 0.70  # both halves of a voice must sound alike, or there are two people in it
OWN = 0.35  # a new sample must sound at least this much like the person it is given to
ALIEN = 0.65  # and less than this like anybody else
SHORTEST = 1.5  # shorter lines say little about a voice
LONGEST = 60.0  # more speech than this does not help


@dataclass(frozen=True)
class Line:
    start: float
    end: float
    who: str
    text: str

    @property
    def spoken(self) -> float:
        """Ends given by a transcript are often late, so the number of words sets a limit."""
        return max(0.0, min(self.end - self.start, 0.6 * len(self.text.split()) + 0.5))


def usable(lines: list[Line]) -> float:
    return min(sum(x.spoken for x in lines if x.spoken >= SHORTEST), LONGEST)


def pick(lines: list[Line]) -> list[Line]:
    """The longest lines first, until there is enough speech."""
    chosen, total = [], 0.0
    for line in sorted(lines, key=lambda x: x.spoken, reverse=True):
        if line.spoken < SHORTEST or total >= LONGEST:
            break
        chosen.append(line)
        total += line.spoken
    return chosen


def unit(v: np.ndarray) -> np.ndarray:
    return v / np.linalg.norm(v)


class Listener:
    """Turns pieces of sound into a voiceprint. Everything runs on this computer."""

    def __init__(self, model: str, threads: int = 2):
        import sherpa_onnx

        self.model = model
        config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=model, num_threads=threads)
        self.extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)

    def print_of(self, pieces: list[np.ndarray], rate: int) -> np.ndarray | None:
        if not pieces:
            return None
        stream = self.extractor.create_stream()
        stream.accept_waveform(rate, np.concatenate(pieces))
        stream.input_finished()
        v = np.array(self.extractor.compute(stream), np.float32)
        size = np.linalg.norm(v)
        return v / size if 0 < size < np.inf else None


def match(voice: np.ndarray, seconds: float, people: dict[str, np.ndarray]) -> tuple[str | None, bool, float]:
    """The most similar person, whether that is certain enough to write down, and the score."""
    ranked = sorted(((float(voice @ v), p) for p, v in people.items()), reverse=True)
    if not ranked or ranked[0][0] < MAYBE:
        return None, False, ranked[0][0] if ranked else 0.0
    best, person = ranked[0]
    second = ranked[1][0] if len(ranked) > 1 else -1.0
    return person, best >= SURE and best - second >= MARGIN and seconds >= ENOUGH, best


def fits(voice: np.ndarray, person: str, people: dict[str, np.ndarray]) -> bool:
    """A name given by mistake, or shared by two people, must not blur a voice that is already known."""
    others = [v for p, v in people.items() if p != person]
    return (person not in people or voice @ people[person] >= OWN) and all(voice @ v < ALIEN for v in others)


def call_roll(voices: dict[str, tuple[np.ndarray, float]], people: dict[str, np.ndarray],
              refused: dict[str, set[str]] | None = None, present: set[str] = frozenset()) -> dict[str, tuple[str, bool]]:
    """Names for the voices of one recording: {voice: (person, certain)}. Nobody is written down twice."""
    found = []
    for who, (voice, seconds) in voices.items():
        known = {p: v for p, v in people.items() if p not in (refused or {}).get(who, ())}
        person, sure, score = match(voice, seconds, known)
        if person:
            found.append((score, who, person, sure))
    result, taken = {}, set(present)
    for _, who, person, sure in sorted(found, reverse=True):
        result[who] = (person, sure and person not in taken)
        if sure:
            taken.add(person)
    return result
