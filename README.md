# Aha / Nihilux voice comparison

**Use standalone OmniVoice for complete English lines on this RTX 4090.** It had the shortest median wait for speech. No live conversion configuration met the 500 ms deadline without underruns. The closest match to the acting remains an open listening question.

## Dialogue

[Dialogue results](dialogue.csv) cover four complete lines and one paced case. Each setup ran five warm trials per case in rotating order. One cold request per setup is reported separately. All 75 warm requests produced audio without detected clipping.

For the 20 complete lines per setup, median time to first speech was 1.174 s for standalone OmniVoice, 1.441 s for Voicebox with OmniVoice, and 1.622 s for Voicebox with Chatterbox Turbo. On paced clauses, Chatterbox Turbo started first at 1.242 s median. It had 86 ms of median total playback gaps per paced turn.

First speech means time until the waveform was available plus its leading silence, not speaker hardware latency. Paced trials include waiting for the text. Real-time factor is generation time divided by audio duration. Voicebox builds the full waveform before its streaming endpoint sends bytes.

Both OmniVoice paths used the same checkpoint, FP16, 32 steps, seeds, and 7.99 s reference. Voicebox trimmed the reference to 7.795 s. The setups also used different Transformers versions. A separate warmed profile showed 178 ms in garbage collection for one Voicebox request. It does not explain the entire difference.

The median Resemblyzer cosine scores against two held-out recordings were 0.842 for standalone, 0.843 for Voicebox OmniVoice, and 0.825 for Turbo. The ranges overlap. These scores measure speaker resemblance, not emotion. All three shortened the longest pause on both held-out lines. Whisper flagged zero, one, and three transcript mismatches respectively. These flags are not confirmed speech errors.

## Live conversion

[PipeWire results](live.csv) cover three five-minute replays of LibriSpeech narration with pauses and continuous speech. Each matched 97 speech starts between software capture and virtual microphone output. No physical microphone, network, or call was tested.

The retained 380 ms capture-clock buffer had no underruns or queue growth. Median delay was 501 ms, p95 was 528 ms, and the maximum was 565 ms. **49 of 97 starts exceeded 500 ms.** The 320 ms variant had six underruns. Independent timer playback had 18. Each configuration ran once. The scripts retain only the 380 ms implementation.

## Hugging Face checkpoints

