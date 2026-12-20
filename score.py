import itertools
import json
import random
import re
from pathlib import Path

import jiwer
import numpy as np
import parselmouth
import pyloudnorm as pyln
import soundfile as sf
from faster_whisper import WhisperModel

p = Path("private")
batch = (p / "latest").read_text()
folder = p / batch
rows = [
    r
    for r in map(json.loads, (p / "runs.jsonl").read_text().splitlines())
    if r["batch"] == batch
]
model = WhisperModel(
    "small.en", device="cpu", compute_type="int8", cpu_threads=3, local_files_only=True
)


def words(t):
    return " ".join(
        re.findall("[a-z0-9]+", t.lower().replace("'", "").replace("’", ""))
    )


def decode(file):
    return " ".join(
        s.text.strip()
        for s in model.transcribe(
            str(file), language="en", beam_size=3, condition_on_previous_text=False
        )[0]
    )


def features(file):
    y, r = sf.read(file)
    f = (
        parselmouth.Sound(y, sampling_frequency=r)
        .to_pitch(time_step=0.01, pitch_floor=70, pitch_ceiling=550)
        .selected_array["frequency"]
    )
    v = f[f > 0]
    energy = np.sqrt(
        np.mean(
            y[: len(y) // (r // 100) * (r // 100)].reshape(-1, r // 100) ** 2, axis=1
        )
    )
    active = np.flatnonzero(energy > 0.01)
    gaps = np.diff(active)
    return {
        "f0_hz": np.round(np.percentile(v, [10, 50, 90]), 1).tolist() if v.size else [],
        "pause_ms": int(max(gaps, default=1) - 1) * 10,
        "length": round(len(y) / r, 3),
    }


refs = {k: features(p / (k + ".wav")) for k in ("target", "trick", "vacation")}
print(refs, flush=True)
for row in rows:
    if row["error"]:
        continue
    text = decode(row["wav"])
    row["asr"] = text
    row["wer"] = jiwer.wer(words(row["text"]), words(text))
    row.update(features(row["wav"]))
    if row["wer"]:
        print(row["engine"], row["case"], row["trial"], text, flush=True)
(folder / "scores.json").write_text(json.dumps(rows, indent=2))
(folder / "references.json").write_text(json.dumps(refs, indent=2))
listen = folder / "listen"
listen.mkdir(exist_ok=True)
(listen / "index.html").write_text(Path("listen.html").read_text())
key = {}


def level(src, dest):
    y, r = sf.read(src)
    l = pyln.Meter(r).integrated_loudness(y)
    x = y * 10 ** ((-26 - l) / 20)
    assert max(abs(x)) < 1
    sf.write(dest, x, r)


for k in refs:
    level(p / (k + ".wav"), listen / (k + ".wav"))
rng = random.Random(int(batch))
for case in ("trick", "vacation", "new", "long", "paced"):
    candidates = [
        r for r in rows if r["case"] == case and r["trial"] == 0 and not r["error"]
    ]
    pairs = list(itertools.combinations(candidates, 2))
    rng.shuffle(pairs)
    for index, pair in enumerate(pairs):
        first = rng.randrange(2)
        for turn in (0, 1):
            for side, label in enumerate("AB"):
                file = f"{case}-{index + 1}-{turn + 1}-{label}.wav"
                row = pair[(first + side + turn) % 2]
                level(row["wav"], listen / file)
                key[file] = row["engine"]
(folder / "answer-key.json").write_text(json.dumps(key, indent=2))
for e in ["direct", "omnivoice", "chatterbox_turbo"]:
    for case in ["all", "trick", "vacation", "new", "long", "paced"]:
        group = [
            r
            for r in rows
            if r["engine"] == e
            and r["trial"] >= 0
            and not r["error"]
            and (case == "all" or r["case"] == case)
        ]
        print(
            e,
            case,
            len(group),
            "first range, rtf, completion, gaps, unmatched",
            np.round(np.percentile([r["first_s"] for r in group], [0, 50, 100]), 3),
            *[
                round(np.median([r[k] for r in group]), 3)
                for k in ["rtf", "completion_s"]
            ],
            round(np.median([sum(r["gaps_s"]) for r in group]), 3),
            sum(r["wer"] > 0 for r in group),
        )
