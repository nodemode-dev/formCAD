# HASHOUT_LOG · interface (frontend/)

Living record of decisions and removed context for the interface, newest first. Read before editing.

## Large drawings vanished under a preview · v1.5.0 (canvas/gl.ts)

From 2000 items on, `showKept` copies a kept picture to the screen and the rubber band is drawn over it. Chromium clears the screen buffer before the first draw after a frame was shown, and a copy with `blitFramebuffer` does not count as that draw. So the rubber band cleared away the picture that was just copied, and only the band was left (#77). Panning draws nothing over the picture, which is why it looked right there. `showKept` clears the buffer itself before it copies. The clear must stay.

After a lost graphics context `onLost` now also forgets the layers of the layout views, the endless lines and the band of the preview. They were taken for up to date and stayed blank until the view changed.

## Dock buttons in the title bar · v1.5.0 (ui/titlebar-tools.ts, agent-dock.ts, styles/touch.css)

The agent dock could be opened only from the Window menu and with Ctrl+J, so people coming from the other Form apps did not find it. The title bar has the family's two buttons now, between search and the workspace list: `agent` for Claude Code, `terminal` for a shell.

**One way of telling.** The dock is made after the title bar, so the two do not know each other. `agent-dock.ts` sends `formcad:agent-dock` with the kind of the tab in front, or null when the dock is hidden, on the module's `onTab` and `onChange` and once after mounting. The buttons only change `is-on` and `aria-pressed`. A click runs a command (`agent-dock-claude`, `agent-dock-shell`), so scripts and the palette have the same two actions. The shared module in `dock/` is untouched.

**Where they are left out.** In the browser edition and on Android they are not made, because no terminal runs there. In a window narrower than 600 px they are hidden, and the Window menu stays.

Checked in Chromium, processor at a quarter and a slow network: the row is complete in the first frame, nothing shifts, and a click changes the button, the dock, and the canvas that makes room for it. In a 980 px window one menu more goes under More.

## Check for Updates · v1.5.0 (ui/updates.ts, ui/shell-part1.ts, ui/menu-spec.ts, ui/settings-dialog.ts, ui/info-dialogs.ts, ui/prefs.ts, ui/guide/kernel-news.ts)

Up to 0.75 the Help menu sent `checkupdates` to the engine as a drawing command, which no one had written, so the person read "Unknown command: CHECKUPDATES" (#75). 0.76.0 took the item away. It is back as a command of the window and does what it says.

**At the start.** README and SECURITY promise that every request is started by the person. So the desktop app asks once, eight seconds after the start, and looks at each start only after a yes (`updatesAtStart`, off by default). A question that was closed counts as answered; the switch is in Preferences, General. In a browser there is no question and no switch.

**One notice at a time.** `tell` takes the last update notice away before it shows the next, so question, offer, download and restart use the same place. A quiet check speaks of a version once and again after a week, with the same `isNews` as the kernel, under a key of its own.

**What the notice offers** follows `update_way` of the shell (see `src-tauri/HASHOUT_LOG.md`). When the feed has nothing for this system, or the download or its signature fails, the notice offers the download page, so nobody is left without a way. The page opens through `openAddress`, because `window.open` does nothing in the desktop window.

**When the engine is gone.** The code of the check is loaded late, from the engine. When that fails at the start, nothing is said, and the next start looks again. From the menu and About it says that the engine is offline.

**A check by hand during the quiet one** does not start a second request. `spoken` makes the running one tell its result, also when there is nothing new. The browser edition has no button in About, as it has no item in the menu.

Checked in Chromium with a stand-in for the shell, processor at a quarter and a slow network: question, offer, download, restart, FormPortal's copy in Traditional Chinese, a wrong signature, an empty feed, and a browser. Only the notice itself changes size; nothing else on the page moves.

## Typing slips, languages and places · v1.1.0 to v1.3.0 (ui/ask.ts, ui/ask-words/, ui/guide/guided/, p16/lengths.ts, part/fields.ts)

**Slips.** A word that no tool knows is taken for the nearest one, one slip up to seven letters and two from eight on. Known words are never changed.

**Languages.** `ask-words/` turns the words of a language into the English ones that the phrases use, so there is one table of phrases. The language of the browser is tried too while the window is English. The tables were written without native speakers.

**Where a tool stands.** `SPOTS` names the button in the open panel for tools that no menu holds.

**Escape** keeps the points it took, for one Ctrl+Y or the button in the message.

**Two numbers.** `;` and `x` part two sizes beyond doubt. A comma between plain numbers stays a place or two sides, and the label says X and Y. In feature forms one comma is a decimal sign, except beside a point or in a function.

## Guided finds tools by sentences · v0.99.0 (ui/ask.ts, ui/ask-phrases.ts, ui/guide/guided/)

**How it finds.** `ask-phrases.ts` holds what people say for each tool. `ask.ts` brings a wish and these phrases to the same words (turns of speech first, then endings, then words that mean the same) and compares them; rare words count for more, small words not at all. A wish is looked up as a whole and step by step. `placeOfTool` puts the tools of the open kind of work in front. It is a table and arithmetic, about 7 ms a wish, no model and no network.

**Teaching it.** When a sentence finds the wrong tool, add the way to say it to `ask-phrases.ts`, not a rule. A rule in `TURNS` is for a turn that says something in itself, such as "too short". `tests/unit/ask-wishes.json` has 151 sentences that must keep working. To see how it does on new ones, write them before looking at the phrases and count them once.

**Languages.** The phrases are English. In other languages the names and the explanations of the tools are searched by the beginnings of the words.

**The card** has its own lane through `.has-guided`, so it covers nothing and the drawing does not jump when a tool runs. A ring goes only round what can be reached now.

## Edges, bodies and typed amounts · v0.98.0 (part/feature-editor.ts, view3d/pick.ts, ui/number-fields.ts, p16/lengths.ts)

While FILLETEDGE, CHAMFEREDGE or BLENDEDGE waits for edges, `wantsEdges` makes a click add an edge without Shift. A picked edge or face is sent with its body, so the engine can take a body into the tree that has no feature yet. The click that enters a number field selects the number; a field with `data-numtext` counts as one. A comma between two lengths means two sides or a place; one comma in a single length is a decimal sign.

## A window that asks for the currency · v0.97.0 (p16/takeoff-currency.ts)

One window serves the import of prices, a changed currency and a new rate. It never asks the web by itself: `rates/online` is called after the warning is agreed to, each time. A rate that a person typed is not replaced by one of the bank.

## Tools that come late, and an empty view · v0.96.0 (ui/tool-bar.ts, p16/stage.ts)

The first tool bar is built before every module has added its commands. A set remembers which commands were missing and is built again once one of them is there. The 3D view of a building is cleared when a project has not answered after 400 ms; a quick change of project does not blink. The plan beside it keeps its old picture until the new one comes.

## Schematics on a light ground · v0.94.0 (styles/tokens.css)

The `--ec-*` colours were one set, chosen for a dark ground; the pale blue of the labels could not be read in light mode. Light mode now overrides the lines and texts. Copper keeps its red and blue in both.

## Guided · v0.93.0 (ui/guide/guided/, styles/guided.css, agent-window.ts)

**Two readers, one card.** A newcomer needs words and the next step; a person who knows CAD needs the name to type and where it is. The same card shows both, with other parts left out, so nothing has to be written twice.

**No second list of tools.** Names, descriptions, short forms, menu places and keys come from the command table, the engine's catalogue and the menus. The tools to start with are the first of each group in the row that is on the screen. A new command is explained without an entry here.

**Off by default.** It covers a corner of the drawing, and people who know FormCAD did not ask for it. The start page and Help offer it.

**The card keeps its size** while its text changes, and gives way to the card of a lesson. While a command runs the card follows it; pointing at another tool explains that one and moving away goes back.

**Agents** may find, point, say and lead round. They start nothing and do not switch the setting: the card shows for them and goes when it is closed, and says that an agent is speaking.

## Typed coordinates: a point or a size · v0.91.3 (canvas/interact/controller.ts, `plainCoords`)

Two settings, one for each reading that existed, both with the old behaviour as default: a rectangle with the pointer on the drawing (TYPEDRECT, a size) and everything else (TYPEDCOORDS, a point). Not one per workspace: the same numbers would draw different shapes depending on the area that is open. The window writes `@` before the text it sends, so the engine, scripts, routines and agents know nothing of it and always read a point.

## Speed, touch, a plan to draw in and one search · v0.87.0 to v0.91.0 (canvas/packed.ts, touch/, p16/plan-view.ts, ui/command-palette.ts, ui/guide/, canvas/interact/pending.ts)

**Large drawings.** The page keeps views on the numbers the engine sends and makes geometry, grips and boxes only when asked. The other reads of a drawing wait for its scene, 8 seconds at most; some 30 requests at once were refused and repeated while it was made.

**No click is lost.** Clicks, Enter and Space wait while an answer is on its way and then act on the prompt that came. Escape drops what waits.

**Touch.** A drag while a point is asked aims 52 px above the finger, because the finger hides the point. The pen counts as a mouse.

**The browser edition loads one OpenCascade.** The IFC reader and the kernel each carry one, and the first to load broke the other; that is why drawn areas made no solid. The page offers a restart and brings the drawings back.

**The plan of a storey** is drawn from the engine's cut and changed with the same tools as the 3D view. A door goes into the wall whose face was clicked; the point used to be carried through to the floor behind it.

**One search** finds commands, typed names, settings and the manual. The two older ones gave different answers.

**Drafting settings** are kept between starts, and only what somebody chose is written. New drawings take the units of the country, asked once.

**Courses.** The engine owns the lessons: each step has a check that reads the document and an action that carries it out. The window only shows and points.

## Workspaces for daily work · v0.86.0 (p16/review-*.ts, view3d/sketch-backdrop.ts, ui/trade/*, ui/recovery.ts, ui/save-conflict.ts, ui/titlebar-tools.ts)

**Review.** The sheet is one picture and one ink layer; moving the view only transforms both, and the sharp picture comes when the view rests. Letters pick tools only while a sheet is open and no field has the keyboard. The trade toolbar and the review bar call the same `useTool`, so text is typed on the sheet from both. Set Scale with a known length uses the tool `known`; the tool `calibrate` of takeoff has its own length and gave a wrong scale. A markup change reads only `review` again.

**The part behind a sketch** is drawn once by the 3D view into a picture under the 2D canvas and moved with it. The engine gives the edges, so a snap lands on its exact values. It wraps `itemsIn`, `zoomExtents` and `setSpace` of the canvas.

**Reads of a busy drawing** give their connection back and ask again. Six waiting reads used up the browser's connections, and Save waited 48 seconds behind them.

**The command search** showed the first matches in the order of registration, so Line was not among the results for "line". Equal names come first, then those that begin with the words.

**The steel panel** marks its usual profile as the default of the list each time the list is filled, because a new project resets every field to its default.

## A voice note is not lost by a key or a close · v0.84.1 (ui/reload-guard.ts, ui/voice-guard.ts, ui/exit-guard.ts, p16/review-panel.ts, p16/review-view.ts, app.ts, graph/canvas.ts, ui/i18n/messages/*/ui.ts)

A voice note lives in the page until it is pinned: first in the recorder, then in `ropts.voice`. Both count, and nothing new is stored. A pin that the engine refuses, for example while a command runs, keeps the note; it was thrown away before. `reload-guard.ts` is a shared family file, byte-identical; it stops Refresh and Back, a mouse's Back button too (at `mouseup`: in Chromium, so in WebView2 too, only that event stops it), and asks before the page is left. The shell already held its close, so `exit-guard.ts` only asks one question more, before the one about unsaved drawings. Quit on a Mac reaches it too since this version (`../src-tauri/HASHOUT_LOG.md`). `voice-guard.ts` stands between, so that `app.ts` and `exit-guard.ts` need not import the review panel. The shortcuts in `app.ts` skip keys that something else has used; F5 is also Cycle Isometric Plane, so a key held for a voice note still reaches them. The graph solves on F5 and keeps the key to itself, or both would run.

## The browser's menu stays away · v0.84.1 (ui/browser-menu.ts, main.ts, public/splash.html)

A right-click where FormCAD has no menu of its own opened the one of the web view: Back, Refresh, Save as, Print. `browser-menu.ts` is a shared family file, byte-identical in every app; change it in the family. It listens on `document` in the bubble phase, so the menus of FormCAD run first. The browser's menu stays only where text is typed: `closest("input")` alone would also keep it on sliders, checkboxes and colour swatches. The terminal keeps it because xterm moves its text box under the pointer, so the menu there is Cut, Copy, Paste. Android is skipped: a long press selects text there and no browser menu exists. The browser edition (`WEB`) keeps the menu, since that page stands in the visitor's own browser. `render.html` is left out: its window is never shown.

## Looks of faces in assemblies · v0.82.0 (direct/layer.ts, render/looks.ts, view3d/scene-format.ts, types.ts)

A body of an assembly has `way`, twelve numbers that lead back into its part; `lookGeometry` lays a picture out there. The painted faces take the matrix of their body in every frame, so they go along when a component is dragged, exploded or animated.

## A sheet that is still being drawn · v0.82.0 (p16/stage.ts, u8/net.ts, styles/p16.css)

`whenDrawn` asks again as long as the engine answers 202. The note under the sheet says which view is drawn and how far it is. After an edit the old picture stays, faded, because it no longer shows the model; another sheet starts as empty paper. The picture, the note and the paper keep their places. The marks of the desk are loaded with the picture, not before it.

## Engine messages in other languages · v0.82.0 (ui/i18n.ts, ui/i18n/match.ts, books.ts, messages/*.ts, ui/command-line.ts, command-palette.ts, output/notes.ts, canvas/interact/controller.ts, styles/cmdline.css)

**The engine keeps sending English.** Agents, scripts, logs and tests read it. The page translates what it shows. `messages/<group>.ts` lists the English texts under a key made from the text itself, so a new text moves no other row and a changed text drops its old translation. `messages/<lang>/<group>.ts` holds the translations. Without such a folder nothing of this is loaded; `fr-CA` and `es-MX` fall back to their parent.

**Matching** (`Book`). Whole texts by a map. A text with inserted values is cut at its marks, and stands in the index under the rarest whole word it has, so a message is compared with a few candidates and no regular expression is made from a text. Measured with all lists on 3,292 messages caught from the engine tests: 17 microseconds each, 2,852 known (the rest are mostly tables of variables). Inserted values stay as they are.

**What belongs to a person is not touched.** Texts on the page (`t`, the page translator) match a pattern only when it has two whole words and ten letters; short ones such as "Body {1}" and single option words count only where the engine alone speaks (command line, notices, the hint). Several sentences on the page need all of them known. Rows of names keep texts under four words, places that hold only names are in `SKIP`, and a choice that is its own value or a table cell takes short texts from the older tables only. Layer names and layer descriptions were translated in the layer manager before; they are not now.

**Prompts.** `Book.prompt` reads 'message or [Options] <default>: typed' and translates the message alone. The button still sends the English word; its meaning stands beside it with up to five options and in its title always. `Copy History` copies the English.

**When.** Interface texts, options and prompts load with the language before the app starts; refusals and reports follow when the page is idle, 1,000 rows at a time. With full-size stand-in tables the app stood after 850 to 960 ms, in French without them 750 to 1,050 ms.

**What is translated.** All interface texts, the common refusals, the options and the prompts of the everyday commands, in 29 languages. The other prompts and the rare messages (`rest`) are English everywhere; the lists are ready for translators.

**Room for meanings.** The meaning beside an option stands there only when the whole line fits the width of the command line, else in its title alone. Then the prompt gives up its fixed half of the line; without meanings it keeps it, so that the options stay in place in English.

**Right to left.** The home screen turns round in Arabic. The drawing area and the command line keep left to right on purpose: coordinates and options are typed that way.

`.pp-head` and `.pp-pick` name parts of both the Properties panel and the feature editor. The rules in `part.css` are bound to the element (`header`, `button`); without that they squeezed the head of the Properties panel, from 0.7.0 to 0.81.0.

## An empty building is fitted once its layer shows · v0.82.0 (p16/stage.ts, ui/doc-store.ts)

`show` waited a fixed 400 ms for the 3D view and showed the model layer after that. A building that loaded sooner was fitted while the layer was hidden; a hidden layer has no bounds, so the view took the fallback of 200 mm and counted as fitted. Fast computers met it, slow ones did not. `sync` now shows the layer before it measures, and `show` waits for `is-3d` itself, at most 4 s.

The first list of documents can arrive after one was made here. Those that stand behind it in the list were opened later, so the newest of them comes to the front, as with every later list.

## Settings follow the drawing in front · v0.82.0 (ui/sysvar-store.ts, ui/shell-part1.ts)

The store of settings asked the engine for "the active drawing", which there is the last one anybody asked about, and learned only of settings changed by SETVAR. A layer made current by a command, or another tab, left the old value in the status bar and Properties. The store now names its drawing (`follow`), ignores settings of others, and loads again when the engine marks a change of the drawing with `settings` (`Document.announce` compares the header).

## Models open in 3D · v0.82.0 (part/register.ts, part/api.ts)

`autoEnter` asked for a closed solid or a feature, so a file of meshes or open sheet bodies (JT, SketchUp) opened on an empty flat view. It now also starts in 3D when the engine says that model space holds only bodies. A drawing with anything flat in it still opens flat.
## Materials and pictures on faces · v0.82.0 (render/looks.ts, scene.ts, live.ts, capture.ts, panel.ts, direct/brush.ts, place.ts, layer.ts, panel.ts, styles/direct.css)

One `brush` holds what the next click puts on a face; the Paint tool, the Outliner and the Faces section of the Render panel show the same one. The numbers of the picture belong to the face painted last, and they are there, only switched off, before a picture is chosen, so nothing moves.

`layOut` gives the places of a picture in the same way as `lay` in `backend/app/render/looks.py`; change both. Faces with a look are drawn over the body as before with colours. In the 3D view a material is its colour, metal and roughness; the rest shows in renders. Pictures are loaded before a render starts, and stay in a cache by content.

Choosing a file opens the app's file dialog; the engine reads the file, so agents use the same command (`paintface`).

## Offer of a newer worker · v0.82.0 (ui/status.ts, ui/settings-dialog.ts, p13/study-panel.ts, p16/models-panel.ts, styles/status.css)

The kernel badge keeps its text and width and gets a dot; a click asks before it downloads. The dot is always there and only hidden, so nothing moves. Preferences, Modeling has the same as a button. The mesher's offer is in the Simulation panel and the BIM worker's in the BIM models panel, where their install buttons are. While the kernel is replaced the badge no longer says that none is installed. The percentage in Preferences was a hundred times too small.
## Your own size tables · v0.82.0 (ui/size-tables.ts, part/gauge-row.ts, p16/steel-panel.ts, p15/weld-panel.ts)

One dialog for all kinds, opened from Steel, Weldment, the sheet metal features and Tools, Customize. The two views (kept sizes, check of a file) are built once and swapped. Rows that are refused or look odd come first. Panels follow `onOwnSizes`. The gauge row writes the thickness with its unit (`1.519 mm`), so it holds in an inch drawing.

## Report or review · v0.82.0 (ui/report-issue.ts, p16/review-button.ts, .github/ISSUE_TEMPLATE/)

`readSections` takes only what is safe by its kind: number fields, tick boxes, options that the program itself offers (`data-fixed`, set where a list is built from constants), result columns with numbers or checks. Text fields never come along, a first column of names becomes the row number, lines with a file name are dropped, and every name the project holds (`projectNames`) is cut out of what is left. A new list with names in it is therefore left out until somebody marks its options as fixed.

The address leaves out `template`: GitHub does not say what happens when a template and a text come together, and the text has the headings of the template already. It stays under 7,000 characters, 2,000 in the Windows shell; rows go from the last table first. The desktop shell opens it with the shell plugin's `open`, which its capability already allows.

## The app's own question for outside agents · v0.82.0 (ui/auto/agent-consent.ts, agent-grants.ts, agent-rows.ts, agent-dock.ts)

The shared dock module knows three answers (`deny`, `once`, `always`) and must not be changed here. `AgentConsent` extends its `Consent` and is handed over through the module's `parts`, so the module draws no box of its own and its guide still explains the question. The adapter gives neither `consent` nor `storedChoice`. Should the module get a fourth answer: `ConsentChoice` needs `session`, `ConsentRequest` a sentence about who asks (`proof`) and a level with a folder, and `consent.ts` a fourth button.

Decline has the focus when the box opens, and Allow once is the highlighted button, not a lasting one.
## Several colours in one building element · v0.82.0 (p16/model-layer.ts)

A row of the building may end in colour runs: a count of points and a colour, one after the other. The layer fills the vertex colours from them, so a window keeps its glass and frame in one mesh and one pick. A row without runs is filled with its one colour as before.

## First values for every field, bars through the concrete, Team on Home · v0.81.0 (p16/fresh.ts, kit.ts, store.ts, register.ts, model-layer.ts, steel-panel.ts, site-forms.ts, u8/net.ts, ui/dock.ts, home.ts, live/panel.ts)

**One sweep in place of field by field.** `register.ts` hands the body of every BIM panel to `fresh.ts`. When the document changes, `freshFields` puts every input, list and text area in them back to its first value: the browser's own `defaultValue`, `defaultChecked` and `defaultSelected`, which the controls of `kit.ts` set from the value they are built with. `starts` gives another first value (an empty number, HEA200), `gridTable.start` the first rows. `lasts` marks what belongs to the computer: the AI provider, the bSDD switch, the server address and name of the Team panel.

**Why events are sent.** Fields hide others, and mirrors such as `tools.options` follow their handlers. So each field that changed gets its events, and `quietly` keeps every request made meanwhile from leaving: many handlers store in the project. A request that waits on a timer (sun) is dropped by its panel. Checked by changing every field in every area (465 stayed before; none now but the lasting ones) and by comparing with a freshly loaded window, also for two projects that both hold data.

**Bars.** While the Bars tab is open the building is drawn at a quarter of its opacity and the bars once more, solid, in a mesh of their own that shares positions and colours. A click asks that mesh first, also 4 pixels to each side; when a field waits for a host, bars are left out. Rows of the bending schedule pick their set.

**Team on Home.** A panel with `home: true` opens beside Home in the frame that collapsed panels already use, because the dock lies under Home. It closes when a document opens.

**Tables.** `cardTable` builds the tables of Steel, Perform, Systems, Electrical and Rooms: cards in a narrow panel, columns in a wide one. The tick boxes under Show element types ran out of the panel because the text column could not shrink.

## Steel panel in tabs, dragging of bars · v0.81.0 (p16/steel-panel.ts, steel-make.ts, structure-design.ts, bar-grips.ts, sheets-panel.ts, register.ts)

**Tabs.** Members, Connections, Bars, Shop and site, Analysis. All sections are built once; a tab only sets a class, so nothing is made or removed (measured: no node changes with a processor four times slower). The last tab is remembered.

**Reports.** What a button did now stands in a line of its own. It shared the box of the schedule, which was written again a moment later when the panel followed the change.

**`BarGrips`** draws five grips over a picked bar set in the Steel area: middle, first and last row, both ends of the bars. It takes the press in the capture phase, so the camera does not turn. While dragging only outlines move, in steps of 5 mm; the engine cuts, checks the cover and shortens the move, and the view follows its answer. Links have no ends to pull.

## Text of a sheet note · v0.81.0 (p16/sheet-desk.ts)

The first click asks the engine for the nearest point, and letters typed meanwhile went to the command line and started commands. The field in the tool row now has the focus from the moment the tool is chosen and keeps it through clicks on the sheet (`mousedown` is prevented there). Enter places the note. When the engine refuses, the points and the text stay and the reason stands under the tool row; other tools show the reason there too.

## Copying to other storeys · v0.81.0 (p16/copy-storeys.ts, model-panel.ts)

A section of its own in place of one typed list of storey ids: what is picked or all of one storey, and a tick for each target. The answer names how many came to each storey and how many stood there already.

## Nothing of one project in the next · v0.81.0 (p16/store.ts, kit.ts, stage.ts, model-layer.ts, tools.ts, draw.ts, and the panels of p16)

`switchDoc` cleared four fields of the store; the building, sheets, review, site, concept, the chosen storey and sheet, tints and the erection step stayed until the new answers came, and what only a button writes stayed for good. It now clears all of them and calls `onSwitch` before the panels paint.

`kit.ts` wraps `reportBox`, `readout`, `note` and `textField` for p16: each goes back to what it showed when it was built. A text field with its own change handler is left alone, because setting it would look like typing. Tables that only a button fills are emptied by hand where they are made. A panel that compares a revision has to compare the document with it: two projects can both be at revision 5, which kept the old weights in the Steel panel. Answers that come after a switch are dropped by the document's id.

**Several picked.** `clicked` takes the click of the view: Shift or Ctrl adds and removes. `pick` is still the last one, so panels for one element need no change; `picked()` gives all ids, used by move, copy, delete and copying to storeys. `want` hands the next fitting click to a field (`idField`) instead of selecting.
## Dragging a point of the cage · v0.81.0 (p10/form-layer.ts)

Pressing within 7 px of a cage point and dragging moves it in the plane of the screen, and the rest of the selection with it; without a drag it stays a click. It comes before the arrows, which start at the same point. Only with the tools Select and Move and without Shift or Ctrl, which add to the selection.

## What belongs to one document · v0.81.0 (view3d/viewport.ts, mount.ts, direct/panel.ts, photo.ts, live.ts, part/refgeo-ui.ts, p10/form-store.ts, p12/cam-store.ts, u8/asm.ts, gumball.ts, io/closing.ts, window-key.ts, ui/doc-store.ts)

One viewport serves all documents, and handles start at 256 in each, so anything kept by handle lit up in the next one. `openPage` empties the view at a switch: photo, preview, poses, focus, clip box, selection, waiting picks. Section, construction plane and camera are kept per document (`page`) and come back. New per-document state of the viewport must be added to `openPage`.

Loading loops that ended with `break` when the document had changed forgot that somebody had asked again in the meantime, so the new document was never loaded. They schedule once more now.

**Closed documents.** All fetches go through the wrapper in `window-key.ts`; `whileOpen` stops the waiting ones of a document that is closing and answers later ones itself with 404, so the callers behave as before and the console stays quiet. If something else than the interface closes a document, requests sent before its event arrives still fail.

## Commands that ask for objects take clicks in the 3D view · v0.81.0 (view3d/viewport.ts, mount.ts, curve-layer.ts, types.ts, direct/manager.ts, u8/gumball.ts)

`View3dController.follow` reads what the running command of the active drawing expects, from both command events (a typed command fires only `formcad:cmdline-applied`, so points were lost before). While it asks for objects the view picks whole bodies whatever the filter says and sends them as `pick`; Shift or a second click takes one out. The bodies picked so far come back as `picked` in the command state and are the ones lit. While a command runs, clicks no longer select faces and Escape goes to the command. A command that starts puts the direct modelling tool away; choosing a tool cancels a waiting command. Dialogs that pick through `vp.onPick` keep the clicks.

**Gumball.** `onRelease` cleared the drag before `dragOp` read it, so no drag was ever written. `dragOp` takes the drag now. A cancelled pointer puts the body back. A uniform scale that starts at the centre grows to the right and up; it used to jump to a tenth.

## Keys while the command line has the focus · v0.81.0 (ui/native-menu.ts, ui/shell-part1.ts, app.ts)

Every typed command leaves the focus in the command line, and the edit commands refused to run while any text field had it. `textFieldTakes(id)` decides now: an empty command line gives undo, redo, cut, copy and select all to the drawing, with text in it they stay with the text. Paste is the text of the system clipboard, unless objects were the last thing copied and the window has not lost the focus since. Delete works on the drawing when the line is empty, something is selected and no command runs, or it would end the command in progress; function keys always do.
## Building panels in a narrow dock · v0.81.0 (styles/bim-fit.css, p16/kit.ts, site-forms.ts, site-view.ts, data-panel.ts, takeoff-panel.ts, takeoff-money.ts, takeoff-revision.ts, review-search.ts, review-panel.ts)

**Nothing is cut off at the usual width.** `bim-fit.css` holds the rules for all building panels: notes, reports, names and first columns wrap. `kit.selectCtl` puts the label above the list when one of its entries is longer than `LONG` letters; `choice` does the same for names that come later. `emptyWord` gives an empty list or table one line that says what will stand there. An empty report shows no frame, but its place stays reserved, and a progress bar uses the place of the report after it.

**Tables.** Under 460 pixels (a container query) schedules, recipes and changed quantities show each row as a small card with the headings in the cells; a wide dock shows the full table. The list of measured items leaves out unit cost, labour and waste there, which are fields of the picked item now, with a button to remove it.

**Site labels.** Lots come first and are always named; the area stands above or below where there is room. A bearing shows only when its side is longer than the text. Stations of a road show at even steps that fit, and beside the line while its corners can be dragged. Points in colour 7 are dark on a light ground.

## A set whose file is not here · v0.81.0 (p16/review-file.ts, review-view.ts, review-panel.ts, takeoff-sets.ts, styles/p16.css)

In a shared project `addSet` sends a new PDF to the team server by itself; sets from before get "Send to the others". `AwayCard` stands on the empty sheet, names the file and offers an own copy or the one on the server, which it fetches by itself the first time. Markups stay visible behind it.

The note under a sheet has its own ground now. It was grey on white wherever the sheet reached under it.

## Markups by hand · v0.81.0 (p16/review-grab.ts, review-handles.ts, review-view.ts, review-panel.ts, styles/p16.css, styles/tokens.css)

Every markup and measured item has a clear copy of its outline 16 screen pixels wide under all visible lines (`.rv-grabs`), so a click counts up to 8 pixels away and the visible line of another markup still wins. Words, stamps, highlights, pictures and text boxes catch the click anywhere inside.

`Carry` moves a markup as a whole by dragging it, picked or not; a measured item only when it is picked, since moving it by accident could change a scale region. Shift and a click picks a callout or a hyperlink instead of following it. Shapes given by two corners have eight handles.

Named colours have tokens of their own (`--mark-red` and so on). They used the state colours of the building views before, and the selection colour is orange, so Blue was orange. A highlight now takes its colour too, as it did in the saved PDF; Yellow is offered as long as no colour was chosen.

## Redraw after an edit of a large building · v0.81.0 (view3d/viewport.ts, curve-layer.ts, p10/form-layer.ts, u8/gumball.ts, direct/layer.ts, p16/model-layer.ts, store.ts, stage.ts, io/api.ts, ui/panels/properties-panel.ts)

**One frame for one edit.** `invalidate` draws the whole model, about 0.6 s for 10,000 elements without a graphics card. Curves, form, gumball, direct modelling, the sun and `setScene` asked for it after every edit, four frames before the new geometry. They now ask only when something of theirs changed or was visible. A layer that patches its own objects in place must do the same.

**Only what changed.** `ModelLayer` keeps the building with a key and asks `bim/building/changes?have=<key>`. `patch` writes the changed elements into the buffers when their sizes stay the same and uploads those ranges only; `splice` puts new buffers together from the old ones when an element came, went or has another size. Colours are always uploaded whole, because the selection paints into the same array and an update range left behind would hide it. If the part is replaced while the answer is on its way, all of it is asked for again.

**Only the part of the picture that changed.** `invalidateBox` takes the box of what moved, before and after, and `renderPart` draws the scene again inside that rectangle of the screen: a scissor, only the bodies whose box meets it (`BodyBatch.pick`), and for the building only its elements there (`ModelLayer.only`). The rest of the picture stays, which needs `preserveDrawingBuffer`; whole frames cost the same with it. `setPoses` and an edit that keeps the sizes of the buffers use it. The whole view is drawn when the camera moves, the sun or a photo is on, the rectangle covers over 60 percent or touches the view cube, or the bounds of the building change. Compared with a whole redraw the picture is the same, except where two faces lie in one plane: the software renderer rounds depth differently under a scissor, about a hundred pixels in such a spot.

**View before panels.** `bim.lead` lets the view load and draw first; the summaries, trees and schedules follow. An earlier `schedule` now wins over a later one that already waits.

**Not done: leaving out faces that point away.** It halves the time of a frame, but about one pixel in a hundred along edges changes by a few steps of 255, because hidden faces shine through there today.

The properties panel read the whole header, 2.5 MB for such a building, for six lists of names. `api.tables` leaves the header out.

## New texts in 29 languages · v0.81.0 (ui/i18n.ts, ui/i18n/keys.ts, keys-more.ts, tables/*.e.ts)

`keys-more.ts` holds the English texts added since 0.69.0 and `keys.ts` spreads it at its end, so row numbers go on from 2467. Their translations are the fifth part of each language, `<lang>.e.ts`, found with `import.meta.glob`, so a later part needs no line in `LOADERS`. New texts go at the end of `keys-more.ts` and of every `e` file.

Long help sentences of the building and site panels and all engine messages stay English for now. No native speaker has read the new rows.

## Assemblies by dragging, links to neighbours, more drawing tools · v0.77.0 (u8/asm-tools.ts, context-links.ts, context.ts, asm.ts, asm-panels.ts, register.ts, draw/tools-detail.ts, palette.ts, runtime.ts, register.ts, p12/cam-panel.ts, tool-panel.ts, p15/mold-panel.ts, part/kinds.ts, fields.ts, styles/u8.css, ui/icons.ts, menu-spec.ts, tool-sets.ts, tool-icons.ts)

**Dragging a mate.** `AsmTools` takes the press in the capture phase, so neither the camera nor the selection sees it. Letting go on another component asks the engine for the mates that fit and shows the result as poses only; the mate is written when Add mate is pressed. An answer that comes late is dropped by its number (`asking`).

**Dragging an explode step** moves along the axis that looks closest to the pointer's way on the screen, unless one is chosen. The distance is rounded to two digits, and typing a number changes the last step.

**Links to neighbours.** The faint bodies around an edited part cannot be picked by the view, so `ContextLinks` casts its own ray at them while one of its two buttons is on. The engine keeps the links; the list only shows them. A link can be frozen alone or all at once.

**Interference** rows with the same two parts stand under one heading, and the list empties when another document comes to the front.
## Pan and zoom by hand, and dropped files · v0.81.0 (canvas/hand.ts, input.ts, renderer.ts, mount.ts, view3d/nav.ts, ui/drop-files.ts, ui/home.ts, ui/menu-spec.ts, ui/shell-part1.ts, styles/canvas.css)

`hand.ts` holds the mode for the drawing and the 3D view. The left button drags while it is on. Esc, Enter, a right click, any other key or a press outside the view ends it, and Esc or Enter then does nothing else, so a command waiting underneath goes on. The cursor comes from a class on the body; nothing is added to the page.

`drop-files.ts` sends dropped files to the engine and opens them one after another through `docStore.openPath`, with its questions. Parts dropped with their assembly, and pictures or material files dropped with a model, are only kept beside it. The shell leaves drops to the page (`disable_drag_drop_handler`), so one path serves the desktop, the browser and the browser edition.

## Direct modelling with the mouse · v0.76.0 (direct/, view3d/viewport.ts, shade.ts, kit.ts, rig.ts, mount.ts, u8/snap3d.ts, styles/direct.css, ui/menu-spec.ts, ui/shell-part1.ts, ui/tool-sets.ts, ui/dock-sets.ts, part/register.ts, part/kinds.ts)

**One tool at a time.** `DirectTools` (manager.ts) owns the tool, the strip with hint, value and choices, the layer that draws, and the inference. A tool gets hover, press, drag, release, key, value and choice. The view knows only `vp.tool` with three hooks. Presses are taken on the host in the capture phase, so the camera controls never see them; a press the tool does not want goes on to the camera, and Alt with the left button always does. Keys that arrive while a button has the focus still reach the tool.

**Preview.** Dragging moves a mesh made once at the press (`Lift` is a prism scaled by its matrix, `Ring` a cylinder face pushed along its normals, `RoundStrip` the arc along a straight edge), so a frame costs well under a millisecond before drawing. Where the result cuts into the body the mesh alone does not show it: `Trial` asks `/direct/preview` for the exact body, one request at a time and always the newest value, and puts it in place of the body. The drag draws in the same animation frame it is handled in (`vp.flush`).

- A click without a move holds the face to the pointer until the next click. Typing after a finished pull undoes it and does it again with the new value, as long as the pointer has not moved.
- The place of a rectangle or line is decided by the face under the pointer that also holds the first point, so a line may start on an edge.
- The radius of a round face is fitted to the mesh's points. Its normals are off by a degree or more and gave a wrong radius.
- `snap3d` keeps quiet while a tool is on; two sets of marks were drawn otherwise.

**Shadows on the model.** `ShadeLight` is one directional light with a shadow map that is drawn again only when the sun, the bodies or the bounds change, not when the camera moves. The joined batch of many bodies is off while it shines, because it has its own shader.

**Editing in place** uses `vp.setFocus`: bodies outside are drawn as in ghosted display and cannot be picked. **Walking** casts nine rays ahead and one down for each step against the same meshes that are drawn; the camera's opening angle is wider while walking and put back after.

**Points are made neat before they are sent.** The view keeps coordinates as 32 bit numbers, so a corner at 150 could come back as 150.00001. A wall drawn from such a point and cut 150 deep kept a skin no thicker than a hair. `clean` drops the digits that cannot be right, and the first point on a face rounds from the origin and not from where the pointer touched the face.

**Matching a photo** (direct/photo.ts): the photo is the scene's background and the camera is pinned to the one the engine worked out (`rig.pin`), with its own opening angle. Turning the view lets go of the photo. The camera controls stay away while pinned, or they would straighten the horizon.

**In a building project** the bar of tools shows only in the Concept area. The shadow receives a faint sheet of paper under it in dark themes, because a shadow on black cannot be seen.

**Fit from straight above** measured the box with the wrong side directions and cut the model off; it now takes them from the camera.

**Menus.** Entries that named engine commands which did not exist now open what does the job: templates and samples open the start page and the demos, the save format sets the preference, the 3D mouse opens its settings. The entry for an update check is gone, because formCAD makes none.
## Services, wiring, links, rooms, library and energy panels · v0.79.0 (p16/systems-draw.ts, systems-parts.ts, systems-panel.ts, electrical-panel.ts, links-part.ts, rooms-part.ts, library-part.ts, energy-parts.ts, store.ts, tools.ts, model-panel.ts, models-panel.ts, data-panel.ts, perform-panel.ts, register.ts, ui/dock-sets.ts)

A part is a section with its own `paint`; the panel that holds it calls that on every change. Drawing tools for services work at a height above the floor (`z`), and their preview is a ribbon as wide as the run. The engine makes the joins (`meet`), so what the mouse draws and what an agent sends are joined the same way.

`model-layer.ts` asks for a redraw only when a model's key, visibility or opacity changed, and no longer computes normals, which flat shading does not read. With 10,000 elements and no graphics card a frame takes 0.6 to 0.8 s, so each needless redraw is felt; the ones left after an edit come from the curve, form and gumball layers.

Systems, electrical and perform are read only while their area is open; before, one visit made every later refresh of the project ask for them.

## Drawing tools, types, picked element and the sheet desk · v0.79.0 (p16/draw.ts, tools.ts, infer.ts, types-panel.ts, element-panel.ts, sheet-desk.ts, views-more.ts, sheets-panel.ts, model-panel.ts, stage.ts, register.ts, ui/dock-sets.ts, styles/p16.css)

`draw.ts` is a list of tools: how many clicks, a hint, an optional preview, an optional height, and what to send. A new tool is one entry; the bar shows the entries of the current area. The preview replaces the rubber line, so a door shows its width on the wall and a stair its outline before anything is made.

The Picked element panel changes one element; the Types panel changes all of a type. Wall profiles and roof edges are small SVG pictures that are edited in place and sent when the pointer is released.

The sheet is an image with an SVG layer over it in paper millimetres. The engine says where every note, mark and callout lies (`map`) and which model point is under the pointer (`snap`), so the page holds no geometry of its own. Moving the pointer draws the plain position at once and the snapped one when the answer comes.
## The Site panel by mouse · v0.80.0 (p16/site-*.ts, p16/stage.ts, p16/register.ts, styles/site.css, styles/tokens.css, canvas/media.ts, styles/u8.css)

- The panel had one long column of typed coordinates. It now has six tabs (Ground, Roads, Land, Water, Map, Sheets) of sections that fold; which are open is remembered. Everything with a place is drawn in the view, and the typed fields stay for exact numbers.
- `SiteView` is one view layer for all lines, contours, marks, labels and corner handles, fed by `site/lines` and `site/contours.bin`. It asks again only when the site's `stamp` changes. Lines are pulled towards the eye in clip space, because lines that lie on the ground otherwise flicker into it.
- Clicking snaps to corners, marks and parcel points first, then to the centreline of a road, then to the ground.
- Above 600 survey points only as many are drawn as leave about 3,000 on screen, in steps of two and with a gap between going up and coming down, so that the number does not change back and forth.
- Point clouds load by box: the coarsest boxes in view first, then finer ones until points stand 1.5 pixels apart or 3 million are shown.
- Tables and lists patch their cells; only the small charts are drawn anew.
- `view3d/mount.ts`: when two calls of `enter()` overlapped, the first one came back after its frame, saw a newer token and switched the view off that the second had just switched on. The view then stayed black. The one that finishes now switches it on again, and the older one leaves a running view alone.
- `.u8-btn.is-primary` had no hover rule of its own, so its dark text stood on a dark ground while the pointer was over it.

## File types of other programs in the open and import lists · v0.73.0 (ui/file-dialogs.ts)

Open and Import list SolidWorks, Parasolid, ACIS, SketchUp, Revit and Grasshopper files, and Open now also lists STEP, IGES, 3MF, glTF and PLY, which the engine opened already but the list hid. Export gains Parasolid text (`.x_t`). These types skip the import options window: they state their own units, so there is nothing to ask, and the report shows in the notes as for DWG.
## Draw order and text entries of the menu · v0.74.0 (ui/menu-spec.ts, draw/register.ts)

The Draw Order entries now send plain commands instead of one command with an option. A command with an option runs at once and cannot ask for objects, so with nothing selected it did nothing. Modify, Object has a Text group: scale, justify, number. TOLERANCE is another name for the tolerance frame.

## Sheet sets, standards and PDF lines · v0.74.0 (sheetset/, canvas/underlay-lines.ts, canvas/interact/snaps.ts, styles/sheetset.css, ui/icons.ts, ui/menu-spec.ts)

Two dock panels, both patched in place with a list of fixed height, so nothing below them moves. The sheet set panel keeps only the answer of the last action; the engine holds the set, and each button sends one action. It follows the drawing in front: a drawing that belongs to a set brings that set up. Sheets are dragged, or moved with Up and Down for the keyboard.

The standards panel reads by GET when a drawing comes to the front, because a command would end the one that is running there. Fixes go through the command, so Undo takes them back.

The commands SHEETSET, STANDARDS, PDFIMPORT, PDFATTACH and IMAGEATTACH typed in the window open the panel, the dialog or the file dialog. Attaching asks for the file and then hands it to the command, which goes on asking for page and point as before.

Snapping to a PDF: `linesNear` fetches the lines of a page once (kept for 12 pages) into a tree and gives the snap search small stand-in items around the cursor, each its own item, so crossings between two of them count. The first look at a page starts the fetch and finds nothing yet.
## People in the drawing · v0.75.0 (live/store.ts, overlay.ts, send.ts, panel.ts, register.ts, styles/live.css, styles/tokens.css, io/events.ts, ui/icons.ts, ui/dock-sets.ts, part/register.ts, p16/register.ts)

The Team panel is for every document now and replaces the BIM one. Pointers, selections and names sit on one layer above the drawing and the 3D view and move by transform only, so nobody else's pointer makes the canvas draw. Nodes are made once for each person and hidden, not removed. The strip with the state and the faces is out of the flow, so people coming and going move nothing.

Nothing is sent and no frame is asked for while nobody else is there (`live.company`). With company the page sends its pointer, view and what it edits at most 15 times a second and only when something changed; the engine adds the selection and the running command. Following a view sets the canvas or the 3D camera from the other person's; the first own click or wheel turn ends it.

## The browser edition starts without a network · v0.75.0 (web/host.ts, engine-worker.ts, sw.js, vite.web.config.ts)

The build writes `sw.js` with the list of every file and its hash; the list's hash is the cache's name. The service worker is registered after the engine is ready, so the first start does not compete with it. A new version copies unchanged files from the old cache, checks what it loads against the hash, and waits; the page offers it, saves, and reloads only when the user says so. Old caches go when the new one takes over.

A Web Lock makes sure one tab owns the storage: IndexedDB would keep whichever tab wrote last. A second tab says so and starts by itself when the first closes. After a start the drawings autosaved in the last visit are opened again without a question, because closing a tab is not a decision to lose them.
## Factors, shop data, steel stairs and more bars in the steel panel · v0.78.0 (p16/steel-make.ts, steel-panel.ts, styles/p16.css, styles/u8.css)

The new controls live in `steel-make.ts`; `steel-panel.ts` only places them. The factor fields are written out in the interface with the recommended values, so they are there before the engine answers and nothing moves. Fields that do not belong to the chosen kind are hidden, not removed. What a check leaves out is said under the results, never only in the manual.

A primary button took the hover background of a plain button and kept its own dark text, so its name could not be read while the pointer was on it, which is always the case right after a click. It has the hover colour of the primary tokens now.

## A plan set from PDF to bid with the mouse · v0.78.0 (p16/review-zoom.ts, review-over.ts, review-handles.ts, review-tools.ts, review-search.ts, takeoff-sets.ts, takeoff-money.ts, takeoff-revision.ts, takeoff-panel.ts, review-panel.ts, review-view.ts, store.ts, kit.ts, styles/p16.css, styles/tokens.css, p14b/kit.ts)

The sheet had one size, so a pixel was 0.3 mm of paper and accuracy ended there. `PageZoom` moves and scales the frame; the picture is asked for again at 160, 220 or 300 dpi once the zoom rests and is swapped after it is decoded. `--rv-px` holds the width of a screen pixel in sheet millimetres, so handles, snap marks and lit places keep their size on screen.

Clicks of the measuring tools snap to ends, crossings and lines of the drawing. The engine finds the point, because the lines live there. A click is drawn at once and moved when the answer comes; `finish` waits for the last answer. The draft and the snap mark take no pointer events: they are redrawn between the two halves of a double-click, and a double-click whose target has gone never arrives.

With no tool on, a click selects a markup or a measurement and gives it handles; a small dot in the middle of an edge makes a new corner, a double-click removes one. Callouts and hyperlinks still open on a click, so they are selected from the Markup list.

Finds of a symbol, search hits, changed places and the two-point picker are drawn from fields of the store (`rfinds`, `rlit`, `rpair`), never sent as markups. Colours of items follow the order of their names over eight tokens, so the legend, the list and the sheet agree.

Driven in Chromium: add a PDF set, number it, measure an area, a length and a counted symbol, cut a hole, draw a scale region, check the scale, price, bid, add the new issue, compare, carry over, search. The snapped area and length were exact (99.28 m2 and 16.85 m).

## The refused tab waits its turn · v0.70.0 (io/window-key.ts, ui/file-dialogs.ts, ui/output/dwg-prefs.ts)

The page keeps the engine's handover secret in `localStorage` and sends it when it claims the window key; the reasoning is in the engine's log. A claim answered with a wait above 0 is repeated after it, at most three times, before the page's other requests go out, so opening a new tab right after closing the old one just starts a little later. A wait of 0 means another tab is open: the page says so and asks again every 1.5 seconds while visible, then reloads, since everything it asked for before was refused.

The DWG file type no longer says it needs a converter, and the preference is worded as an extra: reading and writing are built in. The name still changes to the 2000 format when a LibreDWG converter is switched on, because saving then goes through it.
## Panels that fit the workspace, and an empty building · v0.72.0 (ui/dock.ts, ui/dock-sets.ts, ui/shell-part2.ts, styles/dock.css, p16/stage.ts, p16/register.ts, p16/store.ts, p16/model-layer.ts, styles/p16.css, view3d/mount.ts, view3d/rig.ts, view3d/cube.ts, p13/register.ts, p14b/register.ts, draw/register.ts, backend/app/bim/store.py, backend/app/routers/bim.py)

Side dock. All 62 panels stood in one column in every workspace, features first. `dock-sets.ts` names the panels of each workspace, and of each area in BIM, in their order; the rest are one click away under More Panels at the foot of the column, by group, with a tick. Asking for a panel from a menu shows it as before and it stays in that workspace. Order, folding, height and which panels show are kept per workspace in `formCAD.dockSpaces`. The old keys are still read: whoever moved a panel by hand before keeps that order, with every panel, in every workspace until they move something there or use Reset Panels. A change of workspace moves and hides the existing nodes in the same task as the attribute change, so there is no frame in between; nothing is rebuilt. Each panel has a command, `dock-panel-<id>`, which takes `show: true` or `false`.

BIM, electronics, manufacture, simulate and form each revealed their own panels on arrival, which unfolded what had been folded, opened a dock that was hidden and scrolled to the last one; that is why a new project showed Team. Removed, as was the reveal of Drawing Views on the first layout. Manufacture and Simulation studies start 360 px high and scroll inside, so that the panel after them is in view too.

Empty building. A new project opens on Model, an opened IFC file on Coordinate. The drawing tools of Model stood in the same row as the area tabs, 2,011 pixels wide in a 1,152 pixel view, so none of them could be seen; they have a row of their own and stand in the tool row as commands `p16-draw-wall` and so on. The empty view was half a metre wide, so a first wall came out 118 mm long; an empty site now counts as 12 by 10 m. Every edit in a building moved the camera back to that half metre because a scene without solid bodies was always refitted; the view is now kept. The clip range follows what the view shows, or a wide view of a small scene cut the grid down to a strip. The view cube moves below the bars.

`padding-bottom: 1px` on `.bim-root`: when the bars cover their own layer exactly, Chromium without a graphics card leaves a black strip as high as the bars at the foot of the canvas.

## Names, focus and keyboard · v0.72.0 (ui/dropdown.ts, styles/focus.css, ui/command-palette.ts, ui/param/status-chip.ts, ui/panels/layer-manager.ts, ui/panels/prop-rows.ts, ui/auto/automation-prefs.ts, ui/auto/appload-dialog.ts)

A sweep through Home, 12 workspaces, two feature panels and 27 dialogs looked for controls without a name, without a visible focus and without a way to reach them by keyboard. The styled dropdown was the main offender: it took only the select's own `aria-label`, so 15 panels had nameless ones. It now takes the text that stands before it. The native select behind it was still a tab stop, one invisible pixel wide; it is out of the tab order and hands focus on.

`focus.css` comes last because several inputs set their border with a higher specificity than the shared focus rule. A box shadow does not show on a canvas, hence the outline there.

Still by arrows only, on purpose: rows of a list whose search box keeps the focus (command search) and buttons inside a toolbar.

Load Application threw when a command was still running, because the engine then answers without the two lists.

## Guided first sessions · v0.72.0 (ui/guide/sessions.ts, ui/guide/guide.ts, ui/home.ts, ui/icons.ts, ui/output/register.ts, styles/guide.css, part/sketch-entry.ts, part/feature-editor.ts)

Two sessions, a small plan and a bracket, start from Home or Help and make an ordinary document. `sessions.ts` is data: each step says what to do, which tool to point at and a test on the document itself (entities, features and their state, finished exports). The card reads the document again after every change to it and moves on by itself; a step that was done stays done, so an undo does not send anyone back. Any way of doing the step counts: a circle instead of a rectangle, an extruded cut instead of the hole builder.

The card is not modal, folds to its title, can be left at any time and says so when another document is in front. Its height is fixed so that no step moves it. The session survives a reload in `sessionStorage`. An export is taken from the job feed, because the engine keeps no list per document.

The plan session sets DIMSCALE 50 and TEXTSIZE 150 on its own document, or text in a 6 m plan could not be read, and places the view so that the card covers nothing that has to be clicked.

Found on the way: Start Sketch opened its plane list at the bottom left corner of the window, it opens under the button now; Fillet, Chamfer and the like ignored what was selected and now take it; Export proposes STEP for parts and assemblies instead of DXF.

## Views that keep up with large models · v0.72.0 (canvas/gl.ts, canvas/painter.ts, canvas/renderer.ts, view3d/body-batch.ts, view3d/viewport.ts, view3d/kit.ts)

Drawing: a still frame of the entities, 30 % larger than the view on each side, is kept in a texture. While only the centre of the view or the rubber band changes, that picture is copied and the moving layers are drawn over it. The stamp that decides whether it still holds is the scale, the size, the theme, the display revision and the store's build count. It is made on the second frame with the same stamp, so a zoom or an edit costs nothing extra. Used from 2,000 objects and not while pictures are shown. A pan by a fraction of a pixel is rounded and drawn exactly 140 ms after the last move.

3D: from 24 bodies on, bodies of one colour that lie near each other are joined into chunks of up to 64, one draw for faces and one for edges. Picking and highlights still use the single bodies, which leave the scene graph. A body with its own pose, paint or stand-in is left out of its chunk, so dragging one body rebuilds one chunk. Ghosted, x-ray and technical still draw body by body because their look depends on the order.

While the camera moves and frames take longer than 40 ms twice, bodies smaller than 120 px are drawn from a thinned mesh (vertices snapped to five cells across the body) with 1 px edges, and at half resolution if that is still slow. Full quality returns 180 ms after the last move. At rest the joined view is the same pixels as before.

Moving the mouse over the 3D view redrew the whole scene each time. It now redraws only the overlay unless the highlight changed. Bodies whose data did not change keep their view across a refresh.

## Named tools and a workspace that follows the document · v0.72.0 (ui/tool-bar.ts, ui/tool-sets.ts, ui/tool-icons.ts, ui/workspace-follow.ts, ui/menu-spec.ts, ui/shell-part1.ts, ui/titlebar-tools.ts, ui/prefs.ts, view3d/mount.ts, styles/toolbar.css, styles/status.css, p14b/register.ts, p16/register.ts)

Tools: a row above the drawing, one set per workspace plus one for an open sketch. `tool-sets.ts` holds only which menu a group comes from and which of its commands stand in front; membership and labels come from the menus and the command registry, and a command that is not in the named menu is dropped. In Drafting and in a sketch the rail's own label wins, because the menu calls the plain circle "Center, Radius" under its Circle submenu. The group name under the tools opens every command of the group.

Fitting: all buttons are measured once per language and height, then the fullest group gives up its last tool until the row fits; two tools per group always stay and below that the row scrolls. Nothing is rebuilt on a resize or a workspace change, sets are only shown and hidden. Tools use `aria-disabled` so their title still explains them.

Default: named for new users, icons for people who already have stored window settings. The first start decides (`lookFor`: any `formCAD.` key in storage means an existing user) and `pinToolLook` writes it down, or a second start would take a new user for an old one. The compact look is the rail and the 3D icon bars, unchanged.

Workspace: `WorkspaceFollow` maps the document's kind to a workspace when another document, or a layout tab, becomes active. A workspace chosen by hand is remembered for that document in `sessionStorage`, so a reload keeps it. The lock beside the name now has a meaning: locked, nothing follows. The BIM and Electronics studios switched the select themselves and ignored the lock; those blocks are gone.

3D view: whether it is showing is now kept per document. It used to stay on when another tab was a plain drawing, where LINE then drew nothing anyone could see. An empty part or assembly opens in it. Its note for an empty document sat under the canvas and had never been visible.

Status bar: the reserved widths added up to 1660 px, so at 1440 the kernel button and the jobs button were cut off. Widths now step down at 2000, 1840, 1700 and 1440.

## Mouse presets, wheel settings, 3D mouse, keyboard in the 3D view · v0.72.0 (view3d/nav.ts, view3d/puck.ts, view3d/nav-prefs.ts, view3d/rig.ts, view3d/viewport.ts, canvas/input.ts, ui/pref-extras.ts, ui/settings-dialog.ts, ui/prefs.ts, ui/menu-spec.ts)

Presets: `nav.ts` holds six tables of button and key to orbit, pan or zoom, named by what they do. The first one is the old behaviour. OrbitControls swaps orbit and pan on its own when Shift or Ctrl is held, so the rig sets the opposite action before it sees the press (`bindButtons`, capture). A button with no entry does nothing on a drag; clicks still select.

Wheel: the direction is the sign of `zoomSpeed`, set per wheel event and put back to plus on a press so that drag zoom never reverses. The two wheel settings also drive the 2D canvas.

3D mouse: `puck.ts` decodes the reports (1 move, 2 turn, or both in a 12-byte report 1, 3 buttons), scales them to -1..1 at 350 counts and moves the camera on a frame loop that stops when the cap is at rest. Nothing is asked of the device interface until Connect is pressed; after that it reconnects at start. The filter is the HID usage for multi-axis controllers, not a maker. Where only the Gamepad interface exists, that is polled. No hardware was here: only made-up reports were run.

`pref-extras.ts` exists so Preferences can show rows made by the 3D view without importing it, which would change the order in which the shell parts mount.

`home()` started two camera moves and the second cancelled the first, so Home view never turned back to the home direction. It is one move now. The 3D canvas is in the tab order; Tab only cycles snaps while one is under the cursor, or focus could never leave.

## Home's side panel edge takes the keyboard · v0.69.0 (ui/home.ts)

The edge could only be dragged. It now has a place in the tab order: Left and Right move it 8 px (32 with Shift), Home and End go to its limits, 180 and 420 px, and Enter or a double-click puts back 232.

## The family pass: gear, themes, dock tour, menus, Preferences keys, title row · v0.69.0 (ui/icons.ts, ui/themes.ts, ../index.html, dock-tour.ts, agent-dock.ts, ui/menu.ts, canvas/interact/menu.ts, part/tree-panel.ts, ui/command-line.ts, graph/popups.ts, ui/settings-dialog.ts, ui/caption-buttons.ts, ui/titlebar-tools.ts, ui/shell-part1.ts, ui/home.ts, styles/titlebar.css, styles/settings.css)

Gear: `settings` is the family's solid gear, the same path as FormDeck, and the button sits at the far right of the title row after the title tools. Every opener carries `data-prefs-open`, whose `aria-expanded` follows the window.

Themes: the family's 26 come first in the picker, in the family's order (`FAMILY_THEMES`, the first 26 keys of `THEMES`), then the 13 looks FormCAD offered besides them under More looks. `retired` is gone, so the eight themes that only a saved choice could show are offered again, and Graphite, Dusk, Fjord, Aurora and Cocoa are new in both tables (`themes.ts` and the head script). No id changed its colours.

Dock tour: the shared `dock/` module is untouched. `firstRun` in the adapter writes `seen` into the dock's own entry (`formCAD.agentDock`) as the tour starts, so closing the dock half way counts too, and answers false while a dialog is open so the next opening tries again. Preferences, Agents has the row that clears the flag; the command `agent-dock-tour` does the work. The flag, like every other window setting, was lost at each start because the engine picks a new port; the shell now keeps the window's storage in a file (shell log).

Menus: `placeAt` (flip, then clamp) and `menuKeys` (arrows, Home, End, Enter, Escape, Tab) in `ui/menu.ts` serve every menu opened at a point: tabs, canvas, feature tree and command line. The command line and feature tree menus used to clamp only, which put the pointer on a row. `menuKeys` stops the event at once, or the canvas would read the same Escape as cancelling the command. Focus goes back where it was. Scrolling the canvas menu closes its open submenu.

Preferences: Up, Down, Home and End walk the rail (one tab stop), Tab stays inside, Mod+comma closes. Reset waits 400 ms before the reload so the shell has written the emptied storage.

Title row: the shell builds the window with or without the system frame (shell log); the page only reads `__FORMCAD_TITLEBAR` and no longer switches decorations after load. The eight resize edges are FormVis's; before, a frameless window could not be resized by its border on every desktop. A choice kept in the page's storage by 0.67 and 0.68 moves to the shell's file once (`unset`).

## Printers in the Plot dialog (issue #51) · v0.68.0 (ui/output/plot-dialog.ts, ui/output/page-form.ts, ui/output/output-api.ts, ui/i18n/keys.ts, ui/i18n/tables/*.d.ts, README.md)

The engine lists each printer as a plot device (`Printer: <name>`, output `printer`; engine log), so the Printer/plotter list shows them with no new control. `PageForm` keeps every device's output (`outputs`) and works out the chosen one in `applyMode`, so the form follows a change of device; before, `deviceOutput` was set only when a layout loaded. Copies sits under the device, always there and enabled only for a printer, so choosing a device never moves the form; the request carries `copies` only for a printer. With a printer chosen, OK does not ask for a file: the dialog says the plot is being sent and the toast names the printer the job reports (`printed`). Add Print Server... asks for an address (ipp://, ipps://, http://, https://, or \\server\printer on Windows), the engine checks and keeps it, and the dialog lists the devices again with the new printer chosen. Four strings (Copies, Add Print Server, Added the print server, Sending the plot to the printer) are added at rows 2457 to 2460 in all 27 base languages; `setup/i18n.py check` reports 29 languages, 0 problems. Not checked: the dialog in a running window.

## Providers, the Assistant panel, the dock's new programs, the titlebar and Android save and share · v0.67.0 (ui/providers.ts, ui/settings-dialog.ts, agent-dock.ts, io/terminal-api.ts, ui/caption-buttons.ts, ui/shell-part1.ts, ui/native-menu.ts, ui/menu-spec.ts, io/android.ts, styles/agents.css)

Providers (sprint contract C2): Preferences gains an Assistant section (provider, address for local and custom entries, model typed or picked from the provider's list, key stored through the engine, Add Custom Provider) and a dock panel, Assistant, that shows a short off note with a button to its settings until turned on. One listener set repaints rows in place from `GET /api/providers`. The panel asks with its own fetch and a five-minute limit, because `call` stops at 30 s and a model with several tool calls takes longer. Its strings, the new Preferences rows, the titlebar setting and the Android and dock command labels are rows 2420 to 2455 in all 27 full tables.

Dock (C3): the shared `dock/` module and the finder stay unchanged and hash-checked. The adapter adds `opencode` and `ollama` to its tabs and overrides the `grok` string and the two tour bodies through `strings`; their labels come from the engine's `label` field and their icons fall back to the terminal mark. Install commands for both are in the Window menu list.

Titlebar (C4): `Custom Title Bar` (opt-in) became `Use the Desktop's Titlebar` (Linux only, opt-out), so Linux and Windows get the app's own titlebar by default and `CaptionButtons` turns decorations off; Preferences, Workspace, Window holds the same switch. `menusInWindow` and its command are removed, so macOS always uses the global menu bar and never draws `.cv-menubar`.

Android: `io/android.ts` adds File, Save a Copy to the Device and Share, only when `FormcadAndroid` is present; the menu skips their ids elsewhere. Answers come back through `__formcadAndroidDone` by token.

## Android form factors and render tier · v0.67.0 (ui/platform.ts, main.ts, styles/shell.css, ui/file-dialogs.ts)

`startPlatform()` runs before the first paint and does nothing unless the Android shell set `window.__FORM_PLATFORM__`. It toggles `cv-form-desktop`, `cv-form-tablet` or `cv-form-phone` (and `cv-form-keyboard`) on the root only when they change, and listens for `form-platform`. Tablet and phone raise the control tokens; phone also sets the dock width to zero and narrows the Preferences rail, so no container is rebuilt. `renderTier()` records WebGPU, WebGL2 or neither in `data-render`; the 3D view keeps three's WebGL2 renderer, and with neither the 2D canvas still draws. `onOpenPaths` sets `window.__formcadOpen` when `FormcadAndroid` is present, so files handed to the app open like files from the desktop shell.

## Preferences in every language (issue #49) · v0.67.0 (ui/i18n/keys.ts, ui/i18n/tables/*.d.ts, ui/settings-dialog.ts, ui/auto/agent-rows.ts, ui/output/dwg-prefs.ts, setup/i18n.py)

Every table already held every key; the English in the #49 screenshot came from strings that were never keys. Preferences was walked in Chrome (text, `title`, `aria-label`, `placeholder` and `option` of every section) and the 166 strings missing from the key list are rows 2254 to 2419, translated in all 27 full tables (es-MX and fr-CA inherit). Left out on purpose: language names (shown in their own language), colour hex values, DXF and DWG, the MCP address, the engine's token error, and the `<label> value` aria labels, which are composed in `panels/controls.ts` and are not keys. Part d now spans rows 1573 to 3099 in `setup/i18n.py`, so new rows go on the end of the d files and the loaders and the language test keep their four parts. The page translator skips text over 200 characters, so a long note built in English stayed English after a language change; the Preferences note helper, the agent rows' notes and the DWG tools note now paint through `t()` and repaint on `onLanguage`.

Still English elsewhere: about 1,000 strings that panels pass to `t()` are not keys yet (Studies, BIM, sheet metal, machining, vault, graph and others). They need rows in all 27 tables at once, because `setup/i18n.py check` fails any table missing a row.

## Preferences sections and the rail's collapse button (issue #49) · v0.67.0 (ui/settings-dialog.ts, styles/settings.css)

Cause: `.cv-dialog-body` is a grid with `align-content: start` and implicit `auto` rows, so `.cv-prefs` and `.cv-prefs-pages` (`height: 100%`) took the height of their content (about 9,000 px in Chrome) instead of the body's. The pages never scrolled; the body clipped them. A click on a section marked its tab, then `scrollTo` had nothing to scroll, so General stayed on screen. The Preferences body now has one `minmax(0, 1fr)` row, which gives the pages a real height and a scrollbar. While a click scrolls to a section, the scroll spy waits until the scroll reaches the target (or 1.5 s pass), so the highlight does not walk through the sections in between; a section too near the end to reach the top keeps the highlight it was given.

The rail is a two-row grid (list, then the collapse button), and the button sits on `--z-selected` above the tabs (`--z-raised`), so a tab that overflows the list can never take the button's click. Checked in Chrome at 1460x890 and 1120x680: Modeling scrolls to its card and stays highlighted, scrolling by hand moves the highlight, and the button toggles the rail between 232 px and 76 px with nothing else repainting.

## Engine words in every language, plate settings, roof loads, connection strength shown · v0.66.0 (p16/structure-*.ts, p16/structure-words.ts, p16/structure-loads.ts, p16/steel-panel.ts, ui/i18n.ts, ui/i18n/keys.ts, ui/i18n/tables/*.d.ts)

Engine words are shown through keys `struct.check.<id>`, `struct.opt.<material>.<key>` and `struct.choice.<material>.<key>.<id>` (a separate prefix so a choice id never clashes with an option key; US labels take a `.us` suffix), falling back to the English the engine sends. The design and options table bodies opt out of the page translator and repaint on a language change, because the translator cannot tell a key from its shown text. `reverse()` in `ui/i18n.ts` skips `struct.*` rows: 678 of their translations equal another key's, so a switch back to English could have turned another panel's text into a struct key. Bar suggestions are rebuilt from the engine's string by pattern, since rows carry the layer counts but not the bar count and diameter; an unknown pattern is shown as sent. Four labels were renamed because the bare words collided with other panels' keys: Use to Utilisation, Check to Checks (headings), Flange to Beam flange, Cut to Cut type. Results lines are templates with named fields. The Connection strength section was built but never appended to the panel body; it is now. Plate settings (offsets with its note, subgrade, roofs), the model preview with its warning line, ground pressure, segments per member and the floor load target (all slabs, all roofs, one of them, per plan or per surface) live in `structure-shells.ts`, `structure-analysis.ts` and `structure-loads.ts`; all slabs still sends `{q}` as before.

## Second order, buckling, plate results, member design by material, EnergyPlus row · v0.65.0 (p16/steel-panel.ts, p16/structure-analysis.ts, p16/structure-shells.ts, p16/structure-design.ts, p16/structure-view.ts, p16/perform-panel.ts, ui/i18n/keys.ts, ui/i18n/tables/*.d.ts, styles/tokens.css, styles/p16.css)

The structural interface is split into `structure-*.ts`; `steel-panel.ts` only wires them. The 3D overlay attaches itself to `bimStage.vp` on first use and follows the BIM model layer's visibility, so no registration line is needed. Hiding the building while a contour or a mode shape shows uses `Object3D.layers` (layer 31), not `visible`, because `ModelLayer.sync` rewrites `visible` on every refresh; the raycaster then skips the hidden models too. The mode shape is fetched for the buckling case named in the results; the solve sends no case, so the engine picks the most loaded. The torsion-bending box is off by default, matching the engine. Every new result area is a fixed-height report box or table wrap, controls that do not apply are disabled rather than hidden, and Remove keeps its place with `is-off`, so nothing shifts. Design rows are keyed; expanding inserts only the sub-rows (checks with clause, bars, column summary, note). Timber options are filtered by their `family` key. PUT answers wrapped as `{rev, result}` are unwrapped. The EnergyPlus row shows the engine's `name` verbatim, as its licence asks, and polls every second while installing. Contour colours are the `--struct-ramp-0` to `--struct-ramp-4` tokens. Concrete check names and engine option labels arrive as English text and are shown capitalised, not translated.

## Design check table, team fingerprint, Knowledge panel · v0.61.0 (p16/steel-panel.ts, p16/team-panel.ts, ui/knowledge-panel.ts, ui/shell-part3.ts, styles/p16.css)

Structural analysis gains a second keyed table under the results (member, ratio, governing check, class, profile) and a two-line report with the failing count and the assumption line; both are emptied with the results table when nothing is solved. Ratio sits second because the panel is narrow. The analysis note no longer says there is no code check.

The Team panel shows the fingerprint with the address and token when hosting (and says when hosting is this computer only and not encrypted), fills it into the join form for the host's own window, and has a fingerprint field for joining.

The Knowledge panel is a general dock panel (not BIM only), styled with the BIM panel kit; its note may wrap (`.kn-panel .bim-note`) because it is fixed text set once. Spaces and search hits are keyed lists updated in place. Verified under 4x CPU and network throttling: adding a folder lists it with its counts, the report reads 5 files and 4 parts, a search shows the passage with the matched words in brackets; no page errors. The design table was driven the same way (12 rows, ratio column visible, no page errors).

## Sketch block mark, flexible toggle, editing in place · v0.60.0 (canvas/cmarks.ts, ui/menu-spec.ts, u8/asm.ts, u8/asm-panels.ts, u8/context.ts, u8/register.ts, view3d/mount.ts, io/api.ts, styles/u8.css)

The block relation draws as a square with a cross in the constraint bar and sits last in Parametric > Geometric.

Assembly rows gain two buttons made once with the other row actions and updated in place each paint: E (edit a part in place, hidden on sub-assemblies) and X (flexible or rigid, hidden on parts, accent coloured when on). Neither rebuilds the row.

Editing in place: `ContextLayer` is a view layer holding see-through copies of the context bodies (mesh plus crease edges, edge-soft colour) and their snap points. It follows the active document: when the active summary has `in_context` it fetches the context scene once per document and swaps the group's children after the parse; otherwise it empties the group. Its bar is absolutely placed at the bottom centre of the 3D host (the form tools bar owns the top centre), hidden by the attribute, so showing it moves nothing. Context snaps reach the picker through `snapSources` in mount, a list each scene load appends to the bodies' own snaps; the layer asks for one refresh after it loads so the snaps join without waiting for an edit. Snap points from the context carry body -1.

Verified under 4x CPU and network throttling: the flexible toggle turns on in place, E opens the part with the base and the sub-assembly drawn around it at the right offsets (6 context objects, 341 snaps), the bar appears at the bottom without moving anything, Save and return switches back to the assembly and hides the bar; no page errors.

## Element corners, mappings, stair shapes, strength · v0.59.0 (p16/infer.ts, p16/tools.ts, p16/model-layer.ts, p16/model-panel.ts, p16/steel-panel.ts)

The placement tools ray-cast the model meshes at most every 60 ms and offer the hit triangle's corners within 12 screen pixels as a last-resort snap, so storey features (wall ends, grid crossings) still win. Corners are compared on screen through the viewport's public project, because a corner high up on a roof is far from the ground point under the cursor.

The Exchange mappings section reads the mappings with a plain request (not the store's build call, which schedules a model reload) and writes them through the build call so the export sees them. The Connection strength section sets forces by a PATCH on the picked connection and fills its table through keyedList, like the checks table.

## 3D inference in the BIM placement tools · v0.57.0 (p16/infer.ts, p16/tools.ts, p16/model-layer.ts)

Inference lives in its own module and works in the storey plane, in coordinates relative to the model origin, on the snap features the engine returns for the active storey (refetched when the tool is picked and after every change). Priority: point snaps (ends, corners, midpoints, columns, grid crossings, guide ends, the suggested point) within 12 px, then the x or y axis from the last point within 3 degrees (or the locked axis), then parallel or square to the last edge the cursor passed near, then tracking from points the cursor rested on for 350 ms (the last two are kept), then extension of an edge, then on an edge. The tolerance is 12 px measured on the ground plane at the cursor, so it stays the same on screen at any zoom.

Guides, the snap marker and the length label are drawn on the viewport's overlay canvas through the layer's draw hook, so nothing in the DOM changes while the cursor moves. Axis guides use the canvas axis colour tokens, parallel and square guides the accent, tracking and extension the snap colour.

Keys are taken in the capture phase and stopped when used, because the view's digit shortcuts (standard views) would otherwise act on a typed length. A typed length replaces the cursor distance along the cursor direction until Enter places it or Escape drops it. Tab accepts the suggested point: the fourth corner of a rectangle after three points of an outline, or the first point to close a wall run or an outline (an outline is finished without repeating its first point). The tape tool's guides last for the session and are cleared with Shift+G.

## Tolerancing in Model notes · v0.56.0 (p10/pmi-panel.ts, styles/p10.css)

The composite lower zone, its datums and the datum targets are fields of the existing note form, shown by kind. The form's reserved height grew to 500 px so that switching between kinds does not move the panel. Datum targets are typed as "kind size" separated by semicolons. A stack-up line that is only a note id, with an optional direction, is taken from that note. The stack-up result is a report box of fixed size.

## Presenting the building · v0.55.0 (p16/flythrough.ts, p16/model-panel.ts, p16/store.ts, styles/p16.css)

Exploding storeys is a mesh query parameter, so the layer reloads the model once per slider step through the same path as the erection slider. Fly-through playback sets the camera without animation on each animation frame from a Catmull-Rom curve through the key positions and targets, with field of view and view height eased linearly. Recording draws each frame from the viewport's own canvas into a canvas of even size up to 1920 wide, encodes it with the storyboard encoder, and puts the camera back afterwards. The visualizer's result image replaces the content of a fixed-height box, so the dock does not move. The visualizer block sits in its own braces because the panel already has a report box of the same name.

## Fabrication detailing · v0.54.0 (p16/steel-panel.ts, styles/p16.css)

The NC1 drawing comes from the engine as SVG text. It is parsed with DOMParser and the one svg node is swapped into a box of fixed height, so the dock does not move when a drawing arrives; the box keeps the last drawing while the next loads, and a drawing with the same piece, length, hole count and size is not swapped at all. Strokes use non-scaling widths so a 6 m member and a 300 mm plate read the same. The connection checks table shows failures first, then fills up to six rows with passing checks. Picking a member fills the cut and reinforcement host fields unless one of them has focus.

## Analysis, schedule designer and clash sets · v0.53.0 (p16/steel-panel.ts, p16/data-panel.ts, p16/coord-panel.ts, p16/site-panel.ts)

Each new section loads only once a BIM document is current, and again when the document changes (watched through `bim.onChange` with the last id kept). Loading at build time asked for `/api/docs//...` and broke the start-screen checks. Designer schedules join the existing Schedules list as options whose ids start with SC, so they reuse its table, in-place cell editing and export. Group, subtotal and total rows get synthetic keys so `keyedList` keeps them stable. `lines` is exported from the site panel rather than copied. The analysis results table and the clash set list are `keyedList`s, updated in place.

## Review and issues · v0.52.0 (p16/review-panel.ts, p16/review-view.ts, p16/issues-panel.ts, styles/p16.css)

New markup kinds are drawn in the existing marks layer; ink collects points on pointer move with pointer capture and finishes on pointer up, and click handling ignores the ink tool. The area fill class is `rv-areafill`, because each mark group already carries `rv-<kind>` and an `rv-area` fill rule would have dimmed the area's own label. The Markup list and the punch filters reuse `keyedList`, so a status change or reply updates one row in place; the snapshot in an open topic is fetched once per viewpoint, decoded off screen and swapped in, with its box reserved by an aspect ratio. Tool set names use a field, not `window.prompt`, which the desktop webview does not offer reliably. The access token field is a password input and is cleared after Connect.

## Terrain and grading section, panel reveal · v0.51.0 (p16/site-panel.ts, p16/register.ts)

The Site panel gains a Terrain and grading section built once; the three-line report and the id field are the only nodes that change. One id field serves gradings, pads (ids starting with G) and corridors, so balancing a pad or a grading is the same button. `register.ts` used to reveal all sixteen BIM panels on every document change, and `dock.reveal` scrolls each into view, so any site or building edit jumped the dock to the last panel (Team) about a second later; panels are now revealed once per BIM document and workspace entry.

## Roads and drainage section · v0.48.0 (p16/site-panel.ts)

A Site panel section built once with an alignment id, a design speed and a rainfall intensity, two buttons and a three-line report that is the only node that changes. Corridor regions, sections, equations, offsets and catchments are driven through `site_edit` and the routes; the panel covers the two checks a user runs most.

## Shape and grid tools · v0.47.0 (p16/model-panel.ts, p16/models-panel.ts)

One new section in the Building model panel, built once; its only changing node is the two-line report. Actions use the picked element (`bim.pick` on model B) and go through `bim.build`, so each is one undoable building edit and the view refreshes from the revision like every other edit. The grid readout names free grids by kind. The BIM models panel's Selected model section gains Make editable, which reports how many elements were added and how many could not be made editable.

## The window in the browser · v0.46.0 (web/host.ts, web/engine-worker.ts, ui/file-dialogs.ts, main.ts, styles/web.css, vite.web.config.ts)

`web/host.ts` is imported first and does nothing unless the web build defines `VITE_FORMCAD_WEB`. In the web build it starts the engine worker and wraps `fetch` and `WebSocket` for same-origin `/api` URLs only, so the fourteen modules that call the engine are unchanged; every call waits for the engine to be ready. The boot screen is one fixed element on the overlay-modal layer, removed once when the engine is ready; its text changes in place, nothing else in the page is touched. Open reads the chosen file into the worker's file system under `/files/opened/`; Save As returns a path under `/files/saved/` and remembers the file handle (or falls back to a download), and after each engine reply the host checks whether that path changed and writes it out once. `/data` and `/files` are IndexedDB-backed and written back 0.8 s after the last request. The worker is a module worker named with the base URL, which is how it finds `pyodide/`, `wheels/` and `engine.zip` in both the dev server and the static build.

## Steel panel shape code tables · v0.45.0 (p16/steel-panel.ts)

The Reinforcement section gains a Shape codes select and an Import shape codes button above the schedule. The select's options are rebuilt only when the list of table ids and names changes, and its value follows the schedule's `shape_table` through `setValue`, which never fires a change, so loading a schedule cannot write the project back. Changing the select is an undoable building edit, then the schedule reloads. The report box reserves four lines, the fourth naming the table and its status, so the panel does not grow when it appears. Tables load once per building revision, just before the schedule.

## Perform panel life cycle library · v0.44.0 (p16/perform-panel.ts)

The life cycle section lists the model's materials with one select each, filled from the current factor, the engine's suggestions and the last library search; a select is rebuilt only when its option list changes. The list loads once per document and building revision, and only once performance data has loaded, so no request goes out without a document (the browser checks for failed requests caught an empty document id). Imports go to the library routes, which are not per document.

## The BIM studio, Systems, Perform and Team panels · v0.43.0 (p16/systems-panel.ts, p16/perform-panel.ts, p16/team-panel.ts, p16/store.ts, p16/register.ts)

`bim.docCall` is the one helper for document routes that the newer panels use. Systems and Perform data load with the other headers only once one of those areas has been opened, so the other areas do not pay for them. The energy run button disables itself for the length of the run and while EnergyPlus is missing; results are painted from the stored result, so a reload shows the last run. The Team panel shows the host token once in its report box and clears the join token field after joining; while linked it asks the engine to sync every 4 s (skipped while the window is hidden or a sync is in flight) and refreshes the model only when something arrived.

## The BIM studio, Concept area · v0.42.0 (p16/concept-panel.ts, p16/store.ts, p16/model-layer.ts, p16/stage.ts, p16/register.ts, styles/tokens.css, canvas/media.ts)

The Concept panel calls the concept routes through `bim.conceptCall`; reads that change nothing (faces, sun study, stroke cleanup, export) pass `refresh = false` so the panel does not trigger a reload of every header. The time slider sends the sun after 250 ms of rest. Scenes store the rig's camera spec and are shown with `rig.setSpec(..., true)`, the rig's own animated move. The white model is a material switch in the model layer (vertex colours off, `--concept-white`), applied to every part except the concept model `C` so shadows keep their colour, and reapplied when a part reloads.

## The BIM studio, Site area · v0.41.0 (p16/site-panel.ts, p16/store.ts, p16/model-layer.ts, p16/stage.ts, p16/register.ts, styles/p16.css, styles/tokens.css, canvas/media.ts)

The Site panel talks to the site routes through `bim.siteCall` (changes, then one refresh) and `bim.siteGet` (reads). The store loads `site` with the other headers in one refresh. Alignment elements are typed as lines of text (`line L`, `arc L left R`, `spiral L left R1 R2`, `inf` for straight) because a row editor per element type would be a larger panel for the same data; picking an alignment fills the fields from the stored one. The panel's selects are rebuilt only when the list of clouds, alignments or display settings changes, compared as one string.

Surfaces, corridors, pads, networks, rain and routes all arrive in the Site pseudo-model `S` as one mesh, so they load, hide and pick like any model. Point clouds are separate `THREE.Points` per cloud in the model layer, coloured from `--site-low` to `--site-high` by height, created once per cloud id and removed when the cloud goes; their visibility follows the Site model's eye. Point size is 2 px without attenuation.

## The BIM studio, Steel area · v0.40.0 (p16/steel-panel.ts, p16/store.ts, styles/p16.css)

The Steel and rebar panel works on the building through the steel routes. Picking a column, beam or slab fills the matching id field unless that field has focus. The erection slider sets `bim.upto`, which `meshQuery` sends as `upto`; the elements key changes with it, so the layer reloads only when the step changes. Congestion reuses the find colouring (one tint source at a time). The bending schedule table is keyed by element, shape and length and updated in place.

## The BIM studio, Review and Takeoff areas · v0.39.0 (p16/review-view.ts, p16/review-panel.ts, p16/takeoff-panel.ts, p16/cost-status.ts, p16/stage.ts, p16/store.ts, styles/p16.css, styles/tokens.css)

The Review and Takeoff tabs share one overlay: a frame sized to the page's aspect inside the stage (a ResizeObserver writes only the frame's width and height when they change), the page image underneath and an SVG with the page's millimetre viewBox on top. Markups, takeoff items, punch pins and voice pins are SVG children rebuilt from the review summary on each change; the draft of the tool in use is a separate group repainted on pointer moves, so moving the pointer touches only that group. The page image is swapped only after the new one decodes, like the sheet preview; a compare shows the comparison image in the same frame.

Tool options (markup text, stamp, colour, item name and costs, calibration distance, punch title, the recorded voice note) sit in one plain object the panels write and the overlay reads when a tool finishes, which keeps the panels and the overlay from calling each other.

Voice notes use the browser's MediaRecorder; the recording is sent base64 to the engine and played back from it.

The status bar's live cost is one span inserted before the engine readout with a fixed width and `visibility: hidden` when not shown, so showing it moves nothing. It asks for an estimate a second after a change in the Part, Assembly and Manufacture studios.

## The BIM studio, Data area and coordination · v0.38.0 (p16/data-panel.ts, p16/coord-panel.ts, p16/model-layer.ts, p16/store.ts, p16/stage.ts, styles/p16.css, styles/tokens.css, canvas/media.ts)

Colouring by result (found elements, clashes, compare) is one map of GlobalId to colour token held by the layer. Painting resets each part's colour buffer from its base colours and writes the mapped elements, then puts the selection back on top; a part that reloads repaints its tint. The stage only calls the layer when the map's signature changes, so a refresh that changes nothing repaints nothing. New tokens `--bim-added`, `--bim-changed`, `--bim-clash` with matching media fallbacks.

The schedule is a fixed-height scrolling table. Rows are keyed by element id and updated in place; an editable cell is an input that is written only when it is not focused and its text differs, so a refresh while typing does not take the text away. The header row is rebuilt only when the column set changes (another schedule kind).

Linked files: the store polls `bim/state` every 8 seconds while a BIM document is open and the page is visible, compares the link list as a string, and refreshes only when it changed.

## The BIM studio, Sheets area · v0.37.0 (p16/sheets-panel.ts, p16/stage.ts, p16/store.ts, styles/p16.css)

The Sheets tab covers the 3D view with the chosen sheet as an image. The engine draws the sheet as SVG; the stage fetches it as bytes with the window key, makes an object URL, decodes it in a detached image, and only then swaps the visible image's source and revokes the old URL, so a redraw never shows an empty frame. The image box fills the stage area and the picture is fitted with `object-fit: contain`, so a new sheet of another paper size changes nothing around it. A redraw happens when the key changes: document, sheet, the building's hash from the sheets summary, and the sheet set itself; every edit already refreshes the summaries, which is how a wall moved in the Model area reaches the sheet.

The view form keeps the storey, side, schedule and section line fields in one slot of fixed height and shows only the one the type needs, so changing the type moves nothing below. The lists have fixed heights like the other BIM lists.

## The BIM studio, Model area · v0.36.0 (p16/tools.ts, p16/model-panel.ts, p16/stage.ts, p16/model-layer.ts, p16/store.ts, styles/p16.css)

The Model tab adds a bar to the stage: storey filter, colour by material or renovation status, and the drawing tools. A tool installs `clickHook` and `moveHook` on the model layer; a click is cast onto the horizontal plane at the active storey's elevation (minus the project origin) and sent as millimetres in world coordinates. Walls are sent one segment at a time as they are clicked, so undo removes the last segment; outlines (slab, roof, space, railing) are sent on Enter or Finish. Doors and windows send the clicked point as `near` and the engine finds the wall.

The native model's mesh request carries the view as query parameters (`mode`, `storey`, `kinds`); the engine's cache key includes them, so the elements request tells the layer whether to fetch a new mesh. A second sync that arrived while a load was running used to be dropped, which left the storey filter showing the old storey; the layer now remembers the latest request and runs it when the load ends. Spaces start hidden because they are opaque volumes in this renderer and would hide the interior.

The app replaces native `select` elements with its own dropdown and keeps the select as the source of truth, so the stage listens to the select's change event as Electronics does.

The BIM dock panels are hidden outside the BIM studio by one rule on the root's `data-workspace`; five more panels in every studio's dock pushed Properties further down for nothing. The colour test in `e2e/test_undo_and_selection.py` now aims at the selection's Color row and not the Current settings row, which shares the label and is visible for the moment before the selection reaches the panel; on a fast run the click went to that row as it hid.

## The BIM studio, Coordinate area · v0.35.0 (p16/, styles/p16.css, ui/titlebar-tools.ts, ui/home.ts, ui/file-dialogs.ts, ui/icons.ts, io/events.ts, canvas/media.ts, styles/tokens.css)

One studio, `bim`, with area tabs in its stage bar; each later area adds a tab to `AREAS` in `p16/store.ts` rather than a new studio. The pack follows Electronics (p14b): a stage bar mounted once into the stage, panels registered with the dock, a MutationObserver on `data-workspace`, and a 3D layer added to the shared viewport. A BIM document switches the studio picker to BIM once per document.

`ModelLayer` draws one mesh per federated model with vertex colours from the IFC styles; picking raycasts the visible meshes and maps the face index to its element by a binary search over each element's first triangle, so no per-element objects exist. Selection repaints only the picked element's vertex colours from a kept copy. The layer listens to its own pointer down and up on the viewport canvas and ignores drags, so orbiting never picks.

Lists (models, tree, properties, topics) go through `keyedList` in `p16/kit.ts`: rows are created once per key, updated in place and moved only when the order changes, so a refresh after an edit touches the changed text nodes only. Every list and note has a fixed height, and controls are disabled rather than hidden, so nothing below moves when an element is picked (checked at 4x CPU and network throttling: the next panel header moved 0 px).

The dock shows every registered panel in every studio and sorts unknown panels by `order` (10000 plus it). The BIM panels first had orders 0 to 3, which put them above Properties and Layers in the Drafting studio and pushed the Properties colour control out of a test's reach; they now take 60 to 63, after the Part studio's panels (44 to 51).

## The dock's Properties panel shows · v0.35.0 (styles/part.css)

The dock's Properties panel body takes the class `pp` for its rows and fields, and the Part studio's floating feature pane (`<aside class="pp">` in `part/feature-editor.ts`) used the same class for its own positioned, hidden-until-open box, so `.pp { visibility: hidden }` in `part.css` hid the dock panel's whole body. The two box rules are scoped to `aside.pp` now; the shared `pp-*` row and field rules stay shared. The strict xfail on the browser test that recolours a line from the panel is gone.

## The window key · v0.35.0 (io/window-key.ts, main.ts, io/events.ts, io/terminal-api.ts, io/api-agents.ts)

`io/window-key.ts`, imported first in `main.ts`, takes the window key the desktop shell injects (`window.__FORMCAD_WINDOW_KEY`, deleted once read), or reuses the one kept in `sessionStorage` after asking `GET /api/window/key` whether it still holds, or claims one with `POST /api/window/key`. It then wraps `window.fetch` so every same-origin request carries `X-FormCAD-Window-Key`, waiting for the key first; this covers the twenty-odd modules that call the engine without changing any of them. The two websockets add `?key=` through `socketUrl`, and the event stream opens only once the key is settled. `io/api-agents.ts` lost its own claim, retry and `X-FormCAD-Window` header: the wrapper sends the one key. A second page run from source gets no key, so the engine refuses its requests and says why.

## Interface size chips at 150 % · v0.33.0 (styles/settings.css)

At 150 % the six preset chips wrapped into two rows inside the control column. They keep one row now: narrower side padding inside this control only and no wrapping of a chip's text. Checked in headless Chromium at 75 % and 150 %: the control stays inside its group and no chip text is clipped.

## Home side panel and About · v0.33.0 (ui/home.ts, ui/info-dialogs.ts, styles/menu.css)

The Home side panel already opened with FormDeck's header (the app icon, the name, "by nodemode.ai"); its name now reads FormCAD, as the app is named everywhere else. About FormCAD had "by NodeMode" and no mark: it now shows the same icon, FormCAD and "by nodemode.ai" (kept untranslated like the Home header), and still reads `Version` from `src/version.ts` with the engine's version under it.

## 26 themes, FORM-DARK for new users, readable text on the accent · v0.33.0 (ui/themes.ts, index.html, ui/settings-dialog.ts, ui/prefs.ts, ui/titlebar-tools.ts, styles/)

- Offered: exactly 26, `OFFERED` in `themes.ts`. The app's 13 own themes (90s, Duck, Pro Dark, Pro Medium Gray, Pro Light Gray, Pro Light, Classic, Solarized Dark, Adwaita Light, Adwaita Dark, Breeze Dark, Soft Light, Soft Dark) stay; the family set gives FORM-DARK, Studio Dark, NodeMode Dark, Light, GitHub Dark, Midnight Blue, Forest, Sand, AMOLED Black, Paper, Mist, Sage and Blossom. 13 are light.
- Ember, Violet Haze, Slate, Mono Ink, Deep Ocean, Rose Noir, Terminal Green and High Contrast are family dark themes dropped from the end of the family list to make room: marked `retired`, so the swatch grid and the light and dark pickers no longer offer them (a picker still lists one that is that person's saved choice), but they stay in `THEMES` and the boot script, and anyone who chose one keeps it.
- New users: FORM-DARK (a copy of FormPortal's AMOLED theme) and `#9a7bd8`, FormCAD's hue in `design/app-hues.json`, which was already the accent default. The dark half of the system-matching pair defaults to FORM-DARK too. A saved record keeps its theme and accent; a saved record with no usable theme means Studio Dark (`SAVED_DEFAULT_THEME`), what it meant when it was saved. `APPEARANCE` stays 4, so no choice is reset. The inline boot script in `index.html` follows the same rules before first paint. The title bar's light and dark button goes back to the person's chosen dark theme rather than always Studio Dark.
- AMOLED Black is true black on every surface: `--bg-tertiary` is `#000000` now, and under `data-oled` `--surface-raised` is the node colour instead of a grey mix.
- Readable ink: `--accent-ink` already means accent-tinted text here and `--text-on-accent` also sits on the success and danger fills, so the black or white chosen by `accentInk()` (contrast against the accent) is `--accent-contrast`, set by `applyTheme` and the boot script, and used by every element whose background is the accent: primary buttons, the selected Preferences rail tab, the chosen command-line option and the part bar grip.
- Five new rows in every table (FORM-DARK and the four light names, following each language's "Sand (light)").

## Interface size, the controls · v0.33.0 (ui/settings-dialog.ts, ui/interface-size.ts, ui/menu-spec.ts, styles/settings.css)

Preferences, Interface (and Display, where the old select also sat) show "Interface size": six preset chips (75, 90, 100, 110, 125, 150 %) and "Custom size (%)" from 50 to 200 in steps of 5. Both copies listen for `formai:ui-scale` and set only the chip state and the number. View, Interface Size has Zoom In, Zoom Out and Actual Size (commands `ui-zoom-in`, `ui-zoom-out`, `ui-zoom-reset`, also in the palette) with Ctrl or Cmd and `=`, `-`, `0`. No canvas zoom uses those chords (the graph editor zooms on `=` and `-` without a modifier), so they are free. `scaleChord` handles them in a capture listener and marks the event handled, so the command table's own key dispatch does not run them a second time; the keys are on the commands so menus show them. Nine new rows in every table.

## Interface size, the engine · v0.33.0 (ui/ui-scale.ts, ui/interface-size.ts, ui/prefs.ts, main.ts)

`ui/ui-scale.ts` is the family's module, copied whole: in the desktop app it asks the shell to set the page zoom, in a browser tab it sets CSS `zoom` on the root element. `startScale()` runs first in `main.ts`, before the language loads. Removed: the older "Interface scale", which set `zoom` on `body` from `prefs.uiScale` (75 to 300 %) on every prefs change. A person who had chosen a size keeps it: when the family key `formai.uiScale` is not stored yet and `prefs.uiScale` is not 100, it is carried over once as `uiScale / 100`, clamped to the family's 50 to 200 %. `prefs.uiScale` stays in the record so older copies of the app still read it. No code read the body zoom for coordinates.

## The applications menu notice and setting · v0.33.0 (ui/desktop-entry.ts, ui/settings-dialog.ts, main.ts)

`ui/desktop-entry.ts` asks the shell for `desktop_entry_status` once the shell is mounted (only inside the desktop app). When the outcome is `added`, one notice goes through the app's own toast with a Remove action (`desktop_entry_set(false)`), kept until dismissed (`ms: 0`), so nobody misses it. Preferences, General, Startup has "Add to the applications menu (AppImage)": the row is built hidden and shown only when the status says the app runs from an AppImage, which is known before the dialog can open, so nothing moves while it is open. Two new rows in every table; Remove already had one.

## Install buttons and Install commands · v0.33.0 (agent-dock.ts, io/terminal-api.ts)

The adapter gives `install(kind, {cols, rows})`, which posts to `/api/agents/install` and returns the tab record, so dock 2.3.0 shows Install in the More agents rows and in Claude Code's not-installed note, and opens the program when the install tab ends. The palette has Install Claude Code, Install Codex, Install Cursor, Install Antigravity and Install Grok (group Window), each calling `dock.install(kind)`, which opens the dock if it is closed. Six new rows (1753 to 1758) in every table.

## Grok in the dock · v0.33.0 (agent-dock.ts, io/terminal-api.ts)

`Extra` is `'antigravity' | 'grok'`, `tabs().builtin` lists `grok` after Antigravity, and `agentStatus()` passes the engine's `grok` record through. The Agent Dock command's description names five programs (new row 1752 in every table; the old row stays). The unit and e2e lists of launchable kinds include `grok`.

## Dock module 2.3.0 · v0.33.0 (dock/, ui/i18n/, tests/unit/agent-dock.test.ts)

`dock/` is the family's module 2.3.0 copied whole, `MANIFEST.json` and `CONTRACT.md` included, not edited: Grok, Install buttons when the adapter gives `install`, and Claude Code as the first tab when the dock opens with no tab and Claude Code is installed. The engine's `agent_programs.CONTRACT` and the recorded dock tabs in `setup/agents.py` (now with `grok`) follow. The adapter translates the module's English through `t()`, so the eight new or changed sentences (Grok, Install {program}, Installing, installed, the two not-installed notes and the two tour bodies) are new rows 1744 to 1751 in all 27 full tables; the old rows stay because rows are positional. Three tab tests expected a shell first; they now expect Claude Code first (the engine stand-in reports it installed) and open the shell by hand.

## Outside agents ask in the window, the settings say who may act, and the dock shows every call · v0.32.2 (agent-dock.ts, io/api-agents.ts, io/events.ts, ui/auto/agent-rows.ts, ui/auto/agent-activity.ts, ui/settings-dialog.ts, styles/agents.css, index.html)

Ported from the FormShot design, against the engine routes `/api/automation/agents` (GET, PUT), `/api/automation/agents/consent/{id}` (POST) and the new `consent` and `agenttraffic` engine events.

- The dock module's consent dialog was built but never shown, because `formcadAgentDock()` gave it no `consent`, `storedChoice` or `openSettings` (CONTRACT clause 15). It now gives all three. `consent.subscribe` maps `asked` to `add` and `withdrawn` and `answered` to `withdraw`. Recovery: on subscribe (so after a reload) and every time the events socket reaches `open` again (`events.onState`, the existing reconnect signal), the adapter reads the waiting requests, adds each, and withdraws the ids it had added that the engine no longer lists. A 404 to an answer means the request is already gone and is not an error. `openSettings` runs the `settings` command on the Agents section. The dialog is a native `<dialog>` opened with `showModal`, so it sits in the top layer above the settings dialog and every z-index; its `--dock-*` tokens were already mapped in `styles/agent-dock.css`.
- Settings, Agents, new Permissions group above the address rows: the Outside agents radio group (ask, allowed, blocked, each with its sentence), Tools offered to agents (standard, full, restricted) and When no window is open (allow, refuse). Controls are built once; every write is a PUT whose answer is painted into them, and the `consent` `choice` event paints the same way, so a change made in another window or by the engine shows without a rebuild. The changed-outside line and the engine-unreachable line are hidden status lines; unreachable also turns the controls off, a refused write (400, 403) shows the engine's sentence and puts back the last known values.
- Agent activity is an app-owned dock tab (`tabs().own`), not a side panel: it sits beside the agent terminals whose calls it lists and inherits the dock's size limits (320 px wide, 120 px tall) and its placement. The feed listens from app start, keeps the latest 500 calls in memory, and fills the log once when the tab first opens; later calls are appended in one fragment per animation frame, the oldest rows are dropped past 500, and the log stays pinned to the bottom only while the user is within 24 px of it (a resize observer keeps it there when the tab is shown again). Filters hide a source by a class on the root, so nothing is rebuilt; the hidden set is kept in `formcad.agentActivity.hidden`. Under 420 px (container query) the time column goes and the duration drops under the text. A refused call (one with a note) reads "refused", a failed one "failed · n ms", both in the danger colour with the note wrapping on its own line.

- The window key: `io/api-agents.ts` claims `POST /api/automation/agents/window-key` on first use, keeps the key in memory and sessionStorage (`formcad.windowKey`, so a reload keeps it), drops it and claims once more when the engine refuses it (403, or a read without `requests`, after an engine restart), and sends it as `X-FormCAD-Window` on the agent routes with its own small fetch, because `call()` takes no extra headers. Without it the engine refuses answers and setting changes, so a program holding only the session key cannot answer its own question.
- The radio group overrides `.cv-field`'s `align-items: center`, which had centred each option by its own width into a staircase.

Nothing re-renders outside these events; under 4x CPU throttling three calls added three rows and changed the counter text only. Unit tests: the two dock tab tests now count terminal tabs only, since the activity tab is always there. No new tests were added (law 10); the behaviour was checked in Chromium against a live engine with a throwaway script (the question at 1440 and 560 px, once, Escape as deny, the activity tab at 1440 and 700 px, the settings rows at 1440 and 760 px, and writes from the rows reaching the engine).

## The window answers agents with its state and a picture · v0.32.2 (agent-window.ts, io/events.ts, canvas/renderer.ts, canvas/types.ts, view3d/viewport.ts, main.ts)

Issue #31. `agent-window.ts` listens for the new `window` engine event and posts the answer to `/api/window/replies/{rid}`: `state` (active document, kind, space, 2D or 3D, the 3D camera, display mode, pick level and grid, the 2D centre and height, workspace, window size and focus, whether a command runs) or `capture` (a PNG). The 2D canvas and the 3D viewport keep `preserveDrawingBuffer: false`, so `Renderer.snapshot()` and `Viewport3D.snapshot()` draw a frame synchronously and the bridge copies the layers into one 2D canvas in the same task; no buffer flag changed, so no frame cost when no agent asks. A 2D capture while the 3D view covers the canvas is refused with the reason rather than returning the hidden canvas. Nothing is added to the DOM and nothing re-renders outside the request.

## A drawing that holds solids opens in the 3D view · v0.32.2 (part/register.ts)

Issue #31. `autoEnter` waited for `partStore.tree`, and the part store loads only for `MODEL` kinds (part, assembly, surface, form). A STEP, IGES or 3DM file opens as a `drawing`, so the tree never came, the 3D view never turned on, and the window showed an empty 2D grid over valid solids. The engine log of the report shows 26 display requests and no `/scene` request. Now only `MODEL` documents wait for the tree; any other document goes straight to the `GET /bodies` check and enters the 3D view when a body has solids. Each document is still checked once, so leaving the 3D view sticks. Cost: one `GET /bodies` when a drawing is first activated.

Checked in Chromium against a live engine and kernel: `bracket.step` opened through `/api/docs/open` turns the 3D toggle on and requests `/scene` (the same check times out on the previous code); the full browser suite has the same 29 failures and 7 passes before and after the change on this machine, all of them "a new drawing not met", unrelated to this change.

## MB3 v0.32.0 right-click menus keep under the menu bar, take the cap and the hint (ui/menu.ts, canvas/interact/menu.ts, part/tree-panel.ts, ui/command-line.ts, ui/panels/popover.ts, styles/part.css, styles/cmdline.css, styles/menu.css)

FORM-MENU-OVERLAP-FIX 1.2.0, section 3b. Every menu opened at a point clamped its top to 4 px from the window top, with at most the stylesheet's cap, so a long right-click menu in a short window was placed over the menu bar. They keep opening at the pointer (below and right of it, or flipped above or left), and now: `barFloor()` is the bottom of `.cv-menubar` plus 4, or 4 when the bar is not drawn (`has-native-menus`, `is-menubar-hidden`: its height is 0); the top is never above it; `menuCap(floor)` is set as the inline `max-height` before the menu is measured.

- `PopupMenu.openAt` (the file tab menu, the Properties panel menu) sets `floor`, so it and its submenus also get the hint of MB2.
- The canvas right-click menu (`Panel.place`, main menu and its side menu) gets floor and cap; the hint came with MB2.
- The command line menu (`openMenu` in `ui/command-line.ts`, up to 8 recent commands and 5 more rows, about 420 px) gets floor, cap and hint. Its rows are wrapped once into a `.cv-menu-list` where the menu is built, the pill is added after it, and the list's `scroll` runs `flagMore`; the card `.cv-cmd-menu` no longer scrolls (`overflow: hidden`), the list is a flex column whose rows are `flex: none`, so nothing shrinks and the look is the same. The hint selectors in `styles/menu.css` are `.has-more > .cv-menu-list` and `.no-fade > ...`, no longer tied to `.cv-menu`, so this card uses them as they are.
- The feature tree menu (`openMenu` in `part/tree-panel.ts`) gets floor and cap; `.pt-menu` scrolls past the cap (`overflow-y: auto`). It is 5 fixed rows (about 170 px), cut off only in windows under about 230 px tall, so it gets no hint.
- `Popover.show`, used by the layer, layer manager and layout tab right-click menus at a 1 px anchor under the pointer: a flipped popover stops at the floor. Its own `max-height: 60vh` is below the 75% cap, so it is unchanged.

Not changed: the graph editor menu (`graph/popups.ts`) is placed inside the graph canvas bounds, which lie under the bar; the tool rail flyout opens beside its rail button, not at a point.

Removed:

```ts
const top = Math.max(4, Math.min(fitsBelow ? y : y - h, window.innerHeight - h - 4));
```

```ts
const top = Math.max(4, Math.min(y + h <= window.innerHeight - 4 ? y : y - h, window.innerHeight - h - 4));
```

```ts
menu.style.top = `${Math.max(4, Math.min(y, window.innerHeight - h - 4))}px`;
this.menu.style.top = `${Math.max(4, Math.min(y, window.innerHeight - h - 4))}px`;
const top = below ? r.bottom + 2 : Math.max(4, r.top - h - 2);
```

## MB2 v0.32.0 the more-below hint on cut-off menus (ui/menu.ts, canvas/interact/menu.ts, styles/menu.css)

FORM-MENU-OVERLAP-FIX 1.2.0, section 3a. Menus are see-through glass, so a gradient over the rows would show as a band and a mask on the scrolling panel would fade the glass, border and shadow too. The `.cv-menu` panel is now a card that does not scroll, holding `.cv-menu-list` (the rows, which scroll and carry the mask) and `.cv-menu-more` (the pill). `max-height` stays on the card. Every place that put rows on the panel or read them from it now uses the list: `setItems`, `items()`, `subTop` and each `scrollTop = 0`. The canvas right-click menu (`Panel` in `canvas/interact/menu.ts`) shares the `.cv-menu` class, so it gets the same list and pill. Nothing outside these two files reads the rows from the panel; the e2e helpers find rows by role inside `.cv-menu[role=menu]`, and the list has `role="none"`.

Removed:

```ts
this.panel = el<HTMLElement>('<div class="cv-menu" role="menu" hidden></div>');
this.panel.addEventListener('scroll', () => { if (this.panel.scrollTop !== this.subTop) this.closeSub(); }, { passive: true });
this.panel.replaceChildren();
this.panel.appendChild(node);
return Array.from(this.panel.children).filter(...);
this.subTop = this.panel.scrollTop;
this.panel.scrollTop = 0;
```

```ts
this.root.replaceChildren(...used);
```

`flagMore(panel, list, instant)` sets `has-more` while rows remain below (more than 1 px). Every open calls it with `instant` just before `visibility` is cleared: `no-fade` turns the transitions off, the computed opacity is read so the state lands, and `no-fade` comes off, so a menu opens with the hint already in place and never fades in. The list's `scroll` calls it without `instant`, so the hint fades out in 160 ms at the last row and back in over 490 ms (the transition of the state being entered runs). `--menu-more` is a registered `@property` so the mask animates; with reduced motion there is no fade. `scroll-padding-block-end` keeps a row focused by the arrow keys out of the fade. In `PopupMenu` the hint runs only for menus with a floor (all of them from MB3).

## MB1 v0.32.0 menu bar menus stay under the bar and take a 75% cap (ui/menu.ts)

FORM-MENU-OVERLAP-FIX 1.2.0, section 3. `MenuBar.open` placed its menus with `PopupMenu.openAt`, the right-click routine: a menu that did not fit below its point was flipped above it and clamped to 4 px from the window top, so a menu longer than the room under the bar covered the bar. The stylesheet's `calc(100vh - var(--space-2))` cap is larger than that room, so it did not help. Submenus had the same fault in `openBeside`.

Removed:

```ts
b.menu.openAt(r.left, r.bottom + 4);
```

```ts
this.panel.scrollTop = 0;
const w = this.panel.offsetWidth, h = this.panel.offsetHeight, pad = 4;
const y = Math.max(pad, Math.min(row.top - pad, window.innerHeight - h - pad));
```

Now `MenuBar.open` calls `openUnder(x, y)`: the top is the button's bottom plus 4 and nothing moves it; `floor` keeps that edge on the menu. `menuCap(top)` is `min(75% of innerHeight, innerHeight - top - 4)`, set as the inline `max-height` while the panel is still `visibility: hidden`, before it is measured, so the menu never paints at another size first; the rest scrolls. A submenu reads its root's `floor`, takes `menuCap(floor)` before measuring and never goes above the floor; it still opens beside its row. The bar closes its menu on window resize, so the cap follows the window height.

## About FormCAD shows the third-party notices (ui/info-dialogs.ts, io/api.ts, styles/menu.css)

The About dialog gains a closed "Licences and third-party notices" section. The text (about 1.5 MB) is asked of `GET /api/notices` only the first time the section opens, and is set as text into a `pre` of fixed height that already holds a loading line, so opening it moves nothing below it. A failed load says the file in the app folder holds the same text and asks again on the next open. Colours, spacing, radius and font sizes are tokens. FormCAD has no Settings > About page, so the Help menu's About dialog is the place for it.

## Names from a document are set as text (part/config-ui.ts, graph/node-view.ts)

Design Table column headings and graph port dots were built by putting the label or port name into the HTML handed to `el()`. Both come from the opened file (table keys and the saved ports of a node whose type is not installed), so the heading span is now created empty and filled by `setText`, and the dot gets `data-side` and `data-port` through `dataset`. Any text from a document or the engine goes in through `setText`, `dataset` or `escapeHtml`, never into an `el()` template.

## CV2 v0.30.0 curve extraction and deform menus (view3d/extract-ui.ts, main.ts, ui/menu-spec.ts, ui/i18n/keys.ts, ui/i18n/tables/*.d.ts)

The Curve menu gains Project onto Surface, Project Curves along View, Pull onto Surface, Contour and Extract Isocurve; Modify gains a Deform submenu (Bend, Flow along Curve, Flow along Surface, Cage, Cage Edit, Remove Cage). `extract-ui.ts` registers `u96-project-view`: it takes the selected curves and bodies from the selection bus and the 3D view, reads the camera's world direction, and runs `crvproject` with it; without a 3D view it says to open one rather than guessing a direction. The 12 labels are keys 1732 to 1743 in part d. The cage has no handles in the 3D view; its points are moved from the command line. The menus were not opened in a browser in this release.

## CV1 v0.29.0 surface control points in the 3D view (view3d/surface-layer.ts, surface-eval.ts, viewport.ts, layer.ts, nurbs-ui.ts, nurbs-api.ts, u8/analysis-colors.ts, ui/menu-spec.ts)

Handoff 9.2. With Show Control Points on, the selected single-face surface shows its control net; a plain drag moves a point on the view plane, Shift-click adds or removes points and a drag moves all picked points. The net stays until points are turned off or Escape, because the engine clears the selection after each command. While the net is shown the layer draws the surface itself: `SurfaceEval` evaluates the NURBS (rational, with analytic normals) on the grid the kernel supplies, into fixed buffers updated in place, and `Viewport3D.setProxyBody` hides that body's own view and highlights, so nothing swaps at the start or end of a drag and no engine round trip happens while dragging. Layers get an optional `frame()` before each render. Zebra and isophote stripes on the live surface come from `AnalysisColors.stripesFor` with the same field and shader as the engine values, from the live normals; other analysis modes show plain shading on the live surface. Show Zebra Stripes (`u9-zebra`) toggles the engine's `zebra` and `analysisoff`. Release runs `srfpoints` once with absolute positions, one undo step; on failure the poles go back and the engine message shows. The surface layer is built before the curve layer so a pole under a curve point takes the pointer (both moved before, with a stray grip undo step). A trimmed surface previews with a staircase edge from the kernel's inside mask; the committed surface is exact. Not done: the gumball on points, Escape during a drag.

Checked by the worker in Chrome at 4x CPU throttle, Rhino walk step 2: four drags of a 5 by 8 net, the engine's deltas equal to the interface's to 7e-15 with 0 px screen error, only the dragged pole changed, five undos restored the surface exactly; stripes present and changing at three samples in every drag; 0 layout shifts; no DOM node structure change during a drag (only existing readouts' text); 0 console errors; evaluator plus stripes 6.0 ms median per update.

## LA2 v0.28.0 lightweight components in the assembly tree (u8/asm-panels.ts, u8/asm.ts)

A lightweight part row's badge reads "lightweight" with a tooltip saying the solid loads when a command needs it; each part row has a load act (resolve, or make lightweight again) whose title is updated in place; the panel bar has Resolve all; the status line counts lightweight instances. `TreeNode.lightweight`. Checked by the worker in Chrome at 4x CPU throttle: no console errors, no failed requests, no shift when badges change after resolving. A shift of 0.0049 came when the tree filled on opening the 100-part assembly (the panel growing in the dock); whether it predates 0.28.0 was not established.

## LN2 v0.27.0 labels of the panels touched in 0.27.0 (ui/i18n/keys.ts, ui/i18n/tables/*.d.ts)

Keys 1591 to 1677: every literal `t()` label in the files changed since 0.26.0 that had no key (toolbox, feature editor, assembly panels, status chip), plus the labels that reach `t()` through variables: the hole size status sentences, the status words in both spellings (lowercase in the toolbox, capitalised through `pretty` in the hole builder) and the size notes from `hole-sizes.json` and `fastener-sizes.json`. A note added to those files needs a key too, or it shows in English. Count words such as "samples" or "rows" follow a number and are one form per language; in Russian, Ukrainian, Polish, Czech and Serbian the genitive plural is used, which is wrong after 2 to 4. Fixing that needs plural forms in `t()`. About 800 labels in panels not touched since 0.24.0 still have no key (the 0.24.0 notes say other panels are in English).

## HB1 v0.27.0 hole builder size notes (part/feature-editor.ts, part/api.ts)

The hole builder showed the size table's whole notice (about 16 lines, English only, with the file's status words such as `two_sources`) above the fields. It now shows one translated sentence, set when the dialog is built, and the full notice is its tooltip once the table has loaded, so nothing moves when the table arrives. The note under Size names every source a row cites (`sources`), not only the first, with "Sources:" when there are several. Checked in Chrome at 4x CPU throttle (2026-11-22): the toolbox Standard size fills the size fields and shows "M20 · read once · Source: IS 2269: 2006 ..."; the hole builder's note for M6 lists IS 10952, IS 1364 (Part 3) and IS 4218 (Part 2); the mates panel shows 3 reference rows for symmetric, 4 for width and 2 for path, slot, cam and coincident. Over three runs no layout shift came later than 500 ms after the action that caused it, and there were no console errors.

## SC1 v0.27.0 per-selection constraint state in the status chip, midpoint glyph (ui/param/status-chip.ts, canvas/cmarks.ts, canvas/renderer.ts, canvas/types.ts, ui/menu-spec.ts)

The canvas already coloured each entity from its own constraint bar state (blue under, red over, normal ink fully); splines now get a state too. The status chip now answers for the selection: when the selection holds constrained entities it shows their worst state as the chip's dot and the sum of their freedoms, read from `CanvasApi.barFor`; with nothing selected it falls back to the whole sketch. It repaints only when its key changes, writes text, class and title in place, and keeps its fixed 176 px width. The midpoint relation has its own glyph and an entry under Parametric > Geometric Constraints.

Checked by the worker in Chrome at 4x CPU throttle on a small sketch and on the 204-entity sketch: layout shift 0, no console errors.

## UP1 v0.26.0 underlay pictures on the canvas (canvas/pictures.ts, canvas/gl.ts, canvas/cpu.ts, canvas/painter.ts, canvas/renderer.ts, canvas/store.ts, canvas/types.ts, canvas/mount.ts, io/api.ts, ui/menu-spec.ts, ui/panels/props-kinds.ts)

An underlay's picture arrives as an `img` prim (three corners, clip ring, fade, version stamp). The store keeps the items that carry one in `pics`; `Pictures` fetches each picture once per version through `api.underlay` (the session key goes in the header, so no URL carries it), turns it into an `ImageBitmap`, shrinks it to 4096 pixels on the long side when larger, and asks for one redraw when it is ready. While a new version loads, the previous bitmap of the same underlay keeps being drawn, so a changed file swaps in place instead of blinking. Bitmaps not drawn for 600 frames are closed and their textures deleted.

Both painters draw pictures first, under the layout viewports and the drawing, which matches the plot. WebGL: a textured quad per picture with premultiplied alpha; fade multiplies the colour and alpha, which blends toward whatever is behind (the background canvas). Clipping uses the stencil: bit 1 is the viewport's outline for pictures seen through a layout viewport, bit 2 the underlay's own clip, and the quad draws where both are set; each ring is a triangle fan written with INVERT, so concave and self-crossing clips follow the even-odd rule like the viewport clip. Textures from a lost context fail `isTexture` and are uploaded again. Canvas 2D: the same with `clip('evenodd')`, `globalAlpha` and a transform from picture pixels to the screen.

Checked in Chrome at 4x CPU throttle: a PNG, a JPEG and a PDF underlay appeared, then clipped and faded in place; layout shift 0; no console errors. The canvas 2D painter was type-checked, not run.

## LN1 v0.24.0 29 interface languages, system language, right-to-left (ui/i18n.ts, ui/i18n/langs.ts, ui/i18n/keys.ts, ui/i18n/tables/, ui/prefs.ts, ui/settings-dialog.ts, agent-dock.ts, styles/shell.css)

Key list. `ui/i18n/keys.ts` is the English strings the tables translate, one per row. It was collected by walking the running interface (Home, every menu and submenu, Preferences, the Studies panel, the agent dock) and reading every visible text, `title`, `aria-label` and `placeholder`, in three runs that became parts a (rows 0 to 548), b (549 to 1060) and c (1061 to 1572), each sorted on its own. A table row is addressed by its position, so the list is append-only: a new string goes at the end, an unused one stays, nothing is reordered. Strings past row 1572 need a part d in `setup/i18n.py` and in `LOADERS`.

Tables. `ui/i18n/tables/[code].[part].ts` is `const T: Record<number, string>` keyed by row. `rows()` joins a language's three parts with the key list into the English-keyed table `t()` already read, so nothing that calls `t()` changed. Each part is its own chunk, loaded only when that language is chosen. es-MX and fr-CA hold only the rows that differ from es and fr; `LANG_PARENT` sends the rest to the parent. The tables were written by a model, not by people; `python3 setup/i18n.py check` proves their form (every row present, placeholders the same as the English, no em dash), not their wording.

Switching. `setLanguage` loads the tables, sets `lang` and `dir`, runs the listeners, then walks the page. Text that code wrote with `t()` in the old language has no English record in the walker, so it used to stay in the old language (German "Körper" in an Arabic toolbar). For the walk after a switch, `back` maps every string of the old language to its English key, and text or attributes found in it are translated again from that key. `back` is cleared after the walk.

System language. `languageAuto` (on by default) makes `loadPrefs` pick the first of `navigator.languages` that FormCAD has, by full tag then by its parts, with aliases for zh-Hant, zh-HK, pt, no, nn, sr, es-419 and es-US. Choosing a language in Preferences turns it off; Auto turns it back on.

Right-to-left. Arabic sets `dir="rtl"` on the root, so the grid, menus, dialogs and dock mirror. The stage, the command line, its popup and the terminal stay left-to-right: drawing coordinates, typed commands and shell output read left to right in every language. The agent dock's adapter passes its English through `t()` with `{app}`, `{noun}` and `{start}` filled first.

Measured (Chromium, CPU 4x, `lang_check`, system locale de-DE): Home loads in German with layout shift 0 and no English left among the key list's strings; Preferences switches to Arabic and back to English without a reload; Home, Preferences and all 14 top menus show none of the key list's strings in English while Arabic is on; no German is left after the switch; no console errors. Switching to or from Arabic moves the dock and the stage to the other side once; the browser counts that as a layout shift of 0.89 because the move lands after its 500 ms input window. An Arabic system starts mirrored with layout shift 0, since the app waits for the tables before its first content paint. Not covered: about 1700 strings a static scan finds in other panels and every message the engine writes stay English.

## LK1 v0.22.0 the look: own accent, layer tokens, in-place updates, movable and resizable panel groups, segmented bar, card rows, declared properties (index.html, styles/, ui/themes.ts, ui/dock.ts, ui/panels/pref-rows.ts, ui/panels/layer-manager.ts, graph/node-view.ts, graph/canvas.ts)

The reference is formvis 2.8.1 at ca3b435, read and run side by side in Chrome. The owner's design skill and its audit scripts were not used, at his word, so there are no audit numbers here; parity is by reading and by looking.

Sheet order. `dock/dock.css` and `agent-dock.css` load before `scrollbars.css`, as formvis loads its dock sheets, so the scrollbar rules win over the dock's.

Accent. `#9a7bd8` is the hue formportal's `design/app-hues.json` and formai.studio's tokens give formCAD; the default was formvis's `#f97316`. Three places hold the default and must agree: `tokens.css`, the boot script in `index.html` and `DEFAULT_ACCENT` in `themes.ts`. A stored choice carries an `appearance` number; it is 4 now. A stored 3 or 2 whose accent is one of the two old defaults (`OLD_DEFAULT_ACCENTS`: `#aba0d3`, `#f97316`) reads as the new default, in both the boot script and `readChoice`; any other stored accent is the person's and is kept. A person who had picked exactly `#f97316` on purpose cannot be told apart from one who never chose and gets the new default once; Preferences still offers any colour. The fallbacks beside `--accent-color` in the canvas theme and the 3D layers follow, as does the stopped-window page in the shell. `--brand-orange` is a named colour and stays.

Layer tokens. `--z-under`, `--z-local-2`, `--z-local-4`, `--z-local-5` with formvis's values. After this, the formvis token names formCAD lacks are 29, all of them the image editor's own (`--cv-ants-a`, `--handle-image`, `--node-opacity` and the like); none is shell vocabulary.

In place. `NodeView.buildPorts` kept a key of port names and, when it changed, rebuilt every row. It keeps `rowEls` and calls `setCell` per cell, which replaces a cell's children only when that cell's port name changed; `forget` drops map entries of ports that left. `ensureWidget` clears the body only if it has a child. The layer manager built its header and its menu with `innerHTML` in the constructor; they are made once as nodes. Its layer state `<select>` was emptied and refilled when the states changed; `patchList` keeps the options by key. Ending a rename with Enter or Escape focuses `.lm-rows` (now `tabindex="-1"`) before the input is removed, where focus used to fall to `body`.

Panel groups. formvis's `PanelGroup` moves tabs between groups; formCAD's dock has one panel per group, so what was taken is what applies: the grip, the drop line and the splitter. `bindMove` starts after 6 px on the grip, shows the one `.cv-drop-line` (made once, last child of the column, moved by `transform`) at the slot `slotAt` finds, and on release `moveBefore` writes the new order and `place` moves that one group and its strip button. `rank` is the saved index, or 10000 plus the panel's `order` for a panel the saved order has never seen, so new panels land after arranged ones. `justMoved` swallows the click that ends a drag, so the group does not fold. Each group ends in a `.cv-dock-split`: a drag sets `--group-h` and `is-sized` (flex-basis, the body scrolls), arrow keys step 16 px, a double click clears it. Keys: `formCAD.dockOrder`, `formCAD.dockHeights`; `resetLayout` clears both. Neither is offered while the column is collapsed to icons or in the fly-out.

Segmented bar. `.cv-seg` with formvis's rule; `segRow` in `pref-rows.ts` is a radiogroup of buttons with roving tabindex and arrow keys. Used for Save new drawings as and Orientation. Units of new drawings keeps `radioRow`: its two labels are too long for a bar.

Card rows. `.lp-row` and `.pt-row` take formvis's layer row look (hairline border, 8 px corners, raised surface) at 28 px.

Not taken, with the reason. The stage dot grid: formCAD's drafting stage is covered edge to edge by the canvas host, whose pre-paint line grid matches what the canvas then draws, so a dot grid there would be either invisible or a flash; the graph stage already has the dot grid. Document tabs already had formvis's rounded top corners and the pop-up 4 px number slider (`.cv-numpop-track`) was already here. Preferences already is the family's floating panel with its rail, wire and port, the splash is the family's 360 by 200 window and Home has the family's layout; the owner asked for these and they were checked against formvis in the browser, not rebuilt.

Layout shift found and removed. With a fresh engine and 4x CPU throttle, opening a demo from Home showed two shifts. The new-tab button was laid out under Home and moved when the first tab arrived: it is `visibility: hidden` while `body.cv-home-open` and the strip has no tab. The graph grid set `inset: -g` on every zoom change: its inset is a fixed 50 px, the largest spacing (`GRID` 20 times `Z_MAX` 2.5), and only `transform` and `background-size` change.

Declared properties. Forty custom properties were read in a sheet and declared in none (script sets them on single elements). Each reading sheet has a `:root` block at its top: the fallback value where every use agrees, `initial` where uses differ or have none (`--gx-*`, `--p15-*`, `--c`, `--h`, `--lm-pop-w`). `initial` on a custom property is the guaranteed-invalid value, so `var()` behaves exactly as before.

Left as found: `public/splash.html` holds an older icon inside an HTML comment, as formvis's does.

Seen in Chrome on Linux, 4x CPU throttle, fresh engine per run: layout shift 0 at first paint in the studio and light themes and opening the drafting, part and graph demos; fresh profile and old-default profile open violet, a chosen green stays; group drag, splitter and reload as described; graph node and layer renames keep their nodes. No console errors. Not seen: the desktop window, macOS, Windows, the other 27 themes.

## WK1 v0.21.0 where the page finds the session key, and dock module 2.2.1 (io/api.ts, ui/status.ts, render/net.ts, dock/)

`token()` in `io/api.ts` used to read only `<meta name="formcad-token">`, which the engine wrote into every page it served. It now looks in three places, in order: `window.__FORMCAD_TOKEN`, which the desktop shell sets before any page script runs and which is deleted as soon as it is read; the meta tag, which the engine writes for the first page load only when it was started for a browser, and which Vite's dev server still writes from the session file; and `sessionStorage` under `formcad-token`, where a key that came by meta tag is kept so a reload of the same tab still works after the engine has stopped handing it out. `sessionStorage` dies with the tab and is not shared between tabs, which is the point. The key the shell gave is never stored: the shell gives it again on every load. Every module that sends `X-FormCAD-Token` already calls `token()`; `render.html` adopts its own token from the address and is untouched.

A page with no key gets 401 on every route and showed "Engine offline" with the note that tells the person to start the engine, which would have been wrong. The status item's note now says the engine gave its key to the first page, when the page holds no key (`KEY_NOTE`). The text of the item itself is unchanged, so nothing moves.

`EnvFile.md5` is `sha256`, following the engine's listing. Nothing in the interface read the field.

`dock/` is formvis's folder at ca3b435, module 2.2.1, copied with `cp` over 2.2.0 and not edited: `CONTRACT.md` and `strings.ts` differ. `agent-dock.ts` needed no change.

Seen in Chrome on Linux at 4x CPU throttle, against an engine serving the built page: the first session connects and still connects after a reload with no meta tag in the reloaded page; a second, separate session gets no key, shows "Engine offline" with the new note, and logs the 401 answers it should; layout shift 0 in both. Not seen: the page in the desktop window.

## AD1, v0.20.0 the agent dock: the family's shared dock module 2.2.0 (dock/, agent-dock.ts, io/terminal-api.ts, styles/agent-dock.css, index.html, main.ts, ui/menu-spec.ts)

`frontend/src/dock/` is formvis's folder at 9480a07, copied with `cp` and never edited here: 16 files, every hash equal to its `MANIFEST.json` (`./formCAD agents check` fails on a changed, missing or extra file).

Names. formCAD already says "dock" for its right-hand panel column (`ui/dock.ts`, `styles/dock.css`, `registerDockPanel`, `dockWidth`, `formCAD.dockCollapsed`, the command `toggle-dock` "Side Dock"). None of that changed. The new feature is the "agent dock" in formCAD's own files: `agent-dock.ts`, `styles/agent-dock.css`, the commands `agent-dock`, `agent-dock-terminal`, `agent-dock-claude`, the storage key `formCAD.agentDock`, the grid variables `--cv-agent-h` and `--cv-agent-w`. The module's own names (`ft-dock*`, `data-ft-dock*`, `--dock-*`, `--ft-dock-size`) clash with nothing in formCAD; its `.is-on` is scoped under `.ft-dock`.

Adapter (`agent-dock.ts`). Tabs: shell, Claude Code, Codex, Cursor, Antigravity (`DockAdapter<'antigravity'>`). No Chat (formCAD has no chat pane, and the module's Chat needs an engine side that was not ported), no Activity (no feed), no consent or stored choice (formCAD gates outside agents by token and trust class). Errors by status code: 0, 502, 503, 504 unreachable; 401, 403 refused; 424 not installed; 409 busy; a bare 404 or 405 old engine. Classes map to `cv-tt-btn`, `cv-btn`, `cv-btn cv-btn-primary`, `cv-input`, `cv-note`. Theme changes come from `nm:ui-settings-changed`.

Layout. The dock root is mounted once, at shell mount and before the reveal, as a child of `.cv-app` before the status bar. `.cv-app` gains a row (`--cv-agent-h`) between the main area and the status bar and a column (`--cv-agent-w`), both 0 px until `data-ft-dock="open"`, so opening, closing and resizing only change two grid tracks. Chrome-hidden mode hides the dock with the rest of the chrome. Tokens: `--dock-*` map onto formCAD's surfaces, lines, text, accent, danger, spacing, radius and font tokens in `styles/agent-dock.css`, linked after every other sheet; the module's `dock.css` is linked last.

The home. `.cv-home` is fixed over the window; while the agent dock is open the home ends at the dock's edge (bottom or right) and the status bar under a bottom dock stays visible, so the dock can be used with the home open. Closed, the home is as before.

Menu: Window, Agent Dock (after Menu Bar), checked while open. The chord is the module's own, Ctrl+J (Cmd+J), which was free; it is not also bound in the command registry, so a rebinding in Preferences cannot disagree with it.

Checked in headless Chrome against the built interface served by the engine, CPU throttled 4 times: Ctrl+J opened the dock at 280 px with the home showing; a terminal tab opened and `echo ui-$((40+2))-ok` printed `ui-42-ok`; the head showed new, Claude Code, Antigravity (found by a stand-in), more, restart, side, hide; More listed Codex, Cursor and Antigravity; Ctrl+J closed it. A MutationObserver on `.cv-app`'s children saw no node added or removed in open and close, the other children were the same nodes, and `.cv-main`'s children saw 0 mutations. Console: no errors. `tsc` with the module's strict flags passes on `dock/`, `agent-dock.ts` and `io/terminal-api.ts`. Not checked: the right-hand side, light themes, macOS and Windows webviews.

## SM28, v0.19.6 the Studies panel can install the mesher (p13/study-panel.ts, p13/sim-store.ts)

The mesher worker is published (formai-binaries, `mesher-6.2.2608`) and the engine could always install it, but nothing in the window asked it to: the Studies panel only said "The mesher is not installed". A row with one button, Install mesher, now sits under that note.

The row and its button are made once when the panel mounts, with `hidden` set, and `paintParts` only flips `hidden` and patches the note's text: shown when the engine says the mesher is not available and no install is running, hidden otherwise. While an install runs the note shows the engine's own message with the percentage and loses its error colour. `sim.installMesher()` posts to `/api/docs/{id}/sim/mesher/install`, then reads `/sim/status` once a second until `installing` is false, emitting after each read; it stops if the active document changes. Nothing is rebuilt.

The note keeps its reserved `min-height`; the button row adds height only in the not-installed state, which is the state the panel opens in on a machine without the mesher, so nothing shifts later except when the install finishes and the row goes away.

Checked in headless Chrome against a live engine and the public release, without CPU or network throttling: before the click the note reads "The mesher is not installed: No mesher is installed." and the row is shown; during the download the note reads "Downloading the mesher. 23%" and the row is hidden; afterwards the note reads "Mesher 6.2.2608". The note and the row were the same two nodes throughout, no sibling was added or removed, and the console stayed empty. Not checked under 4x CPU and slow network: the change is one `hidden` flag and one text node, with nothing that loads late. Not seen on macOS or Windows.

Known and left: the not-installed sentence says it twice ("The mesher is not installed: No mesher is installed."), because the panel's prefix and the engine's message say the same thing.

## E27, v0.19.0 the tool rail and the panel column take formvis's measurements, and the column collapses to a strip (styles/shell.css, styles/dock.css, styles/tokens.css, ui/dock.ts, ui/tool-rail.ts, ui/prefs.ts)

The rail was grouped like formvis in 0.18.0 but not sized or drawn like it, and the right column had none of formvis's chrome. Both were measured from computed styles with formvis 2.3.6 and formCAD running side by side at 1440 by 900.

Rail. 52 px wide (was 44; `--cv-rail-w`), formvis's accent-tinted gradient over the rail surface, no gap between tools. A tool is 34 by 28 with radius 7 and a 1.75 stroke icon (was 36 by 32, radius 8, 1.6). The active tool is 32 wide with radius 8, the soft accent fill, the accent line and a faint top highlight (`--rail-active-highlight`, the one token added). A tool with variants carries a 4 px dot in its corner where it had a triangle. The flyout is a glass card: padding 6, radius 12, 34 px rows, 14 px labels, 24 px key caps, opening 4 px beside the button and level with it. The flyout's title row stays; it is formCAD's own. The 2 px focus outline stays, although formvis draws none on tools: it is an accessibility state.

Column. 288 px by default (was 300; `--cv-panel-w`, the `dockWidth` preference default and the grip's double-click). Group heads are 40 px, the panel name sits in formvis's tab chip, the fold chevron is a 22 px round button, body padding is 6/10/8, and the hairlines use formvis's line colours. New: the column collapses to a 46 px strip of 34 px icon buttons (a button on the first group head collapses it, a button on top of the strip expands it); a strip button opens its panel in a 288 px glass flyout beside the strip. The panel's own node is moved into the flyout and back, never rebuilt, so its state and its scroll survive. The choice is stored in `formCAD.dockCollapsed`. Asking for a panel from a menu expands the column first.

Known and not solved here: the column holds every panel group of every workspace, 49 of them, one under another, so the strip lists 49 icons and scrolls. formvis's column holds about nine. The fix is to show a panel group only in the workspaces it belongs to, which needs a workspace-to-panel table that does not exist yet; it is the next step, and a decision for the owner on which panels each workspace shows.

Not ported: formvis's dragging and merging of groups and the extra buttons on its group heads.

Measured with the processor slowed 4 times: no panel rebuilt in any path, 49 groups before and after each; layout shift 0.00007 on editor load; opening a rail flyout and picking a tool moves only the command line prompt (0.0015, as before); folding a group and collapsing the column move what the click asks to move. Looked at in Studio Dark, AMOLED Black and Light. Design-language audit: 0 FAIL, 67 WARN, as before.

## H26, v0.19.0 the home is a port of formdeck's home, not an approximation of it (ui/home.ts, styles/home.css, ui/shell-part1.ts)

The home written in 0.17.0 took formdeck's layout by eye. On the owner's Mac it did not look like formdeck: a 320 px side panel against formdeck's 232, flat boxes, four fixed columns of wide tiles, section links pushed to the far right, a dashed empty box, and the status bar still showing under it. This entry is the port, measured against formdeck running beside it.

Side panel. 232 px by default; a 6 px strip on its edge resizes it between 180 and 420 px and collapses it below 120; a 14 by 56 px tab on the edge hides and shows it, and when it is hidden the tab sits alone on the window's left edge and the content re-centres, as in formdeck. Width and hidden state are stored (`formCAD.homeNav`, `formCAD.homeNavHidden`, under the prefix Reset Settings clears) and applied before the home is mounted. Items, the active item, count badges, section titles, the separator and the pinned foot carry formdeck's measurements and states on formCAD's tokens.

Content. Padding 32/40/56; the hero has formdeck's dashed line, faint accent glow, raised icon tile, mono format tags and 36 px actions; "See all" and the notes sit beside each section title. One card class, `cv-card`, for demos, templates, recent files, projects and outputs, in grids that fill the width from 208 px columns. Templates have category chips (Drawing, Model, Graph) and a search box, on Start and on the Templates page, kept in step; filtering hides cards in place. Recent holds its place with a skeleton card that becomes a same-size "No drawings yet" card, so nothing jumps. The narrow tab row appears below 720 px (it was 1100).

Window. While the home is open, `body.cv-home-open` hides the status bar and the home reaches the bottom of the window. The bar keeps its box and is only made invisible, so the editor underneath does not move when the home opens or closes. The title bar stays: it carries the window controls and the drag area.

Left out because formCAD has no data for them: formdeck's trash, the per-card menu (pin, hide, delete with undo), its agents group, its template preview. formdeck's two head buttons touch; formCAD keeps its 8 px gap.

formdeck has no minirail: no rail class anywhere but its preferences dialog. The nearest thing on its home is the hide and show tab, which is ported.

Measured with the processor slowed 4 times: layout shift 0 on a cold load, a hard reload, switching between the five sections, and opening the home over a drawing and going back; 0.00003 on opening a demo, from the editor; no node added or removed when the panel collapses. Collapsing or expanding the panel moves the content (0.306 when the click comes from a script), which is the re-centring formdeck does and the direct answer to the click. Looked at in Studio Dark, AMOLED Black and Light, at 1440, 1920, 900 and 700 px wide.

## M25, v0.19.0 the menu bar has 13 menus, not 28 (ui/menu-spec.ts)

The owner's first look at the Mac build: the native menu bar ran off both sides of the screen, with most titles cut to two letters ("Mo...", "Di...", "Pa..."). `buildMenus` returned 28 top-level menus, one per command section, which is a list of the engine's modules and not a menu bar.

It now returns 13: File, Edit, View, Insert, Format, Draw, Modify, Annotate, Model, Engineer, Tools, Window, Help. The first seven and the last three are unchanged. Three new menus hold the other 18 as submenus under their old names, so nothing a user knew is renamed, only moved one level down:

- Annotate: Dimension, Drawing.
- Model: Sketch, Parametric; Part, Solid, Assembly; Curve, Surface, Form, Mesh; Graph. "Solid" is the old Model menu (direct solid modelling), renamed only because its parent now carries that word.
- Engineer: Simulate, Generate; Manufacture, Produce; Routing, Electronics.

Rules kept: every section function is untouched and still calls `section(name, ...)`, so each engine command keeps its group for the command palette and the shortcut list; the new menus only wrap them in `S(label, ...items)`. Checked by bundling the file as it was and as it is and comparing: 28 against 13 top-level menus, the same 646 leaf items, the same 412 engine commands with the same groups, the same deepest nesting. `NativeMenus` and the in-window `MenuBar` read the list generically, so neither changed; with 13 entries the in-window bar no longer needs its "More" overflow at ordinary widths.

Not done, on purpose: hiding menus by workspace. It would make the bar shorter still in Drafting, but a command that vanishes when the workspace changes is harder to find than one that is one level down.

## R24, v0.18.0 the display pull follows the active document (canvas/renderer.ts)

Found while chasing the open defect below; it is a real fault of its own and not that defect's cause. `Renderer.pull` read the document id once, before its loop. When the active document changed while a display request for the earlier one was still waiting on a slow engine, `setDocument` could only queue a second pass; the loop then saw that the id no longer matched, stopped, and dropped the queued pass. Nothing was fetched for the new document and its pending fit never ran, until some later engine event started a pull. A failed request dropped a queued pass the same way.

The loop now reads the active document at the start of every pass and, when the document changed during a request, goes on to the queued pass for the new one. A failed request goes on when the document changed or a pass is queued and stops otherwise. No delay, no second fit and no extra request in the ordinary case; `setDocument`, `fitNow` and the per-document view are untouched, so a tab keeps the view the user left it with. The outer catch stays, so an error while applying a payload is swallowed as before.

Evidence: in headless Chrome with every engine request held for two seconds, a switch forced during a request in flight left the store empty before the change and showed the fitted plan after it. A plain click on a demo card did not hit the fault in that setup with requests held and the processor slowed 12 times.

OPEN, not fixed in 0.18.0: in the packaged Linux build of 0.17.0 and of 0.18.0, run on a virtual display with software rendering, a click on the 2D drafting card opens "Studio plan" with the grid and the axes only. The drawing appears on the first wheel step or zoom extents. What is known: the engine log shows one `GET /api/docs/<id>/display` answered 200 right after the open; the grid is already drawn at the fitted view (eight wheel steps back from the later picture give the same origin), so the store holds the drawing and the fit ran; moving the pointer, which repaints only the top layer, does not bring the drawing; a build with this entry's change and a build that also repainted all layers when the home closed (tried, then taken out) both still show it. Not reproduced in headless Chrome against the dev server, nor against the packaged engine's own interface with WebGL switched off. So the scene layer is not painted, or not presented, on the first frames after the data arrives in WebKitGTK there; whether a real Linux desktop or macOS shows it is not known. Next step: run the package with the web inspector on (`WEBKIT_INSPECTOR_SERVER`) and read `Renderer.runFrame`, `Store.work` and the painter on the first frames.

## A23, v0.18.0 the family design-language audit (styles/tokens.css, styles/p14b.css, styles/u3.css, styles/properties.css, eleven 3D layer files)

The family audit (`audit_design_lang.py` of the formai design-language pack, run on `frontend/`) went from 17 FAIL and 71 WARN to 0 FAIL and 67 WARN.

The 17 failures were one block: `styles/p14b.css` opened with a `:root` rule declaring the ECAD colours (`--ec-wire`, `--ec-fcu`, `--ec-board` and the rest) as raw hex outside the token sheet. They are the app's own media colours, so they keep their values and their names and now sit in the canvas block of `styles/tokens.css`, where the audit accepts them; `p14b/view2d.ts` reads them from `html` as before. Two stray literals went with them: the layer colour swatch's fallback `#fff` in `u3.css` is `--canvas-paper`, and `properties.css` read `--accent-hover`, a name declared nowhere, with `--accent-color-hover` as its fallback; it reads `--accent-color-hover` directly.

The 67 warnings that remain are all of one kind and are not defects: custom properties a component sets on its own element from code to carry a number or a per-instance value into its rule (`--p` for a progress fraction, `--pct`, `--dt-cols`, `--p11-rows`, `--gx-colour` for a node's own colour, `--u2-wf`, `--rn-cube-top`, `--vp1` and the like). The audit sees them read in a sheet and not declared in the token sheet; they are not tokens and must not be declared there.

Eleven files outside the canvas folders read a token with `getPropertyValue` and handed the text to three.js or a 2D canvas: the simulation and toolpath layers (`p12`), the mold layer (`p15`), the analysis scene (`an1`), the PMI and form layers (`p10`), the joint and comment layers and the plot (`p11`), the flat-pattern layer (`sheet`) and the result layer (`p13`). They worked because those tokens are plain hex today and would have broken the day one became a `color-mix`. All go through `tokenHex`, `tokenCss` or `tokenHexCss` of `canvas/ink.ts` now, with the same token names, fallbacks and scope elements. The comment markup written into an exported SVG gets a hex string so the file stands alone. One behaviour note: `p13/result-layer.ts` used to leave its colour alone when a token was missing and now applies the fallback, which is the colour the material was built with.

The pack's parity inventory script (`parity_inventory.py`) could not be run: it stops with a regular-expression error in its own pattern table on Python 3.12 and 3.13.

## T22, v0.18.0 AMOLED Black and the oled flag (ui/themes.ts, index.html, styles/tokens.css)

A 29th profile, id `amoled`, label AMOLED Black: the true-black theme formtxt added in 0.33.0, with the same values. `--bg-primary`, `--bg-secondary`, `--bg-node` and `--canvas-bg` are `#000000`, so on an OLED screen those pixels are off and panels are told apart by `--border-color` `#262626` and `--border-light` `#3a3a3a` alone. `--bg-tertiary` stays `#141414` because fields, menus and selected rows use it as their only fill. Text is `#ededed`, `#a6a6a6` and `#858585` (17.9, 8.6 and 5.7 to 1 on black), off-white to limit halation. High Contrast is not this theme: its panels are `#0a0a0a` and `#161616` and its borders are bright.

The profile is in both tables that hold the profiles: `THEMES` in `ui/themes.ts` and the pre-paint `PROFILES` in `index.html`, so a reload paints black on the first frame; a theme in one table and not the other paints Studio Dark first and then switches. In formCAD a `PROFILES` row has eleven columns: the ten of `NAMES` (the tenth is `--grid-color`) and then `--bg-node`. The swatch grid and the Dark theme list in Preferences are built from `THEMES` and needed no change.

`oled: true` on a profile makes `applyTheme` and the pre-paint script put `data-oled` on `html`; `applyTheme` takes it off for every other theme. CSS hangs the true-black exceptions on the attribute, not on the theme id, so another OLED profile needs only the flag. One block in `styles/tokens.css`, `:root[data-oled]`, holds them all:
- `--bg-hover` and `--border-soft` go from white at 6% and 8% to 10% and 12%. Over black the old values gave 1.10 and 1.14 to 1 against the surface where Studio Dark gets 1.17 and 1.24 from the same tokens.
- `--surface-1` is `--bg-primary`. Its mix of the window colour and `--bg-tertiary` came out `#090909`, lit pixels across every panel body.
- `--line-0` is `--border-color`. It is the window colour mixed toward black, which on black is black, so every hairline between the tab strip, the rail, the dock and the canvas vanished.
- `--canvas-bg-model` is `#000000` and the grid alphas go from 7% and 16% to 10% and 22%. The model-space canvas is `#212830` for every dark theme and does not come from the profile.

Not done: the desktop window's own background before the page paints is the shell's fixed `10, 10, 10` (`src-tauri/src/main.rs`), and the splash is the same for every theme.

## C21, v0.18.0 drawing surfaces resolve tokens through one probe (canvas/ink.ts new, canvas/media.ts new, canvas/*, view3d/*, render/*, p14b/*, p12/layer-preview.ts and the 3D layers)

The console showed `THREE.Color: Unknown color color-mix(...)` on every document. `p12/layer-preview.ts` read `--lp-bridge` and `--lp-gap` (which are `--accent-ink` and `--accent-color-hover`, both `color-mix`) with `getPropertyValue` and handed the raw expression to three.js, which cannot parse it, so the colour silently became something else. The same raw read was in the ECAD 2D views (`--ec-bg`, `--ec-paper`, `--ec-grid` straight into `fillStyle`), the 3D tooltip ink, the analysis and board layers, and `view3d/kit.ts`, which read `--canvas-selection`, a token defined nowhere, so the 3D selection highlight was grey.

`canvas/ink.ts` is now the one place a token becomes a colour: a hidden probe span per scope, created once, gets `color: var(--token)`, the browser computes it, and `parseCss` reads the `rgb()` or `color(srgb ...)` result. Results are cached per scope and token and the cache is dropped on a theme change. `tokenRgba`, `tokenCss`, `tokenHex` (for `setHex`) and `tokenHexCss` are the ways in. `--canvas-selection` is now declared in `tokens.css` as `#4a8fff`, the blue both canvases already fell back to.

`onThemeChange(cb)` in the same file is the one theme signal: it listens to `nm:ui-settings-changed` in the capture phase (so the cache is cleared before anyone reads), to `formcad:prefs-changed`, and to a MutationObserver on the `html` and `body` attributes, and notifies only when that signature changed. Subscribers repaint in the same frame; before, the 2D canvas and the 3D viewport refreshed one animation frame late, the ECAD board layer never refreshed, and the ECAD 2D views had an observer that missed the body class. Nothing is rebuilt on a theme change: colours are re-read and surfaces marked dirty.

The 2D grid takes its colour from `--text-primary` and its alpha from `--canvas-grid` and `--canvas-grid-major`: pixel-identical in Studio Dark (major grid 47, 54, 61 before and after) and visible on true black. The layout sheet's surround is the background colour under AMOLED. The app's own drawing colours (grips, snap and tooltip notes, constraint marks, view-cube ink, lights, the default body, render materials, ECAD fallbacks) are one named table, `MEDIA` in `canvas/media.ts`; axis, ACI, copper, silk and material colours stay where they were. ACI 7 already flips against the background through the `contrast` uniform.

Left: `graph/ops.ts` group swatches read a raw property and keep only six-digit hex; those values are stored as group data, not drawn from the theme.

Verified in headless Chrome against a running engine: the drafting, part and graph demos in Studio Dark, AMOLED Black and Light; background pixels 33, 40, 48, then exactly 0, 0, 0, then 223, 227, 232 on all three; the first animation frame after a live switch already in the new colours, also under 4x CPU throttling. Not verified: the render preview's live look, and the ECAD views on screen (their resolved values were read in the page).

## S20, v0.18.0 grouped tools on the rail (ui/tool-rail.ts new, ui/draw-rail.ts, styles/shell.css)

The rail was one flat column of 87 tool buttons. It now follows formvis's rail: 16 named groups in four clusters separated by dashes. Draw: Lines, Shapes, Circles and Arcs, Curves, Points. Modify: Transform, Trim and Corners, Edit Objects. Annotate: Hatch and Regions, Text and Tables, Leaders and Marks, Dimensions. 3D: Freeform Curves, Surfaces, Solid Edit and Check, Sheet Metal. Every tool keeps its command id, and a tool missing from the group map lands in an automatic More Tools group, so a later addition to the rail cannot disappear.

A group is one button showing its current tool, with a corner mark when it holds more. A click runs the face tool; press and hold (350 ms) or a right click opens the flyout; from the keyboard ArrowRight, the context-menu key or Shift+F10 opens it with focus inside, arrows, Home and End move, Enter or Space picks, Escape or ArrowLeft returns focus to the button. The pick becomes the group's face and is remembered per group in localStorage `formCAD.railFaces`; a rail tool started from the command line, a shortcut or a menu also becomes its group's face, as in formvis. The group of the running command is lit with the existing active style; the sheet-metal tools report no running command and never light.

Zero flash: each button holds every icon of its group, built once, and a face change toggles `hidden`; each flyout is built once in `#overlay-root`, fixed, glass, in the menu z band, so opening one moves nothing. The rail is the same in every workspace because nothing in the code varies it; per-workspace sets would be a separate decision. It fits a 757 px page without scrolling (content about 594 px).

## S19, v0.18.0 the empty row under the tabs is gone (app.ts, ui/panels/array-bar.ts, ui/shell-part1.ts, ui/menu-spec.ts, styles/shell.css, styles/titlebar.css, styles/tokens.css)

`.cv-options` was a 36 px grid row between the document tabs and the canvas. The only thing that ever mounted in it was the array bar, shown while an array is edited, so it was an empty band nearly always. The row is out of the `.cv-main` grid (rows are tabs, stage, command line) and the canvas starts under the tabs. The element now sits inside `.cv-stage` as an overlay strip on the stage's top edge: glass tokens, the chrome z band, hidden until a child is visible (`ArrayBar` sets `hidden` on the host; later content must do the same). The canvas host's rectangle is identical with the bar hidden and shown (x 44, y 74, 1096 by 533 in a 1440 by 900 headless window), in dark, light and under 4x CPU throttling.

Removed with it: the Window > Tool Bar command (`win-toolbar`), its `options` view flag, the `is-options-hidden` rules and `--cv-options-h`. A toggle for a strip that shows itself only when it has something to show means nothing. An old `formCAD.view` value that still holds `options` is ignored.

## H18, v0.17.0 home in the family layout, with Templates, open drawings and Demos (ui/home.ts, ui/home-files.ts, ui/demos.ts new, styles/home.css, public/demos/)

The home follows formdeck's home (0.39.0): brand line with formCAD's own mark and "formCAD by nodemode.ai" (marked `translate="no"`), a view switcher, and a Start page ordered greeting, hero, Recent, Demos, New from template. Templates is now a view of its own listing every entry of `TEMPLATES`; Projects and Outputs stay because they are existing features. An Open drawings group in the side nav lists the open documents, patched in place by document id (`patchList`), and a click switches to that document and closes the home; it stands where formdeck lists its open decks.

Left out, on purpose. Trash: the engine has no deleted-files concept (the only "trash" in the engine is a kernel cache list in `part/rebuild.py`), and a view with nothing behind it would be fake. formdeck's resizable side panel, its Agents section, template preview dialog, pin and hide on recent cards and template category filters: deck-specific, without engine support here, or pointless for eight templates.

Demos. `ui/demos.ts` holds the three cards (`drafting`, `part`, `graph`) and `openDemo(id)`, which posts to `/api/demos/{id}/open` through `call` in `io/api.ts`. The engine answers with the document summary of a fresh untitled copy; the home then runs `docs.refresh()` and `docs.switchTo(id)`, because `DocStore.upsert` is private. That costs one extra `GET /api/docs`; a public `adopt(doc)` on the store would save it and was not added in this change. A card is busy while its request runs and a failure is a toast. A graph document opens on the plain canvas, where the demo would show only its baked outline, so after the `graph` demo opens the home runs the `gr-open` command once (when the editor is not already open). Pictures are `public/demos/<id>.webp`, 640 by 400; each picture box is reserved at `aspect-ratio: 16 / 10` on a token background and an image that fails to load hides itself, so a late or missing picture never moves the layout.

Zero flash. The home is still built once; views switch with `hidden` and an active class; lists are patched by key. The compact Recent list reserves 140 px while it loads and its empty state is a dashed box of the same height, so the section does not jump when the list arrives empty.

Verified: `npx tsc --noEmit -p .` clean; screenshots in headless Chrome at 1440 by 900 and 1440 by 1400 against a running engine. Not verified: clicks through the views, and nothing under CPU or network throttling.

## S17, v0.17.0 splash and startup against formvis 2.3.5 (public/splash.html, src-tauri/src/main.rs, src-tauri/src/window_state.rs, backend/formcad_engine.py)

The shell was compared step by step with formvis 2.3.5. Already equal: the reveal module (`reveal.rs` is the same code), the hidden transparent 360 by 200 splash, the engine port handshake, the queue for `.fcad` and `.dxf` files that arrive before the page is ready, the exit gate (`exit-requested`, `confirm_exit`) and the engine stop (SIGTERM, 1.5 s, then kill). The page registers its exit listener before it marks itself ready, so a quit never waits on a page that is not listening.

Brought over. The splash bar carries the family's four-stop gradient (`#3A7BFF`, `#9A5CFF`, `#FF4F7A`, `#FFAE2B`) in place of the two-stop one; formCAD's icon and name stay. A web view that dies is reloaded once; a second death within two minutes replaces it with a plain page offering Restart FormCAD or Quit (`window_state::on_renderer_stopped`, `crash_loop`, `shell_choice`). Its links use the shell's own `formcad-shell` scheme, caught by the main window's `on_navigation` hook and never loaded; `renderer_choice` opens the exit gate, then restarts (stopping the engine first) or exits. Once that page is up the close button exits at once, since a dead page cannot answer a quit request. The shell passes its process id as `FORMCAD_SHELL_PID` and `watch_parent` in `formcad_engine.py` watches that id (POSIX only, as before), so the server exits when the shell is gone even if the frozen launcher was force-killed.

Not wired on Linux: formvis watches the renderer there through WebKitGTK's `web-process-terminated`, which needs `webkit2gtk` as a direct dependency. formCAD does not have it and none was added; the recovery page is macOS only (Tauri's `on_web_content_process_terminate`). Windows has no such hook in formvis either.

Left out, because they are not startup or formCAD has nothing behind them: the updater, the native renderer, display profile and desktop-integration modules, agent and MCP launch modes, launch runs (`--command`, `--action`, `--script`), fonts, `--no-skin` and interface zoom. formvis also chains every open onto one promise so live opens and waiting files never interleave; formCAD still starts one loop per batch.

Verified: `cargo check --release` and a full `tauri build` on Linux; `npx tsc --noEmit -p .`. The macOS-only code is not compiled on Linux, and the reveal and the recovery page have not been run on a desktop.

## F16, request storm and stale generative outcomes (ui/panel-gate.ts new, p15/kit.ts and the six p15 specs, p13/sim-store.ts, p14a/gen-store.ts, p14a/route-store.ts, p12/cam-store.ts, p12/additive-panel.ts, p12/nest-panel.ts, p10/plastic-panel.ts, p10/pmi-panel.ts, p10/mesh-panel.ts, part/config-ui.ts, part/refgeo-ui.ts, part/store.ts, draw/store.ts, ui/panels/model-tol-rows.ts)

Every workspace panel refreshed on every document event. `gate(panels, kinds, wake)` now allows a fetch only when the document kind is served and one of the panel hosts (`[data-panel]`) intersects the viewport (one shared IntersectionObserver); otherwise it marks stale and the observer or a document switch wakes it, so reveal still loads. Kinds: model panels part, assembly, surface, form; weld and mold part only; cost and design check part and assembly; inspection also drawing; part and draw stores skip ecad. Unknown kind (no document) is allowed so the stores keep their own empty handling. Measured requests per edit (Chromium, 1500 px): ecad board 87 to 106 before, 33 after (about 13 are the electronics store itself); part-core 65 to 83 before, 35 after; first load 160 to 102 (part). Left: macro and script watch, vault, render and cam machine fetches still run on every event. Stale outcomes: sim fetchAll now drops an answer whose document is no longer active, switchDoc bumps the sequence, `recordsDoc` tells gen which document its study records belong to, and loadOutcomes refuses to ask for another document's study; three bracket and frame switches produced one outcomes request, status 200.

## I17, drive-through fixes for v0.14.0 and v0.15.0 panels (p15/weld-panel.ts, p15/toolbox-panel.ts, p15/inspect-panel.ts, p14a/gen-store.ts, ui/menu.ts, styles/titlebar.css, styles/p15.css)

Found by driving the panels in Chromium. (1) Weld member form: `paintSizes` compared the select value `sh:flat_bar` with the bare shape name, so every size field stayed hidden and no member with a shape profile could be added; it now strips the prefix and runs once after load. (2) Toolbox CSV import sent unit `in`, the engine takes `inch`; the option value is now `inch` (before, the unit was refused or not scaled). (3) Generative store reset itself on every document store change, which dropped the running job, the progress bar and the cancel button as soon as the document revision moved; it now resets only when the active document id changes. (4) Menu bar overflow: 28 menus do not fit under 1500 px, everything after Simulate (Produce, Tools, Window, Help) was clipped by `overflow: hidden`. `MenuBar` now measures the buttons on resize (ResizeObserver, no DOM rebuild, only `hidden` toggles), shows a trailing "More" button when they do not fit and fills it with the hidden menus as sub menus; keyboard arrows skip hidden buttons and a mnemonic for a hidden menu opens it under "More". The title bar grid column for the menus is `minmax(0, 1fr)` outside native menus so the menu bar width does not depend on its own content. (5) Table empty note is a fixed one line height (was two lines when wrapped, a 0.0009 layout shift when the first row arrived). (6) MBD camera list puts `iso` first so a new view is not made from the back by default. Not changed: hiding the original body after a generative Apply (the engine has no body visibility toggle or command; it would be a new feature), and stale generative study requests after switching documents (sim records of the old document remain until the first refresh, a harmless 400 in the console).

## U17b, v0.14.0 Electronics workspace (p14b/*, styles/p14b.css, io/events.ts, ui/icons.ts, ui/menu-spec.ts, main.ts, index.html)

Own 2D surface, not the drawing canvas. The drawing canvas is an entity renderer tied to the drawing store, so schematic and board use one `View2d` (a single 2D canvas per editor, pan and zoom by matrix, one requestAnimationFrame repaint, no DOM per item). Zero flash follows from there: nothing is created or removed when the design changes, only repainted. Colours come from `--ec-*` tokens in p14b.css (copper, silk, wire) read once per theme change.

Stage and 3D. `EcadStage` mounts one overlay over the stage (class `is-ecad`) like the graph editor; the 3D board tab turns the viewport on (`v3-toggle`), reduces the overlay to its head bar and shows `BoardLayer`, which parses the worker `.mesh` bytes (header 96 bytes, positions, normals, indices) for the board and the component compound. Leaving the tab turns 3D off again only if the tab turned it on.

Store. `ec` fetches summary, scene, ERC, netlist, board, zone fills and ratsnest together and commits them only when scene and summary agree on the revision (a refresh that straddled an edit once showed 24 parts and 23 components); the link status loads apart so a slow link read cannot hold the board back. DRC is run on demand (markers go stale when the revision moves, the panel says so). The autorouter is one POST with `pcbjob` events for the bar and Cancel.

Known and left: every other panel still refreshes about 50 routes per document event on an ecad document (costing, inspection, weld and so on), which makes the first load and each edit take seconds under load; the link routes open the enclosure as a second document and the interface jumps to it, so the store switches back to the board; panel paths are typed text fields; schematic text has no rotation; no arcs.

## U18, v0.15.0 Weldment, mold, toolbox, inspection, cost, DFM, design check and sustainability panels (p15/*, styles/p15.css, ui/icons.ts, ui/menu-spec.ts, main.ts, index.html)

Six dock panels built from one small kit (`p15/kit.ts`): `dockPanel` fetches only while the panel is unfolded and on `doc` events (debounced, one request chain at a time), tables are fixed-height keyed lists patched in place (`table`), forms are built once and fields hidden or relabelled (weld size fields, rule fields, generator sizes). No new event type: engine state is read on `doc` events. The weldment panel edits the `weld_frame` feature through the part routes (whole `members`, `gussets`, `end_caps`, `junctions` lists are replaced per edit, sketch profiles are sent as `refs.profiles`); the drawing table uses the WELDCUTTABLE command at 0, 0. Mold draft colours are one `MoldLayer` with three face-patch meshes (engine face index plus one is the viewport face id), cleared when the scene rebuilds. Toolbox insert reuses `asm.componentOfBody` and `vp.onPick` for the hole and seat picks; faces are sent as id minus one. Menu "Produce" holds the six panels and the colours toggle.

## U17a, v0.14.0 generative design, harness, pipes and electrical schematic panels (p14a/*, styles/p14a.css, p13/sim-store.ts, ui/icons.ts, ui/menu-spec.ts, main.ts, index.html)

Four dock panels, built once, lists and tables patched in place (`entityList` over `patchList`, `dataTable` keeps a pool of row and cell nodes and only hides extras, fixed heights). Generative studies are FE1 study records with `type: generative`, edited through `sim.update` (debounced options write), run and read through `/gen`; the job is the GenStore's own (events `topojob` with `kind: generative`, plus a 700 ms poll); one edit in `p13/sim-store.ts` `onEvent` makes the simulation store ignore `kind: generative` events so a generative run never shows as a simulation job. The outcome explorer is a fixed-height card list (144 x 108 thumbnail reserved, source set only when it changes), sortable by mass, safety factor or method; showing an outcome feeds the engine's display payload (von Mises per vertex) into the shared p13 `ResultLayer`. Apply uses `genapply` (mesh, or solid with the unite option). Harness, pipes and schematic panels read through a `Feed` (only while the panel is unfolded) and post to the RT1 and RT2 routes; the 3D routes (bundle paths, flagged segments in the danger colour, node points, pipe straights and arcs) are one `RouteLayer` of three preallocated line buffers and a point buffer, drawn with draw ranges. Formboard preview is one SVG with a fixed pool of 40 lines and 40 labelled dots. Wire, device and node lists show the engine's flags (single-source bundle rules and bend radius status) verbatim. Decisions: new generative study takes the first body in the view when none is selected; regions are boxes, cylinders, spheres or the selected body; library material add creates the study material; schematic pins are chosen from selects fed by the device's pins; pipe route points are typed one per line (x y z, or @component x y z). Known: the outcome mesh is drawn inside the original block, which is not hidden; no formboard drag editing; cables are made as N sequential pins; no compare with a harness document; pipes have no per-vertex radius editor.

## U16, v0.13.0 Simulation workspace (p13/*, styles/p13.css, io/events.ts, ui/icons.ts, ui/menu-spec.ts, main.ts, index.html)

One `ResultLayer` owns the result mesh, a wire mesh, the mesh-display lines and the probe pins for the life of the viewport. Field, ramp and range changes patch the position, `disp` and colour attributes (geometry rebuilt only when the vertex or index count changes); deformation scale, on or off, and animation are one shader uniform (`uAmp`) added to `MeshLambertMaterial` by `onBeforeCompile` (`transformed += disp * uAmp`), so animation costs no buffer upload. Values are coloured on the CPU from the engine ramp stops, in raw SI; legend and limits convert with `display_factor`. Records are generic: the study type list, option forms and field names come from the engine overview; load, fixture, contact and control forms are built once per kind and type and hidden or shown, and the edit host has a reserved height. Edits are debounced PUTs; forms are reloaded only when the record JSON changes. Topology and shape studies run through `/topo` (job, cancel, result, display) and their `topojob` events; the mesher button is off for them. Probes raycast the undeformed result mesh and POST the point. Contact add uses the picked faces for side A and all faces for side B until the user edits it (the engine refuses an empty selector). Library material add sends only `{library, name}` and lets the engine fill cited values.

## I13, v0.12.0 integration of the Manufacture workspace (p12/{sim-panel,sim-layer,cam-panel,tool-panel,nest-panel,lathe-panel,register}.ts, styles/p12.css, ui/menu-spec.ts)

Simulation player wired to the mounted routes: snapshots are x-major (`top[i * ny + j]`), the stock mesh is patched in place per snapshot, the pose route has no tip at snapshot 0 (the tool stays hidden), the tool and holder come from the pose answer and are rebuilt only when the operation changes. Machine model view: table disc and head cylinder in the WCS group, patched by matrix on each step, with the A, C, X, Y, Z solved by `POST /cam/machines/{id}/solve` shown as one text line; a toggle hides them. Changing the stock kind sent a box with size 0 and was refused: the panel fills box and cylinder sizes from the model bounds. `Use in this document` sent `id`; the engine wants `library_id`. The process form got a name and a kerf helper, the nest report shows a time budget notice. New panel `camturn` (Turning, probing and mill-turn): profile check, thread pass depths, probing cycle forms built once per cycle from the engine defaults, mill-turn machine record with mode lines, check and export, and the setup mode assignment (machine and turn or mill per setup). Nothing is rebuilt on events: lists use `patchList`, selects use `fillSelect`, forms are built once.

## U15, v0.12.0 Manufacture workspace (p12/*, styles/p12.css, io/events.ts, ui/icons.ts, ui/menu-spec.ts, main.ts, index.html)

Panels are built once; op parameter forms are built once per operation kind from the engine registry and hidden or shown, lists and fixed-height boxes reserve space, so no step shifted layout. Toolpaths and the layer preview never rebuild on playback: `setDrawRange` on `LineSegments`, instance count and in-place matrix writes on the solid `InstancedMesh` (windowed to 120000 beads). Layer pack counts are element counts (vertices, segments), not scalars. The resolved WCS comes from op `state.summary.wcs` (one engine edit in `cam/gen.py`) because setups store the unresolved origin. Process records have no name in the engine view. Simulation player and machine view were written to the CAM2 spec and not driven (routes not mounted). Nest cut-path arcs draw as chords.

## I12 integration, v0.11.0 (p11/motion-panel.ts, p11/vault-store.ts, p11/vault-panel.ts, p11/joint-panel.ts, render/live.ts, render/panel.ts, render/net.ts, render/store.ts, render/scene.ts, view3d/viewport.ts, styles/render.css, styles/an1.css, styles/p10.css, ui/menu-spec.ts, render.html)

Pattern instances broke the motion panel lists. `asm.tree` lists every pattern instance, and instances of one pattern share a component id, so the "parts that may fall" list and the pair selects of the motion panel were fed duplicate keys. `patchList` keys nodes by `data-key`, so the extra nodes were never matched, never removed and were moved on every paint: with an assembly that has a pattern open in another tab, every joint event removed and re-added 12 options and 6 rows (852 nodes on a dynamics cancel, layout shift 0.057). The panel now lists first instances only (`!n.index`, the same test `asm.ts` uses for world matrices). After the change the same 27 step run shows 0 removed and 0 added except where a row is really added or deleted, and the dynamics steps shift below 3e-4.

Job bars widened the dock. `.xw-job` is a one column grid with an automatic track, so the nowrap phase text ("dynamics · 23 % · t 91.8 s · 45900 steps") set the track to its own width: during a dynamics run the section grew from 275 to 282 px against a 275 px container, the whole dock content moved by up to 7 px on every progress event (total layout shift 0.0012 per run and cancel, sources already detached when the observer reported them). The track is now `minmax(0, 1fr)` in `p10.css` (this also covers the mesh, plastic and wall map job bars). A run and a cancel now report 0.

Vault panel race. A refresh that was in flight when the document selection changed could write the old document's version list into the new document and then ask for the new document's comments with the old version (two 404s in the console). `history` and `side` now compare the document id before and after the request and drop a stale answer.

View cube under render mode. The cube is drawn inside the viewport's own GL canvas, which the render canvas covers. While a sample is shown the viewport now draws only the cube (`Viewport3D.setCubeOnly`, `renderer.clear()` in place of the scene render) and the render canvas is clipped round the cube square with a `clip-path` whose offsets are custom properties set once from `cubeRect()`; while the render canvas is hidden (camera moving, scene rebuilding) the raster scene is back as before. Checked with a path traced scene: the cube shows 269 colours in its square, a click on it turns the camera.

Appearance form. A section "New appearance" (name, colour, metallic, roughness) posts to `POST /api/render/library` through `renderStore.addAppearance`, then selects the new row in the picker. The form adds a user row only; editing and deleting user rows stays on the routes. The picker's option list is still rebuilt when the library count changes (one select, not visible while closed).

Smaller. Decal images are applied only when they are a png, jpeg or webp data address (the engine blanks others on read as well). The shot list badges have a minimum width (a duration edit moved the badge, 1.9e-5). The turntable preview button has a minimum width (its label change moved its neighbour, 5.4e-5). The render page links the token sheet and uses tokens for its two colours. Four arrow characters in vault and joint panel texts are words now. "Pin to Vault (typed)" is in the Assembly menu so the typed `vaultpin` flow is reachable from the menus (a panel form for it is not built).

## U14, v0.11.0 interface for Phases 28 and 29: joints, motion studies, dynamics, the vault (p11/*, styles/p11.css, io/events.ts, ui/icons.ts, ui/menu-spec.ts, u8/asm-panels.ts, main.ts, index.html)

Layout. Everything lives in `src/p11/` and registers from `p11/register.ts`: `joint-store.ts` (joints, links, studies, contact sets, dynamics settings, one refresh per document event), `joint-layer.ts` (view layer), `joint-panel.ts`, `motion-run.ts` (job, frames, playhead, playback), `motion-panel.ts`, `plot.ts`, `vault-store.ts`, `vault-graph.ts`, `vault-panel.ts`, `comment-layer.ts`, `kit.ts` (fold sections, report box, job bar, shared helpers). Three dock panels: Joints, Motion Study, Vault. The vault store only fetches while its panel is unfolded (`show` sets `active`); the joint store fetches for any assembly because the glyph layer needs it.

Joint symbols. One `LineSegments` per joint, built once per type and size (unit glyph per type: cube, ring with arrow, double arrow, ring and arrow, slot and ring, square and ring, three circles), drawn in the frame of side B; its matrix is set from the component world pose, so a pose preview (drive slider, study playback, apply) only moves matrices (`JointLayer.follow`) and never rebuilds geometry. Colour by state: free, at a limit, outside, suppressed, selected. The engine answers frames as `{o, z, x}` while the contract says `origin`; both are read.

Faces and edges. The viewport's face and edge ids are 1-based persistent ids and the engine wants an index, so a picked reference is sent as `id - 1`. The same off-by-one was in the U8 mate panel (`face: f.face`), which the engine refused with "The face index N is outside the body" for the last face; fixed there with one edit. Component datums (origin, planes, axes) are offered through a select because the engine takes `origin: "xy"`, not `true`.

Drive. A slider drag posts `drive` with `commit: false, report: true` and shows the returned poses; releasing posts `commit: true`; one release is one undo step (checked with the toolbar Undo and Redo). The slider range is the joint's limits, else -180 to 180 for an angle and value plus or minus 50 for a length, fixed per selection so the thumb does not jump.

Motion study. Tracks and keys are edited in a fixed five-row timeline (keys are buttons moved with `transform`, the playhead is a background gradient, so neither causes layout shift): double-click a lane adds a key at the pointer time with the joint's current value, drag moves it, the form below edits time, value and easing. Tracks name the joint by name (`M1`) as the engine stores it. A run is a job: the engine's `motion` events and a 250 ms poll feed one bar; frames are read in pages of 200 up to 2400; the playhead picks the nearest frame (the engine's `apply` also rounds to the nearest frame); Apply posts `jobs/{id}/apply` and is one undo step. The plot is one canvas, a click or drag on it moves the playhead, the stop time is a dashed line. A stop by a contact shows the pair and the gap in millimetres; a stop by a solve failure shows the engine message.

Dynamics. Same job bar and plot; the parts that may fall and the contact sets are check lists (state kept in the panel, not in the file). Cancel posts `jobs/{id}/cancel`; the report says "Cancelled after".

Vault. History is one SVG (keyed `path` and `circle` nodes patched in place) next to a keyed row list, both inside a 240 px scroll box; the lane gutter is a constant five lanes wide (a sixth lane overlays the fifth) because a gutter that follows the lane count moved the rows by 28 px when switching documents (shift 4e-4, now 0). Shift-click marks a second version for a compare. Merge: start from two branch selects, one card per conflict with Base, Ours and Theirs buttons (the chosen one is outlined), Take ours or theirs for all, Complete enabled only when nothing is unresolved, Abort. Check-in without a binding either makes a new vault document or, with the box ticked, adds to the selected one on the chosen branch (needed to put a branch file on a branch). Lifecycle, where-used and uses, audit, comments and replies are plain keyed lists. Comments pin to the selected body (`entity:<body id>`, the engine's entity handle), keep the camera, and may carry a freehand markup stored as an SVG; showing a comment selects the body, restores the camera and redraws the stored strokes (the SVG is parsed and only `path` data matching a strict pattern is drawn, never inserted). Numbered markers are drawn by `CommentLayer` at the body centre; no marker click, the panel list is the way in.

Flash. CPU 4x, 150 ms, 1.6 Mbit/s over 34 steps in the three panels: layout shift inside the panels 0 on every step but the draw-markup toggle (button label width, fixed with a minimum width after the run) and the resolve badge (same); lists have fixed heights (no min and max pair) because lists that grew pushed the section below (contact set add, 0.005). Switching between an assembly and a part tab shifts the whole dock (0.17, removed 114 nodes), which is the existing document-type switch, not these panels.

Known and left: comments are not shown in drawing views, only the 3D view; a moved comment anchor is not re-resolved across versions (engine side); vault pinning of components (`vaultpin`) has no interface; the checked-out file path is asked with the app's own path dialog.

## RN1, v0.11.0 render mode, material and environment pickers, decals, turntable, tiled final frames (render/*, render.html, styles/render.css, vite.config.ts, ui/icons.ts, ui/menu-spec.ts, main.ts, index.html, package.json, package-lock.json)

Own renderer, not the viewport's. The viewport keeps drawing the raster scene; render mode adds one canvas (`.rn-canvas`, created once, between the 3D canvas and the 2D overlay, `pointer-events: none`) with its own `WebGLRenderer` and the path tracer. Orbit, pick and the engine selection are untouched. The canvas is only toggled by the `is-ready` class: the camera moving, or the scene changing, hides it (the raster view shows) and it returns after the first sample. The view cube is drawn inside the viewport's own GL canvas, so it is covered while render mode is on. Measured at CPU 4x, 150 ms, 1.6 Mbit/s: layout shift 0.

One library, one material. `materials.ts` turns an appearance row into a `MeshPhysicalMaterial` (glTF names: metalness, roughness, ior, transmission, thickness, clearcoat, sheen, emissive). The raster pass and the path tracer share the same objects. Materials are shared by a key of their values so identical appearances are one material for the tracer (it dedupes by identity). Thickness and attenuation distance are stored in millimetres and divided by the document's millimetres per unit.

Scene builder. `RenderScene` makes one plain mesh per body from the viewport's parsed `BodyData` (assemblies are already flattened by the engine: each instance is its own body in world coordinates, which the tracer needs because it does not take instanced geometry). A group per body carries the pose so exploded steps and joint drives (AN1) move a body without touching its geometry; the tracer rebuilds its BVH when a pose signature changes. Decals use three's `DecalGeometry` on the body mesh, lifted 0.4 percent of the decal depth along the normal so the tracer does not see coplanar triangles; image decals wait for their image to decode before the tracer reads textures. The floor is one plane 40 radii wide just under the lowest point.

Environment. `HDRLoader` parses the Radiance file into a half-float equirect texture; the world is Z up and the file is Y up, so the environment rotation is Euler(90 degrees, 0, yaw, order ZYX), which applies the quarter turn first and the typed yaw about the world Z second. A resolution that is not on disk is downloaded through the engine on first use.

Tiling and sync. `tiles` is per side: 4 means 16 scissor tiles per sample. After every tile the code reads one pixel of the float target: without it the command queue ran ahead of the GPU process, the timings were meaningless and the final `toBlob` waited for all of it. The image is made in bands when it has more than 8.5 million pixels or when its height passes the driver's limit (`MAX_TEXTURE_SIZE`, `MAX_RENDERBUFFER_SIZE`): each band is a full path trace with `setViewOffset`, copied into a 2D canvas. 4K is one band. The smoothing option runs the package's `DenoiseMaterial` (a spatial filter, not a learned denoiser) on the float target at display time.

Final frames. Three ways with one code path (`FrameRenderer`): this page, a headless browser started by the engine, or a hidden desktop window (Tauri `WebviewWindow` with `visible: false`, loading `/render.html`). The hidden window was written against the API and not run here: it needs `core:webview:allow-create-webview-window` and `core:window:allow-create`, which I added to `src-tauri/capabilities/default.json`; the hidden page only talks to the engine over HTTP with its run token, so it needs no window entry of its own. The dialog creates a job record first, so progress, cancel and the result report are the same for all three.

Known and left. Preview resolution is a fraction of the viewport (quarter, half, full). The view cube is covered while rendering. Several bodies sharing a decal key match the first body found. No colour picker for new appearances yet (the routes exist). Light theme not re-checked (tokens only).

## AN1, v0.11.0 storyboards, illustration styles and video (an1/*, styles/an1.css, ui/icons.ts, main.ts, index.html, package.json, package-lock.json)

Own scene. The storyboard never touches the live viewport: `an1/scene.ts` builds a second three scene from the viewport's body views (geometry and line geometry shared, own meshes, line objects, hull meshes and materials), poses it from the engine matrices (delta against the component world matrix, as `asm.showPoses` does) and renders it with its own `WebGLRenderer`. That gave exact output size for LineMaterial widths and the outline hull, no restore step after an export, and a preview that equals the file. Two renderers exist: the preview (a canvas inside the viewport host, absolutely positioned, hidden until used, `object-fit: contain`, so showing it moves nothing) and an export renderer created and disposed per export. The scene rebuilds only when the model revision or the set of body ids changes.

Styles (`StyleId`): shaded (lit, no lines), outline (lit with ink edges and the inverted-hull silhouette), white fill with lines (unlit paper fill, ink edges, hull), flat colour with lines (unlit part colour, ink edges, hull), lines with dashed hidden edges (paper fill writing depth, ink edges, and a second line object per body with `GreaterDepth`, dashed, soft ink). Ink, paper and background come from `--v3d-edge-ink` and `--canvas-paper`. Edges are the kernel's B-rep edge segments already in the scene, not mesh-derived; silhouettes use the hull, not a per-frame silhouette extraction. Vector output of the line passes is not built (drawing pipeline territory).

Video. `an1/video.ts` uses Mediabunny's `CanvasSource` (WebCodecs under it) into `Mp4OutputFormat` (fast start in memory) or `WebMOutputFormat` with a `BufferTarget`; Mediabunny files are used unedited from `node_modules` (MPL-2.0, NOTICE row). Encoder choice: avc in MP4 if `getFirstEncodableVideoCodec` says yes for the size and rate, else vp9, av1, vp8 in WebM, else a refusal that lists what was tried (no silent fallback, no ffmpeg). Frames are fetched from the engine in chunks of 120, drawn, added with `preserveDrawingBuffer`, and the bytes go to `PUT storyboards/{name}/video`. Export is cancellable between frames (AbortController).

Frame sources. `viewport` is the scene above. `raster` and `path` call RN1's `FrameRenderer` (`render/capture.ts`, dynamic import so the render stack loads only for these) with the delta poses and the stored camera, draw the result into the export canvas and encode that. The viewport styles do not apply to those two; the preview always shows the viewport scene, so for them it shows pose and camera, not materials.

Panel (`an1-board`, order 34): fixed-height lists, selects filled with `patchList` (an empty initial option list; a static first option is never touched by `patchList`), a play and stop button with both icons present and one hidden, fields skip updates while focused. Timeline is a row of shot blocks sized by frame count plus a playhead range input; it does not drag-resize shots or show key diamonds.

## F10, v0.10.0 audit fixes (p10/interchange.ts, styles/p10.css)

Finding 6, Run checks shift. The findings list had `min-height: 90px; max-height: 220px`, so 57 rows pushed the wall map section by 130 px. It is now a fixed `height: 220px` (scrolls inside); measured at 4x CPU, 150 ms, 1.6 Mbit/s: shift 6.8e-5 (the job bar text), 2 removed, 57 added inside the list, against 0.0078 before.

Export dialog unit. `exportWithOptions` reads INSUNITS from `/api/sysvars` and passes the matching unit (inch, foot, mm, cm, m) to the dialog; the unit select now offers the same six units as the import dialog.

## I11 integration, v0.10.0 (p10/interchange.ts, p10/register.ts, p10/form-panel.ts, p10/plastic-panel.ts, styles/p10.css, ui/doc-store.ts, ui/output/output-api.ts)

File, Open of 3D files. `docStore.openPath` asks `openHooks.ask` (set in `p10/register.ts`, no import cycle with `interchange.ts`) before a foreign file opens; `openOptions` inspects the file without a document, shows the same import dialog (document unit reads "New document", no unit choice because a new document takes the file's unit, a unit choice for STL, OBJ and PLY) and the answer goes to `/interchange/open` as `options`. Cancel opens nothing. The duplicate "carries no unit" line is dropped when the dialog already explains it.

Export dialog. Choosing AP242 ticks the PMI box (it stayed empty, so an AP242 export silently carried no notes); the notes block has a fixed height of six lines and scrolls (a wrapped AP242 note grew the dialog by 12 px, shift 0.0012).

Form panel. The six primitive field sets are built once and shown or hidden by shape (they were swapped with `replaceChildren`, 8 nodes removed per shape change); the field area reserves six rows (shape change shifted the sections below, 0.0024).

Plastic panel. Job bars for the checks and the wall map (commands `plasticcheck`, `plasticwall`, Cancel goes to `meshes/cancel`).

Known and left: the wall map reveals the Surface Analysis dock group, which pushes the Plastic group down (shift 0.013, the existing Z1 behaviour); the job bar phase text changes width on each phase (shift below 1e-4).

## U13, v0.10.0 interface for Phases 25 to 27 (p10/*, styles/p10.css, ui/output/register.ts, ui/file-dialogs.ts, ui/icons.ts, ui/menu-spec.ts, part/kinds.ts, io/events.ts, graph/*, graphx/*, main.ts, index.html)

Layout. Everything new lives in `src/p10/` and registers from `p10/register.ts`: `kit.ts` (command runner, report box with a fixed row count, job bar, foldable `section`), `interchange.ts` (import options, export options and report dialogs), `pmi-panel.ts` and `pmi-layer.ts`, `form-store.ts`, `form-layer.ts` and `form-panel.ts`, `mesh-panel.ts`, `plastic-panel.ts`. Panels reuse the `u8/ui.ts` controls and `u8-*` classes; only what they lack is in `styles/p10.css` (prefix `xw-`, tokens only). Sections fold (state in `formCAD.p10.folds`), because one long panel was 2,500 px tall.

Interchange. `importCommand` and `exportCommand` in `ui/output/register.ts` call `importWithOptions` and `exportWithOptions` first; they return false for any extension they do not own, so DXF, DWG, SVG, 3DM, STL and OBJ keep the old path. The import dialog is filled from `POST /interchange/inspect` (with the document id, which the engine needs to answer the document unit and the mismatch) before it opens, so no row appears or hides after it is visible. Unitless formats (STL, OBJ, PLY) ask for the unit, default the remembered one per project name and then the document unit, and show the engine's size hint as a note; nothing is rescaled without the choice. The export dialog follows the option names the engine lists (`schema`, `unit`, `pmi`, `bodies`, `binary`, `linear`, `angular`); PMI export always ends in a report dialog (written, dropped, read, not recovered), other formats only when there are warnings. Open (File > Open) of a 3D file is not routed through the dialog: the engine route takes no options.

PMI. The panel holds a list, a form and the last write and read reports. Features come from the 3D selection (a FaceRef or EdgeRef number is the persistent id the engine wants); tolerance frames take several. `PmiLayer` draws the engine display list: lines and arrowheads as three `LineSegments` groups by state (ok, lost, unsupported, from tokens), text drawn on the overlay at `text_at`. It rebuilds geometry only when a signature of the list changes.

Form. `form-store.ts` is the only state: cage record, mode (vertex, edge, face), tool, selection indices, soft selection weights from `/subd/{h}/soft`. Edge and face selection are read from the viewport selection (pid minus one); setting the mode also sets the pick filter. Vertices have no viewport pick kind, so `FormLayer` picks the nearest projected cage vertex within 10 px. The gizmo is the gumball's maths on the selection centroid in world axes with only the parts of the active tool. A drag previews by moving a local copy of the cage wire and points (soft weights applied, symmetry images not previewed); on release one command (`subdmove`, `subdrotate`, `subdscale` with `soft` and `symmetry`) is sent, so one drag is one undo step and the smooth surface updates then. Soft radius defaults to 0.75 of the largest extent until the user types one. Entering the Form workspace turns editing on and reveals the panel; leaving turns it off.

Mesh and plastic. Mesh tools run the MW1 commands with the ticked meshes and show the step lists; the job bar reads `meshjob` events and its Cancel posts `/meshes/cancel`. Interactive caps are read from `/meshes/limits`; a mesh over the interactive cap for conversion is refused before the request. Plastic features are the generic schema driven feature editor (icons and `pl-*` commands in `part/kinds.ts`); the panel edits the rule over `PUT /plastic/rule` (a tooltip on each value shows the cited source) and runs the checks report and the wall thickness map through the existing analysis display.

v0.9.0 leftovers. Run Headless has a Document field (none or any open document, default the active one) sent as `document`. Editor reopening prefers the remembered graph by document id, then by file path, then the first graph that has nodes. Loop End already used the engine level `remark`; the node showed the warning icon for every message, so a node whose messages are all `remark` now shows a calm info icon (`has-note`) and keeps the warning icon only for warning and error. Loop Begin and Loop End get a widget with scope, and Loop End also max passes (writes the input's persistent value) and collect.

Flash (CPU 4x, 150 ms, 1.6 Mbit/s): layout shift 0 for every Form, PMI, plastic, mesh and dialog step measured; one 1.7e-5 shift on typing into a plastic rule input (the inner text of the input, no node added or removed). Nodes removed inside panels: one (the deleted PMI row).

## I10, v0.9.0 audit fixes (graph/ops.ts, graph/popups.ts, graph/canvas.ts)

Finding 11. `GROUP_COLOURS` (six raw hex values) became `groupColours()` in `graph/ops.ts`, which reads six colour tokens (`--accent-color`, `--ok`, `--canvas-axis-z`, `--sm-bend-up`, `--warn`, `--danger`) from the root with `getComputedStyle` and keeps the ones that resolve to `#rrggbb`. The group menu swatches and `groupSelection` use it. A group's colour is still stored in the file as the resolved hex, so a graph keeps its colours when the theme changes; the swatches are read once when the menu is built. The token set drops the violet and pink of the old list. Typecheck and build pass; not re-driven in Chromium.

## I9 integration, v0.9.0 (view3d/viewport.ts, sheet/draw-flat.ts, graphx/preview-layer.ts, graphx/optimizer.ts, graphx/bake-dialog.ts, graph/canvas.ts, styles/graph.css)

Flat pattern picks: the picker's body list and snap list are empty while `bodiesHidden`, so face, edge and snap picks no longer land on the folded bodies behind the flat (scan of 80 points over the flat: no hit; the same scan with the flat off hits a face).

Flat drawing view: `POST /drawviews` takes `flat`, so the PATCH fallback in `flatViewTool` never ran (the created view already reports `flat`); removed with its `dv` import.

Preview colour: a graph preview body whose scene colour is not the default body colour gets a material tinted with it (one material per colour, cloned from the accent fill, kept in `tints`); selection still uses the hot material. The facade preview shows the blue of its attribute node.

Optimizer fitness list: outputs of kind `any` (the expression node) are offered when the node state shows one numeric item; before, only `number` and `integer` kinds were listed and the facade fitness could not be chosen in the panel.

Bake default: with nothing selected the dialog ticks only nodes whose geometry is not wired onward (the facade gave 167 objects from 7 nodes, which baked every intermediate shape; now 1 node). A selection still wins, and all rows are used when every node feeds another.

Wire box select: a marquee also selects every wire with both ends inside it. The count `.gx-stat` min width is 7 spaces of 32 px so the status text no longer changes the box width (layout shift 7e-5 and 1.5e-4 gone, 0 now).

## Graph editor canvas, Phase 23, v0.9.0 (graph/*, styles/graph.css, io/events.ts, ui/menu-spec.ts, main.ts, index.html)

Rendering: nodes are DOM, wires are one SVG path per wire, both inside one world element moved by a single transform (pan and zoom write one style value per frame; the dot grid is a separate element moved by transform). DOM nodes keep text, widgets (U12 mounts real inputs) and hit testing native; SVG gives per-wire classes for item, list and tree styles; Canvas 2D was rejected because widgets and focus would need a second DOM layer. Port and wire positions are computed from the model (fixed row heights), never measured, so no layout reads happen on edits. Nodes are positioned with left and top and use `content-visibility: auto`, port dots sit inside the node box (paint containment clips outside it). `will-change: transform` on the world was removed: with 500 nodes it made layerization cost about 25 ms per frame against about 4 ms without.

Patching: records are immutable; the canvas keeps a node view per id and re-patches only views whose record object changed, wires whose endpoints changed, and states whose object changed. A node's class is written once per change (one DOM mutation). Measured: slider change on a 4 node graph under CPU 4x and 150 ms, 1.6 Mbit/s: 0 child nodes added or removed, 1 attribute mutation (the Divide node leaving its warning), layout shift 0.00008 for the whole session including opening the graph.

Engine contract: every edit is a whole-definition PUT (`live` coalesces to one undo step); undo and redo arrive as a `graph` event with reason `definition` and the canvas diffs and patches. A solve never blanks nodes at once: stale marks and busy marks appear only after 250 ms. Cycle and kind checks run in the interface for feedback; the engine stays the authority and a refused PUT reloads the definition.

Pan frames with 500 nodes and 1000 wires (headless software raster, machine load about 10): pan 32 ms average, zoom 21 ms, single node drag 45 ms (long tasks remain on drag, layerization of the paint artifact); at CPU 4x pan 175 ms. Idle floor is 16.7 ms. Known gap: drag at this size is not 60 fps; per-node chunk count (clips from text overflow) is the next thing to cut.

## Sheet metal interface, Phase 22, v0.9.0 (sheet/*, styles/sheet.css, part/fields.ts, part/feature-editor.ts, part/kinds.ts, draw/palette.ts, draw/runtime.ts, view3d/viewport.ts, ui/draw-rail.ts, ui/menu-spec.ts, ui/icons.ts, styles/tokens.css, styles/part.css, main.ts, index.html)

Feature panels stay schema driven. The nine sheet metal types come from the registry (group `sheetmetal`) and open through the existing `FeatureEditor`; `part/kinds.ts` only adds their icons and `sm-*` commands (rail group, Part > Sheet Metal submenu). What the generic panel could not say is added in `part/fields.ts`: an enum whose default is null gets a first option "From the sheet metal rule" and reads back null (the per-bend overrides of jog, sketched bend and flanges); `showWhen` hides K, allowance, deduction, table, backup K, width, offsets, hem gap and teardrop angle by the method or mode chosen, and the relief ratio and depth when the type is none; readable words for the enum values. `sheet/bend-field.ts` replaces the raw JSON box of bend relief (`bends`) and corner relief (`corners`) with a checkbox list and a pair list over the engine bend records (rows patched in place). The panel footer was hidden under the gumball bar at 900 px height (the bar never moved); `.pp` now ends 38 px higher.

Flat pattern. `sheet/store.ts` reads `GET /sheetmetal/flat`, `/flat/props` and `/bends` on doc events (debounced) and writes `PUT /flat`; it never computes geometry. `FlatLayer` is a ViewLayer built once: a fill mesh, an outline and two dashed bend line objects (up and down colours from the tokens `--sm-bend-up`, `--sm-bend-down`, the blank tinted with the accent), geometries swapped only when a signature of the flat data changes, labels drawn on the overlay (direction, angle, radius). Toggling hides the body group through `Viewport3D.setBodiesHidden` (also dropped from the fit bounds), looks from +Z, fits, and refolding restores the saved camera; no container, canvas or toolbar node is created or removed. Measured under CPU 4x, 150 ms, 1.6 Mbit/s: toggle on, refold, cut list reveal and dialog open all give layout shift 0 and 0 nodes lost; the first open of a dialog or panel adds its rows inside the reserved box.

Rule editor. The rule lives on the root feature (`base_flange` or `convert_sheet`), so the dialog edits that feature's params through `part.edit` and the tree rebuilds. The live BA, BD, K, neutral radius and setback for 90 degrees are a display mirror of `bend.py` for the three closed forms (method table shows the per bend values the engine recorded, listed under the dialog). The mirror matches the engine to 1e-5 on the R20 channel (BA 6.09469, BD 3.90531). Fields for unused methods stay in place and dim, so nothing moves.

Bend tables. The editor reads and writes `/sheetmetal/tables`; shipped and built in tables are read only (Copy makes a document table); a table without a source text is not saved from the dialog (the engine allows it; R20 asks for a source per value).

Cut list is a dock panel (`sm-cutlist`) with the sheet facts and the bend rows; the flat DXF dialog offers the bending and cutting profiles, version and bend notes, then the normal path dialog, and posts `POST /sheetmetal/flat/export`. Flat views are a tile in the drawing view tools: the engine route `POST /drawviews` drops `flat` (the model has no such field), so the tool creates the base view and then PATCHes `changes.flat`. The 3D toolbar gets a separator and three buttons appended to `.pt-tools3d` (flat pattern, rule, cut list).

## Graph widgets, palette, bake, optimizer, preview, v0.9.0 (graphx/*, styles/graphx.css, ui/icons.ts, ui/settings-dialog.ts, main.ts, index.html)

Everything registers from `graphx/register.ts`, after `graph/register.ts`. It uses only the public surface of `graph/` (`registerNodeWidget`, `registerNodeIcons`, `graphBus`, `graphEditor` with its `store`), plus `graphEditor.store.apply/flush/ensureCatalogue/refreshList/open`, which the editor class already exposes. The head bar of the editor gets one button group inserted before `.gx-grow` and two side panels appended to `.gx-root`; no U11 file was edited.

Widgets. Each factory builds its DOM once in `host` and `update` only patches (value text, a `--gp-fill` custom property, hidden flags, text of a `pre`). Persistent data is `{type, tree: {"{0}": [...]}}` written through `ctx.edit`. The slider drag and the Enter or blur of the typed value are the only writers; a drag sends `live: true` until release and then one final write, so the document holds one undo step per drag (checked: one undo returns the slider and the display). Typing does not write per key, only on Enter or blur, so a run of live edits can never be left open. Min, max, step, decimals and whole numbers sit behind the gear in a Dialog (engine clamps and snaps; the widget applies the same rule so the thumb never waits for the solve). Widgets stop pointerdown, keydown and dblclick so the canvas does not drag or delete the node under them; wheel is stopped only inside `.is-scroll` areas. The panel decides between text editing and tree display by whether a wire reaches its input (`graphEditor.record()`), re-checked on wire events. The button writes true, waits for the engine `solved` event of this graph (4 s cap), writes false: two document edits per press, by design of the engine node.

Palette. One `aside` built once; sections and items go through `patchList` keyed by category and type id, rebuilt only when the catalogue id list changes (plugin enable or disable). Category icons are drawn in `ui/icons.ts` as `gc*` entries (no icon library); categories without an entry fall back to `graph`. Drag sets `application/x-formcad-node`; double click and Enter add at the view centre.

Preview. `GraphPreviewLayer` is a `ViewLayer` with its own group and one slot per preview body (mesh, line segments, points, each with preallocated attributes). A solve fetches `/preview` once (30 ms debounce, one in flight), parses with the existing scene parser and copies into the slot buffers; a buffer is replaced only when the new data exceeds its capacity (power of two). Checked under CPU 4x plus 150 ms network: the group and every slot keep their uuids across a 12 step slider drag, `created` stays 2 while `patched` grows. The parser drops body flags and the node of each body, so the layer reads the record table and the meta JSON itself (point flag, selected flag, `node`). Selection highlight swaps the three materials of a slot; it follows `graphBus` selection and the server selected flag. The viewport only draws in its 3D mode: closing the graph workspace enters 3D when the layer has geometry, and the first preview frames the camera once when the document has no bodies.

Optimizer. The panel posts `commit: false` and applies the best values itself by writing the slider `value` persistent data through `store.apply` (one undo step), so Apply best is an explicit user action. Progress comes from the `graph` events with reason `optimize` and a 400 ms poll of the job; the convergence chart is one SVG path, its `d` patched per update; the history of the job result replaces the live trace when the job ends.

Bake dialog lists nodes whose catalogue outputs have geometry kinds, with item counts from the solved state; layer is free text over a datalist of document layers, colour is by layer unless unchecked. Run headless takes the open graph (definition fetched from the engine) or a `.graph` path; import and export go through `pickPath`. Plugin node types are the catalogue entries whose id contains a slash, listed under the Plugins settings section.

Known and not mine: `.gx-stat` in the editor head changes width with its text and is the only layout shift measured (4e-5); the global select enhancer turns every `select` into a button plus overlay list, so widget selects keep their class on both.

## I8 round 2 (u8/asm-panels.ts, u8/analysis-panel.ts, styles/u8.css)

Text glyph icons (audit 23) are inline SVG from `ui/icons.ts`: the sub-assembly mark is a `chevronRight` in a fixed span that only toggles visibility (no layout change), and the reload, move earlier, move later and delete actions use `refresh`, `chevronUp`, `chevronDown` and `close` through `act('@name', ...)`; the ramp stop remove button uses `close`.

## I8 integration, turn 8, v0.8.0 (u8/analysis-colors.ts, u8/asm-panels.ts, view3d/viewport.ts, view3d/body-view.ts)

The painted-body material clips: `clipping: true` with the three clipping chunks in both shaders, and the viewport hands the live section planes to the paint material on every section change and every `setPaint` (`clipPaint`). `applySection` now also calls `invalidate`; before, the section only showed on the next unrelated redraw. Zebra stripes travel as the unit vector of the angle (cos, sin, two floats per vertex) and the fragment takes `atan`, so the plus and minus 180 degree wrap interpolates on the circle; the attribute is `vec2` for every analysis and `BodyView.setPaint` sets its item size from the array length (other modes still send one float, the second component reads zero). The conflict explainer threw `items is not iterable` for an engine refusal without `fixes` (the sub-assembly pick message); the list now defaults to empty. Driven in Chromium with real picks: Face level, Pick first on the base top, Pick second on a pin top, distance 70 added, a second distance 95 refused with the explainer and its two Remove buttons; a free component and the crank of the mechanism with its input mate removed dragged with the mouse and committed.

Reserved space (styles/u8.css, u8/analysis-panel.ts): the analysis Settings section takes `.u8-params` min-height 241px so switching modes (which hides and shows fields) shifts nothing below it; `.u8-stops` reserves 110px for the ramp stop rows and `.u8-list` 106px for the mate list, so a mate row or stop arriving moves nothing. Throttled (CPU 4x, 150 ms, 1.6 Mbit/s) layout shift after ready, analysis colours, view place and view update measure 0; the mate add measures 0 counted (the conflict explainer opening under a click is excluded as input-driven).

## Drawings from 3D, v0.8.0 (draw/*, styles/draw.css, canvas/interact/menu-extra.ts, canvas/interact/menus.ts, ui/layout-tabs.ts, ui/menu-spec.ts, ui/icons.ts, main.ts, index.html)

Everything registers from `draw/register.ts`. The engine owns every view, edge class, hatch, dimension link and glyph; the interface reads `/drawviews` (and `?cache=true` for picking), sends `/drawviews` writes or the programmatic `viewdim`, `gdtframe`, `gdtedit`, `datumsym`, `balloon`, `autoballoon`, `bomtable`, `bomupdate`, `centermarks`, `sectionhatch`, `finishmark`, `titleblock` forms, and draws no geometry of its own except tool feedback.

Tools. `ToolHost` catches pointer events on the canvas host in the capture phase while a tool is armed (left button only; move, wheel and middle button still reach the canvas, so panning keeps working) and keeps one window level key listener registered at module load so Escape, Enter and Backspace reach the tool before the canvas controller. A click is a press and release within 5 px; a longer move is a drag, so the detail circle and the break band work both as click, click and as press and drag. The feedback layer is one SVG plus one tag container created at mount; ghost shapes, the selection frame and the five handles are fixed nodes whose attributes are patched, view tags go through `patchList`. Option controls of each tool (section kind and flip, detail scale, break line and gap, dimension kind and direction, finish value) are created once and only hidden or shown, so the tool bar never rebuilds.

Placement. A base view is placed with its centre at the click (the engine centres a view on its `position` because `origin` is the model centre). Projected views are made by dragging from the selected view past its edge: the side is taken from the drop point, mapped to `rel` by the sheet's projection angle (first angle swaps top with bottom and left with right, the same rule as `placement` in the engine) and the engine places the new view in its own arrangement. The move handle sends `position`; the engine applies the alignment constraint of a projected view. Section lines, detail circles, breaks and crop outlines are converted from sheet units to the parent's local millimetres with the one linear map `local = (paper - position) * unit_mm / scale` the DR1 record states; edge picks for auxiliary views and dimensions use the cached curves and DR2's edge ids (`p<pid>` or `<class>.<index>`).

Out of date. A view with `state.status` stale shows an amber badge on its tag and an update button on its list row; error views show a red badge with the engine message. `auto` views rebuild in the engine and only their geometry changes.

Annotation. Editors are Dialogs built once on first use (the glyph list is fetched once, options built once). The frame editor shows a plain text preview of the compartments, never a symbol, and the wording is "geometric tolerance frame"; nothing claims a standard. The annotation settings and document properties dialogs are thin forms over the DR2 routes. Weld symbols are not offered (engine gap).

Shared edits: `ui/layout-tabs.ts` context menu gained two rows (Add Base View, Update Drawing Views) and waits for the layout switch before running the command; the canvas idle menu takes entries from `canvas/interact/menu-extra.ts` (one Drawing submenu while in a layout); the Drawing menu in `ui/menu-spec.ts` is rebuilt from `dw-*` commands.

## Gumball, surface analysis, mesh menu, assemblies, v0.8.0 (u8/*, styles/u8.css, view3d/viewport.ts, view3d/body-view.ts, ui/menu-spec.ts, ui/file-dialogs.ts, ui/icons.ts, main.ts)

All of it registers from `u8/register.ts`; the interface computes nothing and renders engine results.

Gumball. `u8/gumball.ts` is a ViewLayer drawn from `GET /gumball` (origin, axes, alignment). Capture-phase pointer handlers on `vp.host` pre-empt the orbit rig only when a handle is hit. A drag sends the engine preview matrix and the result is applied as a group pose on the selected BodyViews, then cleared after `view3d().refresh()`; a click without movement opens the typed value box. Ctrl-drag relocates, alignment is world, construction plane or object, all engine side.

Analysis colours. A per-body paint material replaces the shared per-colour material inside `BodyView.apply`, so painting never touches shared materials. Values come from the engine binary arrays (`application/vnd.formcad.analysis`); the ramp is a DataTexture and stripes sample by band index so zebra stays crisp. NaN becomes a sentinel and draws the engine undefined colour. Curvature combs and naked edges are engine polylines drawn on the overlay. Section clipping is not applied to painted bodies.

Assemblies. `u8/asm.ts` holds the tree, status, explode list and component world matrices, refreshed by a debounced poll on doc events. Pose previews (mate drive, component drag, explode) are group matrices set through `vp.setPoses` as a delta new * inverse(old world), so nothing is rebuilt while moving. The 409 refusal object `detail` is kept by `u8/net.ts` and rendered by the conflict explainer with one remove button per fix. All lists use `patchList`; rows are built once and patched.

Engine fix made here: `routers/interchange.py` `save_as` routed `.3dm`, `.stl`, `.obj` into the native save and refused them; they now write a copy through `files.write_any` (the document keeps its name and path), matching the file dialog.

Known gaps: engine snap candidates are display only apart from gumball relocate; drag of a fully constrained component returns no poses by design; mate picking has no preview.

## Integration fixes, v0.7.0 (part/register.ts, part/feature-editor.ts, part/api.ts, view3d/mount.ts, view3d/nurbs-ui.ts)

Cold boot 3D entry. Root cause of the intermittent late entry: the controller's idle `create()` could run before the document list arrived, the viewport constructor asked for a grid through `docOrFail`, which threw, and `create` latched `failed = 'No drawing is open'` for the session, so every later `enter` returned at once. The asks now reject (the grid already catches) instead of throwing, `docOrFail` is gone and nothing latches on a missing document. The retry U6 added is removed; auto entry runs from the tree change, from controller creation and once at registration, so it no longer depends on event order. Measured before: 3 failures in 8, 1 in 8, 3 in 8 cold boots; after: 0 in 28.

Bodies without features. A document whose tree has no features asks `GET /bodies` once and enters 3D when any body holds a solid (`summary.solids`); surface-only documents stay in 2D.

Early feature editing. Opening a feature panel calls `View3dController.holdAt(fid)`: the controller fetches `GET /part/scene-at?to=fid` instead of the live scene, the live scene and its delta cache are reset, and the preview asks carry `hold`, so the viewport shows and picks against the body as it stands at that feature, not the final body. Closing the panel releases the hold and reloads. The document rollback is never touched.

Seam badges. The controller compares a cheap signature of the cached bodies (sampled positions per body) before and after each scene load and dispatches `formcad:scene-touched` when it changed; the analysis layer clears its seams on it. A reload with no geometry change, which every selection or command event causes, leaves the badges. The scene `rev` is 0 in the stream, so the signature, not the revision, decides.

The `model-tolerance` 404 seen in the console by U6 came from an engine started before U7 mounted the route (U6's engine log shows the requests and the 404 for a route added later); with the current tree it does not occur (28 cold boots, no response of 400 or more).

## Part feature tree, feature panels, configurations, materials and mass, v0.7.0 (part/*, view3d/refgeo.ts, view3d/viewport.ts, view3d/mount.ts, ui/dock.ts, ui/dom.ts, ui/menu-spec.ts, ui/icons.ts, styles/part.css)

Everything part-related lives in `part/` and registers itself from `part/register.ts` (dock panels `features`, `configurations`, `refgeo`, the `pt-*` commands, the Part menu, a 3D toolbar and three dialogs). The interface renders engine state only: the tree, the type schemas, the hole table, reference frames, configs, materials and mass numbers all come from the routes; nothing is computed here. The feature panel is one overlay inside the 3D host with a form per type cached after its first build, so reopening a type is a visibility flip. A panel is schema driven: each parameter slot becomes a field, each reference slot a `RefSlotView` with chips and a pick toggle. While a pick toggle is on, `Viewport3D.onPick` receives the selection instead of the viewport selection store.

Live preview is `POST /part/preview` (engine side, see the engine log). The scene it returns goes into a separate group through `setPreview`, so the real bodies are untouched and a preview, a refusal or a cancel never changes what the tree shows. OK awaits one last preview, commits, reloads the scene, then clears the preview, so there is no frame without a body. An empty or refused preview blocks OK (`lastBad`) so an error feature cannot be created by accident.

Hole sizes: the engine table is shown as is. Each row carries its status in the select label and a note under it; the notice text is shown above the fields. No value is presented as a standard. Empty clearance, counterbore, countersink and tap rows stay empty and the user types numbers.

The rollback bar is a zero height node with an absolutely drawn line, so moving it never shifts a row (measured layout shift 0 under 4x CPU and 1.6 Mbit/s). It is one cached node, placed alone by `paint`: when the engine moves the bar, only that node moves instead of every row being reinserted. Drag listeners sit on `window` because the bar node moves in the DOM during a drag and loses pointer capture. Reorder is offered only where `canmove` says yes; the verdict is cached per drag and a refusal shows the engine message.

Shared edits: `ui/dock.ts` `place` now picks the smallest greater `order` instead of the first in insertion order (panels registered late landed at the bottom). `ui/dom.ts` `patchList` now runs `update` right after `create`, so a created row is filled by the same code that patches it; existing callers only had their update run twice on first paint.

Sketch entry: a face pick or a plane from the chooser creates the sketch in the engine, the 2D canvas opens on `sketch:<Name>` and a banner offers Finish Sketch, which exits, rebuilds and returns to 3D. Known limits: edits to an early feature pick against the final body, so the engine may refuse refs from later features; a document with bodies but no features does not enter 3D by itself.

## Curves and surfaces interface, turn 7 (view3d/layer.ts, curve-layer.ts, analysis-layer.ts, nurbs-api.ts, nurbs-ui.ts, diag-store.ts, ui/panels/bool-diag-panel.ts, model-tol-rows.ts)

The viewport takes extra layers through `ViewLayer` (`addLayer`, `project`, `rayAt`, `fitLayers`, optional `bounds`); nothing else in the viewport knows about curves. Curves are not in the binary scene, so `CurveLayer` reads `GET /curves` and draws them in the 3D view; control and edit point markers are painted on the 2D overlay and hit-tested with the same projection, so no point sprites exist in the scene. Grip ids come from the engine grips route (`c<i>`, `e<i>`), 3D positions from the curves route (the grips route is XY only). Drags are caught on the host in the capture phase, before the rig, only when a marker is under the pointer; a control point drag previews locally with a de Boor evaluation (non-periodic curves), an edit point drag moves the marker, and release sends one `/grip` stretch (one undo step) and patches the line from a refetch. The drag plane is horizontal through the grip when the view is not near edge-on, else camera facing; the engine keeps z.

Reports reach the interface through `GET /surface-last` (the runner memory the surface commands already fill, plus a sequence number added to `keep_report` and `do_naked`) because a typed or menu run returns no result record. The interface listens to `formcad:command-state` and `formcad:cmdline-applied`, reads the report when the sequence moved and the command output names it, and never replays a report on reload. Seam state is three-way: green when gap, angle and curvature are inside the document tolerances, amber when only curvature is outside, red otherwise. Booleans open the diagnostics panel only when they fail or when the run was a check; a passing BOOLOP stays quiet. Report coordinates are millimetres and are divided by the drawing scale before drawing. Model tolerance rows sit in Document Info and call MODELTOL.

## Audit minors closed, turn 7 (view3d/planes.ts, view3d/plane-api.ts, view3d/grid.ts, view3d/viewport.ts, view3d/mount.ts, view3d/types.ts, ui/layout-tabs.ts, ui/settings-dialog.ts)

`view3d/planes.ts` lost the plane algebra (`worldPlane`, `planeThrough`, `planeOnFace`, `toLocal`, `fromLocal`, `niceStep`); the engine answers planes and grid lines (`POST /plane`, `POST /grid`, see the engine log). What stays in the interface is drawing: `rayHit` (ray to plane), `planeCoords` (two dot products that place the grid centre each frame) and `STARTING_PLANE`, the literal Top plane the viewport holds before the first answer. `view3d/plane-api.ts` is the two fetches; `ViewListener` gained `askPlane` and `askGrid`, which the mount supplies from the active drawing. A plane change is asynchronous: the old plane stays until the engine answers, a refusal (three points on one line) shows its message in the hint line. `ConstructionGrid` asks for lines when its key changes (plane sequence, half octave of the visible height, octave of the radius and of the target distance), one request at a time with the newest waiting, and shows nothing until the first answer so a wrong step is never drawn. With SNAPMODE on and no object snap, `sendPoint` asks the engine to quantise the picked point before posting it. The layout tab list and the viewport scale popover now patch their buttons in place (`patchList`, bold weight toggled only when it changes) instead of replacing the children on each opening. Preferences, Agents says in one sentence that the control port is trusted completely.

## App icon, v0.7.0 (src-tauri/icons/, public/favicon.png, public/splash.html, index.html, assets/formcad_icon.png)

The owner's new icon (a gradient gear lifted over its white outline on a dark rounded tile, 1024 px PNG with transparency) replaces the drawn mark everywhere. The six bundle icons the Tauri config lists (32, 128, 256, the PNG, ICNS and ICO) were generated from it with `tauri icon` into a scratch folder and only those six copied in; the Android, iOS and Windows Store sizes it also makes are not used. The favicon is a 256 px PNG (`favicon.svg` removed). The splash embeds a 144 px WebP (4.2 KB) as a data URI in the `img` at 72 by 72 CSS px, so it paints with the first frame and cannot pop in later; the old inline SVG mark is gone. `assets/formcad_icon.png` is the 1024 px source (the old SVG removed). Checked: the splash rendered in Chromium with the icon, the embedded bytes equal the generated WebP.

## Audit round two, v0.6.0 (io/api-auto.ts, view3d/{kit,cube,grid}.ts, styles/tokens.css)

LISP support folders are read and saved through `/api/automation/lisp-support` (the programmatic `lisp support` action no longer exists). The 3D viewport palette reads its edge, paper, grid and view-cube colours from `--v3d-*` tokens (dark values on `:root`, light values on `body.theme-light`); the only literals left in `view3d/` are CSS keywords used when a token is missing.

## Integration fixes, turn 6 (view3d/named-views.ts, view3d/views-dialog.ts, ui/dialogs.ts, ui/layout-tabs.ts, ui/dialogs/view-dialogs.ts) · _v0.6.0

Named 3D views now live only in the engine (views route with `camera3d`); the localStorage copy and the per-document key are gone, so a view saved in one window restores in another and with the saved file. Named Viewports preview: the SVG keeps its rect nodes and sets changed attributes, adding or removing only the difference in tile count (a 5 tile to 2 tile switch removes 3 rects and keeps 2). Layout tab context menu: the eleven items are built once, later opens only set text and the disabled flag, and the one pixel anchor for the popover is created once instead of per open (0 nodes added or removed on reopen at CPU 4x). Dialogs: `open` moves the scrim to the top of the overlay stack only when it is not already last, and a document level Escape handler closes the topmost open dialog when focus is outside it (the non-modal LISP Console, Run Script, Macro Recorder, Parameters Manager and Load Application keep focus on the canvas side); with focus inside, the scrim handler works as before. The typed words `lispconsole` and `macrorecorder` now reach the existing interceptors because the engine resolves them.

## Constraints, parameters and automation (canvas/cmarks.ts, canvas/interact/constraint-layer.ts, io/api-param.ts, io/api-auto.ts, ui/param/*, ui/auto/*, styles/u5.css) · _v0.6.0

Constraint glyphs and dimension labels are not prims in the GPU buffer: the engine sends one `cbar` prim per sketch item and the store keeps it in `bars`, so a display delta patches marks in place and the 2D overlay repaints them with greedy overlap avoidance (cached by key, 600 marks at most). Status colours live in `build.ts emit`: an engine `rgb` overrides the colour with flag 0, and a fully defined item with no `rgb` uses ink. Hover draws the related objects in the accent colour; right click on a mark opens its menu, double click on a dimension label opens an inline expression editor. A refusal (409 or `result.refused`) opens the Conflict Explainer, de-duplicated by doc, rev and explanation. Parameters Manager is a non-modal Dialog so the drawing stays live, refreshed on the doc event (120 ms debounce); errors stay inline in the Value cell and a message line. The status chip and the automation pill sit before `.cv-st-hint` at fixed width with `visibility: hidden` when idle, so nothing shifts. Typed commands only reach an interceptor when the engine knows the name, so LISP Console and Macro Recorder open from the Tools menu. The watcher polls only while a script runs (400 ms, then back to event driven). The LISP console queues output and appends 60 lines per frame, capped at 1000. A Python macro never runs before the trust prompt shows its source and SHA-256; plugins are enabled through a confirm that says they run in the engine process. The MCP rows only display and copy the engine's own `claude mcp add` lines; no user config file is written. Not done: Constraint Settings dialog.

## 3D viewport (src/view3d/*, src/styles/view3d.css, ui/menu-spec.ts, ui/icons.ts, main.ts, index.html) · _v0.6.0

three 0.186.1, no new dependency (three-mesh-bvh not added: picking is one face raycast per pointer frame and the bracket is 408 triangles; revisit if a large mesh stalls hover). The `.cv-view3d` host and its WebGL canvas are created once at shell mount and toggled with an `is-3d` class on `.cv-stage` (visibility, never display or rebuild); the first frame is rendered before the reveal and materials are compiled in idle time, so switching 2D to 3D and changing display mode swap one painted frame for another. Measured on the real engine with fixtures/bracket.step at CPU 4x, 150 ms, 1.6 Mbit/s: screencast frames go straight from the 2D colour to the 3D colour with no third colour, layout shift 0, DOM mutations are text patches only (the empty note now writes only when its text changes). Scene comes from G1 `/scene` (little-endian, CRC checked, deltas by `since`); face and edge ids are persistent ids; selection goes to the engine by id. FormCAD defines its own standard views (third angle default; first angle swaps top and bottom, left and right in the named list only); top and bottom carry a 1e-4 tilt so a Z-up camera is deterministic. Named 3D views are saved as "3D <name>" through the views route with a `camera3d` field plus a localStorage copy, because the engine view record ignores `camera3d` today. Snaps reuse OSMODE (vertex, midpoint, centre); markers draw on a 2D overlay canvas.

## Layer manager VP columns, layout From Template, Named Viewports preview · _v0.6.0 (src/styles/u3.css, src/ui/layout-tabs.ts, src/ui/file-dialogs.ts, src/ui/dialogs/view-dialogs.ts, src/io/api-cad.ts)

In a viewport the 14 column grid needed 1146 px in a 986 px table, so New VP Freeze and Description were clipped. The viewport state now has its own column template (narrower fixed columns, name 110 px minimum, description 60 px minimum, VP columns 48 and 96 px); measured at 1440 by 900: overflow 160 px before, 0 after, no header past the table edge, no change to the dialog width so nothing moves on opening. The tab menu item From Template opens the path dialog (native dialog in the desktop app) for .fcad, .dxf or .dwt and posts `layout` action `template`; all layouts of the file are imported (the typed LAYOUT Template asks which). Throttled 4x CPU and 150 ms, 1.6 Mbit/s: 0 layout shift; the only added nodes are the tab context menu buttons, which that menu already rebuilt on each open. Named Viewports preview draws the boxes of the selected saved configuration (`previews` from the engine) and falls back to the active tiles when none is saved; the SVG still replaces its children on a selection change as before.

## Integration walk fixes (layouts, blocks, xrefs, views, plot form) · _v0.5.0 (src/ui/layout-state.ts, layout-tabs.ts, dialogs/block-dialogs.ts, dialogs/view-dialogs.ts, output/page-form.ts, styles/output.css)

Found by driving every U3 path in Chromium against the real engine. (1) Block editor: the engine moves the tab to the block space `block:*BEDIT$name`, but the interface only knew model and layouts, so the canvas kept drawing the model and asked for viewports of a layout called `*BEDIT$name` (404). `LayoutState` now treats only `layout:` tabs as layouts and points the canvas at the block space, so the definition is visible while editing and every insert updates on Save. (2) Blocks window and the Insert dialog with "Specify on screen" called the programmatic insert without a point ("An insertion point is required"); `startInsert` now runs the typed INSERT (name, then Scale and Rotate when set) and the point and attribute prompts follow on the command line. (3) Tab menu Print and Page Setup Manager went to the typed engine commands; they go through `interceptCommand` so the real dialogs open. (4) Xref palette attached with `place: false`, leaving a reference nobody could see (status Unreferenced); it now places at 0,0. (5) Named Views Define Window sent the view name before the corners, but the engine asks for corners first and the name last; the button no longer needs a name and the prompts run on the command line. The command feeds are sequential awaits, not timers. (6) Named Viewports Delete sent `names` as a string (422); it is a list. (7) Plot dialog rows that only exist for models (fit, scale, centre, offset) keep their space in a layout (`.op-hold`, `visibility: hidden`) so switching Model and Layout1 moves nothing; measured shift 0.0048 before, 0 after (CPU 4x, 150 ms, 1.6 Mbit/s).

Not reproduced: the boot 404 and the 0.003 command input shift U3 reported (nine boots at three window sizes, throttled, unthrottled, dev and built, with and without an open document). The only 404s found were the stale space pulls above (rename or delete of the current layout) and the block editor viewports call, both fixed. Remaining counted shifts: none; typing in the command line moves the autocomplete popup (flagged as recent input, not counted).

## Plot, page setup, plot styles, publish and file types · _v0.5.0 (src/ui/output/*, src/styles/output.css, src/ui/file-dialogs.ts, src/ui/doc-store.ts, src/ui/settings-dialog.ts, src/io/events.ts, src/main.ts, index.html)

Every dialog is built once at shell mount (`output/register.ts`) and registered as an interceptor, so menu, Ctrl+P and typed words (plot, print, preview, pagesetup, stylesmanager, plotstyle, plottermanager, publish, sheetbooks, export, exportpdf, import, saveas, open) all start the same screen. Each dialog loads its lists first and calls `open()` after, so nothing empty is ever visible; no content is rebuilt, selects use `setOptions`, rows use `patchList`.

Engine boundary: the interface never computes sheet sizes, scales or printable areas. The sketch beside the Plot dialog and the Plot Preview both come from the engine preview route (PNG plus X-Sheet-Mm and X-Printable-Mm headers); the sketch draws those numbers as absolute SVG path commands, flipped by CSS, and lays the raster under it with `object-fit: contain`. Preview requests are debounced 350 ms, aborted when stale, and cached by request so the Preview window reuses the sketch render.

Output goes through the engine: the file path from the native dialog (Tauri `plugin-dialog`) or from `PathDialog` (browser fallback: a path field plus a file-type select that appends or swaps the extension) is sent as `path` in the plot request; plot and publish run as engine jobs (`wait: false`) and `job-feed.ts` polls them into the existing JobTracker through the new `events.inject`. Import, Export to DXF or DWG, and opening or saving foreign files use the long-timeout `/interchange/*` routes (330 s, DWG converters can be slow) wrapped in `trackWork` so the jobs list shows a row.

Page setup edits in the manager apply on change (debounced 300 ms) through `PUT /layouts/{name}/pagesetup`, one undo step each. Plot style edits send `setstyle`; editing a built-in table makes the engine store an edited copy in the drawing. Window pick in the Plot dialog hides the dialog and takes two canvas clicks.

Measured zero flash (Chromium 1440 by 900, CPU 4x, 150 ms and 1.6 Mbit/s, dev server): opening the plot dialog 40 nodes added (the one-time native select options), layout shift 4e-6 before and 0 after fixing the sketch caption width; paper size and orientation changes 0 added, 0 removed, 0 shift; Model to Layout1 switch 1 added, 4 removed (option rows), shift 0.0048 from rows that exist only for model space; Preview open and close 0 shift.

Ports: 8290 and 5290 were held by another agent's engine started before P1 and X1 landed (no plot or interchange routes), so verification ran on 8292 and 5292 with `FORMCAD_CORS_ORIGINS` set for the guard.

## Interface geometry moved to the engine, prompt label width · _v0.4.0 (src/ui/panels/{props-kinds,properties-panel,quick-select-dialog}.ts, src/io/api.ts, src/ui/menu-spec.ts, src/styles/{tokens,cmdline}.css)

Audit majors. The Length, Angle, Circumference and Area rows are plain rows now (`{field: value}` to `PUT /properties`; the engine resolves them, see the engine log); the `lineLength` and `lineAngle` write bodies, the circle conversions and the `num` and `open` helpers are gone. The polyline area comes from the properties payload: `poly-area.ts` was deleted and `withExtras` removed from `properties-panel.ts`. Quick Select is a view: on open, scope change and type change it reads `GET /qselect` (kinds with counts, property list, choice values) and patches the type list and property list in place; OK posts `POST /qselect` and applies the returned handles. `quick-select-model.ts` was deleted (its catalogue and matcher live in the engine); `api.ts` gained `qselectInfo`, `qselect` and their types. Changing the object type swaps the property rows through `patchList` (about 10 rows added and 9 removed inside the list, no layout shift). Menu: the submenu label is "Extra Tools". Command line: `.cv-cmd-pre` reserves its width from the token `--cmd-pre-min` (50 percent, the same as its maximum) so a changing prompt no longer moves the input; input attributed layout shifts over the walk fell from 0.028 to 0.009 under 4x CPU and network throttling, the rest are the dynamic input arrow and boxes appearing.

## Layers, layouts, views, blocks, xrefs interface · _v0.5.0 (src/ui/{layout-state,layout-tabs,u3-register}.ts, src/ui/panels/{layer-*,layers-panel,popover}.ts, src/ui/dialogs/{view,block}-dialogs.ts, src/io/api-cad.ts, src/canvas/{store,gl,cpu,painter,renderer,types}.ts, src/styles/u3.css)

Layout tabs and the viewport controls live in a 26 px bar at the bottom of the stage, not the status bar: the status bar has no room at 1440 px. The canvas host gets `bottom: 26px`, so nothing shifts. Layouts draw from the display route's `layout` object; viewport items are already in paper units and are drawn as clipped "under" batches (stencil with an even-odd INVERT fan in GL, `clip('evenodd')` on the CPU painter). The GL context now asks for a stencil buffer. Maximise is a zoom to the viewport bounds, not a renderer mode. Interface computes no geometry: scale lists, clips, bounds and layer matching all come from the engine. Block editor mode is a banner over the stage top polled from `GET blockedit`; the Blocks window starts INSERT with the name supplied and lets the engine prompt for the rest. Dialogs open through interceptors for bare command names; ATTEDIT falls back to the typed `-attedit` when nothing selected is a block reference. Blocks has no typed command (menu only). Three small one-off python scripts edited my own new files during the session; everything else was Edit.

## Canvas window selection sends its box · _v0.4.0 (src/canvas/interact/select.ts, src/io/api.ts)

`finishWindow` passes the dragged or two-click corners (world, in the order given) through `deliver` and `applyPrompt` into the `selection` canvas input as `box`, so the engine records a Window or Crossing area for the command that asked (STRETCH vertex rules need it). The type gained an optional `box`; click and cycle picks send none. No visual change; nothing is added to the DOM.

## Properties, Quick Properties, QuickCalc, Find, Quick Select, array bar · _v0.4.0 (src/ui/panels/{properties-panel,prop-rows,props-kinds,row-factory,property-store,selection-bus,quick-props,quickcalc-panel,find-dialog,quick-select-dialog,quick-select-model,array-bar,engine-run,poly-area}.ts, ui/shell-part3.ts, styles/properties.css, main.ts, index.html, io/api.ts, ui/menu-spec.ts, ui/shell-part2.ts, ui/icons.ts, canvas/interact/controller.ts and menus.ts)

Selection source: the interaction layer now publishes `formcad:selection {doc, handles}` from its frame loop whenever the selected set changes, and accepts `formcad:set-selection {handles, mode?, commit?}` (commit false only syncs the canvas, used when the engine announces a selection change, for example after FIND). `selection-bus.ts` is the single reader and writer for panels; `property-store.ts` fetches `GET /properties` once per selection or revision change (one rAF, stale answers dropped, own edits skip the echo of their revision) and every consumer paints from it. Rows are built once per panel from `RowDef` lists in `props-kinds.ts` and patched with `setText`, `setHidden`, `setValue` and an in-place option patcher; per-kind sections exist for every kind up front and are only shown or hidden (a kind seen for the first time without a section gets one once). Mixed selections show one section per kind present and the type selector filters the palette view only (it does not change the canvas selection); shared values show, differing values show `*VARIES*` as a placeholder or selected label. Edits go to `PUT /properties` (one undo step each); derived rows (line Length and Angle, circle Circumference and Area, polyline Area) are translated to the engine fields (`end`, `radius`) on the client and are refused with a message unless the geometry is uniform. A point field that varies disables its X and Y rows because the route reports variation per field, not per axis. Nothing selected shows the current settings, written through the sysvars store (CECOLOR, CLAYER, CELTYPE, CELTSCALE, CELWEIGHT, THICKNESS, TEXTSTYLE, DIMSTYLE, CMLEADERSTYLE, CTABLESTYLE, TEXTSIZE), with name lists from the snapshot tables. Quick Properties is a floating box in the stage, placed 28 px from the last pointer position when the selection changes, shown when QPMODE is above 0, no command runs and the selection matches the payload; a status bar toggle (`toggle-quickprops`) flips the sign of QPMODE. QuickCalc is a dock panel (Mod+8 toggles, focuses the field); evaluation, variables and unit conversion use `POST /api/calc`, drawing picks run the engine `quickcalc.pick` command through the normal command line path and read the answer from the last history line when the command goes idle; history (100, 20 shown through 20 prebuilt rows), variables (50) and `ans` persist under `formCAD.quickcalc`. Find and Replace calls `POST /find` (find selects the matches, Replace All replaces on the engine, Replace rewrites one text, multiline text or dimension object through `PUT /properties` because the route has no per-object replace). Quick Select has no engine route: it reads `GET /snapshot` (raw entity records), keeps the objects present in the current display, and sets the selection from the client (include, exclude, append, wildcard, numeric compare with tolerance). The array row lives in the empty `.cv-options` bar and appears when every selected object is an associative array; fields are the per-shape rows of the properties route and Edit Array starts ARRAYEDIT.

Shell wiring: `shell-part3.ts` registers the commands before the panels (the palette context menu resolves ids when it is built). Menu ids: `open-properties` (Modify), `open-quick-select` (Edit, Tools), `open-find` (Edit, idle context menu), `win-quickcalc` (Tools, Window, Mod+8), `toggle-quickprops` (Window), `deselect-all`; `win-properties` keeps Mod+1 and now toggles the dock panel through `formcad:ui` actions `panel:toggle:<id>` and `panel:reveal:<id>` handled in `shell-part2.ts` (toggle hides the dock when the panel is already in view, otherwise reveals it). The engine commands `cal`, `find` and `qselect` are no longer menu entries; typing them still reaches the engine. Three icons were added (`calculator`, `quickSelect`, `quickProps`).

Verified (production build served by the engine, Chromium 1440 by 900, software GL, engine on 8291 and a private data folder because 8290 and 5290 were taken by another agent's processes): typecheck and build pass; `arrays-groups-props.fcad` line selected, layer then colour changed in the palette and read back from `GET /display` (layer Groups, colour red), two undo steps restore both, the palette follows; line plus text selected shows `*VARIES*` on Layer, type selector lists All, Line, Text and narrows to Text; ten real canvas selection changes added or removed 0 elements anywhere in the document; `2*pi` gives 6.2831853072 with history, an error echo, a variable `w = 3+4`, `w*2 = 14`, 25.4 mm = 1 in, a Distance pick from two canvas clicks; `text.fcad` Find for Line finds 8 occurrences in 7 objects and selects them, Replace changes one object, Replace All changes the rest, two undos restore the text, Zoom to changes the view; Quick Select Circle radius 4 selects 20 of 27 circles, exclude on layer Arrays selects the other 77 objects, a wildcard with append gives the union; a rectangular array 4 by 2 edited to 6 columns from the bar becomes 12 items and one undo returns 8; Quick Properties edits a line length to 50 and its close button turns QPMODE off; Mod+1 hides and shows the dock; Modify > Properties reveals the panel. Known limits: ArrayBar and kind rows read per-field variation (X and Y vary together); each enhanced select adds its own popup node to the overlay root, so the palette adds about 40 hidden popups (the existing dropdown design); the Properties palette `My` tab is a disabled placeholder as in the spec; Quick Select reads the whole snapshot, so a very large drawing pays one full fetch per opening.

Renames (canvas/interact): `SnapHit` is now `SnapCandidate`, `DynBox` is now `InputField`, `GripMode` is now `GripAction`, `PathKind` is now `TrackPathType`; behavior unchanged.

## Dialogs and editors · _v0.4.0 (src/ui/dialogs/, src/ui/panels/mtext-*.ts, styles/u2.css, io/api.ts, command-line.ts, shell-part1.ts, main.ts, index.html; engine routers/uistyle.py)

Interactive starts of HATCH, GRADIENT, HATCHEDIT, STYLE, DIMSTYLE, TABLESTYLE, MLEADERSTYLE and TEXTEDIT go through `interceptCommand(name)` (`ui/dialogs/intercept.ts`), called in `runEngine` and in the command line `submit` and `runCommand` for a bare word only; a hit opens a dialog built once and the engine command never starts. Hyphen forms, options and `POST /command` keep the engine behaviour; the hatch family honours HPDLGMODE. MTEXT is not intercepted: the engine runs its corner prompts on the canvas and the editor opens when the state is `mtext` waiting for text (`GET /mtext` pending gives the box), commits through `POST /mtext`, and Escape cancels the command. Hatch boundary picking drives the engine: the dialog closes, `hatchpick` runs with the canvas clicks, the dialog reopens and reads the picks with `hatchpick {}`; creation passes `picked: true`. The multiline editor is a contenteditable of flat `<p>` and span runs mapped to the code string by `mtext-codes.ts`; format commands go through a paragraph model and patch only the paragraphs, typing is the browser's own (0 elements added outside the editable over 20 characters). Dimension style preview is `POST /api/docs/{id}/ui/dimstyle-preview`, which builds an unsaved dimension whose overrides are the working variables; pattern swatches come from `GET /api/ui/patterns` (segments from `hatchfill.pattern_segments`). The app's number fields swallow `input` events, so previews update on change, not per keystroke. `patchList` does not call `update` for a node it just created; list rows in the managers paint inside `create` too.

## Draw integration · _v0.3.0 (src/ui/draw-rail.ts, ui/menu-spec.ts, ui/shell-part1.ts, ui/icons.ts, canvas/build.ts, canvas/types.ts, canvas/interact/gripper.ts, canvas/mount.ts, styles/interact.css, main.ts)

Grips: the interaction layer now uses `items[].grips` from the display list directly; the `GET /grips` lookup, its per item cache and the `dirty` flag in `gripper.ts` were removed. The engine emits the same string ids the `/grip` route reads (`start`, `mid`, `end`, ...). `api.gripSets` stays in `io/api.ts` as an unused client method. Locked-layer objects now show grips and the engine refuses the edit with its message.

Wipeout: masking moved from `item.kind === 'wipeout'` (which also painted the frame in the background colour) to the prim flag. A `fill` prim with `mask: true` is built in its own batch segment (`split()` before and after) with flag 2 (background colour), and an item that carries one draws its prims first and its frame geometry after, so the frame stays visible and later items draw on top. Both WebGL2 and the Canvas 2D fallback read the same batches. FILLMODE does not affect a mask. The mask also hides the grid because the scene canvas sits above the background canvas.

Menus: engine commands without an `option` (every Draw item and the tool rail) now post `{text: <name>}` to `/input` (`api.sendInput`), the same path as typing, so each command starts interactively and prompts; `/command` stays for items with an `option` (zoom, pan, and so on). Break Line was added to the Draw menu. View menu items `ViewCube` and `UCS Icon` are the registered canvas commands `toggle-viewcube` and `toggle-ucs-icon` (labels shortened to the menu names); the engine commands `viewcube` and `ucsicon` do not exist. Draw items for commands the engine does not have yet (Region, Boundary, Hatch, Gradient, Table, Multiline Text, Single Line Text, Block, Define Attributes) still answer "Unknown command" and belong to later phases.

Tool rail: `draw-rail.ts` fills the empty `.cv-rail` once at shell mount with 23 icon buttons in five groups (lines, shapes, curves and marks, points, annotations of geometry), each a `data-cmd="x:<name>"` button so the existing delegated click in `app.ts` runs the same registered command as the menu (a second click listener would have started every command twice); disabled with no document, titles patched in place. Thirteen new inline `currentColor` icons were added to `icons.ts` (`xline ray mline poly3d donut solid2d helix revcloud wipeout divide centerMark centerLine breakLine`). Variants (arc forms, circle forms) live in the menu only.

Dynamic input boxes: `.cv-dyn-value` min width is 9ch so a growing number no longer reflows the box beside it (it was the only non input layout shift left, 2e-5 per move).

Verified (Chromium 1440 by 900, engine 8290, Vite 5290, software GL): typecheck and build pass; every Draw item and rail icon starts its engine command; one of every Draw command drawn through menus, rail, typing and canvas clicks with snaps, the new object read back from `GET /display` for each; grip drag of a LINE end moves only p2 and undo restores the geometry exactly. Under CPU 4x, 150 ms latency and 1.6 Mbit/s with `draw-all-part1.fcad`: app-ready after 13.3 s, layout shift 0 after ready, 0 elements added or removed over 3 s idle and over a LINE with 20 pointer moves outside the history strip. Pan, 120 frames of middle drag, software GL, 2 cores: draw-all-part1 median 29.5 ms, p95 38.8, max 45.4 (CPU 4x: 56.4, 72.3, 85.7); lines-100k median 243 ms, p95 309, max 408 (CPU 4x: 385, 447, 497). The lines-100k figure is above the 50 to 83 ms F1 recorded for the same kind of full view pan; the cost is SwiftShader vertex work for 200,000 vertices, a hardware GPU run is still owed.

## Canvas interaction · _v0.3.0 (src/canvas/interact/, styles/interact.css, canvas types and renderer, io/api.ts, command-line.ts, status.ts)

`attachInteraction(canvas, host)` (called from `canvas/mount.ts`) builds one `Interaction` that turns pointer, keys and the engine command state into canvas input. Engine state arrives from `formcad:command-state` and a new `formcad:cmdline-applied` (the command line dispatches it from `apply`, so typed input is seen too); a new `formcad:cmdline-text` says the typed text changed (dynamic input reads the command line input, which stays the single source of truth). Point prompts (`expect` point, distance, angle) resolve every frame through the spec order: running object snap (computed in TypeScript from exact `geom` of items near the cursor via a new `CanvasApi.itemsIn`), else grid or isometric lattice snap, else tracking paths (polar with POLARANG, POLARADDANG and POLARMODE, acquired points after a 0.4 s rest, extension and parallel, crossings of two paths or a path and an object, PolarSnap steps), else ortho (Shift inverts, isometric plane axes). The result goes out as `{point, snap}`; a typed bare number at a point prompt is direct distance along the sliding path or rubber band; dynamic input text `d<a` or `x,y` is rewritten to `@d<<a` or `@x,y` before the command line submits it. `/preview` is called once per frame with a single request in flight and stale answers dropped; prompts without a jig draw a line from `base`. Selection: pick box picks topmost by draw order, window and crossing from drag or two clicks (PICKDRAG), PICKADD and Shift, hover preview (SELECTIONPREVIEW), cycling badge and list (SELECTIONCYCLING) and Shift+Space stepping; at idle changes are mirrored with `PUT /selection`, at an engine selection prompt they go out as `{selection}` and entity prompts get `{pick}`. Grips: engine grip ids come from `GET /grips` (E1 display grips use list indices that do not match E2 ids, so the display grips only give positions), drag or click-click stretch with live `POST /grip {preview}`, Space or Enter cycles stretch, move, rotate, scale, mirror, Ctrl collects copies committed as one undo step, right-click grip menu runs the engine options. The dynamic input tooltip, options list, cycling badge and context menus are DOM built once and patched; tracking tips, snap markers, grips and boxes use the existing canvas overlays. F1's LTSCALE factor in the renderer was removed because the display list already folds it into `lt.scale`. The status bar coordinate readout now formats with LUNITS and LUPREC.

## Drafting renderer · _v0.3.0 (src/canvas/, styles/canvas.css, io/api.ts, main.ts, index.html)

`mountCanvas(host, deps)` builds three canvases once (background and grid, WebGL2 scene, overlays and cursor) and patches them: display items are chunked by draw order, each chunk holds float32 vertices relative to its own origin in three batches (triangles, hairlines, instanced wide quads), and only chunks whose items changed rebuild. Curves tessellate in TypeScript to half a pixel at the finest zoom of a power-of-two band; band-sensitive chunks rebuild when the band changes. Above 8000 items chunks build only the visible area plus a margin. Colour 7 and wipeout masks are shader flags so theme changes cost nothing. Canvas 2D paints the same batches when WebGL2 is unavailable. Picking uses an own packed R-tree. The cube, UCS icon and their menus are painted on the top canvas and take pointer events exclusively; the system cursor is hidden over the canvas unless the preference keeps it. Measured on software GL: 100k lines pan and zoom median 17 to 83 ms depending on how much is visible, canvas nodes created once, CLS from the canvas 0. The engine display route was stubbed outside the repo while E1 finished; the contract shape is what the code reads.

## Exit handshake, keystroke lists and renames · _v0.2.0 (src/ui/exit-guard.ts, shell-part1.ts, titlebar-tools.ts, dropdown.ts, info-dialogs.ts, prefs.ts, three style files)

The desktop shell blocks close and quit and emits `formcad://exit-requested`; `exit-guard.ts` answers it with the existing Unsaved Changes dialog (Apply to All covers several dirty documents), then calls `confirm_exit` with `cancel` true only when the user backed out. No dirty document means no dialog and an immediate exit. The listener is registered before the pending-opens drain because that drain is what lets Rust start asking. The title bar command search is now a fixed pool of 8 slots, the dropdown keeps one keyed row per option and group heading and filters by `hidden`, and the command reference uses `patchList`, so typing changes text, hidden state and order only; `[hidden]` rules were added where `display: flex` overrode the attribute. `SaveFormat` became `FileSaveKind` to stay clear of a reference type name.

## Integration, file dialogs and two flash fixes · _v0.2.0 (src/ui/shell-part1.ts, shell-part2.ts, command-line.ts, file-dialogs.ts, doc-store.ts, prefs.ts, io/api.ts, styles/shell.css, package.json)

Preferences is owned by shell-part2; the fallback `settings` command and its `formcad:open-settings` event were removed. Documents carry `dirty` (boolean) beside `modified` (timestamp); closing and the tab dot read `dirty`. Workspace state is a `data-workspace` attribute on `.cv-app` instead of an event. Events with no listener (`tool-sets`, `hide-palettes`, `palette:layers`) were removed; `formcad:cursor` keeps its status bar listener for the canvas to come. Open and Save As use the Tauri dialog plugin (2.8.4, matching the Rust plugin) with `.fcad` and `.dxf` filters in the desktop app and a typed path in the browser; pending OS opens are drained at start and `formcad://open-paths` is followed. `@tauri-apps/api` is 2.12.4 because `tauri build` refuses a JavaScript API older than the locked Rust crate. Seventeen preference fields that duplicated engine variables were removed with the snap-mode table.

Flash fixes found under 4x throttling: the command-line keyword buttons were created and removed on every prompt; they are now a fixed pool of 16 slots patched in place. The centre title overlapped the 18 menu titles below 2300 px; it now shows only when native menus take the menu row or the window is wide enough.

Verified (Chromium 1440 by 900, CPU 4x, 150 ms latency, 1.6 Mbit/s, cache off): layout shift 0 after ready and after a LINE sequence; `#app` hidden in every frame before ready (0 of 376 and 0 of 388); 3 s idle, 0 node, text or attribute changes in status bar, title bar, command line, tabs and dock; during LINE no element added or removed in those containers except the history strip's rolling rows; zero console errors and zero failed requests.

## Family shell, preferences, command line and dock · _v0.2.0 (index.html, vite.config.ts, src/app.ts, src/main.ts, src/ui/, src/io/, src/styles/)

`app.ts` is the composition root: `mountShell()` builds the shell template once and returns every host element; `onShellMounted` and `onCapabilities` let sections register without editing `startApp`. `shell-part1.ts` registers the title bar, menus, tabs, Home and status bar; `shell-part2.ts` registers Preferences, the palette, the command line and the dock; each is one import in `main.ts`. `onCapabilities` registers at module load so the status bar never shows "Engine offline" before the first answer.

Menu items that are engine commands run `POST /api/docs/{id}/command` and show the engine's answer; nothing in the menus is a dead item. Drafting toggles in the status bar read and write system variables (AUTOSNAP bits 8 and 16 for polar and tracking, OSMODE bit 16384 for running snaps) and follow `sysvar` events; engine variables are the source of truth for drafting options, so the preference store keeps only interface settings. Edit shortcuts are left to a focused text field. The command palette key reads `Shift+Mod+P` because `comboOf` orders modifiers Alt, Shift, Mod.

The dev server injects the token meta by reading the engine's token file and stamps the header on proxied requests; the built interface gets the meta from the engine. Font preloads point at the dev paths and fall back to the CSS imports in the build.

Removed from the formvis carry-over: user skins, favourite themes, the dock-boot script and the remembered-values history; they belong to the image editor.

Verified: typecheck and build pass for each part; the built interface mounts in headless Chrome with no console errors.
