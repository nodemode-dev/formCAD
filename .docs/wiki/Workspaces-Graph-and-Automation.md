# The graph and automation

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-graph-dark.webp"><img src="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-graph-light.webp" alt="A solved node graph that builds a plate with bolt holes"></picture>

**The graph.** A node editor with data trees, about 185 nodes, preview and bake, loops and an optimizer. Commands `graph`, `graphnew`, `graphnode`, `graphconnect`, `graphrun`, `graphbake`; Grasshopper files open as a graph, with placeholders for components FormCAD does not have; headless with `formcad-engine graph run`. File format: `docs/GRAPH_FORMAT.md`. Writing nodes: `docs/NODE_SDK.md`.

**Automation.** LISP (`lisp`, `appload`), scripts (`script`, `rscript`), macros (`macrorecord`, `macroplay`), plugins (`plugins`, `pluginenable`), the CLI and MCP. The trust rules are on [[Agents-and-MCP]].

See manual chapters 5 and 13.
