# Security policy

## Supported versions

Security fixes go into the newest release. Please update before reporting, and
check whether the problem is still there.

| Version | Supported |
| --- | --- |
| The newest release | Yes |
| Anything older | No |

## Reporting a vulnerability

**Do not open a public issue for a security problem.** Use GitHub's private
reporting instead: on the repository's **Security** tab, choose **Report a
vulnerability**. Include what you found, the steps to reproduce it, the version and
platform, and what an attacker could do with it.

You can expect an acknowledgement within a week. We will keep you informed while it
is fixed and credit you in the release notes, unless you would rather not be named.

## What counts

FormCAD runs on your own machine, so the things that matter most are the ways
something outside it could get in:

- **The engine** binds to loopback (127.0.0.1, port 8290 from source) and asks every
  request for a token made new at each start. Anything that makes it reachable from
  another machine, or lets a web page you visit call it: getting past the loopback
  check, the Host check, the Origin check or the token.
- **Agents**: the MCP server (`./formCAD mcp`), the command line and the control
  port (off unless it is asked for) running a command that touches files, processes
  or settings in a way its classification for macros and agents does not allow.
- **The agent dock**: its terminal and its Claude Code, Codex, Cursor, Antigravity and
  Grok tabs. A tab's token reaching anything but the MCP server, a token outliving its
  tab, the window's own token or the engine's settings reaching a program's
  environment or command line, or the terminal routes accepting a tab's or a macro's token.
- **Scripting**: the LISP dialect, macros and Python macros reaching outside the
  isolated process they run in or the system sandbox around it, and a plug-in
  loading when its recorded hash does not match.
- **Files**: opening or importing a drawing or model (`.fcad`, DXF, SVG, STEP, IGES,
  3DM, STL, OBJ, PLY, 3MF, GLB), a node graph or a template in a way that crashes
  the engine, exhausts memory or writes outside the folder it was asked to write to.
- **The downloaded workers**: the geometry kernel, the mesher, the BIM worker and
  EnergyPlus are separate programs the app downloads from
  [formai-binaries](https://github.com/nodemode-dev/formai-binaries) and checks
  file by file against a record shipped inside the app. Installing a file that does
  not match that record, a file the record does not list, or anything from another
  address is a vulnerability.
- **Jobs**: a simulation, generative or toolpath job that gets past its size checks
  and takes the machine down.

Bugs that need someone to already control your machine, or to run a modified build
of FormCAD, are ordinary bugs: please open an issue for those.

## What FormCAD sends over the network

FormCAD collects nothing about you and has no account and no telemetry. It makes a
request outside your computer only in these cases, each one started or turned on by
you:

- **Updates**: Check for Updates reads one small file of the newest FormCAD release on
  GitHub, which holds its version number. The desktop app does so at each start only
  after you turned that on. Update downloads the new version from `dl.formai.studio`.
  The app installs it only when it carries a signature made with the key the app was
  built with, and only after you press Restart and update. Nothing about you or your
  work is sent, and an agent cannot start any of this.
- **The downloads of the kernel, the mesher, the BIM worker and EnergyPlus**: one
  archive each from the
  [formai-binaries](https://github.com/nodemode-dev/formai-binaries) releases on
  GitHub, checked file by file with SHA-256 against the record the app ships.
- **Render environments**: a larger copy of an environment is one HDR file from Poly
  Haven (`dl.polyhaven.org`), checked with SHA-256 and its size against the
  catalogue the app ships. No other host is accepted.
- **The agent dock's install lines**: when Claude Code, Codex, Cursor, Antigravity or
  Grok is missing, the dock shows the line that installs it and an Install button.
  FormCAD runs that line only when you press Install (or choose an Install command),
  in a terminal tab that shows it; the maker's own installer then contacts its maker.
  A program you start in a tab talks to its own service as it does anywhere.
- **Exchange rates**: Get the rates of the day in the takeoff pulls one small file of
  the European Central Bank (`www.ecb.europa.eu`), each time only after you agree in a
  window that says so. Nothing of your work is sent, and an agent cannot start it.
- **Services you turn on yourself**: the Assistant's language model, the AI
  visualizer, a BCF server, the buildingSMART dictionary lookup and an IPP print
  server. Each is off until you name it or tick it.
- **A team server you join** receives the documents you share on it. It runs on a
  computer of yours or of your office.

Nothing else is sent. A request from FormCAD to any other address is a
vulnerability, and so is any of these happening without you asking for it.

## Who holds the session key and the window key

The engine makes two keys at each start. The session key goes into `session.token`
in the data folder, a file only your user can read; outside agents use it, and with
it alone they reach `/mcp` and nothing else, so every change they ask for meets the
permission question. The window key opens the rest of the engine: every `/api` route
except `/api/health` and the key's own route. The desktop app's own window receives
both keys from the app, never from a page the engine serves. Started for a browser
(`./formCAD serve` or the dev build), the engine gives the window key to the first
page that asks (a reload keeps it). A second page is told the engine already has its
window; a second tab of the same browser takes over once the first page is gone. The
engine's pages carry a content security policy: they run their own scripts and talk to
their own engine, nothing else. Macros and agent tabs carry their own scoped
keys, and the command line runs its own engine. A second page, an outside agent,
another user of the computer or a web site getting a working window key is a
vulnerability.

`FORMCAD_HOST` set to anything but loopback makes the engine listen beyond this
computer and prints a warning at start. It still answers only requests whose Host is
127.0.0.1 or localhost.
