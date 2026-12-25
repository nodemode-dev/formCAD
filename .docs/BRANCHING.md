# Branching model

The branch model for FormCAD. The repository has one owner and a co-owner, and agents do much of the work, so the process is light: one protected release branch, short-lived work branches, and every change lands through a pull request merged with a merge commit. The short form of these rules is `BRANCHING.md` at the repository root.

## The branches

```
main ────●──────────●──────────●──────── protected, always releasable; release commits are built from compile_vX.Y.Z
          \        /          /
           feat/[topic]-[x.y.z]          work branches, short-lived,
            fix/[topic]-[x.y.z]          deleted after merge
```

| Branch | Role | Rules |
| --- | --- | --- |
| `main` | Stable, releasable at any commit | Protected: pushes are blocked. Receives pull requests only, merged with a merge commit, never squashed or rebased. CI must pass. |
| `feat/[topic]-[x.y.z]` | New capability | Branch from `main`, pull request back to `main`. |
| `fix/[topic]-[x.y.z]` | Bug fix | Branch from `main`, pull request back to `main`. |
| `docs/[topic]` | README, wiki, manual only | Branch from `main`, pull request back to `main`. No version bump. |
| `chore/[topic]` | Tooling, scripts, dependencies, CI | Branch from `main`, pull request back to `main`. |
| `compile_vX.Y.Z` | Release artifact, not a working branch | Created or moved to main's head by `formai-build` only. Never create or push it by hand. |

The names `main` and `compile_v*` are reserved.

## Workflow

1. `git switch main && git pull`, then `git switch -c feat/[topic]-[x.y.z]`.
2. Commit in small steps. Message format: `type(scope): lowercase sentence describing the effect (x.y.z)`. Author and committer are `nodemode-ai <mackin@nodemode.ai>` for nodemode-ai's own work; a contributor, and any chat or agent working for one, commits under the contributor's own name and GitHub email, and nobody else's commits are re-authored, re-signed, squashed or rebased. No `Co-Authored-By:` or other co-author trailers and no generated-with lines in commits or pull requests.
3. For a release, the last commit bumps every version site: `chore(release): version x.y.z (x.y.z)` (the list of sites is on the wiki's Releasing page).
4. For nodemode-ai's own work, `fpush` signs the commits, pushes, opens the pull request into `main` and merges it with a merge commit when the checks pass.
5. Delete the branch after the merge.

## Releases and tags

Versioning is semver: patch for fixes, minor for new features or workspaces, major for milestones or breaking changes. Versions and tags read `v` then three dot-separated integers, always with dots (`v0.68.0`), never underscores or hyphens inside the version. After a release commit merges, the owner runs `formai-build`, which points `compile_vX.Y.Z` at main's head and starts formcompiler's release; formcompiler drafts the release tagged `vX.Y.Z` at that commit. Tags therefore exist only on `main` commits. A person reviews and publishes the draft.

## GitHub protection settings

One-time setup in Settings, Branches, for `main`: require a pull request before merging, require the CI checks to pass, allow merge commits only (disable squash and rebase merging), block force pushes, block deletions.

## Keeping branches healthy

- Merge `main` into your work branch when it drifts; resolve conflicts on the branch, never on `main`.
- Branches live days, not weeks. One phase per branch.
- Keep the wiki in step: a change to a subsystem's contract updates its page in `.docs/wiki/` in the same pull request.
