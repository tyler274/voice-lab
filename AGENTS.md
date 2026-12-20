# Voice Lab contribution rules

Use `linear-delivery` for planning and implementation and `pr-with-evidence` before opening or updating a PR. Both live in `.agents/skills/`. Update them together from [agent-skills](https://github.com/tyler274/agent-skills) with `sync.py`, including `.agents/agent-skills.lock` in the same PR. Keep experiment rules here.

- Use a focused issue and branch for each change. Protect `main` from direct pushes. Never bypass review, force-push shared history or merge without authorization.
- Run `git diff --check origin/main...HEAD` and `bash -n lab`. Use `nix develop --command` for Python checks and the local launcher for model runs. Record the tested commit, hardware, model revisions, input cohort, failures and observed outputs. Distinguish analysis of saved runs from a new benchmark.
- Keep `private/`, environments, profiles, caches and model downloads out of Git. Use an explicit release manifest for approved recordings and sanitized results. Verify attribution, redistribution terms and checksums. Do not publish the entire working directory.
- Report synthesis and live conversion separately. Do not pool case medians, count repeated listening pairs as new trials or infer acting quality from a speaker embedding.
