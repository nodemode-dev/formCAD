# Live editing

How two or more copies of FormCAD keep one document the same. For using it, see [[Manual-Teamwork]]. The decisions behind it are in `backend/HASHOUT_LOG.md`, entry "Several people in one drawing" (v0.75.0).

## Layout

| Path | What lives there |
| --- | --- |
| `backend/app/team/ops.py` | `build` turns a finished change into a short list of operations; `apply` is the only code that changes a shared document from operations |
| `backend/app/team/patch.py` | compares records and header values inside, so a site or a building sends one element and not everything |
| `backend/app/team/shared.py` | what is shared, what stays personal (`PERSONAL`), and the number range each copy gets (`seat`) |
| `backend/app/team/coedit.py`, `backend/app/team/live.py` | a copy's side: pending changes, rebase, undo, holds, presence |
| `backend/app/team/livehost.py`, `backend/app/team/server.py`, `backend/app/team/host.py` | the host: one order for all changes, the log, checkpoints, tokens |
| `backend/app/team/past.py` | history, named versions, compare and restore |
| `backend/app/team/wire.py`, `backend/app/team/tls.py` | the connection and the certificate with its fingerprint |
| `backend/app/team/vaulthost.py`, `backend/app/vault/remote.py` | the vault over the same server |
| `backend/app/routers/live.py` | the window's routes; `backend/app/automation/views/team.py` is the agent tool `team_edit` |
| `frontend/src/live/` | the Team panel, the strip, pointers and faces |
| `backend/tests/core/test_teamwork.py` | the tests |

## How a change travels

1. A command commits. Before the change is final, `live.stage` builds its operations and refuses one that cannot be shared, that a viewer made, or that touches something another person holds. Nothing has happened yet at that point.
2. The change applies at once on your copy and waits in the pending list.
3. The host checks size, form, role and holds, applies it, writes it to the log, and tells everyone in one order.
4. A copy that hears someone else's change first takes its own pending changes off with their inverses, applies theirs, and puts its own back on.

Work done offline is the same pending list, only longer. It is saved with the file.

## The rules

1. Every rule that looks at more than one object is decided inside `ops.apply`, never by the sender. The host and all copies run the same function, so the same log gives the same document.
2. New ids never meet: a store that hands out numbers from a document header starts at `id_base`. A new store of that kind must do the same, or two people can get one number.
3. A counter named `next` is never sent.
4. Undo is a new change that applies the inverse. A step is left out when someone else changed the same field, object or element since.
5. A part sends its features and its finished body. When two people's edits crossed, the later one rebuilds once and sends the result.
6. When a name still clashes (two blocks named alike), the host refuses the later one and a copy goes under Recover.
7. Anything that stays local, such as a new per-person setting, is listed in `shared.PERSONAL`.

## Tokens and trust

There are two tokens, editor and viewer. They travel only in headers and are kept in the system's password store, so a host that restarts does not lock anyone out. Between computers the connection is https with the host's own certificate; the joining side checks the fingerprint before it sends the token. Plain http is accepted for a server on the same computer only. A server without a window runs with `python -m app.team.server PROJECT --host ADDRESS` in `backend/`; `--new-tokens` replaces both tokens.

## Checking a change here

Run `./formCAD test engine -k teamwork`. For anything that touches `ops.py` or `patch.py`, also run random edits, undos and dropped connections from several copies on one document and compare a hash of the whole state on every copy with the host's.

## Related

[[Engine]] · [[Interface]] · [[Agents-and-MCP]] · [[Manual-Teamwork]]
