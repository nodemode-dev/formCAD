# Development workflow

Read `CLAUDE.md` and `AGENTS.md` at the repository root first, then `CONTRIBUTING.md`. The laws bind every change, whether a person or an agent makes it.

## The laws

1. **Surgical edits.** Single-region hand edits to existing files. No patches, diffs, codemods, sed or edit scripts on tracked files. New files are written whole.
2. **Zero DOM flash.** Render once, patch in place, reserve space before content arrives. Check UI changes under throttled CPU and network.
3. **Tokens only.** Colours, spacing and z-index come from the token files; icons are inline `currentColor` SVG from the app's own icon module. No icon libraries.
4. **No emoji, no long dash in markdown.** Use the interpunct. Near-zero comments in code; decisions go to the HASHOUT logs in the same change.
5. **Versions** are `v*.*.*` with dots, bumped together at every version site by hand.
6. **The engine owns geometry and commands.** The interface renders and dispatches. Features land as registered modules.
7. **Clean room.** Specs only. Never open, quote or name another CAD, CAM, CAE or EDA product, except file-format names and, in the README, the "Opens files of" list and the trademark line.
8. **Licences.** Permissive anywhere; MPL unedited; LGPL only as separate, replaceable programs; GPL and AGPL never in a distributed build. A `NOTICE.md` row before any dependency.
9. **No code from the GPL sibling projects.**
10. **Tests** are added when the owner asks; until then a TEST_PLAN.md is written in the planning sidecar. A change in behaviour updates its tests in the same pull request, and every test follows the five rules in `docs/TESTING.md`.
11. **Planning documents** live in the planning sidecar, not in this tree.

## Also

- Every new route requires the session token. Paths are validated and output extensions forced. Subprocesses take argument lists, a timeout and bounded output.
- Every command or route that touches files, processes or settings is classified for macros and agents.
- Every computing job has size caps checked before it starts.
- Data ships with a cited source per value, or not at all.

## HASHOUT logs

Each tree has a living decision log, newest first, read before editing and written in the same change: `backend/HASHOUT_LOG.md`, `frontend/HASHOUT_LOG.md`, `kernel/HASHOUT_LOG.md`, `mesher/HASHOUT_LOG.md`, `bim/HASHOUT_LOG.md`, `dwg/HASHOUT_LOG.md`, `src-tauri/HASHOUT_LOG.md`, `android/HASHOUT_LOG.md`, `setup/HASHOUT_LOG.md`, and the demo logs (`demo/HASHOUT_LOG.md`, `demos/part/HASHOUT_LOG.md`, `demos/graph/HASHOUT_LOG.md`). The code carries near-zero comments; the reasons live in these logs, anchored by file and symbol. The root log, DEV_PLAN and BUILD_NOTES live in the planning sidecar, not in this tree.

## What CI checks

`.github/workflows/ci.yml` runs on every pull request and on pushes to main and `compile_v*`:

| Job | What it checks |
| --- | --- |
| `seen` | on a push, whether a run has passed with exactly the same files; if so, only the light jobs run on `main` and none on `compile_v*` |
| `frontend` | `npm ci`, `tsc --noEmit`, `npm run build` on Node 22 |
| `backend` | install from the hashed `backend/requirements.lock`, compile, `formcad_engine.py --selfcheck`, boot the engine and probe `/api/health` |
| `scripts` | `ruff check` with the rules in `ruff.toml` (faults only, no style); `bash -n` and the executable bit on every shell script; no em dash in tracked markdown and no emoji in tracked text |
| `shell` | `cargo check --locked` for the Tauri shell on macOS and Windows |
| `linux` | twelve parts side by side: `setup/notices.py --check`, then `./formCAD test unit`, `engine`, `workers` (workers required), `scripts` and `browser` |
| `engine-systems` | the engine tests on macOS and Windows, in two and three parts |
| `engine-freeze` | on macOS (arm and Intel), Windows and Linux: `./formCAD agents check`, `setup/hole_tables.py --check`, freeze the engine and run its selfcheck, start it with `setup/smoke_engine.py` to draw, save, reopen and export, then a licence scan of the frozen engine for GPL and AGPL files |
| `test` | nothing itself; it is green only when all the others are |

`.github/workflows/sbom.yml` writes one CycloneDX file per component on demand. `.github/workflows/audit.yml` looks up vulnerable packages every Monday and when a lock changes (`setup/audit_packages.py`, `npm audit`). `.github/workflows/wiki.yml` publishes `.docs/wiki/` (see [[Home]]).

## Commits and pull requests

Author and committer are `nodemode-ai <mackin@nodemode.ai>` for nodemode-ai's own work. A contributor, and any chat or agent working for one, commits under the contributor's own name and GitHub email, and nobody else's commits are re-authored, re-signed, squashed or rebased. Style: `type(scope): lowercase sentence describing the effect (x.y.z)`; the release commit comes last. No co-author trailers and no generated-with lines. Work happens on a branch from main and lands through a pull request merged with a merge commit; `fpush` signs, opens and merges nodemode-ai's own. The branch model, names and release rules are in `.docs/BRANCHING.md` (the short form is `BRANCHING.md` at the root). Releases are on [[Releasing]].
