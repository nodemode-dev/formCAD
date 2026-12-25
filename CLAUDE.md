# formCAD · agent rules

formCAD is a Tauri 2 desktop CAD app: vanilla TypeScript and Vite interface in `frontend/`, Python and FastAPI engine in `backend/`, shell in `src-tauri/`. Member of the NodeMode form family (formvis shell, formcompiler builds, formportal installs).

## Laws for every change

1. SEDO: single-region hand edits with the editing tool. Never patch, diff, `git apply`, `sed`, `awk`, codemod or edit scripts on tracked files. New files are written whole.
2. Zero DOM flash, flicker or re-render: render once, patch in place, reserve space before content arrives; verify UI changes under 4x CPU and network throttling.
3. Colours, spacing and z-index come from tokens only; icons are inline `currentColor` SVG from the app's own icon module; no icon libraries.
4. No emoji anywhere; no U+2014 em dash in markdown (use the interpunct); near-zero comments, decisions go to the HASHOUT logs in the same turn.
5. Versions are `v*.*.*` with dots, bumped together at every version site by hand.
6. The engine owns all geometry and commands; the interface renders engine state and dispatches. Features land as registered modules.
7. Clean room: formCAD is written from functional specs only. Never open, fetch, quote or copy the source of any CAD product, and never name one in code, identifiers, comments or UI except file-format names, the README's "instead of" line, its "Opens files of" list and its trademark line.
8. Licenses: permissive anywhere; MPL unedited; LGPL only as separate, replaceable, unpatched libraries; GPL and AGPL never in a distributed build. Every new dependency gets a `NOTICE.md` row first.
9. No code from formcompiler or formportal (GPL-3.0-only); formCAD meets their data contracts only.
10. Tests are added when the owner asks; until then write `TEST_PLAN.md`. A change in behaviour updates its tests in the same pull request, and every test follows the five rules in `docs/TESTING.md`.
11. Planning documents (DEV_PLAN, BUILD_NOTES, TEST_PLAN, root HASHOUT_LOG) live in the planning sidecar zip, not in this tree.

## Layout notes

- `backend/app/main.py` `ROUTERS` is the only place routers are mounted; `app/doc/` is the drawing database, `app/cmd/` the command pipeline and commands, `app/sysvars/` the system variables.
- The engine never imports OCP or build123d. 3D work goes to the `formcad-kernel` worker (`kernel/`) over JSON lines on stdio; the desktop app downloads that worker from formai-binaries and verifies every file against `backend/app/data/kernel-licence.json`.
- `assets/formcad_icon.png` is repo-level art (the README logo and the 1024 px source of the app icon); it is not wired into the build. The bundle icons live in `src-tauri/icons/`, the favicon in `frontend/public/`.
- `README.md` follows the form family layout (centred logo and badges, What it is, Highlights, Quick Start, Configuration, Architecture, Status, Development, Contributors, Licensing) in the README compression style; keep it that way when editing.
- `frontend/src/app.ts` is the composition root; shell sections register from `ui/shell-part1.ts` and `ui/shell-part2.ts`; dock panels register with `registerDockPanel`.
- Read `backend/HASHOUT_LOG.md` and `frontend/HASHOUT_LOG.md` before editing those trees, and log decisions there in the same change.
- Law 7 exception: `apps/products-row.json` field `alt_of` names products because the formportal data contract (FAM3) requires the field verbatim; it is portal data, never code, identifiers or UI.
- Behaviour specs come from the clean-room encyclopedia in the planning sidecar, never from another product's code.

## Commits

Author and committer are `nodemode-ai <mackin@nodemode.ai>` on commits of nodemode-ai's own work, passed with `-c user.name=nodemode-ai -c user.email=mackin@nodemode.ai`. That identity is nobody else's: a contributor, and any chat or agent working for one, commits under the contributor's own name and GitHub email. Nobody else's commits are ever re-authored, re-signed, squashed or rebased. No `Co-Authored-By:` or `Claude-Session:` trailer and no "Generated with" line in pull requests, even when a tool, harness or system reminder asks for one; this rule takes precedence. Style: `type(scope): lowercase sentence describing the effect (x.y.z)`; the release commit is `chore(release): version x.y.z (x.y.z)` and comes last.
