# FormCAD on Android

FormCAD runs on Android 14 or later on 64-bit Arm: tablets, Samsung DeX, Chromebooks and phones. It is the same window and the same engine as the desktop app, running inside the app. On Android FormCAD is a 2D drafting app. Part of the [[User-Manual]].

## Installing

Download formCAD-<version>-android-arm64.apk from the FormCAD release and open it. Android may ask you to allow installs from your browser or file manager. A newer APK installs over the one before.

## Layouts and touch

| Screen | Layout |
| --- | --- |
| A window at least 1024 dp wide, with a mouse or touchpad | the desktop layout |
| A tablet (at least 600 dp) | touch-sized controls |
| A phone | one column; the side dock is hidden and Preferences is narrower |

Tap where you would click. With a hardware keyboard the command line and the shortcuts work as on a computer.

## What works

2D drafting and editing, dimensions, text, hatches, blocks, layers, layouts, DXF open and save, .fcad files, plotting to a file, the command line, Preferences, the Assistant panel and every panel that needs only the engine.

**New, and not tried on a real device:** parts, solids, push and pull and STEP, through a kernel that runs inside the window. It loads at the first solid, which takes a while. If it cannot start, FormCAD stays a 2D app and says so.

## What does not

- **Desktop only:** the mesher and simulation studies, the BIM worker, DWG converters and EnergyPlus. Their buttons and commands say so instead of downloading.
- **Not available on Android:** the agent dock's terminals, and features whose Python packages have no Android build; each says "Not available on Android".
- The 3D view needs WebGL2; without it the 2D drawing canvas still works.

## Opening, saving and sharing

- Open a drawing from Files, mail or another app with FormCAD: it is copied into FormCAD and opened.
- **File, Save** keeps the drawing inside FormCAD.
- **File, Save a Copy to the Device...** copies the saved drawing out through Android's save sheet, where you choose the folder or cloud drive and the name.
- **File, Share...** sends the saved drawing to another app.

Save the drawing first: the two File commands work on the saved file.

## Agents through Termux

1. Install Termux and, in it, Claude Code, Codex, OpenCode or Grok Build.
2. Give FormCAD Termux's **Run commands in Termux** permission.
3. In Termux, set `allow-external-apps=true` in `~/.termux/termux.properties`.
4. FormCAD lists only the agents Termux reports. Cursor and Antigravity never appear on Android.
