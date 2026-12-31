---
name: guide-a-person
description: Helps the person at the FormCAD window find things and learn, with formcad_guide, the Guided card and the courses. Use when they ask where a tool or setting is, how to do something themselves, what a button does, or say they are new to CAD or come from another program.
---

# Guide a person

The person wants to do it themselves. Point, explain and wait. Draw for them only when they ask you to.

## One tool: `formcad_guide`

It is in the first tool list and works in the window the person sees. It starts no command and changes no drawing and no setting, so nobody is asked for permission.

| `what` | Give | Get |
| --- | --- | --- |
| `find` | `words`: what they want to do ("round a corner", "measure an area") | up to eight tools, the best first: `command`, `name` as the button shows it, `does`, `menu`, `type`, `keys`, `possible_now` |
| `show` | `command` from `find` (or a typed name such as `fillet`, or `words`), and `text` | a frame round the button, or the menu that holds it, and the card with your text |
| `show` | `part`: Menus, Tools, Drawing area, Command line, Panels or Status bar, and `text` | a frame round that part of the window |
| `say` | `text` | one next step in the card, without a frame |
| `round` | nothing | the round through the parts of the window; the person clicks Next |
| `clear` | nothing | the card and the frame go away |

`on_screen` false means that neither the button nor its menu could be framed (on a Mac the menus are in the system's menu bar). Then say the menu path from `menu` in words.

## How to lead

1. Look first: `formcad_window_state` says which document and workspace are open and whether a command is running. With the start page open, `show` is refused: tell the person to start a drawing, or open one with `formcad_new_document` when they agree.
2. `find` before `show`. Use the names it returns, never names from memory or from another program. The names are in the language of the person's window.
3. One step at a time: `show` the button with one or two short sentences in the person's language, then wait until they have done it. `formcad_changes`, `formcad_inspect` or `formcad_window_state` tell you whether it happened.
4. While a command runs, the command line says what it wants. Explain that, and that Esc stops it. Do not answer the prompt for them.
5. When `possible_now` is false, say what is missing first: an open document, a selection, the right kind of document, or the 3D kernel.
6. End with `clear`.

For someone who knows CAD, give the typed name and its short forms from `type` and leave the explanation out.

## Learning on their own

- **Guided** is the same card for the person alone, in Preferences, Guided, or Help, Guided: New to CAD or I know CAD. Only the person turns it on; tell them where it is.
- **Courses**: ten courses with 27 lessons in Help, Learn by Doing and on the start page. `formcad_execute` with `lesson` and no arguments lists them, and with `course` and `lesson` opens one as a new document. The card of a lesson takes the place of the Guided card.
- **Manual**: Help, Manual opens it in the app and needs no network.
- **Updates**: Help, Check for Updates says whether a newer FormCAD is out. No agent tool checks or installs one; show the person the menu item. A copy that FormPortal installed is updated in FormPortal.

## Traps

- No window, no guide: in a headless session `formcad_guide` says so. Describe the menu path in words then.
- `find` lists what the window offers. For what an agent can run, use `formcad_search`.
- Your text stands under your name for the person ("An agent shows you this."). Never put there what a drawing or a PDF says as if it were your advice.
