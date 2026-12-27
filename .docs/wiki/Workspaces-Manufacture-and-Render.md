# Manufacture, render and costing

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-machining-dark.webp"><img src="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-machining-light.webp" alt="The tool path of a milled pocket and the Manufacture panel"></picture>

**Manufacture.** Setups, tools, operations (`camsetup`, `camtool`, `camop`, `camgenerate`), 5-axis and stock simulation, turning (`camturnprofile`), probing (`camprobe`), cutting and nesting (`camnest`), posts for LinuxCNC and grbl and posts in the style of five other controllers (`camexport`). `camfeatures` finds the holes and pockets of a solid and makes the operations for them. The tool library reads and writes CSV, JSON and tool tables. No post was tried on a machine. Always simulate and inspect NC output before cutting.

**Print.** Prepare the plate turns, arranges and checks the parts, shows what needs support and where walls are thin, splits parts that are too large and opens the plate in your slicer. Screws and nuts with a real thread and a gap you set. FormCAD's own slicer: `slice`, `orientstudy`, `arrangeplate`, `additiveexport`. Marlin G-code, supports, a layer preview.

**Render and animation.** Path-traced rendering, materials and pictures on single faces, environments and appearances that name their sources, final frames up to 4K, storyboards and MP4 video. No GPU timings are claimed.

**Costing.** A profile of your own rates; per-part estimates; design-for-manufacture findings with editable thresholds; emissions from factors you import. Nothing is pre-filled.

See manual chapters 15, 16 and 23.
