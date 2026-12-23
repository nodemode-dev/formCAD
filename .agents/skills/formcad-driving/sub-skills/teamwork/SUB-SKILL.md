---
name: teamwork
description: Works in a FormCAD drawing, part or project that several people edit at once over a team server. Use when asked to join or share a document, see who is editing, hold objects, name or restore a version, or when an edit is refused because someone else holds the object.
---

# Working in a shared document

One tool does it: `team_edit` with `what` and `values`. The document tools stay the same; in a shared document every edit is sent to everyone and shows as the agent of the person you work for. Changes from others arrive by themselves. There is no sync operation.

## Order of work

1. `team_edit` `status`. `linked` false means the document is not shared: work as usual.
2. When it is linked, read `role` (a viewer cannot change anything), `state` (live, connecting, offline), `people` and `holds`.
3. Before a long piece of work, `reserve` the `ids` you will change: an object's handle, or a building element's id. `release` them when you are done.
4. Before a change that is hard to judge later, `version` with a `name` a person will understand.
5. Make the change with the usual tools and check it. Then `status` again: `queued` above 0 means changes still wait for the server.

## Operations

| `what` | `values` |
| --- | --- |
| `join` | `url`, `token`, `user`, and `fingerprint` for an https address |
| `drawings`, `open` | `url`; `url` and `doc` |
| `share` | `url`, `name` |
| `history`, `compare`, `restore` | `before`, `limit`; `older` and `newer` (left out: now); `rev` |
| `leave` | stops sharing; reports `kept_back`, the changes that were not sent |

## Rules

- A token is a secret. Use only one the person gave you for this. Never ask for one in public, repeat it, or write it into a file.
- An edit refused because someone holds the object names that person. Say who, stop, and do not work around it.
- `formcad_undo` takes back your side's own changes only. When someone changed the same thing later, that step is left out and named: report it.
- `restore` changes the document for everyone. Do it only when asked; `compare` first and tell the person what will change.
- Offline is not an error. Your changes wait and are saved with the file. Say how many wait.
- Hosting a server and connecting the vault are done by the person in the Team panel. A server without a window is `python -m app.team.server PROJECT --host ADDRESS` in the `backend` folder; start one only when asked.

## Limits to tell the person

Files a project only points to (IFC models, point clouds, outside references, plan sets in DXF or DWG) are not sent. A PDF plan set of up to 32 MB goes through the team server: `review_edit` `send_file` with `set` gives it, `fetch_file` gets one that somebody sent. Everyone needs the same version of FormCAD.
