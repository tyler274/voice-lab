---
name: voice-checkpoints
description: Uses Hugging Face Skills and the hf CLI when locating, fetching, verifying or updating Voice Lab checkpoints, tokenizers and benchmark dependencies.
---

# Voice Lab checkpoints

Use the Hugging Face Skills plugin for Hub metadata and the `hf` CLI pinned by `omni.lock` for local files. Check the installed command's help before using new options. The plugin and the local CLI have separate credentials. Public model reads do not require login.

1. Check the model card and license with the Hub plugin. Distinguish the original model from the publisher and format of a conversion. OmniVoice weights are CC BY-NC. Do not assume a conversion changes the license.
2. Record the Hub repository, full immutable revision and exact files in `checkpoints.json`. Put the Hub LFS SHA-256 values in `sha256` and the other filenames in `files`. Do not substitute a branch, CDN identifier or ETag for these values.
3. From the prepared lab root, run `nix develop --command .omni/bin/python checkpoints.py NAME` to preview a single download. Choose `omnivoice`, `turbo`, `meanvc2` or `whisper`. Check the size and paths. Add `--fetch` only when a download is requested. Use `--verify` to check local files without network access.
4. Keep model data, tokens and caches out of Git. Report the verified revision and any missing files. Do not claim the benchmark loaded a specific revision based only on a cache match. Do not upload recordings, redistribute weights or launch remote jobs as part of verification.
