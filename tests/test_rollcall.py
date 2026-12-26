import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

import av
import numpy as np

from rollcall import hearing, media, models, server, transcripts, voices
from rollcall.__main__ import DEMO, TOOLS, listener, load_demo
from rollcall.desk import Desk
from rollcall.hearing import Turn, Word
from rollcall.register import Register


class TranscriptTests(unittest.TestCase):
    def test_plaud_segments(self) -> None:
        lines = transcripts.parse('[{"start_time": 1500, "end_time": 4000, "speaker": "Speaker 1", "content": "Hello there"}]')
        self.assertEqual((lines[0].start, lines[0].end, lines[0].who, lines[0].text), (1.5, 4.0, "Speaker 1", "Hello there"))

    def test_exported_text(self) -> None:
        lines = transcripts.parse("00:00:01 Speaker 1\nGood morning.\nHow are you?\n\n00:01:05 Anna\nFine: thanks.\n")
        self.assertEqual([(x.start, x.who, x.text) for x in lines], [(1, "Speaker 1", "Good morning. How are you?"), (65, "Anna", "Fine: thanks.")])

    def test_subtitles(self) -> None:
        lines = transcripts.parse("1\n00:00:01,500 --> 00:00:03,000\nSpeaker 2: Hi\n\n2\n00:00:04,000 --> 00:00:05,000\nSpeaker 1: Yes\n")
        self.assertEqual([(x.start, x.end, x.who, x.text) for x in lines], [(1.5, 3, "Speaker 2", "Hi"), (4, 5, "Speaker 1", "Yes")])

    def test_labels_and_names(self) -> None:
        self.assertTrue(all(map(transcripts.is_numbered, ("Speaker 1", "speaker_02", "", "说话人 3"))))
        self.assertFalse(any(map(transcripts.is_numbered, ("Anna", "Dr Speaker"))))


def towards(*angles: float) -> list[np.ndarray]:
    return [np.array([np.cos(a), np.sin(a)], np.float32) for a in angles]


class DecisionTests(unittest.TestCase):
    def test_similar_voices_are_asked_about(self) -> None:
        voice, anna, eva = towards(0, 0.3, -0.35)
        self.assertEqual(voices.match(voice, 30, {"Anna": anna, "Eva": eva})[:2], ("Anna", False))

    def test_little_speech_is_never_certain(self) -> None:
        voice, anna, eva = towards(0, 0.1, 2)
        self.assertEqual(voices.match(voice, 30, {"Anna": anna, "Eva": eva})[:2], ("Anna", True))
        self.assertEqual(voices.match(voice, 5, {"Anna": anna, "Eva": eva})[:2], ("Anna", False))

    def test_one_person_is_written_down_once(self) -> None:
        a, b, anna, eva = towards(0, 0.2, 0.05, 2)
        self.assertEqual(voices.call_roll({"1": (a, 30), "2": (b, 30)}, {"Anna": anna, "Eva": eva}), {"1": ("Anna", True), "2": ("Anna", False)})


class DemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.listener = listener()

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.register = Register(self.folder, self.listener)
        self.addCleanup(self.register.close)
        load_demo(self.register)

    def names(self) -> dict:
        return {(r["id"][-2:], w): v.get("name") or (f"{v['guess']}?" if "guess" in v else None) for r in self.register.state()["recordings"] for w, v in r["voices"].items()}

    def test_a_name_given_once_appears_on_other_days(self) -> None:
        for day, who, person in (("14", "1", "Nora"), ("14", "2", " Tom "), ("14", "3", "Iris"), ("15", "1", "Pavel")):
            self.register.name(f"2026-12-{day}", f"Speaker {who}", person)
        found = self.names()
        self.assertEqual((found["15", "Speaker 3"], found["17", "Speaker 2"]), ("Iris", "Iris"))
        self.assertEqual((found["16", "Speaker 2"], found["17", "Speaker 3"], found["18", "Speaker 2"]), ("Tom", "Tom", "Tom"))
        self.assertEqual(found["18", "Speaker 1"], "Pavel")
        self.assertIn(found["16", "Speaker 1"], ("Iris?", None))  # a stranger who sounds like Iris is at most asked about
        self.register.refuse("2026-12-16", "Speaker 1", "Iris")
        self.assertIsNone(self.names()["16", "Speaker 1"])

    def prints(self) -> int:
        return self.register.db.execute("SELECT count(*) FROM prints").fetchone()[0]

    def test_only_named_voices_are_stored_and_forgetting_works(self) -> None:
        self.register.state()
        self.assertEqual(self.prints(), 0)
        self.assertFalse(self.register.name("2026-12-14", "Speaker 2", "Tom", remember=False))
        self.assertEqual((self.prints(), self.names()["16", "Speaker 2"]), (0, None))
        self.register.name("2026-12-14", "Speaker 2", "Tom")
        self.assertEqual((self.prints(), self.names()["16", "Speaker 2"]), (1, "Tom"))
        self.register.forget("Tom")
        self.assertEqual((self.prints(), self.names()["14", "Speaker 2"], self.names()["16", "Speaker 2"]), (0, "Tom", None))

    def test_a_stranger_is_not_named_when_few_people_are_known(self) -> None:
        self.register.name("2026-12-16", "Speaker 1", "Repairman")  # sounds a little like Iris
        self.assertEqual(sorted(k[0] for k, v in self.names().items() if v == "Repairman"), ["16"])

    def test_two_people_under_one_name_do_not_blur_the_voice(self) -> None:
        self.assertTrue(self.register.name("2026-12-14", "Speaker 2", "Alex"))
        self.assertFalse(self.register.name("2026-12-14", "Speaker 3", "Alex"))  # another voice, same name
        self.assertFalse(self.register.name("2026-12-16", "Speaker 2", "Sam"))  # Alex's voice under a new name
        self.assertEqual(self.names()["18", "Speaker 2"], "Alex")

    def test_lines_can_be_given_to_somebody_else(self) -> None:
        id_ = "2026-12-14"
        self.register.name(id_, "Speaker 2", "Tom")
        self.register.name(id_, "Speaker 3", "Iris")
        at = [i for i, x in enumerate(self.register.recording(id_)["lines"]) if x.who == "Speaker 2"][:2]
        self.register.name(id_, "Speaker 2", "Iris", only=(at[0], at[0]))
        self.register.name(id_, "Speaker 2", "Guest", only=(at[1], at[1]))
        lines = self.register.recording(id_)["lines"]
        self.assertEqual((lines[at[0]].who, lines[at[1]].who), ("Speaker 3", "Speaker 4"))
        self.assertEqual({self.names()["14", w] for w in ("Speaker 2", "Speaker 3", "Speaker 4")}, {"Tom", "Iris", "Guest"})

    def test_colours_stay_with_people(self) -> None:
        self.register.name("2026-12-14", "Speaker 2", "Tom")
        self.register.state()
        self.register.name("2026-12-14", "Speaker 3", "Anna")
        self.assertEqual(self.register.state()["colours"], {"Tom": 0, "Anna": 1})

    def test_markdown(self) -> None:
        self.register.name("2026-12-18", "Speaker 1", "Łukasz")
        text = self.register.export("2026-12-18")[1]
        self.assertIn("**Łukasz** (0:00)", text)
        self.assertNotIn("Speaker 1", text)

    def desk(self) -> Desk:
        return Desk(self.register, self.folder, TOOLS)

    def wait(self, desk: Desk) -> None:
        for _ in range(4000):
            if all(j["stage"] == "failed" for j in desk.state()):
                return
            time.sleep(0.1)
        self.fail("The desk is stuck")

    def test_a_recording_with_its_text(self) -> None:
        desk = self.desk()
        video = film(self.folder / "Talk.mp4", DEMO / "2026-12-16.mp3")
        job = desk.add(video, transcript=(DEMO / "2026-12-16.json").read_text("utf-8"), ours=True)
        self.wait(desk)
        rec = self.register.recording(job.recording)
        self.assertEqual((rec["title"], rec["file"], rec["day"][:10], len(rec["lines"])), ("Talk", "Talk.mp4", "2026-12-20", 6))
        self.assertFalse(video.exists())  # the copy made for the page
        self.register.remove(job.recording)
        self.assertEqual((self.register.has(job.recording), list(desk.sounds.iterdir())), (False, []))

    def test_what_cannot_be_read_is_explained(self) -> None:
        desk = self.desk()
        (self.folder / "letter.docx").write_bytes(b"not a sound" * 100)
        desk.add(self.folder / "letter.docx")
        self.wait(desk)
        self.assertEqual(desk.state()[0]["error"], "This file could not be opened as a recording")
        desk.dismiss(desk.state()[0]["number"])
        self.assertEqual(desk.state(), [])

    @unittest.skipUnless(models.ready(TOOLS, *models.LISTENING), "the speech model is not downloaded")
    def test_listening_to_a_video(self) -> None:
        desk = self.desk()
        self.assertEqual(self.register.speaks("en"), "en")
        job = desk.add(film(self.folder / "Repair.mp4", DEMO / "2026-12-16.mp3"))
        self.wait(desk)
        lines = self.register.recording(job.recording)["lines"]
        self.assertEqual([x.who for x in lines], ["Speaker 1", "Speaker 2"] * 3)
        self.assertIn("thermostat", lines[0].text)

    def test_listening_again_keeps_names(self) -> None:
        id_ = "2026-12-16"
        self.register.name(id_, "Speaker 1", "Repairman")
        self.register.name(id_, "Speaker 2", "Tom")
        old = self.register.recording(id_)["lines"]
        other = {"Speaker 1": "Speaker 2", "Speaker 2": "Speaker 1"}
        self.register.rewrite(id_, [voices.Line(x.start + 0.2, x.end, other[x.who], "інший текст") for x in old], "uk")
        self.assertEqual((self.names()["16", "Speaker 1"], self.names()["16", "Speaker 2"], self.names()["18", "Speaker 2"]), ("Tom", "Repairman", "Tom"))
        self.assertEqual(self.register.recording(id_)["language"], "uk")

    def test_server_answers_only_its_own_page(self) -> None:
        desk = self.desk()
        web = server.make(self.register, desk, 0)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)

        def get(path: str, method: str = "GET", body: object = None, **headers: str) -> tuple[int, bytes]:
            c = http.client.HTTPConnection("127.0.0.1", web.server_port)
            raw = body if body is None or isinstance(body, bytes) else json.dumps(body)
            c.request(method, path, raw, {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}})
            r = c.getresponse()
            return r.status, r.read()

        self.assertEqual(get("/api/state")[0], 200)
        self.assertEqual(get("/api/state", Origin="https://example.com")[0], 403)
        self.assertEqual(get("/api/state", Host="example.com")[0], 403)
        self.assertEqual(get("/../register.py")[0], 404)
        whole = (DEMO / "2026-12-14.mp3").read_bytes()
        self.assertEqual(get("/api/sound?recording=2026-12-14"), (200, whole))
        self.assertEqual(get("/api/sound?recording=2026-12-14", Range="bytes=100-199"), (206, whole[100:200]))
        self.assertEqual(get("/api/name", "POST", {"recording": "x", "who": "y", "person": "z"})[0], 404)
        self.assertEqual(get("/api/name", "POST", {"recording": "2026-12-14", "who": "Speaker 1", "person": " "})[0], 400)
        self.assertEqual(get("/api/add", "POST", {"upload": "../register.sqlite3", "file": "x.mp3", "modified": 0})[0], 400)
        upload = json.loads(get("/api/upload", "POST", whole, Content_Type="application/octet-stream")[1])["upload"]
        text = (DEMO / "2026-12-14.json").read_text("utf-8")
        self.assertEqual(get("/api/add", "POST", {"upload": upload, "file": "../My memo.mp3", "modified": 1_766_000_000_000, "transcript": text})[0], 200)
        self.wait(desk)
        self.assertIn("My memo", [r["title"] for r in json.loads(get("/api/state")[1])["recordings"]])


