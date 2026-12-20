"""Reconstruct the authorized v1 cohort, or verify an unpacked copy offline."""

import argparse
import csv
import hashlib
import itertools
import json
import random
import shutil
import subprocess
import tempfile
from pathlib import Path
from statistics import median

import numpy as np
import pyloudnorm as pyln
import soundfile as sf

BASE = "405aaebe903ed74113e088046658fdcb3a37bf41"
BATCH = "1797746405"
PRIVATE = Path("private")
RUN = PRIVATE / BATCH
DEST = Path("release-staging/v1")
ENGINES = {
    "direct": "Standalone OmniVoice",
    "omnivoice": "Voicebox with OmniVoice",
    "chatterbox_turbo": "Voicebox with Chatterbox Turbo",
}
CASES = ("trick", "vacation", "new", "long", "paced")
LIVE = {
    "timer": ("1797746661", "Independent timer"),
    "capture380": ("1797747063", "380 ms capture clock"),
    "capture320": ("1797747469", "320 ms capture clock"),
}
# Trust anchor for the exact reviewed file list and bytes, including the logs.
MANIFEST_SHA256 = "b21a22ef031759fa2fd06961df747c98b6d26e065f677f62e0c38da6008f8901"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n"
    )


def decode(path):
    if path.suffix == ".webm":
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-i",
                path,
                "-map",
                "0:a",
                "-f",
                "null",
                "-",
            ],
            check=True,
        )
        return
    y, rate = sf.read(path)
    require(
        y.ndim == 1 and rate in (16000, 24000) and np.isfinite(y).all() and y.any(),
        f"bad audio: {path.name}",
    )
    return y, rate


