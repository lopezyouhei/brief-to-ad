# Brief to ad

Give it a product brief and it makes finished video ads: script, voice, footage, word-by-word captions, music and mix. Each brief gets several versions with a different opening line. A quality gate checks every finished file, and nothing is published until a person says yes.

![Three versions of the same ad with different hooks](docs/preview.webp)

Saltline is a made-up product, and these three came from [one brief](examples/saltline/brief.json). [Watch one with sound](docs/saltline-hook-1.mp4).

## Try it

You need [uv](https://docs.astral.sh/uv/) and ffmpeg. No API keys.

```bash
git clone https://github.com/lopezyouhei/brief-to-ad.git
cd brief-to-ad
uv run brief-to-ad run examples/saltline/brief.json
```

The first run downloads about 1.2 GB of speech and vision models. After that, the three ads take around two minutes on four CPU cores, and they end up in `runs/saltline-launch/`. When you've watched them:

```bash
uv run brief-to-ad approve saltline-launch
```

`uv run brief-to-ad batch examples/saltline/briefs.csv` makes ten more, in different shapes and layouts.

## How it works

```mermaid
flowchart LR
    brief[Brief<br>JSON, CSV or Google Sheet] --> script --> tts[voice] --> clips --> captions --> assemble --> qa{QA}
    qa -- passes --> person{Approved?} -- yes --> publish
    qa -- fails --> report[Report says why]
```

| Step | What it does | Free | Paid |
| --- | --- | --- | --- |
| script | Hooks, body and call to action, with a picture for every line | Your own copy | Claude |
| voice | One recording per line | Kokoro, on your CPU | ElevenLabs |
| clips | One clip per line | Your own footage, Pixabay | Seedance on fal.ai |
| captions | Finds when each word is spoken, writes an ASS file | Parakeet, on your CPU | |
| assemble | Cuts, crops, ducks the music, sets the loudness | ffmpeg | |
| qa | Watches and listens to the finished file | ffmpeg, Parakeet, CLIP | |
| publish | After approval only | A folder | YouTube, as private |

Pick providers in `.env` ([.env.example](.env.example) lists all of them). Product shots and b-roll are set separately, because stock sites don't have your client's product.

A brief has an aspect ratio (9:16, 1:1 or 16:9) and a layout. `sequential` cuts on every line, `fullscreen` runs one clip under the whole ad, and `overlay` keeps the packshot on top of the footage. The full list of fields is in [models.py](src/brief_to_ad/models.py).

## The quality gate

It checks the file that would be uploaded, not the parts that went into it.

To see whether it's any use, a good ad was broken in seven ways:

| What was broken | Caught? | By |
| --- | --- | --- |
| Voice skips the brand name | Yes | Speech recognition on the final mix |
| One clip is frozen | Yes | Freeze detection |
| Same clip used twice | Yes | Perceptual hash |
| Product shot without the product | Yes | CLIP similarity to the packshot, and colours |
| Packaging in the wrong colours | Yes | Colours |
| Exported 6 dB too quiet | Yes | Loudness, -14 LUFS ±1 |
| Music louder than the voice | **No** | The recognizer still understood every word |

Some of these took a second try:

- **The brand name.** The first way of running the local voice skipped every word it didn't know, "Saltline" included. An ad like that sounds fine if you aren't listening for it, and its word error rate is 10%, just inside the limit. So the product name is now its own check.
- **Frozen clips.** The captions keep changing on top of a frozen clip, so ffmpeg's `freezedetect` sees movement. The check only looks at the part of the frame above the captions.
- **Colours.** CLIP gave a sachet in the wrong colours 0.65, and the limit is 0.63. It recognises a sachet, not *your* sachet. The colour check compares the main hues of the packshot with the shot.

The similarity limit comes from the nine demo clips: those with the product score 0.69 or more, those without score 0.56 or less. That's a small sample, so check it against your own product before you trust it. Neither check reads the label, so garbled small print will get through.

In the ten-ad batch, nine pass. The cyclist ad is rejected, and rightly so: cropped to 16:9, the pouring shot loses the sachet.

## What it costs

The example costs nothing. With paid providers, these are the list prices for the same brief, which makes three ads out of seven clips:

| | 480p clips | 720p clips |
| --- | --- | --- |
| Seedance 1.0 Pro Fast, 7 clips | $0.26 | $0.58 |
| ElevenLabs Flash, 357 characters | $0.01 | $0.01 |
| Claude Opus 5.6, one script | about $0.03 | about $0.03 |
| **Per finished ad** | **about $0.10** | **about $0.21** |

These are calculated, not taken from an invoice. The hooks share the body and the call to action, so three ads need seven clips instead of fifteen.

Every paid call is checked against a limit per job and per month before it's made, and logged afterwards. Clips and voice lines are cached by what they were made from, so rewriting one hook pays for one hook.

## Some choices and why

**No workflow framework.** The runner is a list of steps and a SQLite file. Each step declares what it reads, and that gets hashed. If the hash hasn't changed, the step is skipped. If you change the button text, the voice and the clips stay as they are.

**Crashes don't cost money.** A fal request id is saved the moment there is one. If the process dies while waiting, the next run collects the clip that's already paid for.

**Captions use the script's words with the recognizer's timing.** Recognizers write "salt line" and "20%". The script has the right spelling, so the recognizer is only asked when each word was said.

**One recording per line.** Every cut then lands between sentences, and each clip is bought at the length it needs.

**Parakeet instead of Whisper.** It gives word times directly, transcribes a line in about a quarter of a second on a CPU, and runs without PyTorch.

**Approval belongs to the file.** If anything changes after you approve, the new version needs a new yes. Approving twice doesn't upload twice.

## Running it from a Google Sheet

```bash
uv run brief-to-ad serve
```

Import [n8n/brief-to-ad.json](n8n/brief-to-ad.json) into n8n. Every five minutes it reads the sheet and picks up rows with the status `ready`, writes back video links and QA problems, and publishes rows where you put `yes` under `approved`.

1. Import [briefs.csv](examples/saltline/briefs.csv) into a sheet named `briefs`. Add the columns `status`, `approved`, `videos`, `qa_problems`, `cost_usd`, `published` and `error`.
2. In n8n, choose your Google account and the sheet's URL in the five Google Sheets nodes.
3. Set the API's address in the Settings node. Create a Header Auth credential with the name `Authorization` and the value `Bearer <your API_TOKEN>`, and choose it in the three HTTP nodes.

For YouTube, create an OAuth client for a desktop app in Google Cloud, then:

```bash
uv sync --extra youtube
uv run brief-to-ad youtube-login client_secret.json
```

Uploads are private and marked as synthetic media.

## What hasn't been tested

The example, the batch, the API and the n8n workflow have all been run, the workflow with fixed rows in place of Google Sheets. Claude, ElevenLabs, fal, Pixabay and YouTube follow their documentation, and have tests with fake responses, but none of them has been called with a real key yet. The first real run may need a small fix.

Other limits:

- The demo footage is 3D animation rendered for this repo ([source](examples/saltline/source)), not generated or filmed.
- Kokoro doesn't speak German. Use ElevenLabs for that.
- Don't run the same job from the command line and the API at the same time. There is no lock.

## Development

```bash
uv sync --all-extras
uv run pytest
uv run ruff check
```

The tests use real ffmpeg on tiny generated videos and need no models or keys.

## Licences

The code is MIT. Inter, the caption font, is under the [Open Font License](src/brief_to_ad/fonts/Inter-LICENSE.txt). The models are downloaded, not included: Kokoro (Apache 2.0), Parakeet TDT 0.6B v3 (CC BY 4.0) and CLIP ViT-B/32 (MIT). `kokoro-onnx` uses eSpeak NG, which is GPL 3, so check that before you ship this inside a closed product.
