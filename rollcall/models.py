"""The models are downloaded once, checked, and then work without the internet."""
from __future__ import annotations

import hashlib
import ssl
import tarfile
import urllib.request
from collections.abc import Callable
from pathlib import Path

import certifi

RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
TURNS = "sherpa-onnx-pyannote-segmentation-3-0"
Told = Callable[[float], None]

# what: (address, sha256, {name in the archive: name here})
FILES = {
    "voices": (f"{RELEASES}/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx",
               "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b", {"": "voices.onnx"}),
    "turns": (f"{RELEASES}/speaker-segmentation-models/{TURNS}.tar.bz2",
              "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488", {f"{TURNS}/model.onnx": "turns.onnx"}),
    "text": ("https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin",
             "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2", {"": "text.bin"}),
}
LISTENING = ("turns", "text")  # 580 MB together, needed only when a recording comes without text


def ready(folder: Path, *names: str) -> bool:
    return all((folder / f).exists() for n in names for f in FILES[n][2].values())


def fetch(folder: Path, *names: str, progress: Told = lambda _: None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    trusted = ssl.create_default_context()
    trusted.load_verify_locations(certifi.where())  # Python from python.org comes to a Mac without certificates
    for name in names:
        if ready(folder, name):
            continue
        address, checksum, wanted = FILES[name]
        part = folder / f"{name}.part"
        digest, done = hashlib.sha256(), 0
        try:
            with urllib.request.urlopen(address, timeout=60, context=trusted) as reply, part.open("wb") as out:
                total = int(reply.headers.get("Content-Length") or 0)
                while block := reply.read(1 << 20):
                    out.write(block)
                    digest.update(block)
                    done += len(block)
                    if total:
                        progress(done / total)
            if digest.hexdigest() != checksum:
                raise OSError("The download was damaged. Please try again")
            if "" in wanted:
                part.replace(folder / wanted[""])
            else:
                _unpack(part, folder, wanted)
        finally:
            part.unlink(missing_ok=True)
    return folder


def _unpack(archive: Path, folder: Path, wanted: dict[str, str]) -> None:
    with tarfile.open(archive) as box:
        for member in box:
            if member.name in wanted and (source := box.extractfile(member)):
                target = folder / wanted[member.name]
                target.parent.mkdir(exist_ok=True)
                part = target.with_name(target.name + ".part")
                with part.open("wb") as out:
                    while block := source.read(1 << 20):
                        out.write(block)
                part.replace(target)
