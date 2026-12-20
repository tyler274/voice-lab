import json
import sys
from pathlib import Path

import numpy as np
from resemblyzer import VoiceEncoder, preprocess_wav

p = Path("private")
folder = p / (p / "latest").read_text()
encoder = VoiceEncoder(device="cpu")


def embed(file):
    return encoder.embed_utterance(preprocess_wav(Path(file)))


refs = np.array([embed(p / f"{k}.wav") for k in ("trick", "vacation")])
results = {}
for key in ["target", "source"]:
    results[key] = (refs @ embed(p / f"{key}.wav")).tolist()
if len(sys.argv) > 1:
    results["converted"] = (refs @ embed(Path(sys.argv[1]) / "converted.wav")).tolist()
print("controls", results)
for engine in ("direct", "omnivoice", "chatterbox_turbo"):
    scores = []
    for row in json.loads((folder / "scores.json").read_text()):
        if row["engine"] != engine or row["trial"] < 0 or row["error"]:
            continue
        scores.append(
            {
                "wav": row["wav"],
                "case": row["case"],
                "cosine": float((refs @ embed(row["wav"])).mean()),
            }
        )
    results[engine] = scores
    print(engine, np.percentile([s["cosine"] for s in scores], [0, 50, 100]))
(folder / "similarity.json").write_text(json.dumps(results, indent=2))
