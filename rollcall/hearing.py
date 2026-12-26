"""Writes down what was said in a recording and which voice said it. Everything runs on this computer."""
from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np

from .media import RATE
from .voices import SHORTEST, Line, Listener, unit

ALIKE = 0.65  # of the usual likeness of a voice to itself: more than this is one person
CRUMB = 0.8  # seconds: shorter pieces are not compared
FAINT = 1.5  # seconds: a "voice" shorter than this is a scrap of somebody else
SHARE, RARE = 0.03, 25.0  # and in a longer recording, less than this share of it or this many seconds
WINDOW, QUIET = 28.0, 3.0  # seconds: how much is read at once, and a silence that ends such a piece
EDGE = 0.2  # seconds around it
VOTERS = 5  # pieces that decide which language this is
GUESSED = 0.30  # less sure than this on average, the words are a guess at noise
# What the model was taught to write under silence: thanks and credits from the ends of videos
INVENTED = re.compile("дякую за перегляд|спасибо за просмотр|продолжение следует|субтитр|dziękuj. za (ogl|uwag)|napisy|thank(s| you) for watching|subtitles by", re.IGNORECASE)
BREATH = 1.2  # a pause this long starts a new line
LONG = 320  # characters: a longer line ends at the next full stop
ENDS = re.compile(r"[.?!…][\"”»']?$")


@dataclass
class Word:
    start: float
    end: float
    text: str


@dataclass
class Turn:
    start: float
    end: float
    voice: int


class Scribe:
    def __init__(self, folder: Path, listener: Listener):
        import sherpa_onnx
        from pywhispercpp.model import Model

        self.threads = min(4, os.cpu_count() or 1)  # more is slower: on an M1 Pro seven take half as long again
        self.listener = listener
        self.reader = Model(str(folder / "text.bin"), n_threads=self.threads, redirect_whispercpp_logs_to=None, print_progress=False, print_realtime=False,
                            print_timestamps=False, no_context=True, suppress_blank=True, suppress_nst=True, token_timestamps=True, max_len=1, split_on_word=True)
        self.turns = sherpa_onnx.OfflineSpeakerDiarization(sherpa_onnx.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
                pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(folder / "turns.onnx")), num_threads=self.threads),
            embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=listener.model, num_threads=self.threads),
            clustering=sherpa_onnx.FastClusteringConfig(num_clusters=-1, threshold=0.6), min_duration_on=0.2, min_duration_off=0.4))

    def write(self, sound: np.ndarray, language: str = "", progress: Callable[[float], None] = lambda _: None) -> tuple[list[Line], str]:
        """The lines of a recording and the language it is in, which is worked out unless given."""
        def told(done: int, total: int) -> int:
            progress(0.6 * done / max(1, total))
            return 0

        heard = self.turns.process(sound, callback=told).sort_by_start_time()
        turns = [Turn(t.start, t.end, t.speaker) for t in heard]
        parts = pack(turns)
        if not parts:
            return [], language
        language = language or self.language(sound, parts)
        words: list[Word] = []
        before = ""  # the end of the last piece, so that the next one goes on in the same way
        for n, part in enumerate(parts):
            said = self.words(sound, part, language, before)
            if said and before and before.endswith(_text(said)):  # stuck on what it was reminded of
                said = self.words(sound, part, language, "")
            words += said
            before = _text(said)[-120:] if any(ENDS.search(w.text) for w in said) else ""
            progress(0.6 + 0.35 * (n + 1) / len(parts))
        people = settle(cut(turns, words), lambda t: self.listener.print_of([sound[int(t.start * RATE):int(t.end * RATE)]], RATE))
        return compose(words, people), language

    def language(self, sound: np.ndarray, parts: list[tuple[float, float]]) -> str:
        """One noisy sentence is easily taken for another language, so several long pieces vote."""
        votes: dict[str, float] = {}
        for start, end in sorted(parts, key=lambda p: p[0] - p[1])[:VOTERS]:
            for name, share in self.reader.auto_detect_language(padded(sound, start, end), 0, self.threads)[1].items():
                votes[name] = votes.get(name, 0.0) + float(share)
        return max(votes, key=votes.get)

    def words(self, sound: np.ndarray, part: tuple[float, float], language: str, before: str) -> list[Word]:
        found = self.reader.transcribe(padded(sound, *part), language=language, initial_prompt=before, extract_probability=True)
        begin = max(0.0, part[0] - EDGE)
        words = [Word(begin + w.t0 / 100, min(begin + w.t1 / 100, part[1] + EDGE), w.text.strip()) for w in found if re.search(r"\w", w.text)]
        sure = float(np.mean([w.probability for w in found])) if found else 0.0
        return [] if sure < GUESSED or (len(words) < 9 and INVENTED.search(_text(words))) else words


def _text(words: list[Word]) -> str:
    return " ".join(w.text for w in words)


def padded(sound: np.ndarray, start: float, end: float) -> np.ndarray:
    piece = sound[max(0, int((start - EDGE) * RATE)):int((end + EDGE) * RATE)]
    return np.concatenate([piece, np.zeros(max(0, int(1.1 * RATE) - len(piece)), np.float32)])  # shorter pieces are refused


