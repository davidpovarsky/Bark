# Evidence archive

This repository holds product code, tests and real documentation only.
Agent evidence, validation captures, QA run outputs and logs are stored outside the code repository.

| | |
|---|---|
| Enforcement date | 2026-12-21 |
| Branch | `integration/hq-account-7b89` |
| Parent commit | `8db865a8e6dfde0ce0c80307151a0d5801fab1c1` |
| Files offloaded | 20 (352,912 bytes) |
| Server archive | `/mnt/development/projects/agent-evidence/repo-offload-20261221/Bark/integration__hq-account-7b89/evidence-delta.tar.zst` |
| Archive SHA256 | `4cfdfda265b78840b382bd12f21921ce1498317c98fd41ff9b61002d42dac450` |
| Manifest | `/mnt/development/projects/agent-evidence/repo-offload-20261221/Bark/integration__hq-account-7b89/MANIFEST.tsv` |

Restore any offloaded file: `git checkout 8db865a8e6dfde0ce0c80307151a0d5801fab1c1 -- <path>` (history is unchanged), or extract the archive.

Files referenced by code, scripts, CI workflows, Xcode/SPM/build manifests or agent instructions,
team docs (`ai-team`), license/provenance files, top-level guides and every path that exists in the
upstream project are kept in place.

New evidence and logs: write them to `/mnt/development/projects/agent-evidence/Bark/<task>/` or to the
untracked `.reports/` folder of your worktree, and reference them from Asana by path and SHA256.
`.gitignore` and `.github/workflows/evidence-hygiene-guard.yml` (on both `pull_request` and `push`) enforce this.

See [`CODE_ATLAS.md`](CODE_ATLAS.md) and `.github/code-atlas/current/` for the live repository catalog.

<!-- hygiene-guard-v2-20261221 -->
Guard upgraded on `2026-12-21`: `.github/workflows/evidence-hygiene-guard.yml` now enforces cleanliness on both `pull_request` and `push` (blocking new evidence/logs, `* (2).*` duplicates, and new top-level case collisions).
