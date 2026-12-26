# Working together

Several people can work in one drawing, part or BIM project at the same time, on a server of your own. One FormCAD hosts and the others join. There is no account and no hosted service. Part of the [[User-Manual]]. The full text, with every limit, is chapter 27 of `docs/MANUAL.md`.

## Start a session

Open the **Team** panel with Window, Team, or with **Team** on Home. Joining needs no open document.

**The host**

1. Under **Host on this computer**, give a project name.
2. For other computers, listen on this computer's network address. The server is then encrypted with its own certificate. With 127.0.0.1 only this computer can join.
3. Choose who can join and press **Start hosting**.
4. Copy an invitation and send it to one person: an editor may work, a viewer may only look.
5. Open a drawing and press **Share this drawing**.

**Everyone else**

1. Under **Team server**, paste the invitation, give your name and press **Join**.
2. Open a drawing from the list.

If the host's address changes, join again with the new address or a new invitation; shared drawings go on by themselves.

## While you work

| You want to | Do this |
| --- | --- |
| See who is here | look at the strip at the bottom of the drawing |
| Follow someone's view | click their face in the strip; your own click or wheel turn ends it |
| Keep objects for yourself | select them and press **Hold selection**; **Release what I hold** gives them back |
| Take back a change | Undo; it takes back only your own changes, and says so when someone changed the same thing after you |
| Work without a network | go on; the strip counts the changes that wait, and they are sent when the server is back |

Markups, replies, punch items and issues carry the name you joined with, also in the annotated PDF. What someone is editing is held for them without anyone asking. Your current layer, colour and text height stay your own.

## History

**Save version** names the present state. For any version, **Compare** selects what was added or changed since, **Open** makes a copy, and **Restore** brings the state back as one step of Undo.

## The vault on the server

**Connect the vault** links your vault to the server. **Send** and **Fetch** exchange versions, and **Lock** stops others from sending that file. When both sides changed, the others' work arrives on a branch of its own: merge it in the Vault panel, then send.

## Limits

- Everyone uses the same version of FormCAD.
- Files a project only points to (IFC models, point clouds, outside references, plan sets in DXF or DWG) are not sent. Each computer needs its own copy.
- PDF plan sets of up to 32 MB go through the team server when you add them, or with **Send to the others** in the Review panel. For a larger one, use **Choose my copy...** on the sheet.
- Joining needs the desktop app; the browser build cannot check a server's own certificate.
- Tested with two copies on one Linux computer, joined by a network of their own, with other clocks and a pulled cable; not yet between two real computers or on macOS and Windows.
