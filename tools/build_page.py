"""Builds the online demo: the same page, with voices compared beforehand by the real recogniser.

    python tools/build_page.py <output folder>
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rollcall.__main__ import DEMO, listener, load_demo  # noqa: E402
from rollcall.register import Register  # noqa: E402


def main(out: Path) -> None:
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(ROOT / "rollcall/web", out)
    (out / "demo").mkdir()
    for sound in DEMO.glob("*.mp3"):
        shutil.copy(sound, out / "demo")
    with tempfile.TemporaryDirectory() as folder:
        register = Register(Path(folder), listener())
        load_demo(register)
        shown = register.state()["recordings"]
        keys = [(r["id"], who) for r in shown for who in r["voices"]]
        prints = [register.voice(register.recording(r), who)[0] for r, who in keys]
        clear = [register._clean(register.recording(r), who) is not None for r, who in keys]
    for r in shown:
        r["voices"] = {who: {"seconds": v["seconds"]} for who, v in r["voices"].items()}
    data = {"recordings": shown, "voices": keys, "alike": [[round(float(a @ b), 4) for b in prints] for a in prints], "clear": clear}
    (out / "demo/voices.json").write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    page = (out / "index.html").read_text("utf-8")
    (out / "index.html").write_text(page.replace('<html lang="en">', '<html lang="en" data-demo="yes">'), "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