def copy_audio(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix == ".webm":
        shutil.copyfile(src, dst)
    else:
        # Write samples only, dropping container tags and arbitrary trailing data.
        y, rate = decode(src)
        # libsndfile adds a wall-clock PEAK timestamp to float WAVs.
        if sf.info(src).subtype == "FLOAT":
            from scipy.io import wavfile

            wavfile.write(dst, rate, y.astype(np.float32))
        else:
            sf.write(dst, y, rate, subtype="PCM_16")


def compare_csv(name, rows):
    with Path(name).open() as file:
        expected = list(csv.DictReader(file))
    actual = [
        {k: "" if row[k] is None else str(row[k]) for k in expected[0]} for row in rows
    ]
    require(actual == expected, f"{name} differs from reconstructed results")


def summary(rows):
    times = [r["first_s"] for r in rows]
    scores = [r["cosine"] for r in rows if r["cosine"] is not None]
    return {
        "runs": len(rows),
        "failures": 0,
        "asr_mismatches": sum(r["wer"] > 0 for r in rows),
        "clipped_files": sum(r["clipped"] > 0 for r in rows),
        "min_first_s": round(min(times), 3),
        "median_first_s": round(median(times), 3),
        "max_first_s": round(max(times), 3),
        "median_rtf": round(median(r["rtf"] for r in rows), 3),
        "median_pause_ms": median(r["pause_ms"] for r in rows),
        "median_gap_ms": round(1000 * median(sum(r["gaps_s"]) for r in rows)),
        "median_similarity": round(median(scores), 3) if scores else None,
    }


def dialogue(out, ref):
    rows = read(RUN / "scores.json")
    logs = [
        r
        for r in map(json.loads, (PRIVATE / "runs.jsonl").read_text().splitlines())
        if r["batch"] == BATCH
    ]
    expected = {
        (e, c, i)
        for e in ENGINES
        for c in (*CASES, "cold")
        for i in ([-1] if c == "cold" else range(5))
    }
    require(
        len(rows) == len(logs) == 78
        and {(r["engine"], r["case"], r["trial"]) for r in rows} == expected,
        "wrong dialogue cohort",
    )
    require(len(list(RUN.glob("*.wav"))) == 78, "unexpected take count")
    sim = read(RUN / "similarity.json")
    cosine = {}
    for e in ENGINES:
        require(len(sim[e]) == 25, "wrong similarity count")
        for s in sim[e]:
            cosine[e, s["case"], s["wav"]] = s["cosine"]
    fields = [
        "engine",
        "case",
        "trial",
        "text",
        "seed",
        "steps",
        "first_s",
        "completion_s",
        "play_end_s",
        "gaps_s",
        "duration_s",
        "rtf",
        "clipped",
        "peak_device_mib",
        "asr",
        "wer",
        "f0_hz",
        "pause_ms",
        "length",
    ]
    trials = []
    for r, log in zip(rows, logs, strict=True):
        name = f"{r['case']}-{r['trial']}-{r['engine']}.wav"
        src = RUN / name
        require(
            not r["error"]
            and r["ref"] == ref
            and r["wav"] == str(src)
            and all(r[k] == v for k, v in log.items()),
            "trial provenance mismatch",
        )
        copy_audio(src, out / "takes" / name)
        trial = {k: r[k] for k in fields}
        trial["chunks"] = [
            {k: chunk[k] for k in ("arrival", "ready", "compute", "onset")}
            for chunk in r["chunks"]
        ]
        trial["clip"] = "takes/" + name
        trial["cosine"] = (
            cosine.pop((r["engine"], r["case"], r["wav"])) if r["trial"] >= 0 else None
        )
        trials.append(trial)
    cases = []
    engines = []
    for e, label in ENGINES.items():
        group = [r for r in trials if r["engine"] == e]
        by_case = {
            c: summary([r for r in group if r["case"] == c]) for c in (*CASES, "cold")
        }
        cases.extend(dict(engine=e, case=c, **s) for c, s in by_case.items())
        engines.append(
            {
                "id": e,
                "label": label,
                "full": summary([r for r in group if r["case"] in CASES[:-1]]),
                "cold": by_case["cold"],
                "paced": by_case["paced"],
                "warm": summary([r for r in group if r["trial"] >= 0]),
            }
        )
    compare_csv("dialogue.csv", sorted(cases, key=lambda r: (r["engine"], r["case"])))
    write(out / "trials.json", trials)
    return engines, trials


def level(src, blind, dest):
    y, rate = decode(src)
    gain = 10 ** ((-26 - pyln.Meter(rate).integrated_loudness(y)) / 20)
    require(np.max(np.abs(y * gain)) < 1, "level matching clips")
    dest.parent.mkdir(parents=True, exist_ok=True)
    sf.write(dest, y * gain, rate)
    require(sha(dest) == sha(blind), f"blind take mismatch: {blind.name}")


def listening(out, trials):
    listen = RUN / "listen"
    rng = random.Random(int(BATCH))
    key, lines, clips = {}, [], {}
    for case in CASES:
        rows = [r for r in trials if r["case"] == case]
        require(len({r["text"] for r in rows}) == 1, "inconsistent transcript")
        pairs = list(itertools.combinations([r for r in rows if r["trial"] == 0], 2))
        rng.shuffle(pairs)
        line = {"id": case, "text": rows[0]["text"], "pairs": []}
        for i, pair in enumerate(pairs, 1):
            first = rng.randrange(2)
            for turn in (0, 1):
                sides = {}
                for side, label in enumerate("AB"):
                    name = f"{case}-{i}-{turn + 1}-{label}.wav"
                    row = pair[(first + side + turn) % 2]
                    key[name] = row["engine"]
                    src = out / row["clip"]
                    clip = clips.setdefault(src, f"clips/{len(clips):02}.wav")
                    dst = out / "website" / clip
                    if not dst.exists():
                        level(src, listen / name, dst)
                    require(
                        sha(dst) == sha(listen / name), "repeated blind audio differs"
                    )
                    shutil.copyfile(dst, out / "blind" / name)
                    sides[label.lower()] = {"engine": row["engine"], "clip": clip}
                line["pairs"].append(sides)
        lines.append(line)
    require(
        len(clips) == 15 and key == read(RUN / "answer-key.json"), "wrong blind key"
    )
    write(out / "blind/answer-key.json", key)
    return lines


def sources(out):
    clips = read(PRIVATE / "clips.json")
    refs = read(RUN / "references.json")
    raw, rate = decode(PRIVATE / "raw.wav")
    copy_audio(PRIVATE / "raw.wav", out / "sources/raw.wav")
    segments = []
    for name in ("reference.webm", "source.wav", "target", "trick", "vacation"):
        item = clips[name]
        file = name if "." in name else name + ".wav"
        src = PRIVATE / file
        require(sha(src) == item["sha256"], f"bad source checksum: {file}")
        copy_audio(src, out / "sources" / file)
        if "." not in name:
            a, b = item["start"], item["end"]
            require(
                np.array_equal(raw[round(rate * a) : round(rate * b)], decode(src)[0]),
                "cut mismatch",
            )
            segments.append([name, a, b, item["text"]])
            level(src, RUN / "listen" / file, out / "blind" / file)
    require(segments == read(PRIVATE / "segments.json"), "segment mismatch")
    write(
        out / "references.json",
        [
            dict(
                clip=f"sources/{n}.wav",
                start=a,
                end=b,
                text=text,
                **{k: refs[n][k] for k in ("f0_hz", "pause_ms", "length")},
            )
            for n, a, b, text in segments
        ],
    )
    (out / "website/clips").mkdir(parents=True)
    shutil.copyfile(out / "blind/target.wav", out / "website/clips/reference.wav")
    return clips["target"]


def replays(out):
    results = []
    scored = {
        p.parent.name
        for p in PRIVATE.glob("live-*/summary.json")
        if read(p)["seconds"] == 300
    }
    require(
        scored == {"live-" + run for run, _ in LIVE.values()},
        "unexpected scored replays",
    )
    for config, (run, label) in LIVE.items():
        src = PRIVATE / ("live-" + run)
        dest = out / "live" / config
        m = read(src / "summary.json")
        metrics = read(src / "metrics.json")
        require(
            m["matched"] == len(m["onsets"]) == 97
            and not m["missed"]
            and metrics["seconds"] == 300
            and metrics["failures"] == m["failures"],
            "invalid replay",
        )
        onsets = [
            {k: r[k] for k in ("input_s", "delay_ms", "corr", "lag_ms", "shift_frames")}
            for r in m["onsets"]
        ]
        delays = [r["delay_ms"] for r in onsets]
        stats = np.round(np.percentile(delays, [50, 95, 100]), 2).tolist()
        require(stats == m["delay_ms"], "onset distribution mismatch")
        for name in ("input", "output", "original", "converted"):
            copy_audio(src / f"{name}.wav", dest / f"{name}.wav")
        clocks = {k: np.load(src / f"{k}.npy")[:, 1] for k in ("input", "output")}
        t0 = clocks["input"][0]
        for k, values in clocks.items():
            require(
                len(values) * 160 == sf.info(dest / f"{k}.wav").frames,
                "bad clock length",
            )
            np.save(dest / f"{k}_seconds.npy", values - t0)
        chunks = np.array(metrics["chunks"], dtype=float)
        chunks[:, 0] -= t0
        write(
            dest / "measurements.json",
            {
                "onsets": onsets,
                "stats": np.array(metrics["stats"], dtype=float).tolist(),
                "chunks": chunks.tolist(),
                "failures": metrics["failures"],
            },
        )
        results.append(
            dict(
                configuration=config,
                label=label,
                run=run,
                seconds=300,
                matched=len(delays),
                missed=0,
                delays_ms=delays,
                median_ms=stats[0],
                p95_ms=stats[1],
                max_ms=stats[2],
                over_500_ms=sum(d > 500 for d in delays),
                underruns=len(m["failures"]),
                queue_growth_10ms_frames=m["queue_growth_frames"],
                rss_change_mib=m["rss_change_mib"],
                **{"pass": m["pass"]},
            )
        )
    compare_csv("live.csv", results)
    return results


def inventory(root):
    paths = sorted(root.rglob("*"))
    require(not any(p.is_symlink() for p in paths), "symlink in release")
    return {
        p.relative_to(root).as_posix(): sha(p)
        for p in paths
        if p.is_file() and p != root / "manifest.json"
    }


def verify(root):
    manifest = root / "manifest.json"
    require(sha(manifest) == MANIFEST_SHA256, "untrusted manifest")
    files = inventory(root)
    require(files == read(manifest)["sha256"], "unexpected, missing or changed files")
    clips = [v for k, v in files.items() if k.startswith("website/clips/")]
    require(len(set(clips)) == len(clips) == 16, "duplicate website audio")
    for name in files:
        if name.endswith((".wav", ".webm")):
            decode(root / name)
    print(f"{len(files)} verified payloads, {len(clips)} unique website clips")


def build(out):
    target = sources(out)
    engines, trials = dialogue(out, target["sha256"])
    lines = listening(out, trials)
    live = replays(out)
    write(
        out / "website/snapshot.json",
        {
            "version": 1,
            "baseline": BASE,
            "engines": engines,
            "lines": lines,
            "live": live,
            "reference": {"text": target["text"], "clip": "clips/reference.wav"},
        },
    )
    for name in ("checkpoints.json", "dialogue.csv", "live.csv", "NOTICE.txt"):
        shutil.copyfile(name, out / name)
    write(
        out / "manifest.json",
        {
            "version": 1,
            "baseline": BASE,
            "batch": BATCH,
            "gpu": "RTX 4090",
            "sha256": inventory(out),
        },
    )
    print("manifest", sha(out / "manifest.json"))
    verify(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path, metavar="DIRECTORY")
    args = parser.parse_args()
    if args.verify:
        verify(args.verify)
    else:
        require(not DEST.exists(), "move the previous staging directory first")
        DEST.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=DEST.parent) as temp:
            root = Path(temp) / "v1"
            build(root)
            root.rename(DEST)
