"""rollcall [recordings ...] [--demo] [--port N] [--no-browser]"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import webbrowser
from pathlib import Path

from . import models, server, transcripts
from .desk import Desk
from .register import Register
from .voices import Listener

HOME = Path.home() / ".rollcall"
TOOLS = HOME / "models"
DEMO = Path(__file__).parent / "demo"
TEXTS = (".json", ".srt", ".vtt", ".txt")


def listener() -> Listener:
    if not models.ready(TOOLS, "voices"):
        print("Downloading the voice model (26 MB, only the first time)...", flush=True)
    try:
        return Listener(str(models.fetch(TOOLS, "voices") / "voices.onnx"))
    except OSError as error:
        sys.exit(f"The voice model could not be downloaded: {error}")


def load_demo(register: Register) -> None:
    for item in json.loads((DEMO / "index.json").read_text("utf-8")):
        text = (DEMO / f"{item['id']}.json").read_text("utf-8")
        register.add(item["id"], item["title"], item["day"], DEMO / f"{item['id']}.mp3", transcripts.parse(text), item["file"], "en")


def text_of(sound: Path) -> str | None:
    """Text with the same name, next to the recording, is used instead of listening."""
    found = next((t for e in TEXTS if (t := sound.with_suffix(e)).is_file()), None)
    return found.read_text("utf-8-sig") if found else None


def main() -> None:
    parser = argparse.ArgumentParser(prog="rollcall", description="Writes down who said what in your recordings. Name a voice once, and it is named everywhere.")
    parser.add_argument("recordings", nargs="*", type=Path, help="sound or video files to add")
    parser.add_argument("--demo", action="store_true", help="try it with invented recordings")
    parser.add_argument("--port", type=int, default=4680)
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args()
    if missing := [str(f) for f in options.recordings if not f.is_file()]:
        sys.exit(f"Not found: {', '.join(missing)}")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        folder = Path(temporary) if options.demo else HOME
        register = Register(folder, listener())
        desk = Desk(register, folder, TOOLS)
        if options.demo:
            load_demo(register)
        for file in options.recordings:
            desk.add(file, transcript=text_of(file))
        try:
            web = server.make(register, desk, options.port)
        except OSError:
            sys.exit(f"Port {options.port} is busy. Is Rollcall already open? Otherwise try --port {options.port + 1}")
        address = f"http://127.0.0.1:{web.server_port}"
        print(f"Rollcall is open at {address}\nPress Ctrl+C to close it.", flush=True)
        if not options.no_browser:
            webbrowser.open(address)
        try:
            web.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            register.close()


if __name__ == "__main__":
    main()
