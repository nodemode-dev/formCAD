# formcad-bim {release} ({triple})

The BIM worker of FormCAD: a frozen Python program with IfcOpenShell (IFC reading, editing, geometry and writing), its IDS checker, its BCF client and its model compare, clash and schedule tools. FormCAD downloads this archive on first use of the BIM studio, checks every file against the record it ships, and installs it into its per-user data folder. It never sits inside the signed application and the application never links it; the two talk JSON lines over standard input and output.

- `formcad-bim` starts the worker.
- The library folder next to it holds the shared libraries and the Python runtime. They are separate files.
- This archive as a whole is under the GNU General Public License, version 3 or later, because it carries parts under that licence. `GPL-3.0.txt`, `LGPL-3.0.txt`, `LGPL-2.1.txt` with `OCCT-EXCEPTION.txt` and `BIM-LIBRARIES-LICENCES.txt` are the licence texts, `THIRD-PARTY-NOTICES.txt` names every part, and `SHARED-LIBRARIES.txt` names the work, the licence and the source of every library file.
- `GPL-OFFER.txt` is the written offer of the complete corresponding source. The source is on the release page `bim-{release}` of https://github.com/nodemode-dev/formai-binaries together with `requirements.lock`.
- Check this archive with `SHA256SUMS` from the release page.
