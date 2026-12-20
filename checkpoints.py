"""Preview, fetch or verify one pinned Voice Lab checkpoint without loading it."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def main():
    models = json.loads(Path(__file__).with_name("checkpoints.json").read_text())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=models)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true", help="download and verify")
    mode.add_argument("--verify", action="store_true", help="check local files offline")
    args = parser.parse_args()
    model = models[args.name]
    repo, revision = model["repo"], model["revision"]
    files = [*model["files"], *model["sha256"]]
    if not re.fullmatch(r"[\w-]+/[\w.-]+", repo) or not re.fullmatch(r"[a-f0-9]{40}", revision):
        parser.error("Expected a Hub model ID and a full commit SHA")
    if not model["sha256"] or len(set(files)) != len(files):
        parser.error("Expected unique filenames and at least one pinned checksum")
    for name in files:
        if not re.fullmatch(r"[\w.][\w./-]*", name) or ".." in Path(name).parts:
            parser.error(f"Invalid checkpoint path: {name}")

    cache = Path("private/hf/hub")
    base = cache / ("models--" + repo.replace("/", "--")) / "snapshots" / revision
    destination = ["--cache-dir", str(cache)]
    if args.name == "meanvc2":
        base = Path("audio.cpp/models")
        destination = ["--local-dir", str(base)]

    if not args.verify:
        hf = Path(sys.executable).with_name("hf")
        command = [str(hf), "download", repo, *files, "--revision", revision, *destination]
        if not args.fetch:
            command.append("--dry-run")
        subprocess.run(command, check=True)
        if not args.fetch:
            return

    for name in files:
        path = base / name
        if not path.is_file():
            sys.exit(f"Missing: {path}")
        if name in model["sha256"]:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != model["sha256"][name]:
                sys.exit(f"Checksum mismatch: {path}")
    print(f"{repo}@{revision}: files present={len(files)}, SHA-256 matches={len(model['sha256'])}")


if __name__ == "__main__":
    main()