def film(target: Path, sound: Path) -> Path:
    """A real video file, as from a phone: a picture and a sound track."""
    with av.open(str(target), "w") as out, av.open(str(sound)) as source:
        out.metadata["creation_time"] = "2026-12-20T09:15:00Z"
        picture, track = out.add_stream("mpeg4", rate=5), out.add_stream("aac", rate=44100)
        picture.width, picture.height, picture.pix_fmt = 64, 64, "yuv420p"
        for _ in range(5):
            out.mux(picture.encode(av.VideoFrame.from_ndarray(np.zeros((64, 64, 3), np.uint8), "rgb24")))
        out.mux(picture.encode(None))
        turner = av.AudioResampler(format="fltp", layout="stereo", rate=44100, frame_size=1024)
        for frame in source.decode(audio=0):
            for piece in turner.resample(frame):
                out.mux(track.encode(piece))
        out.mux(track.encode(None))
    return target


class HearingTests(unittest.TestCase):
    def test_a_new_line_for_a_new_voice_or_a_pause(self) -> None:
        words = [Word(0, 0.5, "Good"), Word(0.5, 1, "morning."), Word(1.1, 1.6, "Hello."), Word(5, 5.5, "So.")]
        lines = hearing.compose(words, [Turn(0, 1.05, 7), Turn(1.05, 6, 3)])
        self.assertEqual([(x.who, x.text) for x in lines], [("Speaker 1", "Good morning."), ("Speaker 2", "Hello."), ("Speaker 2", "So.")])

    def test_a_turn_cut_a_little_late_does_not_split_a_sentence(self) -> None:
        words = [Word(i, i + 0.9, t) for i, t in enumerate("I will bring it tomorrow.".split())]
        self.assertEqual(len(hearing.compose(words, [Turn(0, 1.0, 0), Turn(1.0, 5, 1)])), 1)

    def test_voices_are_joined_and_strangers_taken_out(self) -> None:
        a, b = towards(0, 1.5)
        pieces = [Turn(0, 5, 0), Turn(5, 10, 1), Turn(10, 13, 1), Turn(13, 18, 1), Turn(18, 23, 0)]
        sounds = {0: a, 5: a, 10: b, 13: a, 18: a}
        found = [t.voice for t in hearing.settle(pieces, lambda t: sounds[t.start])]
        self.assertEqual([v == found[0] for v in found], [True, True, False, True, True])

    def test_speech_is_read_in_pieces(self) -> None:
        parts = hearing.pack([Turn(0, 5, 0), Turn(5.5, 9, 1), Turn(6, 7, 0), Turn(20, 60, 0), Turn(60.5, 61, 1)])
        self.assertEqual(parts, [(0, 9), (20, 48), (48, 61)])

    def test_silence_is_not_a_recording(self) -> None:
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(media.Unreadable):
            (Path(folder) / "x.wav").write_bytes(b"RIFF")
            media.take_sound(Path(folder) / "x.wav", Path(folder) / "x.flac")


if __name__ == "__main__":
    unittest.main()
