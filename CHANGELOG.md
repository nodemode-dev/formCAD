# Changelog

Versions follow `v*.*.*`. Dates from 0.35.0 on are US Eastern; earlier ones are UTC.

## 1.5.0 · 2026-12-30

FormCAD can find and install its own updates. Versions before this one cannot update themselves: download 1.5.0 once, or update in FormPortal.

New

- Help, Check for Updates says whether a newer FormCAD is out. It is in About FormCAD too.
- The desktop app can look for a new version at each start. It asks you once whether it may. Change your answer in Preferences, General, Look for a new version at start. It asks GitHub for the newest number and sends nothing about you or your work.
- Update downloads the new version while you go on working. Restart and update asks about unsaved work first, then installs it. This is for the Windows setup program, the Mac app and the AppImage. A download without the right signature is not installed.
- A copy that FormPortal installed says so and is updated there. Portable copies, deb, rpm and msi packages, Android and the browser get a button that opens the download page.
- Two buttons at the top right open the agent dock: the robot opens Claude Code, the one beside it a terminal. Until now the dock was only in the Window menu and on Ctrl+J (Cmd+J on a Mac).

Fixed

- FormPortal can read FormCAD's description file again. It said "missing field `format`" and could not connect FormCAD to Claude Code, Codex and other agent programs (#75).
- Check for Updates is back and works. In versions up to 0.75 it answered "Unknown command: CHECKUPDATES", and later versions had no such item (#75).
- A drawing with 2000 objects or more no longer disappears while you place a dimension, draw a line or use any other command that shows a preview at the pointer (#77).
- Names of Windows printers in Chinese and other scripts are shown as they are, and a plot goes to the right printer (#78). If a page setup still holds a garbled name, choose the printer again.
- The preview of a plot works for layouts with names in Chinese and other scripts.
- The words Printer/plotter and Printer in the plot and page setup windows are in the language of the window.
- Two printers whose names differ only by a space, a dash or an underscore are both in the list.
- DXF files of release 2000 and 2004 keep names in Chinese and other scripts for layers, blocks, text and dimension styles, views, layouts, printers and plot style tables. They came back as \U+7246 and the like. A printer's name comes back right from DWG files of those releases too.
- Text files in the encoding of your computer, such as Big5 or GBK on a Chinese Windows, are read right: price lists, size, tool, steel and emission tables, linked CSV tables, hatch and linetype files, scripts, aliases, LISP files, survey points, field books, LandXML, IFC quantities, OBJ materials, shapefile tables and documents of the knowledge base.
- What a Python macro prints in Chinese and other scripts is shown right on Windows.
- After the graphics driver was reset, the views of a layout and endless lines are drawn again.

Under the hood

- Five libraries of the desktop window are on versions with published security fixes.

## 1.4.0 · 2026-12-28

The points that 1.3.0 left open.

New

- One panel of a curtain wall can be solid, open or thicker than the others, under Panels in Picked element. Solid panels have a colour of their own, and IFC files carry them there and back.
- The steel check names braces that run through a beam, a column or the plates of a joint they do not belong to.
- L, Last, P, Previous and #handle name the object wherever a command asks for one, such as DIMRADIUS, OFFSET and PEDIT. An option with the same letter goes first.

Improved

- Multileaders lie along a turned coordinate system, turn with ROTATE, and keep that in DXF files. Centre marks and level texts of dimensions follow the axes too.
- Making an IFC model editable names the walls whose volume changes because FormCAD joins them to their neighbours.
- An IFC file that stops before its end says so, stays marked, and is not written over.
- Yen, won and other currencies without a small coin are written without decimals in the window, the letter, the summary and CSV files.
- The card of an agent stands beside the drawing when the window is wide enough.
- The three demos in the browser show this version.

Fixed

- IFC files whose length unit is written inside another record keep it when they are saved.
- A name that a drawing sets letter by letter leaves no widths of its letters behind after Remove for good.
- The coloured ground of a text covers the hatch behind it in the window, as it does on paper.

## 1.3.0 · 2026-12-28

Roofs that stay on their walls, drawings in a turned coordinate system, and a closed shell that keeps its wall. Look at this first: a Shell without a face to remove gave the room inside instead of the wall round it. Open such parts and look at their weight again.

New

- Cut, Shell and the other features that need a body work on a block that stands beside the tree when it is the only one. With several, a message asks which one is meant.
- Walls around takes 6000x4000 and 6000;4000, and a corner can be typed as @5000<90.

Improved

- A roof from walls lies on the walls under its eaves. Walls under a gable may stand higher. When the walls under the eaves differ, a message names the lowest one and by how much.
- The check of a building finds walls, columns and beams that stand only partly in each other, and the same object twice at one place.
- Feature forms take a comma before decimals, and a click into a field selects a size with a unit too.
- The arrow keys go through the list of the Guided card.
- A new view on a layout shows long texts in blocks, dimensions and tables whole.

Fixed

- A shell that stays closed keeps its wall. An outward one asks for an open side.
- A roof stays on its walls when its slope changes or the walls get lower or higher. It hung in the air or stood in them.
- An overhang measured from the middle or the inner face of the walls leaves no wall in the roof.
- In a turned coordinate system, ROTATE by points or by a reference turns by the right angle, mirrored ordinate dimensions keep their number, and hatch angles, leader texts and tables follow the axes.
- Quick dimensions in a turned system start at the same points as in the world.

## 1.2.0 · 2026-12-28

Agents, money, reviews and files.

New

- The mesher and the BIM worker show the size of their download, can be stopped while they load, and can be removed.
- A project that a newer FormCAD saved says so when it opens.
- An agent can ask for the conversion of a price list into another currency.

Improved

- Agents on every computer can send and read the letters of every alphabet, and no message ends their way to the window.
- The currency that stands in a row of a price list goes first, and a dollar sign asks which dollar it is.
- An agent that changes the currency of a job without a rate is told what happened to the prices. A second conversion keeps the first amount.
- A damaged IFC file stays marked in the list of models.
- An agent gets the session key to FormCAD only, not to another program on the same port.

Fixed

- A removal finds names that are written with spaces between the letters or broken over two lines, and tells the places where they can still be read.
- Sheet numbers stay in the bookmarks after a removal.
- Objects on a layer that is not printed stay off the paper inside blocks and dimensions too.
- Colours inside a text are the ones that other programs show. Texts coloured inside with an earlier FormCAD show red and blue exchanged once; choose the colour again.
- In a shared review, new words win over a later change of the status, and a markup that somebody changed is not deleted by a person who did not see the change.
- The copy that FormCAD keeps before it writes over an IFC file is never written over itself.
- Two FormCAD windows in one browser no longer lock each other out after a reload.
- STEP parts with a name such as 1:20 keep it.

## 1.1.0 · 2026-12-28

The first steps, and Guided.

New

- Guided forgives slips of typing, understands wishes to change something that is there, and takes whole sentences in every language of the window. It also takes the language of the browser while the window is English.
- Guided knows Remove for good, Go to Sheet, Zoom and Volume, and Show me where rings the button in the open panel.
- Points of a length or an area that Escape took away come back with Bring them back or Ctrl+Y.
- Shell stands on the bar of the part.

Improved

- A click on another edge adds it to Round Edge. Edges at the back can be picked too.
- A click into a size selects it, also after a click on the button that opened the form, so that the typed size takes its place.
- In a narrow window the Guided card starts as its title line.
- MOVE takes a height for bodies.
- A place typed for a wall is shown as X and Y before it is taken.

Fixed

- Edges rounded with Model, Solid and bodies moved with MOVE stay so when a feature of the part changes.
- An expression in parentheses on the command line is sent with Enter and no longer cut at its first space.
- A part that is visited again after a drawing or a building shows its 3D view.

## 1.0.0 · 2026-12-28

Repairs that come first. Look at this first: an adaptive clearing with an extra stock on floors could cut deeper than its stepdown on the way down. Make such programs again with this version before you cut.

Fixed

- Adaptive clearing with stock on floors never cuts deeper than the stepdown.
- LISP is closed to agents at every prompt too, also for answers, functions of their own and files. For people nothing changes.
- A script of an agent that is cancelled is taken back whole, on every way it was started, and the next one can start.
- The report after a removal looks through every sheet, layer, link, field and note of a set of any size, and names each removed word that can still be read.
- An item with a waste takes its price from the price list. It had none, and the bid was too low.
- The exchange rate a job has goes before an older one of the bank, and a message says which one stays.
- Long names with letters of other alphabets in STEP files are readable in other programs.
- An open list takes entries that arrive late and keeps the choice.

## 0.99.0 · 2026-12-27

Guided is made anew: say in your own words what you want to do, and it finds the tool, explains it and starts it. The rest are repairs of drawings, files, steel and machining. Look at these first: programs with a stock to leave on floors that is larger than the one on walls.

New

- Guided understands whole sentences, in the drawing, the part, the building, the review and the takeoff. "Make the hole 8 instead of 5" or "how many metres of skirting board" gives the tools that fit, each with a line that says what it does, in every language of the window. A wish with several steps gets a tool for each step.
- "Use it" starts the tool, "Show me where" rings it in the window, and the card says what to click next while the tool runs. Escape goes back to the list.
- The Guided card stands in a lane of its own beside the drawing. In a narrow window it lies over the drawing and folds while a tool runs.
- The checks of a building find walls, columns, beams, slabs, rooms and objects that stand in each other, and openings that overlap.

Improved

- Names in STEP files keep the letters of every alphabet, and a placement that has only a made-up number takes the name of its part.
- MASSPROP measures regions as well as solids.
- QDIM follows the axes of a turned coordinate system.
- NEW, QSELECT and DSETTINGS typed on the command line open their windows.
- A new view on a layout shows long texts whole.

Fixed

- Adaptive clearing leaves the asked stock on floors when it is larger than the stock on walls. It cut the floor too deep. Make such programs again before you cut.
- Shop drawings carry the piece mark that the cutting files carry.
- The background of a text covers what lies behind it in PDF, PNG and SVG as well.
- DXF files keep their custom drawing properties, and texts in columns are written so that older formats keep the columns.
- A corner cut from a polygon in a sketch gets the size that was asked for, and the other sides stay.
- A graph that moves a value to the end of its range says so in the answer.
- A new part on a busy computer no longer keeps showing the body of the part before.

## 0.98.0 · 2026-12-27

Easier first steps in a part, and agents that find the right tool sooner.

New

- Fillet, chamfer, hole, shell, draft and sketch work on a body that BOX, a copy or an import made. It becomes part of the feature tree by itself.
- For a fillet or a chamfer the edges are picked one after another, without a key held down.

Improved

- A drawing tool started in a part says that it draws in the flat drawing, and offers to start a sketch or to show the drawing.
- The first list of tools reaches an agent at once, and a single command is described without describing all of them.
- An agent that asks for the edge at a point gets the edge that the point lies on, a circle too, with its distance.
- An agent that looks at the window hears which command runs, what it asks for and which dialog is open. Looking at a review asks nobody for permission; changing it does.
- The MCP server finds the key of an engine on this computer by itself when only the port is given, and answers clients that send no version header.
- A sheet scale is understood as 100, 1:100 or 1/100 on every way in.

Changed

- LISP is refused to agents and to Python macros, except at the prompt of a LISP command that waits for an answer, which 1.0.0 closes, and the answer names what to use: `formcad_steps` for drawing steps and `formcad_script` for scripts. For people nothing changes.

## 0.97.0 · 2026-12-27

Wrong results and lost work are repaired, and prices in other currencies are converted. Look at these first: bids with prices from lists in another currency, and roofs drawn from walls.

New

- Prices in another currency are converted. When a price list or a job holds more than one currency, a window asks which currency everything becomes, what an unclear sign such as $ stands for, and what each other currency is worth. Type the rate, or let FormCAD get the rates of the day.
- FormCAD goes online for rates only after you agree. The window says that it pulls one small file of the European Central Bank from the web, that nothing of your work is sent, and that the bank sees your internet address. The rates are for information; when a contract names a rate, type that one.
- Every converted price keeps its first amount, its currency, the rate and the source of the rate.
- Walls around take two typed sides such as 6000,4000, and wall corners can be typed as places: 8000,0 from the origin or @8000,0 from the last point.

Fixed

- A roof made from walls lies on the top of the highest wall, also with a slope and an overhang.
- Escape while counting keeps the marks that were already placed.
- When two people change the same markup, the words of both stay: the later ones in the markup, the earlier ones as a reply.
- Colours of parts inside blocks, dimensions and texts are shown and printed as they are in the file.
- The number shown while a dimension is placed is no longer printed.
- A script or a list of steps that is stopped stops at once and does not go on in the background.
- A click into a number field selects the number, so that a typed one takes its place. A comma works as the decimal sign for lengths.
- A damaged IFC file opens with a notice that says what is wrong with it.
- The `.bak` copy beside a file from another program stays the file as it was when you opened it. A second save wrote over it.

## 0.96.1 · 2026-12-27

The new BIM worker is here: install it from the message in the window, and large IFC models open quickly to the last element.

Changed

- FormCAD installs and offers BIM worker 0.9.0-4.

Fixed

- Remove for good takes away words that are drawn as a fill pattern, and tells when such a pattern elsewhere in the file still has them. A surname that stands alone elsewhere is told too.
- While a large IFC file opens, the plan beside the 3D view no longer shows the project from before.

## 0.96.0 · 2026-12-27

Large IFC models open quickly to the last element, and repairs of drawing, steel, machining and the window. Look at these first: programs of machining setups from the side or from below, and column splices with braces or beams at the same floor.

Improved

- The whole of a large IFC model opens quickly, not only its first part. Nine models of 5 to 49 MB that took 3 to 109 seconds to read now take 1 to 6; a tower of 17 MB with many bodies cut by others still takes 12 to 14. Faces with hundreds of corners, bent reinforcing bars, walls given as a skin, and bodies and colours the way older programs write them no longer wait for the geometry kernel. This is in BIM worker 0.9.0-4.

Fixed

- The work zero of a machining setup from the side or from below is where its name says. Programs of such setups change: make them again and check the zero before you cut. "Model origin" is now called "Part top, minimum corner", which is what it was.
- Column splices stand above the floor when beams or braces meet there, a beam at a column joint gets one connection instead of two, and the check of the steel names plates of two joints that stand in each other.
- Dimensions keep their ties when a polyline is rounded a second time, and DIMREASSOCIATE keeps the good ones.
- In a turned coordinate system RECTANG, POLYGON, XLINE, DIMLINEAR, DIMORDINATE, MTEXT, REVCLOUD and the rectangular arrays follow its axes. DIMORDINATE reads its coordinates, also after a file is saved and opened. DIMLINEAR with Vertical on a circle measures the diameter instead of 0.
- After a reload the part tool bar has all its tools. 14 of 20 were missing.
- While a large IFC file opens, the 3D view no longer shows the project from before.

## 0.95.0 · 2026-12-27

Repairs of bids, removal in PDF files, STEP files, agents and restarts. Look at these first: bids that went out as a workbook, and PDF files from which names were removed.

Fixed

- The takeoff workbook works out the right bid for a wall that is measured by its length and priced by its area. Excel gave another figure than FormCAD.
- Remove for good also looks for a name behind a label such as "Client:", for short names, and in links, layer names, page labels and form fields, and says where one can still be read. The name leaves the title of the sheet in the project, and the gap in the text no longer shows how wide each letter was.
- A STEP file with an odd number of quote marks no longer stops the engine.
- No message of an agent ends the agent server. Unsaved work was lost when that happened.
- A markup of a bid that an agent sends without its base keeps the base it has. Takeoff from a drawing says how many objects lie on hidden layers.
- A page that is reloaded while the engine starts is no longer locked out. Only the browser that had the page gets back in.

## 0.94.0 · 2026-12-26

Agents can show you the way, and every picture is new.

Added

- `formcad_guide`, a tool for agents: it finds the button for what you want to do, puts a ring round it, opens its panel and writes the next step beside it. You do the work, and the agent leads. A new skill tells agents how to guide a person.
- Pictures of 15 parts of the app in light and dark, in the README, the wiki and `docs/images`. `setup/make_pictures.py` takes them all again with one command.

Changed

- The agent skills, the MCP server's own description, the manual, the README and the wiki match this version.

Fixed

- A roof made from walls by an agent, by the API or by a lesson lies on top of the walls. It started at floor level, inside the house, unless a height was given.
- Schematics and boards have colours of their own in light mode. Labels, wires and symbols were too pale to read.

## 0.93.0 · 2026-12-26

Guided: a small card that helps you find your way while you work.

Added

- Preferences, Guided, with three choices: Off, New to CAD, and I know CAD. It is also in the Help menu and on the start page, and it is off until you turn it on.
- New to CAD explains the tool under the pointer in plain words and says what the running command wants next.
- I know CAD is a smaller card with the name to type, the place in the menus and the keys, for people who come from another program.
- What do you want to do? finds tools by plain words, such as round corner, and puts a frame round the button.
- Show me around leads through the parts of the window.

## 0.92.0 · 2026-12-26

Damaged IFC files are safe, and large ones open faster.

Changed

- FormCAD installs and offers the newest workers: 3D kernel 8.0.1-4, mesher 6.2.2608-3 and BIM worker 0.9.0-3. Install them from the message in the window or from the panels.
- Large IFC models show their first part much sooner: after 2 to 3 seconds instead of 17 to 18 in two test buildings. The whole model is there in about 11 to 13 seconds instead of 17 to 18.
- Solids with thousands of edges on one face are made in seconds, and STEP files with such faces open.

Fixed

- An IFC file with lines that cannot be read is no longer written over. FormCAD says so and saves under a new name. With an older BIM worker, which cannot see such lines, it keeps the original as a `.bak` file.

## 0.91.3 · 2026-12-26

You choose what typed coordinates mean.

Added

- Settings, Snaps and Tracking, Typed coordinates: whether `160,100` after a first point is a point in the drawing or a size from the first point. One choice is for rectangles with the pointer on the drawing, the other for the command line and all other commands. Until you change them, both read as before.
- `#160,100` is always a point and `@160,100` always a size. Scripts, routines and agents always read plain coordinates as a point.

Fixed

- A name removed from a PDF is also removed from its bookmarks when the marked box reaches the comma or full stop beside it. Before, it could stay readable there, most often on macOS and Windows.
- Agents see every parameter of a command when FormCAD runs from source on Python 3.14.

Changed

- FormCAD installs and offers the newer workers: 3D kernel 8.0.1-3, mesher 6.2.2608-2 and BIM worker 0.9.0-2. With this BIM worker IFC2X3 models can be made editable, and exported IFC files keep the ids of elements from other programs.

## 0.91.0 · 2026-12-26

An easier start, agents that see what they do, teamwork that holds, and files of other programs that are checked when they come in.

Added

- The first drawing starts in the units of your country, and the start page changes them with one click.
- One search finds commands, settings and the manual, which opens inside the app without a network. Buildings leave as IFC from the Export dialog.
- Every imported solid is checked. FormCAD compares its volume with the file where the file allows it, and names a body that came in damaged or in the wrong size.
- An export says what is not in the file, and What a File Leaves Out says it before you write one. Exported DXF and DWG drawings hold the edges of solids.
- STEP files keep the colours of single faces and the names of parts. SVG files keep their text, colours, line widths, fillings and repeated symbols.
- Agents get a short list of 15 tools and find about 1,000 more by search, with every parameter and its unit. Several steps are one undo, a dry run lists what would change, a read-only mode changes nothing, and pictures of parts, buildings, plans, sheets and layouts need no window.
- Teams join with one line of invitation. Two versions in one drawing are told to both sides.
- Every download has a complete list of its parts, with licences and hashes.

Fixed

- Object snaps, grips and the other drafting settings are remembered between starts, and the drawings of the last session open again.
- Damaged drawings give back what is left of them, or the backup copy, and the damaged file is kept.
- Computers with wrong clocks can work together, a lost connection is noticed in under 20 seconds, and nothing is lost after a crash or when two people add the first mark at once.
- An agent can no longer read files outside its folders through a project that names them as a template. Misspelt names are refused, replaced files are announced, and a cancelled call is stopped and taken back.
- A failed or cancelled kernel download says so and offers another try, with the size of the download.
- A price you type in the takeoff takes nothing from a price remembered under the same name.
- Portable mode keeps everything in one folder beside the program.
- When the engine stops, the page says so within seconds and keeps what you are typing. It refuses changes instead of losing them, and goes on with the recovered drawings when the engine runs again.
- Undo after saving into a PDF no longer takes back what a colleague changed there. Saving warns about places that are only marked for removal, and asks before it replaces another file.
- A scan is read before it is compared with its PDF. Words the reading is not sure of are listed as such.
- Words typed straight after drawing a cloud or another shape belong to it.
- Prices, quotes and crews that cannot be read in an imported list are named and left out, never taken as zero. **Check price lists you imported from CSV files.**
- LandXML roads keep their sharp corners and all their elements. A road that cannot be placed as the file says is left out and named.
- A core inside a room gets its own room, and the room around it keeps its name. A floor beside a partition that ends short has no slanting edge.
- Steel joints that slope and turn are cut to the face they meet, and plates stay clear of flanges. Joints that are left out or fail the check are named before anything is issued.
- Walls and doors inside a building go out of IFC export as internal.
- Find Holes and Pockets names the stock on top of the part, around bosses and outside the outline, and offers the operations that take it off.
- A plain save keeps the DWG or DXF version you chose in Save As.
- Typed sizes in Push or Pull such as `4in x 2-1/2in` give both sides their size, and a size that cannot be read is refused. A rectangle over the rim of a hollow box becomes a lid.
- With Fillet or another form open, a clicked edge or face goes into the field that waits for it.
- Commands typed while a sketch is still opening land in the sketch.
- Long words in a title block stay in their field, and a solid can be exported as an SVG, PDF or PNG picture.

Changed

- IFC files of steel frames are about 30 times smaller and written about six times faster, because equal bolts, plates and members share one shape.
- Panels are built when they are first seen, so the window is ready sooner.
- The tools of review, takeoff, civil and steel fold into menus in narrow windows instead of being cut. Tab stays inside dialogs, and small text is easier to read in every theme.
- The data folder is closed to other accounts of the computer.
- The Linux packages are smaller, because no library is stored twice.

## 0.90.0 · 2026-12-26

Review rounds, estimates, map grids and steel drawing sets.

Added

- Requests for information, submittals with stamps, review rounds and transmittals are in the Review area, with due dates, who is next, a history, and reports as PDF, XLSX, CSV and BCF. Several people can work on them, on the markups and on the sheets through one file in a shared folder, without a server.
- PDF review: names, prices and details can be taken out of a PDF for good, and the new file is read back and checked. Two whole issues are compared by number or order, with the words that changed, and the markups can be taken over to the new one. PDF layers can be switched, forms filled and stamps can hold fields. Sheets are numbered when a set is added, and sheet numbers in the text lead to their sheets.
- Takeoff has a price list to edit, import and export, labour from crews, markups and taxes by kind of cost, alternates, quotes side by side, other currencies, and a bid letter or proposal as PDF or Word document. Quantities are read straight from DXF, DWG and IFC files and read again when the file changes. The workbook works out its recipe materials, order list, hours and bid with live formulas.
- Civil sites know 5,627 map grids of the world, with the US state plane zones, found by country, state, name, number or place. Field books of total stations (RW5, FBK, SDR, GSI, JobXML) become points. Fire flow, hydrant tests, storms followed in time through pipes and ponds, named road cross sections, and a deed that shows its closure while you type.
- One step makes the drawing set of a steel frame, gives letters to the sheets that changed and fills a folder for the workshop. NC1 files become members. 1,908 sections. The arrangement drawing has the grid and its dimensions.

Fixed

- Saving markups into a PDF that somebody else changed meanwhile keeps their edits, moves and deletions. When both sides changed one markup, both versions are kept and marked.
- Stirrups with 135 degree hooks were cut too short, 1375 instead of 1575 mm for a 300 x 500 beam. **Check bar schedules made with BS 8666 or ACI 318 lengths and hooked links before this version.**
- NC1 files whose holes give no depth open again. Notches in hollow sections and angles are in the NC1 file. A member that cannot be made is named while the others are written.
- Steel beams that meet at a slant are cut along the face and coped far enough. End plates stop at the top of a column. A mark you type is kept. Shop drawings show long members at a readable size, and bar density is right in beams, columns and walls.
- A signed PDF asks before it is changed and offers a copy. A scan can be compared with the file it was printed from. An outline that crosses itself gives the right area.
- A recipe no longer counts one piece too many when a length divides evenly. A remembered price is used only when its unit and currency fit.
- The station table follows a changed profile. A straight grade prints no curve values. Exported contours hold no lines without length. Survey labels can be read on the ground.
- Map grids on old datums give latitude and longitude with the datum move. A water network at rest can be solved.

Changed

- A set of 200 sheets opens faster. Lists of a 600-member steel frame take about a second.

## 0.89.0 · 2026-12-26

Buildings: a plan to draw in, elements that follow their type, and complete IFC files with the BIM worker you already have.

Added

- Each storey has a flat plan to draw in, with the 3D view beside it: filled walls, door swings, and rooms with their areas. Walls, doors and windows can be dragged or moved by a typed distance, and dimensions can be locked. Walls around makes four walls and the room in them with two clicks.
- Project phases of your own, worksets, room types that make and keep floors and ceilings, room separators, ramps with landings, and walls that lean.
- Building sheets place themselves: the scale is found for the paper, and four elevations, two sections and a 3D view get their place. Long schedules go on over more sheets. Sheets carry revisions with a table and clouds, and the text of a published sheet can be searched.
- IFC files carry quantities, room boundaries, curtain walls in their separate parts, outside doors and windows marked as such, and the ids that elements brought from other programs.
- A building can be checked against an IDS file before you send it.

Fixed

- Columns and beams of every section have their true body in IFC2X3, IFC4 and IFC4X3 files.
- An element that cannot be written to IFC is named and left out instead of stopping the export.
- IFC2X3 models can be made editable. Stair flights, sloping walls, property sets, classes, phases and zones come along, and what cannot be edited stays as a fixed body of the right size.
- A door or window clicked onto a wall in 3D goes into that wall and not into the one behind it. A typed move of a wall is exact.
- An empty sheet page no longer covers the next drawing. Beam and Column use the steel profile you chose.
- Walls attach to every roof that lies over a part of them. A room around another room keeps its shape.

Changed

- A picked wall, door or column shows its type, sizes, rooms, layers and quantities at once, and IFC export is one click. The panels stay quick with very large models.
- A misspelt value of a building element is refused with the name that was meant. Scripts that sent unknown names now get an error.

## 0.88.0 · 2026-12-26

Drafting, sketching, parts, push and pull, printing and machining, with ten courses and a layout for phones and tablets.

Added

- Ten courses with 27 short lessons, one for each trade. FormCAD checks each step in the drawing, shows the move, can do a step for you, and goes on where you stopped.
- Typing: a coordinate system of your own (UCS) for points, angles and reports, and FILTER, SPELL, LAYTRANS, HELP, OPTIONS and about 220 more names an experienced drafter types. Typed lengths take parameter names. Scripts reach every option of -LAYER, and a mistake names its line. LISP routines can open dialogs.
- The Plot window shows the sheet large while you change it. CTB and STB plot style files are listed, edited and saved. Batch Publish takes sheets of other drawings, puts them in order and can write one file for each sheet. ETRANSMIT packs a drawing with everything it uses into one zip.
- In a part sketch the sizes you type while drawing stay as dimensions, drawn with dimension lines beside the shape. Size the Rest adds the ones that are still missing. Parameters may hold text, and expressions know conditions such as `if(screw = "M8", 9, 11)`.
- Make Drawing turns a part into a finished sheet in one step, with views at a fitting scale, all sizes, hole notes and a title block with material and mass. 79 everyday materials are found by name, grade or number.
- Edges, corners and lines drawn across a face can be dragged in Push or Pull. Ridge turns a flat roof into a gable, and Hollow opens a block into a box. A picked face shows one arrow and takes a typed distance, and size and volume of what is picked stay in view. A component can cut its own opening, and every copy does the same.
- The Print panel prepares a plate with one button: it turns each part to its best side, arranges the parts and shows what needs support and which walls are thin. Large parts are split into pieces with pins. Screws, nuts and fits get a gap that you set, and the plate opens in your slicer.
- New machine programs: a Fanuc-style lathe, and five-axis work for three control families. Routers cut a sheet in steps. 60 more simulation materials.
- Phones and tablets have a layout and a button bar of their own. You draw, select, turn and pull with your fingers.
- Dynamic blocks are changed with grips and in Properties.

Fixed

- The cutter no longer moves at rapid speed into standing stock. Operations for found holes and pockets start at the top of what still stands. The simulation tests rapid moves before the cut that follows them, and generating, previewing and exporting say when a rapid would hit metal. **Create and check programs again that were made with Find holes and pockets.**
- After the 3D worker ended or was stopped, the first change to a part could leave the solid and the saved file at the old size while FormCAD said ok. Files saved this way are put right when they are opened, with a message.
- A fillet or chamfer keeps every piece of its edge, however often the edge is cut.
- Dimensions stay tied when a corner is rounded, cut off, trimmed, exploded or joined, and FormCAD says when a tie is lost. Radius and diameter dimensions follow rounded polyline corners.
- A size in a stepped outline changes only its own side and the one opposite. It is no longer refused, and no side shrinks to nothing. Sketch Dimension takes small circles and short sides, and a polygon with round corners stays regular.
- Clicks made before a prompt appears are no longer lost. A typed length follows the pointer.
- Chinese, Japanese and Korean text plots without black blocks and is real text in PDF files. Colours inside a text stay beside Hebrew and Arabic. The scale in a title block follows the viewport.
- Programs for Fanuc-style and Haas-style mills write every number with its decimal point, and tool changes, coolant and approach moves are right. Inch feeds are right on Sinumerik-style and conversational controls. Tilted operations cut where the stock is. Stress at a point is right on the surface.
- Midpoints, corners and centres snap in 3D from the start. A number typed in the 3D view keeps its first digit.
- "Use this orientation" works, and plates written as 3MF keep their colours and say when a body is open.
- In the browser edition, drawn areas become solids again, and IFC files open after a restart of the page that keeps your drawings.

Changed

- A cut or hole goes into the part, whichever side its sketch lies on. Holes, copies and areas that miss the part are counted in a warning.
- New turning operations are set by the tip of the insert.

## 0.87.0 · 2026-12-26

Large files open faster, and FormCAD needs less memory.

Added

- A large IFC model shows its first part within seconds. The BIM models panel shows how far it is and can stop and go on.
- Reading a big STEP or IGES file can be stopped, and other 3D work goes on meanwhile.
- FormCAD shows a newer 3D kernel with its size. A download can be cancelled and says how it ended, and the kernel can be removed.
- FormCAD opens and exports the kernel's shape text (.brep).

Fixed

- LandXML files in map coordinates open again when they hold two or more manholes, or survey points and a manhole.
- External references keep their paths in every DWG version. Saving keeps the DWG version a drawing came in, from 2000 to 2018.
- A drawing file that was cut off is not replaced by the part that could be read.
- Objects in tilted planes stand at their right place and go back into their plane when saved. One object with an impossible size is left out and named, and the rest of the drawing opens.
- Tables are saved as tables in DXF of version 2007 and later. Tables and arrays are no longer lost when a block has the same internal name.
- Attributes keep a text style of their own, fields are saved for other programs as what they say, and dimension styles with two different arrows come through DXF.
- Names and texts in Cyrillic, Chinese, Japanese and other scripts are right in DWG files of every version. Splines keep their fit points, and dynamic blocks of other programs keep their parameters and grips when saved in the same version.
- Mirror without Merge no longer loses the original body on kernel 8.0.1.
- An IFC file with lines that cannot be read is no longer written over. This needs the next BIM worker.

Changed

- DXF drawings open about 3 to 7 times faster and save about 5 to 18 times faster, depending on what they hold. DWG drawings open up to three times faster. Large drawings appear on the screen in about half the time after the file is read.
- The 3D kernel and the BIM worker start when they are first needed. FormCAD uses about 300 MB less memory while you draw in 2D.
- With the next BIM worker, large IFC models show their first part much sooner and are complete somewhat sooner. With the next 3D kernel, solids and STEP files with thousands of edges on one face are made and opened several times faster.

## 0.86.0 · 2026-12-25

Daily work in each trade: drafting, sketching, PDF review, takeoff, buildings, steel and civil sites. Your work also survives a crash.

Added

- After a crash, FormCAD shows at the next start which drawings have unsaved work and opens them again, ready to be saved to their old place. If the engine stops while the window is open, FormCAD says so and starts again with one click.
- FormCAD asks before saving over a file that somebody else changed, moved or deleted since you opened it.
- Review a PDF, Takeoff, Civil and Steel begin on the start page, each with its own tools and first step. PDFs can be dropped anywhere or opened with File, Open, and Recent lists files saved anywhere.
- PDF review has its own workspace: thumbnails, bookmarks and search beside the sheet, one-key markup typed straight on the sheet, two sheets that move together, a markup list with sorting, filters, status and replies, and measuring with a live reading.
- Markups are read from and saved into the PDF as real annotations that other programs show and edit. Pages can be combined, split, turned, reordered, flattened and printed.
- Takeoff has walls with openings, drops, pitches, repeats, packs, feet and yards, summaries by trade, storey and zone, a comparison with the building, a workbook with live formulas and a PDF with coloured sheets.
- The part stays visible behind an open sketch, square to the face, and its corners, edges and centres can be snapped to.
- Sketches have a slot, a rectangle by three points, one dimension tool and edges that stay linked to the part. Sketches also stand on reference planes, made with a button.
- New 3D tools Offset Outline and Rotate or Copy. Typed lengths take units, a double click repeats the last push, and the tape leaves guides beside an edge.
- Walls can be split, trimmed, extended, turned and given a length. Floors, ceilings and roofs made from walls follow them, and a storey can change its height with what stands on it.
- Stairs outside the usual limits are named, with limits for several countries.
- Clashes keep their status, name and note between runs and after reopening. Comparing two versions of a model tells element by element what was added, moved, reshaped or given other properties.
- Steel has UK, US and more European sections, lasting part marks with quantities, cut lists and net weights.
- Civil sites have cut and fill between two surfaces, areas by slope and level, spot levels, contour labels, parcels from bearings and distances with a written description, sight distance on vertical curves and a check of pipes as laid.
- A list shows what is still running, with a button to stop it. The drawing then goes back to how it was before that step.
- Agents can edit walls, make floors from walls, arrange PDF pages, number steel and make cut lists. Answers name the unit, what failed and which names were wrong.

Fixed

- A slow or hanging 3D, mesh or BIM job no longer blocks saving, autosave or your other drawings. If the 3D kernel stops by itself it starts again, and most steps are repeated without you noticing.
- Shapes drawn in a part sketch keep their relations: rectangles stay rectangular, slots and fillets stay tangent, and polygons stay regular when corners are dragged or sizes change. Rounding or trimming a corner no longer distorts the outline.
- ZOOM and PAN work inside layout viewports and during other commands, Last picks the newest object, grips take typed values and options, TRIM and EXTEND take blocks as edges and a line drawn across the waste, and dimensions keep their size when a corner is rounded.
- Sheets of DWG and DXF drawings from other programs open, plot and save with their own size, place, scale, windows and layer settings. Drawings with doubled layout names open with every sheet kept. Plot style tables beside a drawing are used.
- Drawings from other programs keep more when saved: groups, reference paths, edited attributes and attributes of several lines, text masks and columns, dimension arrows, arc length dimensions, hatch links, leader links and wipeout layers. Curves of any degree open from DWG with their right shape, justified text stays in place in other programs, and 3D faces and meshes are shown and can be moved.
- A DXF file that was cut off opens with what is whole and says that objects are missing.
- Doors and windows stay in place when a neighbouring wall moves.
- IFC element ids stay the same every time a project is reopened, and issues carry the same ids as the exported file.
- Clash checks measure the exact distance between surfaces, find touching parts and count each pair once. Opening a BCF file keeps your own topics.
- Quantities of roofs, walls, slabs and beams come from their real solids in takeoff, schedules, life cycle figures and IFC files.
- A damaged PDF no longer blocks saving. Comparing sheets finds single digits in small text. Voice notes, pictures and attached files stay with the project.
- NC1 files follow the DSTV standard for slots, faces, angled ends, cope radii and grout holes. Bars follow their concrete when it moves or changes, and hooked links have their bent cutting length.
- Survey files in feet are read at their true size, point clouds are found again after closing, moving or copying a project, and LandXML keeps pipe sizes, levels, curves and hidden faces.
- Fillets follow an edge that a later cut splits, and say when an edge stays sharp. Roughing clears every flat face and names levels it could not cut. Wall thickness is measured correctly in the molding and machining checks.
- The command search shows the closest names first.

Changed

- Recovery copies are written a few seconds after your last change, and within about a minute while you keep working, instead of every 10 minutes. An interval you set yourself is kept, unless it is 10.
- In schedule formulas, the area of a wall is now the area without its openings.
- A numbered survey list without a title line is read as number, north, east, level, code.
- Making IFC2X3 models editable, keeping the ids of other programs' elements in exported IFC files, writing quantities of walls, slabs, roofs and beams into them and naming changed materials need the next BIM worker. Everything else works with the present one.

## 0.85.3 · 2026-12-24

Fixes for lost work, wrong toolpaths and drawings from other programs.

Fixed

- A DWG of version 2004 or later can be saved any number of times. Before, the second save stopped with "Internal Server Error". The draw order is kept each time.
- Saving to DXF, DWG or DWT asks first when the file cannot hold everything, such as solids, meshes, 3D curves, sketches or building elements. The drawing stays marked as unsaved until you agree or save it as .fcad.
- A save, export or plot that fails says why and leaves the file on disk as it was. Before, a failed STEP, IGES, 3DM, PDF, PNG or SVG export could destroy the file it was replacing.
- A fault in one drawing no longer stops autosave for the others.
- Adding a weld frame no longer deletes the bodies made before it. A drawing that lost a body this way gets it back at the next edit of the part.
- Pushing or pulling a face with its sides following no longer removes other parts of the body, and a stored body no longer replaces the one that was there.
- Find holes and pockets no longer takes a boss with a hole for a counterbore, so the toolpath leaves the boss standing. Bosses and pins on a pocket floor stay, open pockets stop at what stands beyond them, and blind holes reach their full depth.
- Round pockets with an island no longer run into the wall, and wide bores no longer leave a post in the middle.
- Mirrored blocks, arcs, polylines, hatches, texts and dimensions in DXF and DWG drawings from other programs appear on the correct side, with their attributes in place. Import such a drawing again if you saved it as .fcad before.
- Mirroring or scaling an arrayed block moves every copy, and exploding or editing a mirrored block keeps its texts, arrays and hatches in place.
- Multiline and multileader styles from other programs are read and saved, and a PDF sheet whose file is missing stays in the drawing as a placeholder.
- On Linux, EnergyPlus and other programs that the installed app starts use the libraries of the system, so energy simulations run. If EnergyPlus cannot start, the Perform panel says why.
- Agents and macros can no longer read files outside the folders you granted, whichever way a command, tool or drawing names the file.
- WELDMEMBER works on frames whose members have no ids.

Added

- A toolpath made by Find holes and pockets warns when it would cut into the finished part, and a pocket says when its cutter is too wide to clear all of it.

Changed

- The Linux packages no longer contain GNU Readline, which FormCAD never used. A build stops if a library that must stay out gets in, and the third-party notices name the system libraries the engine can hold.

## 0.85.2 · 2026-12-24

Licence details of the optional downloads. The app works as in 0.85.1.

Fixed

- The parts lists published with the 3D kernel, the mesher and the BIM worker name the licence of the whole download and of every part in it.
- The README no longer names DWG tools to install: FormCAD reads and writes DWG itself.

## 0.85.1 · 2026-12-24

The new build of the 3D kernel, 8.0.1-2.

Changed

- Install kernel downloads build 8.0.1-2, and FormCAD offers it to everyone who has an older one. It cuts holes into parts with many of them faster and keeps the colours of single faces in STEP and IGES.

Fixed

- Colours of whole bodies in STEP and IGES look the same in FormCAD and in other programs. Before, files went out lighter and came in darker.
- A solid that was shown before no longer stops the kernel when it goes to 3DM or a tool that bends it.

## 0.85.0 · 2026-12-24

IFC in the installed app.

Added

- Install BIM worker in the BIM models panel now downloads the worker, release 0.9.0, on macOS, Windows and Linux. With it an installed app opens, links, edits and saves IFC files and runs IDS checks, clash checks, model checks and comparisons.

## 0.84.1 · 2026-12-23

Fixed

- Right-clicking the window no longer opens the browser's menu (Back, Refresh, Save as, Print). Text fields and the terminal keep Cut, Copy and Paste, and FormCAD's own right-click menus work as before.
- Refresh, Back and closing the window no longer lose a voice note of a review unasked. While one is recorded, and until it is pinned to a sheet, those keys and a mouse's Back button leave the page alone and closing asks first. A note that could not be pinned, because a command was still running, is kept for another try.
- On a Mac, Quit FormCAD (Cmd+Q) asks about a voice note and about unsaved drawings first, as the close button does. Before, it ended the app at once.

## 0.84.0 · 2026-12-23

SolidWorks parts open with their feature list.

Added

- SolidWorks parts made of extrusions, cuts, full revolves, drilled holes, chamfers of round edges and copies in one row open with their features and sketches, ready to edit. Of 31 sample parts 19 do.
- The rebuilt part is compared with the solid in the file. When volume, area or size differ by more than 0.01 percent, or a feature is not known, the finished solid opens as before and the import notes say why.

Fixed

- Windows: Python macros did not start when FormCAD ran from source, or when the Python chosen in the preferences belongs to a virtual environment.
- macOS: Python macros did not start with a Python from Homebrew or python.org, so not when FormCAD ran from source.
- The engine tests no longer wait for a keychain on macOS, and they keep out of the key store of the system everywhere.

Known issues

- Sketches come without their dimensions and constraints. Fillets, splines, sweeps, lofts, sheet metal and parts with several bodies come as finished solids. Mates of assemblies are not read; every part stays where the file placed it.

## 0.83.0 · 2026-12-23

Large IFC files open several times faster, and more of FormCAD is checked on macOS and Windows.

Improved

- IFC: a file of 44 MB opens in 5 s in place of 45 s and needs a quarter of the memory, on two cores. Models of plain bodies gain most; elements with openings, arcs and sweeps take as long as before. This comes with the BIM worker built from this version.
- 3DM: solids in blocks placed with unequal scales come in. Blocks that are empty, linked or missing are named in the import notes.
- The app's pages carry a content security policy: they run FormCAD's own scripts and talk to FormCAD's own engine, nothing else.
- The engine tests run on macOS and Windows too, and every frozen engine is started, draws, saves a DWG, opens it again and exports a PDF.
- 49 new tests for buildings, IFC, ground, roads and water, with values from hand calculation or published formulas.

Fixed

- IFC: mirrored types came in inside out, and some closed bodies had faces turned inwards, which made their volumes wrong.
- Windows: what a Python macro prints had doubled line breaks.
- The table of a site with one parcel says "1 lot".

## 0.82.1 · 2026-12-23

Faults that two outside reviews found, and plain words about IFC.

Improved

- `convert` and `run --export` on the command line also write STEP, IGES, Parasolid text, 3DM, STL, OBJ, 3MF, GLB and PLY.
- Tables of other programs in DXF and DWG files come in as FormCAD tables with their cells.
- The home screen shows IFC only where a BIM worker runs or can be installed, and the README says that none is published yet.

Fixed

- Tables of other programs were left out of DXF and DWG drawings.
- The command line told people to rename an IFC file to `.step`, which cannot work.
- A second tab of the same browser takes over once the first is closed. It showed a home screen where nothing worked.
- A second browser says where FormCAD is open, in place of a home screen where nothing worked.
- The engine's log held the session token and the window key. It names neither now.

## 0.82.0 · 2026-12-22

Revit projects open as buildings, JT files open, faces carry materials and pictures, you decide what each agent may do, and the whole interface speaks 29 languages.

Added

- A Revit project opens as a BIM project: walls with their layers, doors, windows, floors, ceilings, roofs, columns, beams and bars as editable elements where the shape agrees within 3 mm, everything else with its own shape, colours and data. Storeys, grids, rooms, plans, sections, elevations, 3D views, schedules, texts, dimensions, tags and sheets come over. The import report counts what is editable, what is a shape and what is missing.
- JT files open, versions 8 to 10, with exact solids where the file has them.
- A material or a picture goes on a single face, with a size, a turn and an offset. It shows in the 3D view, in assemblies and in renders. GLB, OBJ and 3MF write and read it.
- Outside agents ask with Decline, Allow once, Allow until FormCAD closes and Always allow this agent. Writing files is asked apart from changing a drawing, one folder at a time. Preferences, Agents lists every permission and takes it back.
- Help, Report or Review, and Send a review in the engineering sections, open a filled-in issue on GitHub in your browser. FormCAD sends nothing itself and leaves out names, files and places.
- Your own size tables for gauges, beams, channels, tees, tubes, angles and hollow sections, from CSV or Excel.
- FormCAD stands under "Open with" for the files of other programs it reads.
- Serif, typewriter and bold print on scanned sheets is read.
- Solids and meshes are copied to the clipboard and pasted into another document.
- When a newer kernel, mesher or BIM worker is out, the app offers it and asks first.
- Two plumbing fixtures: a washing machine for 6 to 12 kg and a toilet with a 9 litre flush.
- STEP and IGES keep the colours of single faces (kernel 8.0.1-2).

Improved

- All texts of the interface, the prompts of the everyday commands and the common messages of the engine are in 29 languages. The meaning of an option stands beside it; options are still typed in English.
- The home screen runs from right to left in Arabic.
- Adding a hole to a part that already has many takes about a third of the time (kernel 8.0.1-2).
- Views of large imported buildings are drawn two to five times faster. A note says how far a sheet is, and the project stays free meanwhile.
- A building goes into DXF and DWG as the floor plans of its storeys at true size.
- Files that hold only meshes open in the 3D view.
- The readers of assembly lists and of layers, styles and views in drawings from release 2 to R12 were written again from sample files and public format descriptions.
- SketchUp files saved before version 2021 bring their pictures.
- Standard values of bending shapes, discharge units, conduit fill, conductor resistance, steel sections and tap drills were checked against named sources. Two were corrected: bending dimensions go in steps of 5 mm, and the fault factors of PVC cables above 300 mm2 are lower.

Changed

- "Allow all outside agents" of earlier versions covers drawings only now. Files are asked, and an agent saves in place only in a granted folder.
- On Windows, DXF and IFC files go back to the program that opened them before FormCAD was installed.
- Colours of whole bodies in STEP and IGES are written and read as other programs do (kernel 8.0.1-2). Files of other programs look lighter than before.
- A team server has to run 0.82.0 for pictures on faces.

Fixed

- The status bar and Properties show the settings of the drawing in front. They kept those of another drawing, and missed a layer that a command made current.
- A new building opens at the size of a house also on a fast computer. The view could stay 20 cm wide, and the first wall came out a few centimetres long.
- A document that an agent opens right after the start comes to the front.
- The head of the Properties panel was squeezed since 0.7.0.
- Clash checks find walls, slabs and boxes whose faces lie in one plane.
- A height typed for a wall that is bound to a storey takes effect, or is refused with the reason.
- The parts of an assembly go into STL, OBJ, GLB, 3MF, PLY and 3DM files. Every export names what it leaves out.
- Exporting a solid to 3DM after it was shown no longer ends the kernel (kernel 8.0.1-2).
- A damaged mesh can no longer end the engine.
- A DWG file of release 2000 that is cut off is refused. It opened as an empty drawing.
- Names of layers, blocks and styles are never translated.
- Cut faces show in a cropped section view and between break lines (kernel 8.0.1-2).

Known issues

- No BIM worker has been published yet, so an installed app cannot open IFC files. Building in FormCAD and opening Revit projects work.
- The rarer prompts and messages, and those of the workers, are still English. No native speaker has read the translations.
- Curtain walls, stairs, railings and ducts of a Revit project come as shapes that cannot be edited. Projects of 2022 and 2024 were tried.
- Large models take minutes to go into a 3DM file, and the kernel does nothing else meanwhile.

## 0.81.0 · 2026-12-22

Two reviews of the whole app, the faults they found fixed, and everything new in 29 languages.

Added

- Reviewing together: a plan set of up to 32 MB goes through the team server, or a colleague points it at an own copy.
- Clear print on scanned sheets is read, so those sheets are numbered and searched. It works offline and takes some seconds a sheet.
- Bars that the concrete design asks for are placed in one step. A drawing of the bars of a beam or column is made in one step too.
- A bar set is moved, spread and lengthened by dragging it in the view. Extra bars round openings of a slab are an option of the mesh.
- BS 8666 shape codes in the bending schedule for the shapes FormCAD bends.
- A whole storey, or everything picked, is copied to several storeys at once.
- Make Building from Bodies: bodies pulled up with the mouse become storeys with walls, slabs and a roof.
- Files dropped on the window open, one or several at once.
- Window has an entry for the Team panel.

Improved

- The texts of everything added since 0.69.0 are translated into 29 languages.
- One change in a building of 10,000 elements shows in about half a second. Dragging in an assembly of 200 parts runs at 15 steps a second or more. Neither needs a graphics card.
- Every command that asks for objects takes clicks in the 3D view.
- The Steel panel has five tabs, labels in the building panels wrap, and their tables fit the panel.
- Markups are easy to pick, move as a whole and are resized on the sheet. Yellow, orange and black are new.
- Tap drills of coarse threads follow ISO 2306.
- Agents can do all site work, and can write exports inside the folders you granted.
- The manual, the wiki and the agent skills cover everything since 0.69.0.

Fixed

- Security: a drawing can no longer name a program to start for an energy calculation, and a hostile BCF file can no longer write outside its folder on Windows.
- Sharing a drawing no longer tells the others where its linked files lie on your computer.
- Python macros run again in the installed app. None had since 0.69.0.
- Damaged and hostile files of every kind are refused with a sentence instead of an error, a hang or full memory.
- The overall dimensions of a plan measure the structure only. A door that opens outwards made the building longer.
- Bars no longer run through openings of slabs, footings and walls, and the bending schedule counts them right.
- Weights and stiffnesses in the frame analysis count the root radii. They were up to 5 percent low.
- Undo, redo, copy, select all and Delete work while the command line has the focus and is empty.
- Select all and Delete on 100,000 lines takes 2 seconds instead of up to 2 minutes.
- Dragging the gumball changes the document and not only the picture.
- DWG keeps the draw order from version 2004 on. Block attributes that are off in a file stay off.
- The profile and the sheets of a road follow when it gets longer or shorter.
- Panels show nothing of the project that was open before, and every field starts fresh.
- Copies of a wall on other storeys bring its doors, windows and openings.
- The text of a sheet note no longer runs commands.
- Hidden lines are no longer drawn over visible edges in drawing views.
- Realtime pan and zoom work.
- Two people who make something at the same moment no longer get the same number, and both keep their survey points.

Known issues

- Long help sentences in the building and site panels, and messages of the engine, are in English in every language.
- Revit projects open as shapes only. Text in serif or typewriter print on scanned sheets is not read.
- Only whole bodies take a material. A single face takes a colour.
- Opening files by dropping them on the desktop window has not been tried on macOS or Windows.

## 0.80.0 · 2026-12-22

Roads, junctions, parcels, storm water, water supply and survey, drawn in the view and on sheets.

Added

- Draw a road in the view: click its corners, then drag them. Give it a profile that follows the ground, and drag the profile points in a chart. Profiles have vertical curves.
- Road junctions with rounded corners. A side road that stops up to 12 m short is brought to the main road.
- Roads are cut into the ground, and the finished ground follows every later change to a road.
- Lanes that widen, or take their level, from another line.
- Parcels: draw them, find them from boundary lines and roads, divide them into lots by area and frontage, split them, and list areas, bearings and lengths.
- Parking layouts with stall angle, aisles, islands and accessible stalls.
- Plan and profile sheets with match lines, cross section sheets and table sheets, published as PDF, DWG or DXF.
- Rainfall curves, time of concentration, street inlets, storms with infiltration, detention ponds, and water supply networks with pumps and tanks.
- Survey points from text files and from DXF and DWG drawings, with groups, styles by code, lines from field codes, and traverse adjustment by the compass rule or least squares with a closure report.
- Put the project on the map with 191 built-in grids or your own, and bring GeoJSON, shapefiles and GeoTIFF elevation in and out.
- LAZ and E57 point clouds open without extra software.

Improved

- The Site panel has six tabs, and everything with a place can be drawn in the view.
- Point clouds show more detail as you come closer, up to 3 million points at once. Every point is kept.
- Large sites are much faster: a 5 km road over 200,000 points is made in about 1.4 seconds instead of about 18.
- IFC 4.3 files carry vertical curves, pavement and the place on the map.

Fixed

- Side slopes no longer fold over each other at sharp inside corners.
- One slope that missed the ground no longer removes the slopes of the whole road.
- Survey drawings whose objects lack class names were refused. A level that is far from all others is now named and left out of the surface.
- The 3D view could stay black when a project opened while the view was still loading.

Known issues

- Drainage, pond and water supply results match published examples, but an engineer must check them before use.

## 0.79.0 · 2026-12-22

Buildings with named types, notes on sheets, services that join by themselves, and heat loss for each room.

Added

- Named types for walls, slabs, roofs, ceilings, doors, windows, columns, beams, stairs, railings and curtain walls, with layers, sizes, fire and heat data. Change a type and every element of it follows; a value you set on one element stays yours. Types go to IFC and come back.
- Doors and windows in curved walls, wall profiles you drag, walls attached to roofs and slabs, dormers, roof and slab openings, shafts, ceilings, stairs with winders and railings that sit on them.
- Hipped roofs over any outline, also with sloping inside corners, and with a slope or gable for each edge.
- Dimensions, notes, tags, levels and detail lines placed on a sheet with the mouse; they follow the model. Movable section and elevation markers, callouts, view templates, keynotes, area plans and legends.
- Rooms that follow their walls, room finishes, departments and zones.
- Linked models by shared coordinates, by hand, or origin on origin; true north; saved positions. Copy levels and grids from a link and get a list of what moved there.
- Schedules can list linked IFC models beside the building, and also types, zones, fittings, circuits and electrical panels.
- Ducts and pipes that join by themselves with bends, branches and reducers. Flows add up from the terminals, fittings lose pressure, and the panel shows the hardest terminal to reach and what to balance.
- A route around columns, beams and slabs, a clash check for services, openings cut for runs, drains laid to a fall, and insulation with its heat loss.
- Electrical: panels, circuits, devices, conduit and tray, a load schedule by phase, voltage drop, conduit fill, and cable sizing from a table you enter.
- Energy: the layers of your own types or a construction you give, walls and floors that pass heat between rooms, four kinds of heating and cooling besides ideal air, and a heat loss for each room.
- Twenty ready pieces of furniture and fittings with sizes you can set, and objects from OBJ or STL files.
- New drawing tools show a preview before you click, and agents can do the same through six new tools.

Improved

- Walls join by the function of their layers at corners, T joints, crossings and where several walls meet, and no corner is counted twice in volumes.
- Hidden lines are right inside one element too.
- COBie has all its columns, with zones and systems filled.
- A linked IFC model can be made editable whole: what has no parameters comes in as an editable mesh.
- A building of 10,000 elements opens, redraws after an edit and draws a plan much faster.

Fixed

- Reinforcing bars were a thousandth of their size in exported IFC files.
- Slabs read from some IFC files sat one thickness too low.
- A window counted for the room above as well in the energy model.
- A room around a core was exported slightly too small.
- Schedules of ducts, equipment and site objects did not work on a sheet.

Known issues

- FormCAD writes the energy model as an EnergyPlus file. No simulation with the new systems has been run yet.
- Route around shows only a straight line until it has found its way.

## 0.78.0 · 2026-12-22

Price a job from its drawings, see what a new issue changes, and detail more steel and rebar.

Added

- Price a job from a PDF with the mouse alone: add a set, number its sheets, measure with clicks that snap to the drawing's own lines, give items a recipe, and read the bid with overhead, profit and tax.
- A new issue of the drawings: choose the earlier and the new set and see, item by item, what changed in quantity and cost. Changed places are lit on the sheet. Carry the measurements over, and the ones to look at again are flagged.
- Symbols you box are searched on the lines of the drawing, also turned, mirrored and at other sizes. You keep or drop each find before anything is counted.
- Lettering that was drawn as lines is read, so sheets plotted without real text can be numbered. Find in the sets searches every sheet.
- Drag the corners of a measured area or length, add or remove corners, and cut a hole out of an area. Move, resize and recolour markups the same way.
- Draw a region with its own scale, and check a sheet's scale against a known length.
- Bent plate connections for beams that meet a column or beam at an angle.
- Your own set of partial factors for connections, kept on your computer and stored in the project that uses it.
- Camber, length tolerance and marking for steel pieces, written into the NC1 files. Bent plates carry their fold line.
- Drawings of every plate, angle and member in one run, with equal pieces drawn once.
- Project lists of members, plates and angles, bolts and welds with totals, also as an Excel file.
- Steel stairs, ladders with a cage, and handrails, built from real members.
- Bars for stairs, corbels, wall corners and junctions, door and window openings, column starters in a footing, and pile caps.
- Couplers instead of laps from a bar size you choose, counted in the bar list.

Improved

- Comparing two sheets lines them up first, also when the new one is moved, scaled or turned. If it cannot, pick the same two points on both.
- Pictures appear in the annotated PDF and the punch report as pictures, PNG files with see-through parts included.
- Every connection type now has strength checks, and the panel says what each check leaves out. The assembly and arrangement drawings show how far each connection is used.
- A legend shows each takeoff item in its own colour.

Fixed

- DXF and DWG sets could not be shown in Review, and inch drawings measured 25.4 times too short.
- The bar list added laps that were not in the drawing. It now adds up to the bars that are drawn.
- Changing an item could overwrite its labour price with the one in the price list.
- NC1 files of plates gave the weight of the piece where the format asks for the weight per metre, and solid round and flat bars had the wrong profile code.
- The text of the main button in a panel could not be read while the pointer was on it.

Known issues

- Connection and reinforcement results are working aids. An engineer must check them before use.

## 0.77.0 · 2026-12-22

Large assemblies that stay quick, richer parts and drawings, and shop work from any solid.

Added

- Make a mate by dragging a face or an edge of one component onto another. FormCAD offers the mates that fit, shows the result, and writes the mate when you agree.
- Make exploded steps by dragging components apart, or let FormCAD suggest all of them.
- Flexible sub-assemblies at every level, also when the sub-assembly is drawn in other units.
- Mirror components: the same part turned where that is enough, a mirrored part file where it is not.
- A part edited in its assembly can follow a face or the holes of a neighbour. Freeze links one by one or all at once, and bring them up to date from the assembly.
- Lofts through a closed ring of sections and along guide curves, face fillets, full rounds, and fillets whose radius changes along the edge.
- Layout patterns: repeat a feature on the points of a sketch, along a curve, over an area or from a table.
- Wrap a sketch or text around a cylinder, raised or cut. Tapered holes.
- Standard sizes for clearance holes, counterbores, countersinks, screws, nuts, washers, square and rectangular tubes and angles. Every table names its source.
- Drawings: broken-out sections, hole callouts, ordinate and baseline sets, dimensions taken from the features, and weld symbols. All follow the model.
- Parts lists with the configuration and your own columns. Lists and balloons follow when parts come and go.
- Find holes and pockets in any solid, imported ones too, and make the operations for them.
- Drilling cycles in the Sinumerik-style and conversational posts, with cutter compensation and work offsets in the conversational one.
- Tool library import and export as CSV, JSON and tool table.
- Moulds: cooling channels, ejector pins, sprue, runner and gate as real geometry, checked against the part.

Improved

- Assemblies of 200 parts open, solve, explode and report overlaps in a moment. Overlaps of the same two parts are listed together.
- Changing or adding a feature near the end of a long part no longer rebuilds its start.
- A feature that fails says what to do about it.
- Hole tables read countersinks, counterbores, threads and tapers, also in views of an assembly, and leave out holes you cannot see.

Fixed

- Automatic balloons on a large assembly placed none.
- A view of a large model sat beside the place where it was put.
- An edge picked for a mate could stand for another edge.
- A tapered cut into the face it was drawn on removed nothing.
- Cutter compensation in the control started on the contour, without a lead-in.
- Dwell times in the Fanuc-style, Haas-style and Sinumerik-style posts were written in the wrong unit or word.
- Check boxes that do not apply to a feature stayed visible in its panel.

Known issues

- Dragging a component in an assembly of 200 parts runs at five to six steps a second.
- No machine has run the new drilling cycles. Try them in the air first.

## 0.76.0 · 2026-12-22

Model by dragging: push and pull faces, draw on the model, and reuse components.

Added

- Push and pull any flat face with the mouse, on your own parts and on imported solids. Drag, or click and move, or type a distance. Every pull is one feature that you can edit later.
- Drag a round face to change its radius, and drag an edge to round or chamfer it. The result shows while you drag.
- Draw lines, rectangles, circles, polygons and arcs straight on a face or on the ground, with help lines along axes, edges and points. A line across a face splits it. Pull a closed area at once.
- Draw freehand: a rough stroke becomes clean lines and arcs.
- Several bodies in one part, each with its own features in one tree.
- Groups and components. Place copies, edit one where it stands with the rest dimmed, and every copy follows. Make a copy unique when it should not.
- An Outliner with bodies, groups, components, scenes, paint, sun, section boxes and site photos.
- Move or copy bodies from corner to corner, and type x5 for five copies in a row.
- Sweep a round, square or drawn shape along edges by dragging.
- Tape measure with guides, section boxes with handles, and paint for single faces.
- Walk through a model at eye height. You climb steps, fall off edges and do not pass through walls.
- Shadows fall on the model itself, not only on the ground.
- Match the view to a site photo, so that you model on top of it.
- Eleven kinds of trees, people, vehicles and street furniture, placed with the mouse, and smooth forms in the Concept area.
- Section Analysis: area and centre of the cut through each body.

Improved

- Scenes move smoothly from one to the next, and keep their section box.
- The Solid, Sketch and Graph menus: every entry runs. Project and intersect edges into a sketch, move, offset and delete faces, patterns and joining of bodies are commands.
- New from Template opens the templates, Open Sample offers the three samples, and the default save version is kept.

Fixed

- Zoom to Fit cut the model off when you looked straight down.
- A preview could make later changes fail with "No shape in the worker".
- A cut that ended a hair before the far side left a thin skin.
- The menu entry for an update check is gone. FormCAD makes no such check.

## 0.75.0 · 2026-12-22

Several people can work in one drawing or part at once, and the browser edition keeps your work and starts without a network.

Added

- Work in one drawing, part or project with several people at once, on your own server. Every change reaches the others in a moment, and everyone ends with the same document.
- See who is here: names, colours, pointers in the drawing and in 3D, selections and the command they are in. Click a face to follow that person's view.
- What someone is editing is held for them. You can also hold a selection for as long as you need it.
- Undo takes back only your own changes. When someone changed the same thing since, FormCAD says who and leaves it alone.
- Keep working when the network drops. Your changes wait, are saved with the file, and are sent when the server is back.
- History with authors and times. Name a version, compare it with now, open it as a copy or restore it. A restore is one step of Undo.
- Two tokens: the editor token to work, the viewer token to look only.
- Site, concept, systems, sheets and takeoff are shared, as the building model and the review already were.
- The vault connects to the team server: send and fetch versions, lock a file for everyone, and see when both sides changed. A broken transfer goes on where it stopped.
- In the browser: autosave, and the drawings you had open come back after a crash or a closed tab.
- In the browser: FormCAD starts without a network after the first visit, and offers a newer version when there is one.
- In the browser: IFC files open, show in 3D and save.

Improved

- The Team panel is there for every document, no longer only for BIM projects.
- A team server that restarts keeps its tokens, so nobody has to join again.
- In the browser, parts that need the desktop app say so in one sentence.

Fixed

- Opening an IFC file with Open said that it held a STEP model.

Known issues

- Live editing was tested with several programs on one computer, not yet between computers. The browser edition cannot join a team server.
- Files a project points to, such as linked IFC models and PDF sets, are not sent through the team server.

## 0.74.0 · 2026-12-22

Sheet sets, drawing standards, PDF pages as real geometry, and a working clipboard.

Added

- Sheet sets. Collect the layouts of many drawings in one set, group them, put them in order and number them. A sheet list in a drawing and the texts of the title blocks follow the set.
- Publish a whole sheet set, or the sheets you pick, to one PDF with a clickable index, bookmarks and sheet numbers. Package it as a zip with every outside drawing, image and PDF the sheets need.
- Import a PDF page as drawing objects: lines, circles, arcs, curves, fills, text and the PDF's layers, at the scale you state.
- Snap to the lines of an attached PDF: ends, middles, centres, perpendicular and tangent points.
- Attach TIFF and BMP pictures, fax-packed scans among them.
- Linetypes with words and shapes inside, such as a gas line, show them on screen and in plots, and keep them in DXF and DWG. Seven more come with FormCAD.
- Drawing standards. Check a drawing against the layers, linetypes and styles of your office, fix one difference or all of them, and take the fix back with Undo. Check a folder of drawings from the window or the command line.
- Cut, Copy and Paste of drawing objects, also into another drawing, with Copy with Base Point, Paste as Block and Paste to Original Coordinates.
- Draw order: bring objects to the front, send them to the back, above or under others, and hatches to the back.
- Isolate or hide objects, select similar objects, and add another like the selected one.
- Delete Duplicate Objects removes copies that lie on each other and merges overlapping lines and arcs.
- Scale, justify and number texts, and join single-line texts into one multiline text.

Improved

- Sketches with thousands of constrained objects stay quick to change, and a dimension that does not fit is refused in under two seconds.
- Dragging a corner of a large constrained sketch is about ten to thirty times faster.
- Auto-constrain takes up to 1,000 objects instead of 200.

Fixed

- Ctrl+C, Ctrl+X and Ctrl+V did nothing in a drawing.
- Menu entries for draw order, isolation, duplicates, area, tolerance, block description and annotative objects called commands that did not exist.
- Interlaced PNG pictures plot.
- Text used only by the second or a later drawing of a published PDF no longer has missing letters.
- Drawings published without being open show their outside drawings.
- Dash patterns that begin and end with a dash start in the right place in plots.
- The field that counts blocks no longer always says 0.

## 0.73.0 · 2026-12-22

FormCAD opens SolidWorks, Parasolid, ACIS, SketchUp, Revit and Grasshopper files, and DWG files open and save about four times faster.

Added

- SolidWorks parts, assemblies and drawings open (`.sldprt`, `.sldasm`, `.slddrw`). Parts come in as solids, with their configurations; assemblies with every part in its place; drawings with the lines their sheets store.
- Parasolid files (`.x_t`, `.x_b`) and ACIS files (`.sat`, `.sab`) open as real solids, and solids export as Parasolid text (`.x_t`).
- SketchUp models of versions 6 to 21 open (`.skp`), with groups and components, layers, colours, loose lines and texts, as meshes in true size.
- Revit projects, families and templates open (`.rvt`, `.rfa`, `.rte`): the levels, the project information, the version, and the 3D elements as meshes on a layer per category, with their material colours.
- Grasshopper definitions open as a graph (`.gh`, `.ghx`), with wires, sliders, panels, groups and notes. Components FormCAD does not have stay as placeholders with their wires. Scripts are kept as text and never run.
- 3DM files bring their blocks with every placement, groups, texts, dots, subdivision bodies, named views and pages.

Improved

- DWG files open and save three to four times faster. A 1.1 MB drawing of 25,000 objects opens in about 5 seconds, and 100,000 lines save in about 8.
- Objects in a DWG that FormCAD cannot decode are drawn from their stored picture, and go back into the file unchanged when you save it in the same DWG version.
- The Open and Import lists show every type that opens.

Fixed

- A single empty line in a 3DM file no longer stops the whole file.
- Old polylines and multileaders keep their form when a DWG is opened and saved.

Known issues

- SolidWorks feature history, Revit parameters, views and sheets, and SketchUp textures are not read. Revit files were tried from versions 2022 and 2024 only.

## 0.72.0 · 2026-12-22

Tools have names, the window follows the document you are in, and two guided sessions teach the basics on real work.

Added

- Tools have names. Every workspace shows its tools above the drawing in named groups, and the name of a group opens everything else in it. If you have used FormCAD before, you keep the icons down the side; Window, Tool Names or Preferences, Workspace switches between the two.
- Two guided first sessions on Home: draw and dimension a small plan, and make a bracket. Each step watches your document and goes on when you have done it. You can skip a step or leave at any time.
- Six ways to orbit, pan and zoom the 3D view with the mouse, the direction of the wheel, and zoom towards the cursor or the middle, under Preferences, 3D Navigation. The wheel settings also apply to drawings.
- A 3D mouse can be connected where the window offers a device interface, with speeds for pan, zoom and orbit and a setting to follow only the strongest axis. It is off until you connect it.
- With the 3D view focused, the arrow keys orbit, Shift with an arrow key pans, and plus and minus zoom.

Improved

- The workspace follows the document: a part opens in Part, an assembly in Assembly, a building in BIM, a layout in Drawing. The lock beside the workspace name keeps one workspace for everything, and a workspace you choose by hand is remembered for that document.
- The side panels fit the workspace, and an empty building opens on Model with its tools in reach.
- The 3D view is remembered per document, so a plain drawing no longer comes up in 3D because another tab was.
- Panning a drawing of 100,000 lines is smooth, and models with many bodies turn several times faster. Moving the mouse over the 3D view no longer redraws it.
- Fillet, Chamfer, Shell and the like take the edges or faces you already selected.
- Export proposes STEP for parts, assemblies, surfaces and forms.
- Every button and field has a name for screen readers and shows when it has the keyboard focus.

Fixed

- The status bar was cut off at the right on windows narrower than about 1,700 pixels.
- Home View did not turn back to the home direction.
- The hint in an empty 3D view was hidden behind the grid.
- Dropdowns were two stops for the Tab key, one of them invisible.
- 3D Mouse in the Tools menu did nothing.
- Load Application failed when a command was still running.

Known issues

- The 3D mouse is untested with real hardware. The macOS and Linux desktop windows offer no WebHID, so there it works only as a gamepad.

## 0.71.0 · 2026-12-22

Large drawings and parts with many features respond several times faster.

Added

- `formcad-engine perf` times opening, displaying, editing, undoing and saving a drawing, then builds a part of 40 holes and checks its volume against exact mathematics. `--no-part` leaves the part out and `--json` prints the rows for a script.

Improved

- Undo and redo of a change to 100,000 objects take about a tenth of a second instead of six.
- Moving 100,000 objects takes about 2 seconds instead of 6; rotating, scaling and mirroring them take 3 to 5 seconds instead of about 15.
- Copying 40,000 objects takes about 1 second instead of 5 or more.
- A drawing of 100,000 lines opens in about 1 second instead of 4 to 6, and saves in about 1 second instead of 4.
- Changing the depth of the first feature under 40 separate holes rebuilds the part in about half a second instead of 6.5.
- Undo keeps only the fields of an object that changed, so a long history of large edits takes less memory.
- Grouping 20,000 objects at once, making thousands of groups or layers, and deleting layers with their objects no longer slow down out of proportion.

Fixed

- A face or edge picked after undoing a change to a part was measured on the body from before the undo. It is now measured on the body you see.
- Undoing a deleted or renamed layer, group or style puts it back in its old place in the list, not at the end.

## 0.70.0 · 2026-12-22

Large selections are fast, and drawings from other programs open and save with nothing dropped that FormCAD can read.

Added

- In the browser, a new tab takes over once the old one is closed. While another tab is open the new one says so, and it carries on by itself after you close the other.
- Opening a file FormCAD cannot read says what the file is and what to do instead, for some forty file types.
- Open takes 3MF, GLB, glTF and PLY files; before, only Import did.

Improved

- Selecting 100,000 objects takes about a tenth of a second instead of a minute and a half, and erasing them about 5 seconds instead of three minutes.
- DXF text is read by what the file really holds, not only by the encoding it declares. Japanese, Korean and Chinese character escapes and Vietnamese accents come out right.
- Hatches keep the line pattern the other program drew, also when it uses a pattern FormCAD does not have.
- A damaged DWG says why it cannot be opened.

Fixed

- A DWG opened and saved again keeps dimension pictures, splines drawn through points, leader arrows, gradient fills, hatch boundaries made of lines and arcs, hatch links to their outline, object thickness, linetype generation, hidden attributes, frozen layers and clip shapes of viewports, and lineweights of objects with low handles.
- Hatches written to DXF and DWG are drawn correctly by other programs; the pattern lines had the wrong angle and spacing.
- 3D solids whose placement is stored as text no longer drop out when saved as DWG 2004 to 2010.
- DXF files with polylines that lack their class name open.
- STEP files whose edges are chains of curves open as closed solids; they were refused with a false message about units.
- One badly encoded text can no longer stop a whole drawing from being shown.
- DWG saving is no longer labelled as needing a converter.

## 0.69.0 · 2026-12-21

FormCAD looks and works like the rest of the Form family, starts more reliably on Windows, and has one command for its MCP server.

Added

- All 26 of the family's themes in Preferences, then FormCAD's own under More looks. The theme you chose stays chosen.
- Preferences has Show agent dock tour again. The tour now shows by itself only once, even if you skip it.
- The arrow keys move between the sections of Preferences, and Ctrl+comma closes it as well as opening it.
- On Windows and Linux the window can be resized from every edge and corner.
- Home's side panel can be resized from the keyboard, and a double-click on its edge puts back the usual width.
- `formCAD run mcp` starts the MCP server, as in every Form app, and `run mcp --check` starts it, counts its tools and ends. `mcp` still works.

Changed

- The Settings gear is the family's, at the right end of the title row.
- Menus that open at the pointer stay inside the window, never open under the pointer, and take the arrow keys and Escape.

Fixed

- If the engine does not start within 90 seconds, FormCAD says so, shows the engine's last lines and names its log, instead of leaving the splash up for ever.
- On Windows, two ways a start could hang are closed. The engine no longer asks a system service (WMI) that may never answer, and nothing it loads or starts can wait on the pipe to its window, which stopped FormWav on one PC. Neither was reported for FormCAD.
- An API key the system's password store cannot take is kept encrypted. Before, it was kept in a plain file only you could read; those files are encrypted at the next start.
- Opening Preferences no longer makes your system ask for a password for keys saved with this version or used since.
- Your theme, panel sizes and other window settings are kept from one start to the next.

Known issues

- The new start on Windows and macOS is untested on those systems.

## 0.68.0 · 2026-12-16

Added

- Plot to a printer (issue #51). Every printer this computer can print to shows in the Plot dialog's Printer/plotter list as `Printer: <name>`, with standard paper sizes, and OK sends the plot to it instead of asking for a file.
- Copies, from 1 to 999, for a plot sent to a printer.
- Print servers: Add Print Server... in the Plot dialog takes an IPP address (ipp://, ipps://, http:// or https://), or a shared printer as \\server\printer on Windows, and keeps it with your settings. The engine's `/plot/printers` and `/plot/print-servers` routes list, add and remove them for agents and scripts.

Known issues

- Printing from Windows, from macOS, to an ipps:// server and to a physical printer is untested; the CUPS and IPP paths were tested on Linux with a PDF printer.

## 0.67.0 · 2026-12-15

Added

- FormCAD for Android 14 and newer: tablets, Samsung DeX, Chromebooks and phones, with the engine on the device and the same window as the desktop. Wide windows with a mouse get the desktop layout, tablets touch-sized controls, phones one column.
- Drawings open in FormCAD from Files, mail and other apps on Android, and File, Save a Copy to the Device and Share send them out again.
- An Assistant panel that changes the drawing with FormCAD's own commands through a language model you choose: OpenCode, OpenCode Go, Anthropic, OpenAI, xAI, Google, OpenRouter, Ollama, LM Studio or your own OpenAI-compatible provider. It is off until you turn it on in Preferences, Assistant, and keys stay in the system's secret store.
- OpenCode and Ollama in the agent dock; Grok is shown as Grok Build.
- On Linux and Windows, FormCAD's own titlebar with the menus is the default; on Linux, Preferences, Workspace can use the desktop's titlebar instead.
- On Android FormCAD drafts in 2D: drafting, editing, annotation, blocks, layouts, DXF and plotting work. The modeling kernel, mesher, BIM worker, DWG tools and EnergyPlus say they are desktop only, and other features that cannot run there say "Not available on Android".
- Claude Code, Codex, OpenCode and Grok Build can be started on Android through Termux.

Improved

- Every label, choice and note in Preferences shows in all 29 interface languages, including Traditional Chinese.
- Long notes in Preferences follow a language change at once.

Changed

- On macOS the menus are only in the menu bar at the top of the screen; the Menus in Window option is gone.

Fixed

- Picking a section in the Preferences list now scrolls its page into view; before, only the highlight moved (#49).
- The collapse button under the Preferences list folds and unfolds the list (#49).

## 0.66.0 · 2026-12-14

Added

- Slabs, walls and roofs analysed as plates take part in second-order and buckling analysis; roofs carried by walls or columns are analysed with them.
- Slabs on ground on an elastic subgrade, with the ground pressure shown; slab offsets above the beams as an option.
- Floor loads go on all slabs, all roofs or one of them, per plan area or per surface.
- The steel panel's Connection strength section shows (it was built but not displayed).

Improved

- Second order splits members into segments, so bowing within a member is included.
- Concrete bars that do not fit across a beam are laid in two or more layers; minor-axis shear, hollow box and circular sections, and US sway columns by the storey sum are designed.
- Curved walls follow their curve closely in plate analysis.
- A drawing opened from DWG or DXF and saved again keeps its non-graphical objects (sun and render settings, solid history, constraints, dynamic block data, dictionaries) in FormCAD, DXF and DWG files.
- Every object of the sample and public DWG drawings is read field by field, constraint groups and lookup tables included.
- 3D solids always save in binary form in DWG 2004 to 2018, and tapers and vertex blends are drawn as their surfaces; more solid files from other programs open.
- Check names, options and every label of the steel and structure panels show in all interface languages.
- Downloads of the kernel, mesher, BIM worker, DWG tools and EnergyPlus continue after a dropped connection.

Fixed

- Solids larger than 256 KB were lost when a DWG 2013 or 2018 file written by FormCAD was opened again.
- Some solid files with reversed curves or older text forms drew wrongly or not at all.

## 0.65.0 · 2026-12-14

Added

- Structural analysis: second order (P-Delta), iterated per case and combination, with convergence and the growth of displacements and moments; an unstable case is marked and keeps its first-order results.
- Structural analysis: buckling, with the elastic critical load factors, global or member modes, and each mode shape in the 3D view.
- Slabs and walls can be analysed as plates together with the columns and beams, with deflection, moments, membrane forces, stresses and required reinforcement coloured on the building and listed per panel.
- Member design by material: concrete to EN 1992-1-1 or ACI 318-19 (bending, shear, torsion, columns with biaxial bending and slenderness, crack width and span to depth) and timber to EN 1995-1-1 or NDS 2018 (strength classes, species and grades, glulam, buckling, lateral torsional buckling, deflection), with a Eurocodes or US codes switch.
- EnergyPlus version 26.2.0 installs from the Perform panel, checked file by file, when the computer has none.
- DWG files from release 2 to R12 open with the built-in reader.
- DWG lights, cameras and OLE objects come in, are drawn as symbols in plan and 3D, and are kept in DXF and DWG saves.
- DWG sun and render settings, solid history, associative and dynamic block objects are read field by field.

Improved

- R13 and R14 drawings take their units and settings from the file's header.
- Every ACIS surface and curve kind converts between text and binary, so DWG 2004 to 2010 saves keep every solid; intersection curves are traced, and blends, sweeps with laws and thread flanks are drawn as surfaces.

Fixed

- Solids stored as text in DWG 2004 and later were dropped on opening.
- Re-saved DWG files with lights could not be read by some readers, because the named object dictionary came after the objects that need it.
- Tabs in a solid's data broke it in a DXF R2000 save.
- The DWG writer dropped every OLE object, and DXF saves wrote OLE data as text.
- DWG named views without a coordinate system, and dictionaries in R13 files, were carried as raw data.

## 0.64.0 · 2026-12-13

Added

- Regions, 3D solids and bodies from DWG and DXF files can be moved, rotated, scaled, mirrored, aligned, copied and arrayed, by command or by grip; object snaps find their corners, edge midpoints and circle centres.
- Revolved, swept, offset, summed and lofted surfaces stored without an approximation are drawn as surfaces, not just edges.
- Saving solids in DWG 2004 to 2010 now keeps solids with revolved, swept, offset and summed surfaces and exact curves, which used to be dropped.

Fixed

- Solids in R14 drawings were dropped whenever the drawing was saved.

## 0.63.1 · 2026-12-13

Fixed

- FormCAD opens again after it has been closed (#44, seen on Windows 11). A lock left behind by the engine when the app closed could make the next start think FormCAD was still running; the engine now checks that a running FormCAD really answers before it gives way, and clears its lock when the app window goes away.
- Opening FormCAD while a leftover copy without a window is still running restarts that copy instead of showing nothing.
- When another FormCAD really is using the same data folder, the message says so and says what to do.

## 0.63.0 · 2026-12-14

Added

- DWG: opening keeps multileaders, tables, meshes, real dimensions and multilines, visual styles, annotation scales, colour-book colours, user coordinate systems, viewport settings, dynamic-block data and the drawing's handles; opening a DWG and saving it as DWG again keeps every object.
- DWG: saving writes all of those too, plus regions and 3D solids, shapes, underlays and a preview picture.
- Regions, 3D solids and bodies from DWG and DXF files are drawn (edges in plan, regions filled, shaded in 3D), and their data is kept through saves in every version.
- DWG shapes come in from their shape files; 2018 multi-line attributes keep their tag, text and position.

Fixed

- DXF saves from 2004 on lost the data of regions and 3D solids.
- Dimension association points read correctly only when they were zero.

## 0.62.0 · 2026-12-13

Added

- DWG: Save As writes DWG 2000, 2004, 2007, 2010, 2013 and 2018 with formCAD's own writer; no converter is needed. A converter you set up yourself is still used when DWG support is turned on.
- DWG: 2007 files open with the built-in reader, which now covers R13 to 2018; PDF underlays come in, and regions and 3D solids come in with their solid data (kept, not drawn yet).

Fixed

- Leaders in DWG 2010 and later files were lost or misread.
- Attribute definitions from DWG files all landed at the origin.
- Text with a caret (^) from a DWG file changed when the drawing was saved.
- The measurement setting of DWG 2007 and later files was read from the wrong place.

## 0.61.0 · 2026-12-13

Added

- Structure: steel members are checked to EN 1993-1-1 after a solve (section class, tension, compression, bending, shear, flexural and lateral torsional buckling, and the buckling interaction), with buckling lengths and C1 set member by member.
- Teamwork: a project shared with another computer runs over https with the host's own certificate, checked by its fingerprint when joining and on every later connection.
- Knowledge spaces: folders of the practice's own documents, indexed on this computer, that the assistant can search and read with file and page.

Fixed

- Hollow, channel, tee and angle sections were analysed with the stiffness of a solid rectangle.

## 0.60.0 · 2026-12-13

Added

- DWG: Release 13 and Release 14 drawings open with the built-in reader.
- CAM: a Heidenhain-style conversational post (BEGIN PGM, TOOL CALL, L and CC/C blocks); post templates can number lines with any prefix or none, start anywhere, sign coordinates and use the arc centre.
- Sketches: a block relation keeps the picked objects rigid so they move and turn as one piece.
- Assemblies: flexible sub-assemblies whose parts move by their own mates inside the parent, and editing a part in place with the rest of the assembly shown and snapped to as context.
- BIM: freeform elements from open or broken meshes are wrapped into closed solids for sections, plan cuts and quantities.

## 0.59.0 · 2026-12-13

Added

- DWG: multilines, images, wipeouts, layout names and paper space viewports are read, and multileaders, tables and other custom objects come in as what they draw.
- BIM: hipped roofs on L, T, U and other non-convex outlines; wall layer lines meet at corners and stop at the wall a T joins; quarter-turn, half-turn and spiral stairs; channel, angle, tee and hollow profiles with UPN channels and equal angles in the catalogue; an Exchange mappings section; the placement tools snap to corners of 3D elements.
- Steel: connection strength checks from design forces for bolts, plates, welds and base plate bearing.

Fixed

- Square and circular hollow sections could not be found in the profile catalogue by name.

## 0.58.0 · 2026-12-13

Added

- DWG: the built-in reader now reads linetypes and text styles, the drawing's units, linetype scale and extents, polyface and mesh polylines, leaders and tolerance frames.

Fixed

- DWG files opened with the built-in reader were given units from the English or metric setting only; they now take the drawing's own units.
- A damaged DWG could stop the built-in reader with an error instead of passing the file to the converter.

## 0.57.0 · 2026-12-13

Added

- DWG: FormCAD opens DWG 2000, 2004, 2010, 2013 and 2018 files with its own reader, with no converter installed: layers, blocks with attributes, lines, arcs, circles, ellipses, points, text, multiline text, polylines, splines, hatches, solids, 3D faces, rays, construction lines and dimensions as drawn. What it does not read yet is listed in the import notes; other versions and damaged files still go to the converter.
- BIM: the placement tools snap in 3D: to ends, corners, midpoints, columns and grid crossings, along the x and y axes with coloured guides, parallel and square to an edge, tracking from points, and along edge extensions, with a length and angle label. Arrow keys lock an axis, a typed length places the next point, Tab accepts the suggested point, and a Tape tool draws guides.

## 0.56.0 · 2026-12-13

Added

- Tolerancing: datum targets and composite position and profile frames, kept in AP242 STEP files both ways; tolerance stack-up with worst case, root sum square, Monte Carlo and each dimension's share of the variation.
- Parts: `partfromspec` makes a bar sized for a described load, reach and material, checks its stress and deflection by hand and sets up a static study to confirm it.
- Sketches: constraint status lists what to fix: conflicts, redundant constraints, constraints whose geometry is gone, and geometry that can still move.

Fixed

- Angle dimensions were written to STEP files in degrees where the file declares radians.
- Tolerance frames in the view showed their value with every decimal.

## 0.55.0 · 2026-12-13

Added

- Assemblies: motion studies that drive several mates together over time, with the path, speed and acceleration of tracked points, overlaps found along the way, and a CSV table.
- Surfaces: Rebuild Surface refits a surface with the control points and degree you give; Unroll Surface lays a surface flat, exactly when it is developable and with the least stretch otherwise.
- Manufacture: helical boring, thread milling, edge chamfering and engraving; posts for Fanuc-style, Haas-style, Mach3 and Mach4, and Sinumerik-style controllers.
- BIM: pull the storeys apart to see each floor, record fly-throughs through views you pick and save them as video, and send the view to an image service you name for a visualisation.
- Agents: `formcad_motion_study`.

## 0.54.0 · 2026-12-13

Added

- Steel connections: fin plates that drill the beam (with slotted holes), clip angles, extended end plates with column stiffeners, cap plates, column and beam splices, and bracing gussets, beside end and base plates; beams carried by other beams; bolts with lengths from the grip, and welds with size, sides and length.
- Connect every joint: one run places base plates, splices, cap plates, gussets and beam connections by rule, copes secondary beams and notches beams that enter a column between its flanges.
- Connection checks: edge distance, pitch, gauge, largest spacing, holes clear of roots and edges, and fit between column flanges.
- Member cuts: copes, flange notches, angled ends and weld bevels.
- Reinforcement by host: beams with hooked bars and hooked links, columns with cranked bars and links or spirals, walls with two faces and end U-bars, and footings with bent-up mats; cover per face, laps by rule, automatic bar marks, and checks of laps, hooks and cover.
- Shape classes for hooked bars, hooked links, cranks and spirals.
- NC1 files with outer and inner contours, weld bevels, slotted holes, markings, piece marks and saw angles, for members, plates and angles; an NC1 viewer; plates as DXF.
- Assembly drawings with welded parts, weld symbols and parts and bolt lists; steel arrangement plans; reinforcement tagged in sections.
- IFC: reinforcement as bars swept along their bends with diameter, length and role, and bolts as fasteners.

Changed

- A connection on a column's web now sits on the web and drills it, instead of sitting at the flange tips.
- Members are cut back to their connections in the model, in NC1 files and on shop drawings.

## 0.53.0 · 2026-12-13

Added

- Structural analysis: the building's columns and beams as a frame, with fixed or pinned bases and rigid or pinned beam ends, self-weight, member, joint and floor loads, combinations (with standard ones), member forces and moments, deflection as span over deflection, stress ratios, and the deflected shape in the 3D view.
- Schedule designer: your own schedules of any building element, steel, reinforcement, ducts and pipes, equipment, site objects or punch items, with calculated fields, filters, grouping, subtotals, totals and decimals; edit the building through them, export them, and place them on sheets.
- Clash sets: saved clash checks with classes to ignore and grouping, re-run with each clash keeping its status, assignee and issue, and clashes that are gone marked resolved.
- Simulation: frequency response and transient thermal studies.
- Formulas in schedules and takeoff take comparisons and if-else.

## 0.52.0 · 2026-12-13

Added

- Issues: BCF 2.1 and 3.0 read and written by FormCAD itself, keeping cameras, selection, visibility, colouring, clipping planes, lines, bitmaps, snapshots, priorities, labels, due dates, links, related topics and documents; open in one version and save in the other; pictures of the view on topics; more views per topic.
- Issues: connect a project to a BCF API server, then push and pull topics, comments, views and snapshots, with conflicts reported instead of overwritten.
- Review: ellipse, polygon, polyline, ink, text box, hyperlink, image, dimension and area markups; markup status and reply threads with a filtered list; markup tool sets saved, shared through a folder, exported and imported.
- Punch lists: priority, trade, several photos, a place in the model, status history, filters and saved views, a PDF report, BCF 2.1 or 3.0, and Send to Issues.
- Teamwork: live review sessions share drawing sets, markups, punch items and BCF topics.

Fixed

- A team member's edit made just before your own could be skipped by your next sync.
- Writing an annotated PDF failed for markups drawn as polylines.

## 0.51.0 · 2026-12-13

Added

- Terrain: breaklines kept exactly as triangle edges (crossing breaklines meet at a shared point; survey points on a breakline take its level), soft breaklines, outer and hide boundaries, and surface edits (add, delete, raise, lower or set points in an outline, add a breakline, set boundaries, swap an edge).
- Grading: feature lines graded to daylight on the surface at cut and fill slopes, with cut and fill volumes; balancing a grading or a pad to a cut and fill target; pasting a grading into a finished-ground surface; the mass haul of a corridor; survey points with a name and code.
- LandXML: breaklines, boundaries, survey points, grading feature lines and storm and sanitary pipe networks with inverts, in both directions.

Fixed

- Levels read from a surface now follow its triangles, so breaklines, holes and trimmed edges show in profiles, structures and volumes.
- Editing anything in the BIM workspace no longer scrolls the side panels to the last panel.

## 0.50.0 · 2026-12-13

Added

- Plan sets: sheet numbers and titles read from PDF page labels, bookmarks and title blocks; text search across sets; binders that group sets; markups saved into a copy of the PDF as standard annotations.
- Takeoff: scale regions within a sheet and a check measurement; areas with cut-outs, volumes from a depth, slope factors; symbol counting in any rotation, mirrored and at other sizes; formulas that turn a measurement into materials and labour; a bid summary with overhead, profit and tax.

## 0.49.0 · 2026-12-13

Added

- Fields in text, multiline text and block attributes: file name and path, date, document properties, drawing variables, an object's area or length, block counts and layer counts, shown as live values while the text keeps the field.

## 0.48.0 · 2026-12-13

Added

- Alignments are checked against a design speed (radius, spiral length, grade), take station equations, and give offset alignments with widening.
- Corridors by regions, each with its own assembly of lanes, shoulders, curbs, sidewalks, ditches and daylight slopes, with superelevation, cross sections and cut and fill volumes.
- Drainage design: catchments on structures, flows by the rational method, pipes sized by Manning, inverts set for cover and crown matching, and the hydraulic grade line.

Fixed

- Selecting the site, concept or systems model no longer reports "The project has no model".

## 0.47.0 · 2026-12-13

Added

- Skewed, arc and radial grid lines, with columns placed where any two meet; elements bound to grid lines follow when the grid moves.
- Insert a storey above or below another (the storeys over it move up) and copy elements to other storeys, doors and windows with their walls.
- Push and pull on building element faces: wall tops, ends and sides, slab, roof and space tops, bottoms and edges, column tops and beam ends.
- Linked IFC models can be made editable: their storeys, walls, slabs, columns, beams, doors, windows and spaces become building elements that keep their IFC GlobalId.

## 0.46.0 · 2026-12-13

Added

- formCAD runs in a browser tab with nothing installed and no server: the engine and the OpenCascade kernel run in WebAssembly inside the tab, files are opened from and saved to the user's own disk and never uploaded. `setup/build_web.py` and `vite.web.config.ts` produce a static build for any web host. Manual chapter 26 lists what stays desktop-only.

Fixed

- The MCP stdio tests no longer need `./formCAD install`: the MCP launcher uses an interpreter that already has the engine's packages when the project venv is missing.

## 0.45.0 · 2026-12-13

Added

- Shape code tables you can import for bending schedules: a CSV or JSON file mapping formCAD's shape classes to the codes of a standard you hold, with a template in `docs/examples/shape-codes-template.csv`. The table is chosen per project in the Steel panel or through `steel_edit`.

Changed

- Bending schedules use formCAD's own open shape names (S, L, U, Z, LINK, X) by default. No national standard's codes ship with formCAD, so the partial BS 8666 table from 0.44.0 is removed.
- Bars with two right angles are told apart as U (same side) or Z (opposite sides).

## 0.44.0 · 2026-12-13

Added

- Embodied carbon factor library for the Perform area: 481 generic ÖKOBAUDAT datasets (release OBD_2024_III) ship with FormCAD, and the CLF North American Material Baselines spreadsheet and openEPD declarations can be imported.
- Each material in the model is mapped to a factor, with suggestions and library search in the Perform panel; your own table still wins where it lists a material, and results name their sources.
- `setup/fetch_oekobaudat.py` refreshes the bundled table from the public ÖKOBAUDAT service.

Changed

- Rebar shape codes come from a per-standard data file; the bending schedule names the code list (BS 8666:2020 numbering, partial).

## 0.43.0 · 2026-12-13

Added

- The Systems area of the BIM studio: services systems, round and rectangular ducts, pipes and equipment, sizing by equal friction and pipe velocity, a systems browser, and IFC 4.3 services export linked into Coordinate for clash checks.
- The Perform area: thermal zones from spaces or slabs, gbXML 7.03 export, annual EnergyPlus runs reported in the panel when EnergyPlus is installed, and life cycle figures from your own factor table.
- Teamwork: host a BIM project on your own network, join it from other FormCAD windows, see building edits arrive live, and reserve elements so other people's edits to them are refused.
- Command `BGBXML` and the MCP tools `systems_edit`, `perform_edit` and `team_edit`.

Fixed

- The frozen engine failed to start on Windows because review marks still asked for US Eastern time from a time zone database Windows does not have.

## 0.42.0 · 2026-12-13

Added

- The Concept area of the BIM studio: masses, push and pull of tops and side faces (part of a face pulls out a wing or pushes in a notch), and Make building to turn a mass into storeys, walls, slabs and a roof.
- Sun by latitude, longitude, date and time with ground shadows of masses and building elements, and sun studies with altitude and azimuth.
- Scenes with a camera and a style stepped through as a presentation, a white model style, trees, people and cars, measuring guides, stroke cleanup with suggested next steps, tileable materials from photos, and COLLADA export.
- Commands `BPUSHPULL`, `BDAE` and the MCP tool `concept_edit`.

Fixed

- On Windows, where Python has no time zone database, the command registry failed to load because schedules and title blocks asked for US Eastern time; they now fall back to a built-in US Eastern zone.

## 0.41.0 · 2026-12-13

Added

- The Site area of the BIM studio: point clouds from LAS and survey-point files (LAZ and E57 when their optional readers are installed), surfaces with breaklines, elevation bands, contours and slope arrows.
- Alignments of lines, arcs and spirals with stations, vertical profiles, grades and ground against design; corridors with lanes, crossfall, shoulders and daylight to the ground.
- Building pads, ponds and swales with exact cut and fill; storm and sanitary networks with slope, cover and invert checks; rain runs showing flow paths and ponding; least-cost routes under a steepest slope.
- LandXML 1.2 import and export of surfaces and alignments; IFC 4.3 export of terrain and alignments, linked into Coordinate for IDS checks.
- Commands `BSURFACE`, `BLANDXML` and the MCP tool `site_edit`.

## 0.40.0 · 2026-12-13

Added

- The Steel area of the BIM studio: catalogue profiles (IPE, HEA, HEB, hollow sections and your own) on columns and beams, sloped rafters, bolted end plates that drill the column and base plates, copy to similar joints and connection rules.
- Reinforcement: slab meshes clipped to the outline, bending schedules with shape codes, laps, cover checks and congestion, exported to CSV or XLSX or placed on a sheet.
- Shop drawings of members with holes and dimensions; DSTV NC1 files per member and plate; steel plates and rebar in the IFC export; an erection sequence shown step by step; the analytical model as JSON.
- Commands `BCONNECT`, `BREBARMESH`, `BNC1` and the MCP tool `steel_edit`.

## 0.39.0 · 2026-12-13

Added

- The Review area of the BIM studio: PDF, DXF and DWG drawing sets, sheet navigation by number, markups (clouds, boxes, lines, arrows, highlights, text), callouts that link to another sheet, stamps with name and date, markup tool sets shared through a file, punch lists with status, assignee, due date, photo and pin exported to CSV, XLSX or BCF, sheet compare in two colours with the changes described in words, voice notes pinned to a sheet.
- The Takeoff area: calibration by two points, by typed scale or from the sheet; lengths, areas and counts; counting one symbol across a whole set; unit cost, labour and waste with a live total; remembered prices; quantities from the building; CSV and XLSX export.
- The status bar shows a live cost of the open design in the Part, Assembly and Manufacture studios.
- MCP tools `review_edit` and `takeoff_edit`.

Fixed

- Writing over an XLSX file FormCAD had written before was refused as a different kind of file.

## 0.38.0 · 2026-12-12

Added

- The Data area of the BIM studio: find elements from a plain sentence and see them lit in the view; door, window, space, wall and element schedules whose edits change the model; CSV and XLSX export; formula properties; a history of every changed value with where it came from and when; shared attributes kept for every project; COBie export; an optional bSDD class lookup, off until turned on.
- Coordination: clash checks between models or within one, the building included, each clash a BCF topic aimed at it; model checks for duplicates, missing names and elements off their storey; version compare coloured in the view; linked IFC files reload when they change on disk.
- Commands `BFIND`, `BCOBIE` and MCP tools `building_find`, `building_data`, `coord_run`.

Fixed

- The colour browser test waits for the selection's own properties before it clicks, so it no longer fails on a slow runner.

## 0.37.0 · 2026-12-12

Added

- The Sheets area of the BIM studio: a drawing set drawn from the building model. Floor plans cut per storey with cut walls hatched, door swings, window glazing, tags, room stamps, grid lines and dimension chains; sections along a line; elevations from four sides; 3D views; door, window and space schedules; a drawing list.
- Views follow the model with nothing to refresh: move a wall and every plan, section and elevation shows it.
- Detail by scale (solid fill, hatch by material, wall layer lines), renovation filters (existing state, proposed state, demolished dashed) and graphic overrides by element kind, status or material.
- Sheets on ISO or ANSI paper with a border and a title block filled from the project and the sheet; Make sheet set lays out plans, a section, two elevations, schedules and a drawing list on as few sheets as fit.
- Publish the set as one PDF, or one DXF or DWG file per sheet.
- Commands `BSHEETSET`, `BVIEW`, `BSHEET`, `BPUBLISH` and MCP tools `sheets_edit`, `sheets_publish`.

## 0.36.0 · 2026-12-12

Added

- The Model area of the BIM studio: author a building in FormCAD itself. Storeys and grid lines; walls (straight or arc, with layers, joined at corners), slabs, hip and single slope roofs, columns, beams, straight stairs, railings and curtain walls; doors and windows cut into their wall; spaces drawn or found from the walls, with area, perimeter and volume.
- Drawing tools on the stage: pick points on the active storey, Enter or Finish to close an outline; a storey filter, and colour by material or by renovation status (existing, new, demolished).
- Element properties edit the element: change a wall's thickness or a door's width in the properties panel and the model rebuilds.
- Parametric objects as node graphs: a table, cabinet and bed to start, and any `.graph` with matching outputs becomes a library object; place them in the building or into an opened IFC model as typed elements.
- Massing from a programme of uses and areas, and a massing study converted to slabs and walls.
- Design options per element, and IFC classification per element.
- Export the building as IFC2X3, IFC4 or IFC4X3 with a reference or design view, layers as material layer sets, openings as voids, renovation status in the common property sets, stable GlobalIds, and exchange mappings that rename classes, types and properties.
- 21 building commands (`BWALL`, `BSLAB`, `BROOF`, `BDOOR`, `BSPACES`, `BEXPORT` and more) and three MCP tools: `building_add`, `building_query`, `building_export`.

## 0.35.0 · 2026-12-12

Added

- The BIM studio, with its first area, Coordinate. Open IFC2X3, IFC4 and IFC4X3 files (`.ifc`, `.ifczip`, `.ifcxml`) from File Open, by drag and drop or from the new BIM project template; federate up to 32 models in one 3D view; read the spatial tree; pick an element in the view or the tree; edit its attributes and property sets or delete it, each edit one undo step; write georeferencing; save back to `.ifc` or `.ifczip`.
- IDS checks of the federated models, with per-specification counts and failing elements, and the failures written as BCF on request.
- BCF topics kept with the project: add one at the current view with the picked element, set its status, comment, go back to its view, open and save BCF 2.1 and 3.0.
- The BIM worker, a separate program built on IfcOpenShell that FormCAD downloads on first use (Install BIM worker) and runs as its own process; `./formCAD install-bim` and `freeze-bim` in a checkout.
- Seven MCP tools for agents: `bim_open`, `bim_query`, `bim_set_properties`, `bim_save`, `ids_check`, `bcf_list`, `bcf_add`; `formcad_status` reports the BIM worker.

Changed

- Security: every `/api` route needs the key of the FormCAD window; the session token now reaches `/mcp` only, so an outside agent always meets the permission question. Running from source, a second window is refused with a note.

Fixed

- FROM with a relative offset measured the offset from the base point twice.
- Regions, hatches and loops with arcs reported a slightly small area.
- A release 12 DXF export turned polylines into 3D polylines and dropped their arcs and widths.
- STL and OBJ exports now warn that the file carries no unit, as the manual says.
- A larger mesh detail gave a coarser mesh.
- Typed depths and values were ignored by the sketch feature commands and FEATEDIT.
- A body mirror without merge replaced the body instead of adding the copy.
- Pockets with a wide stepover left cusps in the corners; corner passes now clear them.
- Waterline finishing and 3D adaptive roughing could cut into a closed part.
- A copper pour sat a few thousandths of a millimetre inside its clearance at rounded corners.
- LIMCHECK now refuses points outside the drawing limits.
- The dock's Properties panel showed no body.

## 0.34.0 · 2026-12-11

Added

- `./formCAD agents install` registers FormCAD's MCP server with Grok Build too, as `[mcp_servers.formcad]` in `~/.grok/config.toml` (or `$GROK_HOME/config.toml`), so Grok Build started outside the app's own tab reaches FormCAD. Every other table and comment in that file is kept, the file is backed up before it changes and is replaced in one step, a `formcad` server FormCAD did not write is left alone, and a server you turned off stays off. `./formCAD agents install grok` registers it alone.

## 0.33.0 · 2026-12-11

Added

- Grok is the fifth agent program in the agent dock, beside Claude Code, Codex, Cursor and Antigravity. Its tab is connected to this window like the others.
- Install buttons: when one of the five programs is missing, the dock (and the Install commands in the command palette) runs its maker's official installer in a new tab, with the command shown, and opens the program when it is done.
- The dock opens on Claude Code when it is installed, and on a terminal otherwise.
- Interface size: Preferences has presets from 75 to 150 % and a custom size from 50 to 200 %, View has an Interface Size menu with Zoom In, Zoom Out and Actual Size, and Ctrl or Cmd with `=`, `-` and `0` do the same. In the desktop app it is the window's own zoom, so text stays sharp, and it is applied before the window first paints. A size you chose before keeps applying.
- 26 themes, among them FORM-DARK and four new light ones (Paper, Mist, Sage and Blossom). New users start with FORM-DARK and FormCAD's violet accent. If you already chose a theme or an accent, it stays as it is, and you can switch at any time. Ember, Violet Haze, Slate, Mono Ink, Deep Ocean, Rose Noir, Terminal Green and High Contrast are no longer offered, but keep working for anyone who uses one.
- Text on accent-coloured buttons and tabs turns black or white by contrast, so it stays readable on any accent.
- Linux AppImage: FormCAD adds itself to your applications menu, with its icon, the first time it starts. A notice says so with a Remove button, and Preferences, General can turn it off at any time.
- The Home side panel and About show the FormCAD mark, FormCAD and "by nodemode.ai"; About shows the version.

Fixed

- Linux AppImage no longer crashes at start on Wayland desktops; it uses the system's Wayland libraries when present; FORMCAD_BUNDLED_WAYLAND=1 keeps the AppImage's own copies; deb, rpm and Flatpak are not affected.
- On Windows, Claude Code starts from a `.cmd` launcher again: its connection settings and instructions go in private files instead of words the command interpreter refused, paths with spaces fall back to short names, and a first prompt that cannot pass is typed into the tab when it is ready. Codex gets its settings in a form the command interpreter passes.
- On Windows, the terminal tab starts when `COMSPEC` is quoted or missing.
- The Windows installer ends a running engine before it replaces or removes its files, so an update no longer stops with a file-in-use error.
- A prompt sent to a Claude Code tab that is already running arrives whole, even when it has several lines.
- The agent finder is the family's 1.2.0 and the agent dock is the family's module 2.3.0.

## 0.32.2 · 2026-12-07

- A drawing that holds solids, such as an imported STEP file, opens in the 3D view. Before, its solids never reached the canvas.
- Agents connected over MCP can see what you see. New tools return the window's state and a picture of it, render the 3D bodies without a window, read any of the engine's document views as data, list bodies, interference, the feature tree, the assembly, faces and edges with lasting ids, sixteen checks, and what changed since a revision. Import notes, units and warnings come back with every answer that describes a document.
- Every MCP tool has a title and says whether it only reads, can be undone, is safe to repeat and reaches the network.
- An agent outside FormCAD now asks before it changes anything. A question in the window names the agent and what it wants to do, with its arguments: Deny, Allow once, or Always allow. Reading never asks, and agent tabs inside FormCAD are not asked.
- Settings, Agents, Permissions: choose whether outside agents are asked each time, allowed or blocked, which tools they are offered (Standard, Full or Restricted, which keeps files and folders out of their reach), and what happens when no window is open.
- Agent activity, a new tab beside the terminals in the dock, lists every agent call with its time, the agent, the tool and how long it took. Refused calls show the reason the agent was given.
- Agents and macros reading through the engine keep their own limits on every internal route, so they cannot reach a view that names files or folders.

## 0.32.1 · 2026-11-30

A small fix release for Windows. 0.32.0 was never published, so this release also carries everything listed under 0.32.0 below.

- On Windows the app builds again. The step that packs the engine stopped with "unrecognized arguments", because the licence notices file and the option after it ran together into one argument.

## 0.32.0 · 2026-11-30

- Menus from the menu bar always open just under it and are at most three quarters of the window tall; what does not fit scrolls. Before, a menu longer than the room under the bar was moved up over the bar, to the top of the window. Their submenus keep under the bar too.
- A menu that is cut off shows a soft fade and a small pill with a down arrow at its bottom while more rows are below. Both go at the last row and come back when you scroll up. A menu that fits shows nothing.
- Right-click menus (the drawing, the file tabs, the Properties panel, the command line, the feature tree, the layer and layout lists) still open at the pointer, but never above the menu bar's bottom edge, take the same three-quarter limit, and the long ones show the same fade and pill. Before, a long right-click menu in a short window could cover the menu bar.
- Python macros run in a system sandbox and reach the engine only through a pipe: sandbox-exec on macOS, Landlock and a seccomp filter on Linux where available, a restricted job object on Windows. Each run reports what was enforced. Macro paths are resolved and checked more strictly.
- Saving over a DXF, DWG or DWT file keeps a backup of the old file.
- Help, About FormCAD shows the licence texts of everything the app contains.
- Agent folders: templates and the autosave and template variables stay inside the granted folders, and on Windows npm, pnpm and bun shims start their own program.
- Labels and port names read from a document are shown as text.

- FormCAD has tests. `./formCAD test` runs five layers: interface logic (vitest), the engine and the kernel and mesher workers (pytest against the real app), the app in a browser (Playwright) and the setup scripts. `./formCAD test engine` runs one layer. `docs/TESTING.md` says how to run them and what a test must do to be accepted.
- 1,468 cases run the app and check what a user or a calling program would notice: geometry against closed forms, exported files read back by independent readers for DXF, G-code, Gerber, drill, mesh, PDF and SVG files, undo and save round trips, refusals, and what the window draws.
- No app code changed. Where a test showed the app to be wrong, the test stays as a strict expected failure whose reason starts with `DEFECT:`. There are 12 such defects in 15 cases, among them 3D roughing and waterline toolpaths that cut into the part, the Properties panel hidden in the dock, and typed FEATEXTRUDE ending without a feature. `git grep -n "DEFECT:" backend/tests e2e` lists them.
- CI runs the tests on every pull request in one job, `test`, on Linux, against the kernel and mesher code in this repository.
- Against the published kernel `occt-8.0.1`, 255 of the 257 worker tests pass. The two that do not are the 0.30.0 features that need a newer kernel (solids in 3DM, the surface control net), and the app says so. They will pass once that kernel is published.
- Not run for this version: the tests on macOS and Windows, the desktop window, and the 3D view in a browser. The desktop shell has no tests yet.
- Law 10 in `CLAUDE.md` now says a change in behaviour updates its tests in the same pull request.

## 0.30.0 · 2026-11-22

- 3DM export writes each body as one trimmed, joined polysurface, so a solid opens as a closed solid in the receiving program instead of loose untrimmed faces. A body that cannot be written this way falls back to separate faces and the export report says why.
- Curves from surfaces: project curves onto surfaces along a direction or the view, pull them on along the surface normal, cut contours at even spacing, and extract isocurves (`crvproject`, `crvpull`, `srfcontour`, `srfisocurve`).
- Deform solids and surfaces: Bend, Flow along Curve, Flow along Surface and Cage Edit under Modify > Deform (`bend`, `flow`, `flowsrf`, `cage`, `cageedit`, `cageoff`). A closed solid stays closed, each result reports its distance from the exact shape against the model tolerance, and resetting a cage returns the original.
- These need the 3D kernel released with this version; an older kernel says so.
- The new labels are translated in every language.
- Not run for this version: the desktop window, macOS and Windows, the new tools with a published kernel, and a 3DM file opened in Rhino itself (the file was read back with the 3DM library and measured). The cage has no handles in the 3D view yet; its points are moved from the command line.

## 0.29.0 · 2026-11-22

- Surfaces: fillet, chamfer and variable-radius fillet between two surfaces that share an edge or cross, trimmed back and joined into a valid polysurface or solid (`srffillet`, `srfchamfer`, `srfvarfillet`).
- Drag the control points of a surface in the 3D view: the surface follows live with zebra stripes, and each drag is one undo step. Show Zebra Stripes is one click.
- Untrim gives a trimmed surface back its whole surface or removes only its holes; Shrink Trimmed cuts the underlying surface down to its trim.
- The seam continuity check measures G3 and the seam badge in the 3D view shows it.
- Surface match and extend work on surfaces shown in the 3D view; before, they failed there with "could not be converted to a B-spline surface".
- These need the 3D kernel released with this version; an older kernel says so.
- The new labels are translated in every language.
- Not run for this version: the desktop window, macOS and Windows, and the new surface tools with a published kernel.

## 0.28.0 · 2026-11-22

- Drawings: a hole table lists the holes seen in a view, with a tag beside each hole, its position from the part's corner and its size ("⌀6.00 THRU", or "M6x1 THRU" for a tapped hole), and follows the part when it changes. A revision table lists the drawing's revisions; Add Revision takes the next letter and today's date and updates the title blocks. Dimensions placed on view geometry stay on it through part edits.
- Parts: modelled threads (cut into a hole or added onto a shaft, sized from the hole table or the tapped hole that made the face), Thicken for faces and sheet bodies, and Delete Face that heals the gap or patches it. They need the 3D kernel released with this version; an older kernel says so instead of failing silently.
- Assemblies open with lightweight components: parts are drawn from the copy the assembly keeps and load in full only when a command needs them. A 100-part assembly opens in under a second on the engine; the Assembly panel shows which parts are lightweight and resolves them.
- The new labels are translated in every language.
- Not run for this version: the desktop window, macOS and Windows, a real GPU for the large assembly, and the new kernel features with a published kernel.

## 0.27.0 · 2026-11-22

- References survive edits to an early sketch. Move, add or remove vertices of a sketch outline and the fillets, chamfers and face sketches on its other sides stay where they were. A reference to a side or corner you removed fails with its name instead of jumping to a neighbour.
- Sketches: a midpoint relation (`gcmidpoint`, and Midpoint under Parametric), splines in relations (their ends and points on them), and a status bar chip that shows the state and freedoms of what you selected. A sketch of about 200 constrained objects solves in well under a second.
- Assemblies: five new mates, symmetric, width, path, slot and cam. A component resting against a slot end or a limit mate's stop now comes off it when you drag it back.
- Hole and fastener sizes come from published standards, each with its source and how well it could be read: coarse thread pitches and tap drills from M1 to M64, clearance holes from M42 to M64, and in the toolbox hex nut sizes and socket head cap screw sizes from M14. A value that could not be read is left for you to type. Counterbore and countersink sizes do not ship, because no free published source for them was found.
- While a part sketch is open the window no longer logs failed requests for it.
- The new labels are translated in every language.
- Not run for this version: the desktop window, macOS and Windows.

## 0.26.0 · 2026-11-22

- DWG has two routes. A converter you install yourself (the ODA File Converter) works as before and saves every DWG version. New are the DWG tools: GNU LibreDWG as a separate program that FormCAD downloads from its release page and checks file by file. With them FormCAD opens every DWG version and saves DWG in the 2000 format only, and the save dialog says exactly that. They appear in Preferences once they are published; until then nothing changes. A drawing with multiline text or angular dimensions does not save through them yet: the save stops with LibreDWG's message and writes no file.
- Opening a DWG lists what was lost: LibreDWG's own warnings and every kind of object kept but not shown.
- Images and PDF pages can be placed under a drawing: Insert, Raster Image Reference or PDF Underlay. Clip them to a rectangle or a polygon, fade them, and show their frame, hide it or keep it off the plot (`IMAGEFRAME`, `PDFFRAME`). They sit beneath the drawing, plot in place to PDF, SVG and PNG, and are kept in DXF.
- Publish takes sheets from several drawings into one PDF; it is the replacement for a sheet set manager.
- A table can link to an Excel workbook (`.xlsx`), to its first sheet or one you name, as well as to CSV. Update Data Links reads it again.
- LISP reaches drawing objects through `vla-` and `vlax-` functions, so routines written that way run unchanged.
- The new labels are translated in every language.
- Not run for this version: the desktop window, macOS and Windows, the ODA converter, and the DWG tools on macOS and Windows.

## 0.25.0 · 2026-11-22

- The five proof walks (SolidWorks, AutoCAD, Rhino, Grasshopper, Fusion) were run on Linux with the 3D kernel and the mesher installed. Each step's result is recorded; what failed for a bug is fixed below, and what is missing is planned.
- Drawings: dimension, model-dimension and balloon commands work on drawing views; a vertical model dimension is placed vertically; dimensions on a view follow a model change at once; balloons on an assembly view take that assembly's parts list; an assembly view of a changed component asks you to reload it instead of failing.
- Sketches: the sketch status counts what you have drawn in an open part sketch, and a relation added there belongs to that sketch.
- Agents can open and export STEP, IGES, 3DM and mesh files through `formcad_open_document` and `formcad_export`, and `formcad_status` sees an installed mesher in a new session. A mistyped word gets "Unknown command".
- DXF: extended data, dimension style overrides and repairs that could not be kept are listed in the import notes instead of being dropped silently.
- Kernel source: a fillet on an inside corner is accepted; the sweep along two rails follows both rails; two identical bodies are written to STEP and IGES as two; a shape the kernel cannot translate on import is named in the notes. These reach you with the next kernel download.
- Not run for this version: the desktop window, macOS and Windows, and a real machine for the toolpaths.

## 0.24.0 · 2026-11-22

- The interface speaks 29 languages besides English: Spanish (and Mexican Spanish), Brazilian Portuguese, French (and Canadian French), German, Italian, Dutch, Danish, Finnish, Norwegian Bokmål, Swedish, Russian, Polish, Czech, Hungarian, Ukrainian, Turkish, Greek, Serbian (Latin), Simplified and Traditional Chinese, Japanese, Korean, Indonesian, Thai, Vietnamese, Arabic and Hindi.
- FormCAD starts in your system's language when it has it. Choosing a language in Preferences keeps that choice; Auto goes back to the system language. The switch happens in place, without a restart.
- In Arabic the window mirrors: menus, dialogs and the side column read right to left. The drawing area, the command line and the terminal stay left to right.
- Translated: Home, every menu, Preferences, the agent dock and the Studies panel. Other panels and every message the engine writes are still in English. The translations were made by a model and have not been read by native speakers yet.
- Not run for this version: the desktop window, macOS and Windows.

## 0.23.0 · 2026-11-22

- Agents get a true picture of FormCAD. The MCP server describes the whole studio, and the new `formcad_status` tool says whether the 3D kernel and the mesher are installed and which folders an agent may use.
- The server offers a short list of tools by default, so an agent's context stays small; every command is still reachable through `formcad_execute`, and `--tools all` lists them all.
- An agent can start a simulation study or a toolpath run and follow it to the end: `formcad_sim_start`, `formcad_cam_start`, `formcad_job_status`, `formcad_job_cancel`.
- Tool names use only letters, digits and underscores. A tool called by its old name still works.
- The skill pack for driving FormCAD starts from `formcad_status` and covers the agent dock, rendering and the vault. The kernel notes name the published kernel 8.0.1 and mesher 6.2.2608.
- Not run for this version: a study or a toolpath job to its end, and Claude Code, Codex, Cursor or Antigravity as the client.

## 0.22.0 · 2026-11-22

- FormCAD has its own accent, a violet, in place of FormVis's orange. If you chose an accent yourself it is kept.
- Panels in the side column can be arranged: drag a panel by the grip in its header to move it, and drag its lower edge to give it a height of its own. Reset Panels puts everything back.
- Short two-way choices (Save new drawings as, Orientation) are a segmented bar. The Layers list and the feature tree show their rows as cards.
- Nothing jumps when a drawing or a graph opens from Home, and a graph node or a layer that is renamed updates where it is. After a layer rename the keyboard stays in the Layer Properties Manager.
- Not run for this version: the desktop window, macOS and Windows.

## 0.21.0 · 2026-11-22

- The session key reaches one window. The desktop app hands it to its own window; the engine no longer writes it into the pages it serves. Run for a browser, the engine gives it to the first page only, and a later page says so in its status line.
- The app's window stays on its engine: it refuses to load any other address.
- Render environment downloads are checked with SHA-256.
- `FORMCAD_HOST` set beyond this computer prints a warning at start.
- The agent dock is the family's module 2.2.1; its guide now names Codex, Cursor and Antigravity.
- The README and `SECURITY.md` say what FormCAD sends over the network: the kernel and mesher downloads, a render environment when you ask for one, and nothing else.
- The shell, the scripts, the kernel and the mesher each have a living log beside their code.
- Not run for this version: the app on macOS or Windows.

## 0.20.1 · 2026-11-22

- On Windows the engine can no longer outlive the app. It runs inside a job object that Windows ends with the app, so a crashed or killed FormCAD leaves no `formcad-engine.exe` behind and the next start has one engine.
- An engine that cannot be started shows "The FormCAD engine failed to start" and exits, where the window used to vanish without a word.
- An installed app runs only the engine it shipped with. A build made for release no longer looks in parent folders for an engine script, and says "The FormCAD engine is missing. Reinstall the app." when its engine folder is gone.
- `formCAD.bat agents sync`, `check` and `install` work on Windows.
- One Node minimum everywhere, 22.12: the README, `package.json` and both installers, which refuse an older Node with the same sentence.
- The engine installs from `backend/requirements.lock`, a lock file with hashes for every platform. pip, pip-licenses, Rust (1.97.0, `rust-toolchain.toml`) and Node (`.nvmrc`) have a version in the repository. The unused `backend/requirements_macos.txt` is removed.
- The check workflow checks the agent kit, type-checks the desktop shell on macOS and Windows, and freezes the engine on an Intel Mac as well.
- The frozen engine folder carries `form-app.json` beside `formcad-engine`, so the registry can name how an installed copy starts its MCP server.
- The bundle's long description names the Form family and its copyright names NodeAgentc, Inc.
- Not run for this version: the app on macOS or Windows, a freeze, and the changed workflow.

## 0.20.0 · 2026-11-20

- The agent dock: Window, Agent Dock (Ctrl+J, Cmd+J on a Mac) opens a panel at the bottom or the right of the window with a terminal and tabs that run the real Claude Code, Codex, Cursor and Antigravity, each already connected to this window's engine over MCP with a token made for that tab and ended when the tab closes. A program that is not installed shows the line that installs it. While the home screen is open the dock stays beside it and the home makes room. It is the form family's shared agent dock module 2.2.0, copied unchanged.
- `./formCAD agents install [--dry-run]` registers FormCAD's MCP server with Claude Code, Codex, Cursor and Antigravity for the current user, keeping every other entry and leaving alone a `formcad` server it did not write. `./formCAD agents sync` copies `skills/` into `.claude/skills` and `.agents/skills` and writes `agents/manifest.json`; `./formCAD agents check` checks the kit.
- New dependencies: `@xterm/xterm` 6.0.0 and `@xterm/addon-fit` 0.11.0 (MIT), `ptyprocess` 0.7.0 (ISC, macOS and Linux) and `pywinpty` 3.0.5 (MIT, Windows). The frozen engine collects the pseudo-terminal library.
- Not in this version: a Chat tab, and an `agents` command on Windows.

## 0.19.6 · 2026-11-20

- Simulation can mesh. Mesher 6.2.2608 (Netgen) is published in formai-binaries for Apple silicon, Intel Macs, Windows and Linux, and the app carries the record of that release. The Studies panel has an Install mesher button where it used to say only that the mesher was not installed; it downloads the mesher, checks every file and installs it, showing progress.
- The repository has the family's community pages: `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` and `SECURITY.md`, linked from the README. `BRANCHING.md` says work reaches `main` through pull requests.
- A checkout names FormCAD's MCP server for Claude Code (`.mcp.json`), Cursor (`.cursor/mcp.json`) and Codex (`.codex/config.toml`), so opening the folder in any of them connects it.
- Not in this version: the agent panel inside the app, with its terminal and its Claude Code, Codex, Cursor and Antigravity tabs.

## 0.19.5 · 2026-11-20

- The app can install its 3D kernel. Kernel 8.0.1 (OpenCascade 8.0.1) is published in formai-binaries for Apple silicon, Intel Macs, Windows and Linux, and the app now carries the record of that release, so "Install kernel" downloads it, checks every file and installs it. Before, the app said no kernel was published.
- On Windows the install unpacks into a shorter temporary folder, so a long user name does not push a file past the system's path limit.
- The mesher is not released yet; meshing stays unavailable until it is.

## 0.19.4 · 2026-11-20

- The worker build moved to formcompiler, where the family's signing values are. This repository's `binaries` workflow is removed; formcompiler's `binaries` workflow checks this repository out and runs the same scripts. Nothing has to be set in this repository, and anything 0.19.3 asked to be set here is not needed.
- `docs/RELEASE.md` says how to start it and lists the scripts formcompiler calls here by path.
- Nothing in the app itself changed since 0.19.0.

## 0.19.3 · 2026-11-20

- A publishing run of the worker build (`binaries` workflow, `publish` checked) checks every credential in its first few seconds: it names everything that is missing at once, checks that the release tag is free and that it can create a release in formai-binaries, and only then starts the four builds.
- The signing values have the same names and formats as in formcompiler, so the same values serve both. They still have to be set in this repository.
- Windows signing through Azure uses Microsoft's own action; the program the workflow called before is not one Microsoft offers.
- On macOS the worker is flattened before it is signed, the same shape the app's engine has had since 0.18.1, and the signed program is started once before it is recorded. If Apple refuses a worker, the run prints Apple's reason.
- Nothing in the app itself changed since 0.19.0.

## 0.19.2 · 2026-11-20

- The worker build (`binaries` workflow) can finish. Its last job stopped because the Windows build wrote the notices file with Windows line ends, so its record disagreed with the other three. The notices are written the same on every platform now.
- Three more stops behind that one are fixed before they were reached. All four platforms install the worker from one committed lock on Python 3.12 (they were making four different locks, and the Mac builds were using Python 3.14). The pre-release check accepts a release of one worker while the other has none yet, and no longer asks for a checksum on a source that is a PyPI page.
- Nothing in the app itself changed since 0.19.0.

## 0.19.1 · 2026-11-20

- The worker build (`binaries` workflow) asks for the `macos-15` runner for Apple silicon. GitHub retired the macOS 14 image on 2026-11-02, so the first run lost that job before it started. The Apple silicon worker's recorded minimum is macOS 15, as the Intel one already was.
- Nothing in the app itself changed since 0.19.0.

## 0.19.0 · 2026-11-19

- The menu bar has 13 menus where it had 28: File, Edit, View, Insert, Format, Draw, Modify, Annotate, Model, Engineer, Tools, Window, Help. Annotate holds Dimension and Drawing; Model holds Sketch, Parametric, Part, Solid (the old Model menu), Assembly, Curve, Surface, Form, Mesh and Graph; Engineer holds Simulate, Generate, Manufacture, Produce, Routing and Electronics. Every command is where it was, one level down, and keeps its group in the command palette.
- The home is a port of formdeck's home. The side panel is narrower, can be resized by its edge and hidden with a tab, and remembers both. Demos, templates and recent files are cards in grids that fill the width; templates have category chips and a search box; an empty Recent shows a card, not a box. While the home is open it fills the window and the status bar is hidden.
- The tool rail and the panel column on the right take formvis's measurements: a 52 px rail with its tinted surface, smaller tool buttons with a dot for variants, a glass flyout; panel heads with the name in a tab chip. The column collapses to a strip of icons, each opening its panel in a flyout beside the strip, and remembers it.
- The three browser demos carry the new interface.
- Known: the panel column still stacks every panel of every workspace, so its strip is long. Showing a panel only in the workspaces it belongs to is the next step. The drawing that stays hidden until the first zoom in the packaged Linux build on a virtual display (0.18.0) is still open.

## 0.18.1 · 2026-11-19

- The Mac builds are accepted by Apple's notary. Both Mac builds of 0.18.0 were refused for two files, the engine's Python library as it was reached through two links: the library was signed inside its framework and then shipped as two plain copies outside it. The engine now leaves the freeze on macOS with the library as one regular file, no framework and no links, and is signed after that. Linux and Windows builds are unchanged.
- Nothing in the app itself changed since 0.18.0.

## 0.18.0 · 2026-11-19

- AMOLED Black, a true-black theme for OLED screens: the window, the panels, the drawing canvas and the 3D view are `#000000`, and panels are told apart by their borders. It is in Preferences with the other themes and paints black from the first frame of a reload.
- The tools on the left rail are grouped as in the rest of the family: 16 groups in four clusters, one button per group showing its current tool, and a flyout on press and hold or right click that lists the group's tools with their shortcuts. The chosen tool is remembered per group. Every tool that was on the rail is still there.
- The empty row between the document tabs and the canvas is gone. The array bar that used it now floats over the top edge of the canvas only while an array is edited, and the canvas no longer moves when it appears. Window > Tool Bar, which toggled that row, is removed.
- Drawing surfaces follow the theme properly: the 2D canvas, the 3D view, the render preview and the ECAD views repaint in the same frame as a theme change, the grid stays visible on black, the 3D selection highlight is the same blue as in 2D, and the `THREE.Color` warnings on every document are gone.
- The interface passes the family design-language audit: the ECAD colours moved into the token sheet and two stray literals are tokens.
- A drawing opened while the engine was still answering for another document could show an empty canvas until the next zoom: the request for the new document was dropped. The canvas now always goes on to the document that is active.
- The registry entry signs Mac builds with `apple` (Developer ID signature plus notarization), as formcompiler 0.16.0 requires of every app. The first Mac builds of this app are therefore also its first notarization.
- Known and open: in the packaged Linux build on a virtual display with software rendering, a demo opened from the home shows the grid only until the first wheel step or zoom extents. The cause is not found; it is not the fault above. `frontend/HASHOUT_LOG.md`, entry R24, has what is known.

## 0.17.0 · 2026-11-18

- The first build through formcompiler. The registry file passes its check and builds in contract mode for Apple silicon, Intel Macs, Linux and Windows; the release stays a draft on this repository. The Linux AppImage no longer stops on the physics library's plugin files, and `formCAD.bat desktop build` passes its arguments on.
- The splash bar carries the family gradient. On macOS a window whose page stops twice within two minutes offers Restart FormCAD or Quit, and the engine now exits with the shell even when its launcher was force-closed.
- The home screen follows the family layout: the formCAD mark, Start, Recent, Templates, Projects and Outputs, a list of open drawings, and a Demos section.
- Three demos open from the home screen as untitled copies: a dimensioned floor plan on an A3 sheet, a parametric plate with its feature tree, and a node graph that drives a plate with a ring of bolt holes. The part and the graph show without the 3D worker; editing them needs it.
- Three browser demos, `demo/`, `demos/part/` and `demos/graph/`: the real window over a recording of the engine, opened from `index.html` with no install and no network.
- The kernel and mesher workers are downloaded from the `formcad/` releases of nodemode-dev/formai-binaries. No worker release exists yet, so 3D editing and simulation wait for the first one.

## 0.16.2 · 2026-11-04

- A README in the Form family layout with screenshots of the part, drawing sheet, node graph and NURBS views.
- The manual, the wiki and the skill packs now state the current version.

## 0.16.1 · 2026-11-03

- The unified app icon for the desktop window, the web favicon and the README, and the family icon set.
- Co-ownership of the repository is recorded in the code owners file.

## 0.16.0 · 2026-11-03

- Two agent skill packs: `skills/formcad-harness` for agents that install, run, verify and extend FormCAD, and `skills/formcad-driving` for agents that operate it through its MCP server and command line, both passing the skill validator.
- A user manual (`docs/MANUAL.md`) covering every workspace, and a wiki (`.docs/wiki/`) on getting started, the architecture, each workspace group, automation and agents, building and releasing, licensing and data provenance, and contributing.
- Workspace panels load their data only when shown and only for the documents they serve, so editing a board or a part no longer waits on every other workspace.

## 0.15.0 · 2026-11-03

- Weldments: structural members from your own profile sketches along a frame of lines, with miter, butt, cope and trim corners, gussets and end caps, and a cut list with both cut angles placed as a table on a drawing.
- Mold tools: draft and undercut colours for a pull direction, a parting line, shut-offs for through holes, a mold block split into core and cavity with a volume check, and shrinkage.
- A toolbox of screws, nuts, washers, pins, bearings and structural shapes built from the sizes you enter or import from your own table, inserted into assemblies with their mates.
- Inspection: numbered characteristics from product manufacturing information and drawing dimensions, balloons and a first-article style report; saved model-based views.
- Cost estimates from material, machine time, setup and tooling, manufacturability checks for machining, sheet metal, printing and molding, a design checker for your own rules, and a carbon estimate from factors you enter.
- Release preparation: the binaries repository layout with checksums and the source offer, signing scripts, release workflows and the family registry files, ready to publish.

## 0.14.0 · 2026-11-03

- Generative design: preserved and obstacle regions, loads, a safety factor target and manufacturing methods (3D printing, milling, cutting, casting), giving several outcomes with mass and safety factor that you can apply as mesh or solid bodies.
- Electronics: schematic capture with generated symbols, hierarchical sheets, buses and electrical rule checks; boards with layers, footprints from FormCAD's own land pattern generator, tracks, vias, copper pours with thermal reliefs, design rule checks with fabricator profiles that name their sources, and a two-layer autorouter.
- Board outputs: Gerber X2, Excellon drill, IDF, a 3D board for assemblies, an outline kept in step with an enclosure part, and KiCad files on request.
- Harnesses routed through clips with bend radius checks, flattened to a formboard drawing with wire lists and from-to tables.
- Tube and pipe runs with bend tables for benders, generated fittings and cut lists, and electrical schematics numbered and matched to the harness wires.

## 0.13.0 · 2026-11-03

- A Simulation workspace: studies on parts and assemblies with materials that name their sources, loads, fixtures, contacts and mesh controls, meshed by a separate mesher program, with contour plots, deformed shapes, animation, probes, sections and reports.
- Linear static stress, modal frequencies, heat conduction, thermal stress and linear buckling on curved second-order elements, in jobs you can cancel, with memory checked before a solve.
- First versions of nonlinear statics with plasticity and rubber-like materials, contact, quasistatic and dynamic events, fatigue life from S-N curves, and laminated composites, each checked against a published or analytic case.
- Topology optimization with preserved regions, symmetry and a stress check that keeps the result under your limit, turned into a mesh body; basic shape optimization.
- Flow: laminar pipe and duct flow on FormCAD's own solver, an optional link to SU2 if you install it, electronics cooling, duct pressure loss, and injection fill time with pack and warp shown as estimates.

## 0.12.0 · 2026-11-03

- A Manufacture workspace: setups with stock and work coordinates, a tool library of your own, feeds and speeds, and operations that regenerate when the model changes.
- Milling: face, pocket, contour with leads, adaptive clearing, drilling cycles, rest machining, and 3D parallel, waterline, scallop and adaptive roughing; NC output through post templates for LinuxCNC and grbl with a cycle time.
- Stock removal simulation with gouge marks, 3+2 indexing and simultaneous 5-axis on a table-table machine with collision checks.
- Turning, mill-turn setups, probing cycles, and laser, plasma, waterjet and router cutting with kerf, leads, pierce points and cut order; parts and flat patterns nested onto sheets.
- 3D printing: FormCAD's own slicer with perimeters, rectilinear, grid and gyroid infill, skins, supports, bridges, retraction and Marlin G-code, an orientation study, build plate arrangement, 3MF plates and a layer-by-layer preview; metal printing gets orientation, block supports and warnings.

## 0.11.0 · 2026-11-03

- Joints in assemblies: rigid, revolute, slider, cylindrical, pin-slot, planar and ball, with limits, as-built joints, joint links and drives.
- Motion studies on a timeline with plots of joint values, contact sets that stop the motion, and dynamics with gravity and contacts through MuJoCo in a job you can cancel (not available on Intel Macs).
- A local vault for your files: versions, branches, merges that list each conflict with both values, check-in and check-out with locks, lifecycle states and revisions, where-used, and comments and markup pinned to the model.
- Path-traced rendering in the 3D view, appearances and environments that name their sources, decals, turntables, and final images up to 4K rendered in the window, a hidden window or a headless browser.
- Storyboards from exploded steps, drives and camera moves, five technical illustration styles, and MP4 video export.

## 0.10.0 · 2026-11-03

- STEP files in the AP203, AP214 and AP242 schemas and IGES files carry names, colours, layers, assembly structure and units both ways; when a file's unit differs from the drawing's you choose to convert or keep the numbers.
- Product manufacturing information in 3D: dimensions, the fourteen geometric tolerance characteristics and datums attached to faces and edges, written to AP242 STEP and read back with a report of anything dropped.
- 3MF, GLB and PLY files, with a warning whenever a mesh format carries no unit.
- Form modelling: subdivision bodies with creases, primitives, forms from sketches, editing with soft selection and live symmetry, bridge and fill hole, converted to a closed solid with a continuity report.
- A mesh workspace: repair, self-intersection marks, reduce, remesh, plane sections, mesh booleans and mesh to solid with flat and cylinder face merging, each with progress and Cancel.
- Plastic parts: a rule set whose every value names its source, boss, rib, snap hook, lip and groove features, a wall thickness map and a checks report.
- Graph: the headless run takes a document, the editor reopens your last graph, and loops get scope, pass and collect settings.

## 0.9.0 · 2026-11-03

- Sheet metal parts: a rule for thickness, inside radius and bend method (K-factor, bend allowance, bend deduction or your own table); base, edge and miter flanges, closed, open, teardrop and rolled hems, jogs, bends along a sketch line, bend and corner reliefs, and converting a constant-thickness solid by finding its bends.
- Flat patterns: show and refold in place, bend lines marked up or down with angle and radius, cut list properties (blank size, area, cutting length, bend count), DXF export for laser cutting or for bending, and flat pattern views on drawings with bend notes.
- The graph: a node editor for building geometry from wired nodes, with data trees, item, list and tree access, longest, shortest and cross matching, graft, flatten, simplify and the other tree tools, and only the affected nodes recomputing when something changes.
- About 185 nodes: numbers, sliders, panels, toggles, buttons, value lists, maths and expressions, lists, sets, vectors, planes and transforms, curves, surfaces, solids, intersections, references to the open drawing and attributes; preview in the 3D view and bake into the drawing in one undoable step.
- Loops, an optimizer that tunes sliders to minimise or maximise a result, graphs run without the window from the command line, over HTTP or by an agent through MCP, `.graph` files, and node plugins that load like other plugins, with placeholders when one is missing.
- Fixes: pressing Enter at a file prompt from a macro or an agent now obeys the granted folders; detail views draw their boundary circle.

## 0.8.0 · 2026-11-03

- Analysis in the 3D view: zebra stripes, Gaussian and mean curvature, draft angle against a pull direction, deviation between surfaces or from points, and curvature combs, each with a colour scale you can edit.
- A gumball for moving, rotating and scaling with typed values, a pivot you can relocate and align, and 3D object snaps.
- 3DM files: open and save through the kernel, with curves and untrimmed surfaces kept exactly; trimmed faces are written as a surface plus its trim curves with a warning that STEP keeps them better.
- Meshes: from solids or files, weld, unify normals, fill holes, show naked edges; STL and OBJ read and write.
- Assemblies: components from part files or embedded parts, sub-assemblies, missing and changed file handling that never takes a change silently, patterns that follow part features, configurations and a bill of materials with fixed find numbers.
- Mates: thirteen kinds with degrees of freedom shown per component and an explanation when mates conflict; drive or drag a mechanism, exploded views with steps, interference and clearance checks.
- Drawings from 3D on the layout sheets: projected views in first or third angle, auxiliary, section, detail, broken and cropped views that update with the model; dimensions that follow the model, model items, centre marks, section hatching, geometric tolerance frames and datums drawn from FormCAD's own symbols, balloons, a BOM table and a title block filled from the document.
- Splitting and copying bodies now stay through a rebuild; curve drag previews come from the engine.

## 0.7.0 · 2026-11-02

- A new app icon on the desktop app, the browser tab and the splash, and a README in the form family layout.
- Parametric parts: a feature tree with a rollback bar, suppress, reorder, rename and errors that never lose the tree; sketches on planes and faces; extrude and revolve with every end condition; fillet, chamfer, shell, draft, linear and circular patterns and mirror; references that survive edits upstream.
- Sweep, loft, boundary solids, ribs and a hole builder (simple, counterbored, countersunk and tapped holes). Its size table ships with 24 coarse thread pitch rows from one public standard copy, each marked with its source and status; clearance, counterbore, countersink and tap drill sizes are left for you to fill in, because no free primary source for them could be read.
- Multibody parts, reference planes, axes, points and coordinate systems, configurations, design tables, a materials library with sources, and mass properties about any coordinate system.
- NURBS curves: by control points or through points, rebuild, fit, degree and knot editing, offset, extend, match, and blend curves up to G3, with a continuity report.
- Surfaces: loft, one and two rail sweeps, network, patch, edge, planar, blend and match surfaces to G2, extend, offset, trim, split and join; fillet, chamfer and blend edges; booleans that explain why they failed and show naked edges; a seam continuity check with G0, G1 and G2 badges in the 3D view.
- A model tolerance setting used by every 3D operation.
- Fixes: construction planes and the 3D grid are computed by the engine; installed-package plugins are checked by hash; VPORTS 4 always makes four tiles; layout tab menus update in place.

## 0.6.0 · 2026-11-02

- A built-in LISP language: type expressions at the command line, load routines with APPLOAD, run commands from routines, with file access limited to the support folders you choose and runaway routines stopped.
- Scripts (.scr) with progress, stop and resume; your own command aliases; a macro recorder that saves what you do as a script or a Python macro.
- Python macros that run in a separate, limited process after you trust each file.
- FormCAD as an MCP server for agents such as Claude Code, over stdio or HTTP, with a tool for every command; a local control protocol; a command-line tool that converts and runs files without the window.
- Plugins from a folder or from installed packages, off until you enable each one and checked against their file hashes.
- Inquiry and file commands: LIST, STATUS, TIME, COUNT, NEW, CLOSE, SAVE, AUDIT, RECOVER and COMPARE.
- A 3D view: open STEP and IGES files, create boxes, cylinders, spheres, cones, tori and extrusions, combine them, measure mass properties, and view them wireframe, shaded, with edges, hidden line, ghosted, x-ray or technical, with orbit, a view cube, named views and construction planes.
- Parametric constraints on drawings and sketches: geometric and dimensional constraints, auto-constrain, status colours, a conflict explainer that refuses over-defining dimensions, and a Parameters Manager with equations and units.
- Layouts from template files; Named Viewports shows the configuration you pick; a wider layer manager in viewports; several fixes to TRIM, ARRAYPOLAR, DIMLINEAR and MLEADER.

## 0.5.0 · 2026-11-02

- Blocks with base points, insertion at any scale and rotation, exploded insertion, writing a block to its own drawing, purge, replace and burst; attributes with prompts, defaults, display modes, editing, synchronising and the Block Attribute Manager; attribute data extraction to CSV.
- The Block Editor with dynamic block parameters and actions, in-place reference editing, and external references to other drawings with relative, absolute or no paths, nesting, reload, unload, bind and clipping.
- Layers completed: every property, filters, layer states, and the layer tools (isolate, freeze, lock, merge, delete, walk, previous and more); the Layer Properties Manager and a Layers panel.
- Layouts with paper sizes, margins and page setups; viewports with their own scale, lock, clipping and per-viewport layer overrides; switching between paper and model space; named views and tiled model viewports.
- DXF open and save from R12 to R2018, keeping layers, blocks, attributes, layouts and viewports; SVG and SVGZ import; DWG open and save through a converter you install yourself.
- Plotting to PDF (several sheets, layers you can switch in the viewer, searchable text, links), PNG at a set resolution and SVG in millimetres, with colour-dependent and named plot styles, page setups, plot preview and publishing several layouts at once.
- The Properties palette now asks the engine to change lengths, angles and areas, and Quick Select runs in the engine.
- Stretch with a crossing window drawn on the canvas now moves only the points inside it.

## 0.4.0 · 2026-11-02

- Every Modify command: erase and restore, move, copy, rotate, scale, mirror, stretch, offset, trim and extend (quick and standard), break, join, lengthen, align, reverse, fillet, chamfer, blend, explode, polyline and spline editing, nested copy, move-copy-rotate, change space and flatten.
- Selection by window, crossing, fence and polygons now follows the real shape of each object.
- Rectangular, polar and path arrays stay editable as one object; groups; match properties and the property commands; rename; linetype, colour and lineweight commands.
- The Properties palette, Quick Properties, QuickCalc, Find and Replace and Quick Select.
- Hatches and gradients with 23 patterns, island detection, gap tolerance and boundaries that the hatch follows when they move; boundary and region creation and region union, subtract and intersect; a hatch dialog with pattern swatches.
- Single-line and multiline text with an in-place editor, text styles, right-to-left text, Arabic joining, Thai and kerning.
- Every dimension type with styles, all dimension settings, 20 arrowheads, editing tools and dimensions that follow their objects; the Dimension Style Manager with a live preview.
- Leaders, multileaders, annotative scales, and tables with cell formulas such as SUM, merged cells and table styles.

## 0.3.0 · 2026-11-02

- The drawing area now draws: lines, arcs, circles, ellipses, polylines with widths, splines, points, text, fills and linetypes, in colour and lineweight, with a grid, axes, a crosshair, a view cube and a coordinate icon.
- Pan with the middle button or trackpad, zoom at the cursor with the wheel, double-click the middle button to see everything.
- Every Draw command works with all its options: line, construction line, ray, polyline, polygon, rectangle, arc (all eleven ways), circle (including tangent to two or three objects), donut, ellipse and elliptical arc, 2D solid, point, divide, measure, spline, helix, revision cloud, wipeout, 3D polyline, centre mark, centre line, multiline with styles and editing, and break line.
- Commands show a live preview while you pick points.
- Object snaps (endpoint, midpoint, centre, node, quadrant, intersection, apparent intersection, insertion, perpendicular, tangent, nearest, parallel, extension, geometric centre) with markers and tooltips; polar and object snap tracking, ortho, snap and grid, isometric drafting, typed distances along the cursor direction.
- Select by clicking, by window or by crossing; grips stretch, move, rotate, scale and mirror, with copies.
- Dynamic input shows coordinates, distances and angles next to the cursor.
- Text renders with an original single-stroke font or any installed TrueType or OpenType font, with every multiline text formatting code.
- A constraint solver for drafting and sketching reports under, fully and over defined geometry and names conflicting constraints.

## 0.2.0 · 2026-11-02

- FormCAD opens as a desktop app: a rounded splash, then the window appears whole with the FormCAD Home screen, title bar, menus and status bar.
- Home offers eight templates (2D drawings in millimetres or inches, part, assembly, drawing sheet, surface, form and graph) and lists recent files, projects and outputs.
- A docked command line takes commands with autocomplete, history, recall and clickable options; LINE, CIRCLE, ARC, PLINE, RECTANG, POINT, ERASE, MOVE, COPY, UNDO, REDO, SETVAR, LAYER and UNITS work with typed coordinates.
- The status bar switches grid, snap, ortho, polar, object snap, tracking, dynamic input and lineweight, and shows the 3D kernel's state.
- Preferences has seventeen sections with every drafting, display, selection, file and interface option; the theme follows the rest of the form family.
- Drawings save as .fcad files, keep a backup, autosave in the background and offer recovery after a crash.
- The 3D kernel runs as a separate program; in development it reports OpenCascade 8.0.1.
- The command palette (Ctrl or Cmd K) finds every interface and drafting command.

## 0.1.0 · 2026-11-02

- The repository starts: Apache-2.0 license with the NodeAgentc, Inc. copyright, notices, readme, editor and git settings, and the rules agents follow when they work on formCAD.
- No application code yet: the development plan is waiting for review.