def pack(turns: list[Turn]) -> list[tuple[float, float]]:
    """Stretches of speech to read at once. A sentence is understood better with what was said around it."""
    parts: list[list[float]] = []
    for t in turns:
        if parts and t.start - parts[-1][1] < QUIET and t.end - parts[-1][0] < WINDOW:
            parts[-1][1] = max(parts[-1][1], t.end)
        elif parts and t.end <= parts[-1][1]:
            continue
        else:
            start = max(t.start, parts[-1][1]) if parts else t.start
            while t.end - start > WINDOW:  # somebody talks without a pause
                parts.append([start, start + WINDOW])
                start += WINDOW
            parts.append([start, t.end])
    return [(a, b) for a, b in parts if b - a >= 0.4]


def cut(turns: list[Turn], words: list[Word]) -> list[Turn]:
    """Somebody who answers at once is easily missed, so every sentence is looked at by itself."""
    stops = [(a.end + b.start) / 2 for a, b in pairwise(words) if ENDS.search(a.text)]
    pieces = []
    for t in turns:
        start = t.start
        for stop in stops:
            if start + CRUMB <= stop <= t.end - CRUMB:
                pieces.append(Turn(start, stop, t.voice))
                start = stop
        pieces.append(Turn(start, t.end, t.voice))
    return pieces


def settle(pieces: list[Turn], sample: Callable[[Turn], np.ndarray | None]) -> list[Turn]:
    """Gathers the pieces into people by sound alone: in a noisy place the first division makes a hundred voices of five."""
    prints = [sample(p) if p.end - p.start >= CRUMB else None for p in pieces]
    long = np.array([p.end - p.start for p in pieces])
    clear = [i for i, v in enumerate(prints) if v is not None and long[i] >= SHORTEST]
    if not clear:
        return [Turn(p.start, p.end, 0) for p in pieces]
    sounds, weight = np.array([prints[i] for i in clear]), np.minimum(long[clear], 10)
    group = gather(sounds, weight)
    said = {g: float(weight[group == g].sum()) for g in set(group.tolist())}
    enough = max(FAINT, min(RARE, SHARE * sum(said.values())))
    people = [g for g in said if said[g] >= enough] or [max(said, key=said.get)]
    middles = np.array([unit((sounds[group == g] * weight[group == g, None]).sum(axis=0)) for g in people])
    voice = [None if v is None else int((middles @ v).argmax()) for v in prints]
    heard = [i for i, v in enumerate(voice) if v is not None]
    for i, p in enumerate(pieces):
        if voice[i] is None:  # a short "yes": whoever the first division puts it with, close by
            same = [j for j in heard if pieces[j].voice == p.voice]
            voice[i] = voice[min(same or heard, key=lambda j: abs(pieces[j].start - p.start))]
    return [Turn(p.start, p.end, v) for p, v in zip(pieces, voice, strict=True)]


def gather(sounds: np.ndarray, weight: np.ndarray) -> np.ndarray:
    """Joins the most similar groups while they are alike on average. In noise nobody sounds much like themselves,
    so how alike is enough is taken from the recording: from how close the closest pieces are."""
    n = len(sounds)
    near = sounds @ sounds.T
    np.fill_diagonal(near, -2)
    usual = float(np.median(np.sort(near, axis=1)[:, -3:].mean(axis=1))) if n >= 6 else 0.7
    same = float(np.clip(ALIKE * usual, 0.30, 0.50))
    group, size = np.arange(n), weight.astype(float)
    while True:
        a, b = np.unravel_index(near.argmax(), near.shape)
        if near[a, b] < same:
            return group
        mixed = (near[a] * size[a] + near[b] * size[b]) / (size[a] + size[b])
        mixed[near[a] < -1.5] = -2  # already joined to somebody
        mixed[[a, b]] = -2
        near[a] = near[:, a] = mixed
        near[b] = near[:, b] = -2
        size[a] += size[b]
        group[group == b] = a


def compose(words: list[Word], turns: list[Turn]) -> list[Line]:
    """Words and turns into lines: a new one for a new voice, after a pause, or at the end of a long sentence."""
    voices = [_voice(w, turns) for w in words]
    _whole_sentences(words, voices)
    lines: list[tuple[int, list[Word]]] = []
    for word, voice in zip(words, voices, strict=True):
        if lines:
            before, said = lines[-1]
            size = sum(len(w.text) + 1 for w in said)
            ended = bool(ENDS.search(said[-1].text))
            if voice == before and (word.start - said[-1].end < BREATH or not ended) and not (ended and size > LONG):
                said.append(word)
                continue
        lines.append((voice, [word]))
    order: dict[int, int] = {}
    return [Line(round(said[0].start, 2), round(said[-1].end, 2), f"Speaker {order.setdefault(v, len(order) + 1)}", " ".join(w.text for w in said)) for v, said in lines]


def _voice(word: Word, turns: list[Turn]) -> int:
    def near(t: Turn) -> tuple[float, float]:
        shared = min(word.end, t.end) - max(word.start, t.start)
        return shared, t.start - t.end  # of two at once, the shorter turn is the one who cut in
    return max(turns, key=near).voice if turns else 0


def _whole_sentences(words: list[Word], voices: list[int]) -> None:
    """Turns are cut a little early or late. A sentence said without a pause belongs to who said most of it."""
    start = 0
    for i, word in enumerate(words):
        last = i + 1 == len(words)
        if last or ENDS.search(word.text) or words[i + 1].start - word.end > 0.6:
            part: dict[int, float] = {}
            for w, v in zip(words[start:i + 1], voices[start:i + 1], strict=True):
                part[v] = part.get(v, 0.0) + w.end - w.start + 0.05
            most = max(part, key=part.get)
            if part[most] >= 0.7 * sum(part.values()) or i - start < 3:
                voices[start:i + 1] = [most] * (i + 1 - start)
            start = i + 1
