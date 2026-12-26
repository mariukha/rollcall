"""Lets the program listen to the demo recordings, and keeps the text it wrote.

    python tools/write_demo.py
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rollcall import media, models  # noqa: E402
from rollcall.__main__ import DEMO, TOOLS, listener  # noqa: E402
from rollcall.hearing import Scribe  # noqa: E402

scribe = Scribe(models.fetch(TOOLS, *models.LISTENING), listener())
for item in json.loads((DEMO / "index.json").read_text("utf-8")):
    with tempfile.TemporaryDirectory() as folder:
        sound = Path(folder) / "sound.flac"
        media.take_sound(DEMO / f"{item['id']}.mp3", sound)
        lines, _ = scribe.write(media.read(sound), "en")
    rows = [{"start_time": round(x.start * 1000), "end_time": round(x.end * 1000), "speaker": x.who, "content": x.text} for x in lines]
    (DEMO / f"{item['id']}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(item["title"], len({x.who for x in lines}), "voices")
