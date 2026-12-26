"""Makes the invented recordings of the demo: five days in a small bakery, spoken by synthetic voices.

    (needs sherpa-onnx 1.x, later versions cannot read plain text aloud)
    python tools/make_demo.py <folder of vits-piper-en_US-libritts_r-medium> <output folder>

Afterwards tools/write_demo.py lets the program listen to them.
"""
import json
import sys
from pathlib import Path

import numpy as np
import sherpa_onnx
import soundfile

NORA, TOM, IRIS, PAVEL, COURIER = "Nora", 92, 14, 304, 581
SPEAKERS = {"Nora": 482, TOM: TOM, IRIS: IRIS, PAVEL: PAVEL, COURIER: COURIER}
# What the files are called: the program takes any of these.
FILES = ["Morning planning.m4a", "Call with the flour mill.mp3", "Oven repair.mov", "Holiday opening hours.ogg", "Rye delivery.mp4"]
DAYS = [
    ("2026-12-14T08:10", "Morning planning", [
        (NORA, "Good morning. We have twelve orders for today and two of them are wedding cakes."),
        (TOM, "I can take the wedding cakes, but the oven on the left is still not heating evenly. Yesterday the back row came out almost black."),
        (IRIS, "I called the repair company again. They promised somebody will come on Wednesday between nine and eleven."),
        (NORA, "Fine. Until then we use the big oven for everything that has to look good."),
        (TOM, "Then I need it free from ten to noon. After that anybody can have it, I will be decorating at the table."),
        (IRIS, "I will move the bread to six in the morning. Somebody has to be here at five to open, and I would rather not do it twice this week."),
        (TOM, "I can open on Thursday. I live closer, and the first tram gets me here before five anyway."),
        (IRIS, "Thank you, that helps. I will write it in the calendar and tell the others when they come in."),
    ]),
    ("2026-12-15T16:40", "Call with the flour mill", [
        (PAVEL, "Hello Nora. I am sorry about the last delivery, four bags were wet and we should have noticed that before loading."),
        (NORA, "It happens, do not worry about it. Can you replace them this week, please? We are running low on rye, and Friday is our busiest day of all."),
        (PAVEL, "Yes, I will send six bags on Thursday, and the two extra ones are on us. The driver will call you half an hour before he arrives."),
        (IRIS, "Could we also change the usual day to Tuesday? On Thursdays there is nobody in the back to unload, and the bags stay in the yard."),
        (PAVEL, "Tuesday works for me from January. I need to talk to the driver first, but I do not expect a problem with that."),
        (IRIS, "Perfect. Please send me the new price list too, the one I have is still from the summer."),
        (PAVEL, "The prices go up by three percent in February. If you order before the end of January, you still pay the old ones."),
        (IRIS, "Good to know. Then I will count what we need until spring and write to you on Monday."),
    ]),
    ("2026-12-16T09:25", "Oven repair", [
        (COURIER, "The thermostat is broken. I can replace it now, it takes about forty minutes, and the part costs ninety."),
        (TOM, "Please do it. Can you also look at the door? It does not close properly unless you push it with your knee."),
        (COURIER, "That is only the hinge. I will tighten it for free, but in a year or two you will need a new one."),
        (TOM, "Understood. When can I turn it on again? I have two cakes waiting and the customer comes at three."),
        (COURIER, "Give it an hour after I finish. Heat it slowly the first time, and do not open the door until it reaches two hundred."),
        (TOM, "One hour, slowly, and leave the door alone. I will put a note on it so that nobody forgets."),
    ]),
    ("2026-12-17T14:05", "Holiday opening hours", [
        (NORA, "We have to decide about the holidays today, people keep asking."),
        (IRIS, "I would close on the twenty fourth at noon and open again on the twenty seventh. Last year we sold almost nothing in between."),
        (TOM, "I agree about the twenty fourth, but let us take orders for the thirty first. The doughnuts were gone by ten last time."),
        (IRIS, "Then we need one more person in the kitchen on the thirtieth. I can ask my cousin, she worked here in the summer."),
        (TOM, "Ask her. I will make the dough the evening before, and she can help me with the filling from six in the morning."),
        (IRIS, "I will call her tonight and make the poster for the door. Everybody should see the new hours by Friday."),
    ]),
    ("2026-12-18T11:30", "Rye delivery", [
        (PAVEL, "Good morning, I came with the driver myself this time. Here are the six bags, dry, I checked every one of them."),
        (TOM, "Great, put them next to the shelf, please. Not on the floor, there is a wooden board for them behind the door."),
        (PAVEL, "I also brought a small bag of spelt for you to try. If you like it, I can add it to the order from January."),
        (TOM, "I will bake two loaves tomorrow and let you know. Our customers have been asking about spelt since autumn."),
        (PAVEL, "Then taste it with less water than usual. The first time everybody makes it too wet, and the loaf goes flat."),
        (TOM, "Less water, got it. I will write you on Monday how it went, and send a photo if it looks good."),
    ]),
]


def room(sound: np.ndarray, day: int, rng: np.random.Generator) -> np.ndarray:
    """Every day has another room and distance, as in real life."""
    echo = np.zeros(4000, np.float32)
    echo[0] = 1.0
    for _ in range(14):
        echo[rng.integers(300, 4000)] += rng.uniform(-1, 1) * (0.10 + 0.03 * day)
    out = np.convolve(sound, echo)[: len(sound)]
    noise = np.convolve(rng.normal(0, 1, len(out)), np.ones(8) / 8, "same").astype(np.float32)
    return out / np.abs(out).max() * (0.75 - 0.08 * day) + noise * (0.002 + 0.0015 * day)


def main(voice: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    model = next(voice.glob("*.onnx"))
    tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
        vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=str(model), tokens=str(voice / "tokens.txt"), data_dir=str(voice / "espeak-ng-data")), num_threads=4)))
    rng = np.random.default_rng(3)
    index = []
    for day, (when, title, talk) in enumerate(DAYS):
        pieces, at = [], 0.6
        rate = tts.sample_rate
        pieces.append(np.zeros(int(at * rate), np.float32))
        for who, text in talk:
            sound = tts.generate(text, sid=SPEAKERS[who], speed=1.0)
            samples = np.array(sound.samples, np.float32)
            gap = np.zeros(int(rate * rng.uniform(0.25, 0.7)), np.float32)
            pieces += [samples, gap]
            at += (len(samples) + len(gap)) / rate
        name = when[:10]
        soundfile.write(out / f"{name}.mp3", room(np.concatenate(pieces), day, rng), rate, format="MP3", compression_level=0.75)
        index.append({"id": name, "title": title, "day": when, "file": FILES[day]})
        print(name, title, f"{at:.0f} s")
    (out / "index.json").write_text(json.dumps(index, indent=1), "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
