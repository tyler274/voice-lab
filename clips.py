import hashlib
import json
from pathlib import Path

import requests
import soundfile as sf

p = Path("private")
api = "http://127.0.0.1:17493"
x, sr = sf.read(p / "raw.wav")
clips = {}
for key, a, b, text in json.loads((p / "segments.json").read_text()):
    if key not in {"target", "trick", "vacation"} or not 0 <= a < b <= len(x) / sr:
        raise ValueError("Invalid clip name or time range")
    f = p / f"{key}.wav"
    sf.write(f, x[round(sr * a) : round(sr * b)], sr)
    clips[key] = {
        "start": a,
        "end": b,
        "text": text,
        "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
    }
for name in ["reference.webm", "source.wav"]:
    if (p / name).exists():
        clips[name] = {"sha256": hashlib.sha256((p / name).read_bytes()).hexdigest()}
(p / "clips.json").write_text(json.dumps(clips, indent=2))
name = "Nihilux private " + clips["target"]["sha256"][:8]
profiles = requests.get(api + "/profiles").json()
profile = next((i for i in profiles if i["name"] == name), None)
if not profile:
    r = requests.post(
        api + "/profiles",
        json={"name": name, "language": "en", "default_engine": "omnivoice"},
    )
    r.raise_for_status()
    profile = r.json()
uid = profile["id"]
url = api + "/profiles/" + uid + "/samples"
if not requests.get(url).json():
    r = requests.post(
        url,
        files={"file": ("target.wav", (p / "target.wav").read_bytes(), "audio/wav")},
        data={"reference_text": clips["target"]["text"]},
    )
    r.raise_for_status()
(p / "profile").write_text(uid)
print(uid, requests.get(url).json())
