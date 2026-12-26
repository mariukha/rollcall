# Rollcall

Add a voice memo, a recorded call or a video. You get the text, with a name next to every line. Name a voice once, and the same person is named in your other recordings too.

Everything runs on your own computer. No account, no keys, no upload.

![Naming two voices, then finding what Tom said about the oven](docs/rollcall.gif)

**[Try the example in your browser](https://mariukha.github.io/rollcall/)**: five invented conversations from a small bakery. Listen, name the voices, see who turns up where.

## Install

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). Then:

```
uv tool install git+https://github.com/mariukha/rollcall
rollcall
```

A page opens in your browser. Drop your recordings on it. The first one takes longer, because Rollcall downloads about 600 MB of models. After that it works without the internet.

To look around first, run `rollcall --demo`. To add files from the terminal, run `rollcall meeting.m4a holiday.mov`.

## What it does

- **Takes almost any file**: m4a, mp3, wav, ogg, flac, amr, mp4, mov, webm and whatever else FFmpeg can open.
- **Asks who is speaking**, one voice at a time, and lets you listen first.
- **Recognises people later.** When it is sure, it writes the name. When it is not, it asks "Is this Tom?"
- **Finds what was said.** Type a word, a name, or both: `tom oven`. Click a result to hear it.
- **Lets you correct it.** Tap a name to change it everywhere or only in that place.
- **Saves the text** as Markdown, or copies it with the names in.

If a recording already has a text with times (`.srt`, `.vtt`, `.txt`, or the JSON from the Plaud command-line tool), add both files with the same name. Rollcall then keeps that text and only works out the voices.

## How well it works

It depends mostly on the recording. A phone on the table in a quiet room is easy. Five people walking along a street are not.

I compared it with transcripts of my own recordings, which contain mistakes too, so read these numbers as rough:

| Recording | Words that agree | Speech given to the right person |
| --- | --- | --- |
| A lecture in Polish, one speaker | 75% | 99% |
| Noisy recordings in Ukrainian, several people | 37 to 56% | about half to two thirds |

When it met the same people in other recordings, it wrote 6 names by itself, all of them right. It asked 10 times with the right name and 7 times with a wrong one, and it missed 3 people it should have known.

What helps:

- Choose the language if it is always the same one. In noise, close languages such as Ukrainian and Russian are easily mixed up.
- Name a voice where the person talks for at least 12 seconds. With less than that, the name is saved, but the voice is not learned.

Ten minutes of sound take a little over two minutes on a MacBook with an M1 Pro. Computers without an Apple chip have to do it on the processor, which is much slower: expect it to take longer than the recording itself on an older laptop.

## Voices are personal data

A voiceprint can identify somebody, much like a fingerprint. So:

- Ask people before you let Rollcall learn their voice. There is a checkbox for this next to every name.
- Only voices you named are stored. The others are compared in memory and dropped when you close the program.
- "Forget this voice" deletes the voiceprint for good.
- Recordings, texts and voiceprints stay in the `.rollcall` folder in your home folder. Delete it, and nothing is left.
- The page answers only to your own computer. Other websites cannot read it.

In many places you also need permission to record a conversation at all.

## How it works

1. [pyannote](https://github.com/pyannote/pyannote-audio) splits the sound into turns.
2. [Whisper](https://github.com/ggml-org/whisper.cpp) large-v3-turbo writes the words, in pieces of up to 28 seconds.
3. [WeSpeaker](https://github.com/wenet-e2e/wespeaker) turns every sentence into a voiceprint, and similar ones are gathered into people. How similar they have to be is taken from the recording itself, because in noise nobody sounds much like themselves.
4. Each person is compared with the voices you named. Rollcall writes a name only if it is close enough, well ahead of the second best, and heard for at least 8 seconds. Otherwise it asks.

The page is plain HTML, CSS and JavaScript, served by Python's own web server. The data is one SQLite file.

## Development

```
git clone https://github.com/mariukha/rollcall
cd rollcall
uv run python -m unittest
uv run rollcall --demo
```

`tools/make_demo.py` makes the bakery recordings, `tools/write_demo.py` lets Rollcall write them down, and `tools/build_page.py` builds the online example.

## Licence

The code is under the [MIT licence](LICENSE). The models, the font and the example voices come from other people: see [CREDITS.md](CREDITS.md).
