import io
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pynvml as nv
import requests
import soundfile as sf
import torch
from omnivoice import OmniVoice

p = Path("private")
clock = time.perf_counter
clips = json.loads((p / "clips.json").read_text())
profile = (p / "profile").read_text()
api = "http://127.0.0.1:17493"
models = ["direct", "omnivoice", "chatterbox_turbo"]
lines = {k: [clips[k]["text"]] for k in ("trick", "vacation")}
clauses = [
    "Wait a moment.",
    "Who moved the curtain?",
    "I was saving that surprise for you!",
]
lines.update(
    new=["Oh, you thought that was the ending?"],
    long=[" ".join(clauses)],
    paced=clauses,
)
revs = {
    r: subprocess.check_output(["git", "-C", r, "rev-parse", "HEAD"], text=True).strip()
    for r in ["OmniVoice", "voicebox"]
}
revs.update(
    {
        i.parent.parent.name: i.read_text().strip()
        for i in (p / "hf/hub").glob("models--*/refs/main")
    }
)
nv.nvmlInit()
device = nv.nvmlDeviceGetHandleByIndex(0)


def sample(stop, mem):
    while True:
        mem.append(nv.nvmlDeviceGetMemoryInfo(device).used // 2**20)
        if stop.wait(0.025):
            break


model = None
session = requests.Session()


def render(engine, text, seed):
    global model, prompt
    if engine == "direct":
        if model is None:
            model = OmniVoice.from_pretrained(
                "k2-fsa/OmniVoice",
                device_map="cuda",
                dtype=torch.float16,
                load_asr=False,
            )
            prompt = model.create_voice_clone_prompt(
                ref_audio=str(p / "target.wav"), ref_text=clips["target"]["text"]
            )
        torch.manual_seed(seed)
        y = model.generate(
            text=text, voice_clone_prompt=prompt, language="English", num_step=32
        )[0]
        return y, model.sampling_rate
    r = session.post(
        api + "/generate/stream",
        json={
            "text": text,
            "profile_id": profile,
            "language": "en",
            "engine": engine,
            "seed": seed,
            "normalize": False,
            "effects_chain": [],
        },
        timeout=180,
    )
    if not r.ok:
        raise RuntimeError(r.text[:350])
    return sf.read(io.BytesIO(r.content), dtype="float32")


stamp = str(int(time.time()))
out = p / stamp
out.mkdir()
(p / "latest").write_text(stamp)


def run(engine, key, parts, trial):
    seed = 42 + trial
    row = {
        "batch": stamp,
        "engine": engine,
        "case": key,
        "text": " ".join(parts),
        "trial": trial,
        "seed": seed,
        "steps": None if engine == "chatterbox_turbo" else 32,
        "revisions": revs,
        "ref": clips["target"]["sha256"],
        "error": None,
    }
    mem = []
    stop = threading.Event()
    thread = threading.Thread(target=sample, args=(stop, mem))
    thread.start()
    chunks = []
    timings = []
    start = clock()
    end = 0
    gaps = []
    try:
        for i, text in enumerate(parts):
            arrival = [0.35, 1.0, 1.85][i] if key == "paced" else 0
            time.sleep(max(0, start + arrival - clock()))
            before = clock()
            y, sr = render(engine, text, seed + i)
            ready = clock() - start
            assert sr == 24000 and np.isfinite(y).all() and np.max(abs(y)) > 0.003
            onset = np.flatnonzero(abs(y) > 0.01)[0] / sr
            timings.append(
                {
                    "arrival": arrival,
                    "ready": ready,
                    "compute": ready - (before - start),
                    "onset": onset,
                }
            )
            if i == 0:
                row["first_s"] = ready + onset
            else:
                gaps.append(max(0, ready - end))
                chunks.append(np.zeros(round(gaps[-1] * sr), dtype="float32"))
            end = max(end, ready) + len(y) / sr
            chunks.append(y)
        audio = np.concatenate(chunks)
        path = out / f"{key}-{trial}-{engine}.wav"
        sf.write(path, audio, sr, subtype="FLOAT")
        duration = len(audio) / sr - sum(gaps)
        row.update(
            wav=str(path),
            completion_s=ready,
            play_end_s=end,
            gaps_s=gaps,
            chunks=timings,
            duration_s=duration,
            rtf=sum(t["compute"] for t in timings) / duration,
            clipped=int(np.sum(abs(audio) >= 0.99996)),
        )
    except Exception as e:
        row["error"] = repr(e)
        if trial < 0:
            raise
    finally:
        stop.set()
        thread.join()
        row["peak_device_mib"] = max(mem, default=None)
        with (p / "runs.jsonl").open("a") as f:
            print(json.dumps(row), file=f)
        print(stamp, engine, key, trial, row.get("first_s"), row["error"], flush=True)


for e in models:
    if "--cold" in sys.argv and e != "direct":
        r = session.post(api + "/models/" + e.replace("_", "-") + "/unload")
        r.raise_for_status()
    run(e, "cold" if "--cold" in sys.argv else "pilot", ["Did you hear that?"], -1)
if "--pilot" not in sys.argv:
    for trial in range(5):
        for key, parts in lines.items():
            for e in models[trial % 3 :] + models[: trial % 3]:
                run(e, key, parts, trial)
