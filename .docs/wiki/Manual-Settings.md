# Settings

Preferences opens with Tools, Preferences... or Mod+, (on a Mac also from the FormCAD menu). The sections are listed on the left; click a section to scroll to it, or use the button under the list to fold the list. Every label shows in the interface language you choose. Part of the [[User-Manual]].

| Section | Groups and what they hold |
| --- | --- |
| **General** | **Startup** (Show Home at launch, Show Home when the last drawing closes, Restore the last session; in the desktop app also Look for a new version at start, off until you turn it on), **Behavior**, **Settings Storage**, **Reset** (Reset all preferences) |
| **Guided** | **Help while you work**: Off, New to CAD or I know CAD (see [[Manual-Interface]]) |
| **Interface** | **Theme** (the family's 26, then 13 more looks, with Match system appearance), **Language, Text and Scale**, **Motion and Notices** |
| **Workspace** | **Panels** (Show command line, Show side dock, Dock width, Panel layout: Reset Panels), **Tool buttons** (names and icons above the drawing, or icons only down the side), **Command line** (history; F2 opens the full history, Ctrl+9 shows or hides the line, typing anywhere still reaches it), the title bar options; on Linux, Use the Desktop's Titlebar |
| **Display** | **Interface** (theme mode, animations, interface size) and **Drawing area** (Model background, Layout paper, Crosshair size (%), Keep the system cursor visible over the drawing area, for screen magnifiers and readers) |
| **Drafting** | **Object snap** and **Snap, grid, polar tracking and Dynamic Input**, the quick versions of the drafting aids |
| **Selection** | **Selection modes**, **Grips and preview**, **Visual Effect Settings** (selection effect colour, selection area opacity) |
| **Snaps and Tracking** | **Snap and Grid**, **Polar Tracking**, **Object Snap**, **Dynamic Input**, **Typed coordinates** (whether `160,100` is a point or a size, for rectangles and for everything else), **Ortho**: the full drafting settings (also Tools, Drafting Settings...) |
| **Units and Precision** | **Display units** (Length unit, Angle unit, precision) and the **Current drawing**'s units |
| **Open and Save** | **New drawings** (Default save version), **Autosave and backup**, **DWG files** (Use a DWG converter: one you installed, or the DWG tools; FormCAD reads and writes DWG without it) |
| **Plot and Publish** | **Plotting** defaults, plot transparency |
| **User Preferences** | **Interface language**, **Limits and clicks** (Largest array (objects); Time-sensitive right-click: a quick right-click is Enter and holding opens the menu) |
| **Profiles** | **Profile**: FormCAD keeps your preferences, object snap modes and drafting toggles and restores them at start. Reset to Defaults (keeps the interface language) and Copy as JSON |
| **3D Navigation** | **Mouse and keyboard** (six sets of mouse buttons, wheel direction, zoom towards the cursor) and **3D mouse** (connect one, speeds for pan, zoom and orbit, follow only the strongest axis; not tested with real hardware) |
| **Modeling** | **Kernel**: Status, Version, Location, Install the modeling kernel, and the offer of a newer one when there is one |
| **Graph** | **Graph editor** options, shown when a graph is open |
| **Performance** | **Display** (Wheel zoom strength, Show lineweights on screen, Show transparency on screen, Fill solids and hatches; turning these off speeds up large drawings) and **Engine** (platform and engine version) |
| **Plugins** | **Registered tools**, **Installed plugins**, **Graph node types from plugins**, **Python macros** |
| **Agents** | **What agents may do now** (every permission with its date; Remove takes one back, Take all back all of them), **Folders agents may use** (Grant folder), **Outside agents** (ask, or always allow every one of them), When no window is open, Tools offered to agents, **Connect Claude Code** (its line brings a key of its own), **Agent Dock** (Show agent dock tour again) |
| **Assistant** | **Language model provider**: turn the Assistant on, choose the provider, address, model and key |

## Notes

- **Interface language.** Edit, Interface Language... or Preferences, Interface. FormCAD's interface has English and 29 translations. All texts of the interface, the prompts of the everyday commands and the common refusals and reports are translated; rarer prompts and messages are still English. Type the options of a prompt in English, as shown in the square brackets. Messages of the kernel, mesher and BIM worker stay English.
- **Interface size.** View, Interface Size, or Mod with +, - and 0.
- **Agent folders.** Only you can grant folders to agents, here in the window; an agent cannot change this setting.
- **Keys** for the Assistant's provider are kept in the system's secret store, never in the settings file. Where the system has none, they are kept in an encrypted file only you can read.
- **Reset all preferences** puts every preference back; your drawings are not touched.