[checkpoints.json](checkpoints.json) pins the Hub files present in the prepared lab. The FP32 MeanVC2 GGUF matches the listed conversion revision by SHA-256. This inventory does not change which snapshot the original engines select. The [checkpoint skill](.agents/skills/voice-checkpoints/SKILL.md) describes updates and licensing checks. See the [Hugging Face Skills reference for CLI 2.8.0](https://github.com/huggingface/skills/blob/a36995947892afcd42e27f168c9d9962f54ff273/skills/hf-cli/SKILL.md).

From the lab root with the `.omni` environment installed, preview a download and check local files offline:

```sh
nix develop --command .omni/bin/python checkpoints.py omnivoice
nix develop --command .omni/bin/python checkpoints.py omnivoice --verify
```

Choose `omnivoice`, `turbo`, `whisper` or `meanvc2`. Use `--fetch` to download the listed files and verify them. The script checks SHA-256 for the listed large files and presence for the other files. It uses `private/hf/hub` for snapshots and `audio.cpp/models` for the GGUF. Public reads work without a token.

## Rebuild or verify the evidence

From the prepared lab root, use the `tools.lock` environment and Nix shell. This is an offline export of saved results, not a model run. It requires the original inputs to build, but not to verify an unpacked copy:

```sh
nix develop --command .tools/bin/python export_release.py
nix develop --command .tools/bin/python export_release.py --verify release-staging/v1
nix develop --command .tools/bin/python -m unittest test_export_release
```

The exporter refuses to replace `release-staging/v1`. It checks batch `1797746405` against the run log, regenerates the `score.py` pair order and -26 LUFS normalization, and compares all CSV fields. A pinned SHA-256 covers the exact manifest and, through it, every payload. A changed digest requires a new review, not a blind pin update. Only the verified directory is staged. Nothing is uploaded.

- `manifest.json` identifies the experiment, batch and GPU. `trials.json` contains timings, seeds, ASR and similarity by take. `references.json` maps transcripts and cut times to `sources/`. `takes/` contains the generated waveforms. WAVs retain samples, not container metadata.
- `blind/` includes the key, both orders of each pair and three normalized reference cuts. `website/snapshot.json` uses paths relative to `website/`, one target and 15 unique trial-zero clips. Each line has six A/B presentations, not six independent comparisons. `full`, `paced`, `cold` and `warm` summarize 20, 5, 1 and 25 requests per engine. Gaps are summed per request before taking the median.
- `live/` includes the three scored runs only. Input/output clocks and the first chunk column are seconds relative to the first input frame. See `live.py` for the other metric columns. `measurements.json` contains onsets, stats, chunks and underrun logs. `original.wav` and `converted.wav` are aligned examples, not latency demonstrations.

Read [NOTICE.txt](NOTICE.txt) for attribution and terms. The release does not include weights, raw application state, profiles, smoke runs or unstructured logs. Publication and anonymous download verification are separate steps.

## Planned public comparison

The dashboard and browser runner are planned, not available yet. The recorded baseline is [405aaeb](https://github.com/tyler274/voice-lab/commit/405aaebe903ed74113e088046658fdcb3a37bf41).

1. **Release the evidence.** Package the authorized recordings, transcripts, trial and onset measurements, blind key and checksums as a separate release. Verify 78 dialogue requests and three five-minute replays. The 60 blind files reuse 15 generated takes. Only the 380 ms replay implementation remains available for new runs.
2. **Compare and listen.** Build `/tools/voice-lab` in [DabneyMoeWebsite](https://github.com/tyler274/DabneyMoeWebsite). Render results without WebGPU. Let visitors compare level-matched takes before revealing their engines. Use recorded onsets for delay, not the aligned listening previews.
3. **Test local inference independently.** Use Rust/WASM controls and an [audio.cpp WebGPU worker](https://github.com/0xShug0/audio.cpp/blob/d6a633d1fdc0c5f88f9df385750b305dadf95528/docs/build/webgpu.md). Check new prompts and changed references before calling it cloning. Report Q8_0 browser results separately from FP16 CUDA.
4. **Offer an opt-in runner only after both checks pass.** Keep prompts and audio on the device. Show model requirements before loading. Preserve playback on unsupported browsers.

## Experiment scope

The test used [Voicebox](https://github.com/tyler274/voicebox/tree/3448b18eb769349bf64a1e54737aa368a1446678), [OmniVoice](https://github.com/tyler274/OmniVoice/tree/e3c7218c3b4ed7271d712a47f88085bda802bada), [OmniVoice weights](https://huggingface.co/k2-fsa/OmniVoice/tree/3fc979d1cd72492cd679c5ac2611e0d7ac047ba1) and [audio.cpp CUDA 12.8](https://github.com/0xShug0/audio.cpp/releases/tag/v0.9.8-mr3-acemusic) with MeanVC2 FP32. OmniVoice weights are noncommercial.

This is a record of a local experiment, not a self-contained installation. The lockfiles describe separate Python environments. The `lab` launcher expects sibling checkouts within this directory, cached weights, and an installed audio.cpp library under `private/runtime`. The Nix shell provides system tools, not the models.

Audio, transcripts, profiles, model files, and raw logs stay outside Git. Use only authorized recordings. `clips.py` reads a mono `private/raw.wav` and `private/segments.json` with rows `[name, start_seconds, end_seconds, transcript]` for `target`, `trick`, and `vacation`. Replay uses a distinct 16 kHz mono `private/source.wav`.

On the prepared machine, `./lab dialogue` runs trials against `./lab api`. `./lab score` creates listening pairs for `./lab listen`. `./lab replay 300` runs the virtual microphone test. `./lab measure DIRECTORY` scores it. `export_results.py` takes the scored dialogue directory followed by `name=directory` arguments for measured replays. It writes both CSV files without audio or transcripts.
