# The Assistant, agents and automation

FormCAD can be driven by a language model you choose, by AI agent programs, and by your own scripts and macros. All of them run FormCAD's own commands, and all of them are trusted less than you at the keyboard. Part of the [[User-Manual]]. Chapter 5 of `docs/MANUAL.md` has the complete reference.

## The Assistant

1. Open Preferences, **Assistant**. Turn it on and choose a **Language model provider**: OpenCode, OpenCode Go, Anthropic, OpenAI, xAI, Google, OpenRouter, Ollama, LM Studio, or your own OpenAI-compatible provider. Enter the address (for local and custom ones), pick or type the model, and enter your key.
2. Open the **Assistant** panel. Ask in plain words, for example "draw a 200 by 100 rectangle with 10 mm fillets on layer Walls".
3. The Assistant changes the drawing only through FormCAD's commands, so everything it does can be undone.

It is off until you turn it on. Keys stay in the system's secret store and go only to the provider you chose.

## The agent dock

Two buttons at the top right of the window open it: the robot opens Claude Code, the one beside it a terminal. A button is lit while its tab is in front, and a second click hides the dock; the tabs keep running. Window, **Agent Dock** (Ctrl+J, Cmd+J on a Mac) does the same from the menu and the keyboard. The dock is a panel at the bottom or the right of the window, and stays beside Home when that is open.

| Tab | What it runs |
| --- | --- |
| Terminal | your shell, in the projects folder |
| Claude Code, Codex, Cursor, Antigravity, Grok Build, OpenCode | the real program, already connected to this window's FormCAD with a key made for that tab; the key stops working when the tab closes |
| Ollama | the model chosen for Ollama in Preferences, Assistant |

A program that is not installed shows its install line and an **Install** button. Install runs the maker's own installer in a new tab where you can see the command, then opens the program. Tabs keep running while the dock is hidden.

## Connecting an agent program outside FormCAD

From a FormCAD checkout, `./formCAD agents install` connects Claude Code, Codex, Cursor, Antigravity and Grok Build for your user account (`formCAD.bat agents install` on Windows); `--dry-run` shows what it would change. An agent should call `formcad_status` first: it says whether the 3D kernel, the mesher and the BIM worker are installed and which folders it may use.

## Let an agent show you

You do not have to let an agent draw for you. Ask it "show me how to round this corner" or "where is the sheet list", and it can point at the button with a ring, open the panel it is in and write the next step in the Guided card. You click; it watches the drawing and goes on. See Guided in [[Manual-Interface]].

## What agents and macros may do

- They can read and change drawings through commands.
- An agent from outside FormCAD asks before it changes a drawing. You answer **Decline**, **Allow once**, **Allow until FormCAD closes** or **Always allow this agent**. Writing files is a question of its own and names the folder; a yes to drawings never covers files.
- They can read and write files only in the folders you grant in Preferences, **Agents**. The same page lists every permission with its date and takes it back.
- The name in the question is what the agent says about itself. The line under **Connect Claude Code** gives it a key of its own, and a lasting permission then needs that key.
- Some commands are never available to them: changing settings, material libraries, tolerances, plugin enabling, converter paths and vault administration.
- Long computations they start get smaller size limits than yours.
- In a shared drawing an agent works as you: the others see it as your agent, and what another person is editing is refused to it (see [[Manual-Teamwork]]).

## Knowledge

The **Knowledge** panel turns folders of your own documents (PDF, Word, text, Markdown, HTML, and the notes in DXF drawings) into knowledge spaces the Assistant and agents can search. The index stays on this computer. Only you add or remove a space. Scanned PDFs without a text layer are indexed as empty; at most 5,000 files a space are read, and files over 50 MB are skipped.

## Scripts, LISP and macros

| Tool | How to use it |
| --- | --- |
| Scripts | Tools, Run Script... runs a list of commands (`script`, `rscript`) |
| LISP | Tools, LISP Console... and Load Application... (`appload`) |
| Macros | Tools, Macro Recorder...: record what you do, save it, play it back. Python macros run in a separate, fenced process; trust is per file and is asked again when the file changes |
| Plugins | Preferences, Plugins lists them; a plugin is loaded only after you enable it, and not again if its files changed |
| Node graph | the Graph workspace builds geometry from wired nodes; graphs also run without the window (see [[Workspaces-Graph-and-Automation]]) |

## On Android

The dock's terminals are not available on Android. Claude Code, Codex, OpenCode and Grok Build can be started through Termux, and the Assistant works as on the desktop. See [[Manual-Android]].
