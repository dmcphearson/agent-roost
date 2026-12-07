# Agent Roost

A Python 3 package, `roost/`, started by `bin/roost` (a small launcher). Its commands use only the standard library and must run on the macOS system Python 3.9. Its screens run on Textual, its one dependency, installed in `~/.roost/venv` (`TEXTUAL` in `roost/core/config.py` pins the version; `roost setup textual` installs it). `main()` starts the screens again on that venv's Python. Add no other dependencies.

## Layout

- `roost/core/`: everything that reads or changes Sessions, projects, notes, Handoffs, and roost's install, with no screens.
  A core module a tab shares a subject with is named `<subject>data.py` (`projectdata`, `sessiondata`, `notedata`, `statsdata`), so `core/projectdata.py` is the projects on disk and `tabs/projects.py` is the Projects tab.
- `roost/app/shell.py`: what every tab shares (keys, menus, pickers, the confirm and alert boxes). `roost/tabs/`: one module per tab, each a mixin class. `roost/app/ui.py` composes them into `UI` and lists the tabs (`TABS`). `roost/app/screen.py`: the Textual front end.
- `roost/cli.py`: the commands and `main()`. `roost/demo.py`: `roost --demo`.
- `roost.MODULES` lists every module lowest first. A module imports names only from the ones before it (no import cycles).
- Names the demo or a test replaces at run time (`gather`, `summarize`, `NOTES`, …) are read through their module everywhere else, like `sessiondata.gather()` or `config.NOTES`, so the replacement reaches every caller. A plain `from … import` of such a name would keep the original.

## Gotchas

- Each tab's `draw_*` only works out what to show (its rows, `corner`, `subhead`, and `bar`); its view in `roost/tabs/` (Textual widgets, `Region` rows built with `Line`) draws it and fills the screen-position maps the key and mouse handlers read. A view's per-draw hook is `settle()`, never `arrange` (Textual's own). Key handlers take Textual's key names (`up`, `enter`, `ctrl+q`) or a typed character.

- macOS ships ncurses 6.0 (2015). Its Python binding has no `get_wch`, and its mouse API can't report wheel-down. A rewrite that parsed SGR mouse reports by hand passed pty tests but broke clicking in real Ghostty, so it was rolled back. Any mouse or input change must be tried in a real terminal window before it's kept.
- Every `subprocess` call that runs `claude` must pass `stdin=subprocess.DEVNULL`. Without it, `claude --bg` read the caller's stdin and sent it to a live session as prompts.
- Before `claude --bg --resume <id>`, run `claude rm <id>` if `~/.claude/jobs/<id>` exists. A leftover job entry makes Claude start an empty copy under a new ID instead.
- `claude agents --json` keeps listing retired background sessions with `pid: null`; `live_sessions()` drops them.
- Claude Code's own output is colored; strip ANSI codes before matching it.
- `~/.claude/jobs/pins.json` is shared with Claude Code. Write it only through `set_pin()`, which takes the same `pins.json.lock` directory lock.
- Ghostty's process name is lowercase `ghostty`; match process names case-insensitively.

## Testing

`~/.roost/venv/bin/python -m unittest discover -s tests < /dev/null` uses demo data and temp paths (plain `python3` skips the Textual tests; `< /dev/null` because `roost note` reads stdin). For UI changes, `roost --demo` gives a safe live view. Never test against real sessions by piping input into roost.

### Red, then green

- New behavior and bug fixes get their tests from the `test-writer` agent (`.claude/agents/test-writer.md`) first, and those tests are shown failing before the change is made.
- The agent implementing a change doesn't write or edit tests. A test written or loosened so one's own work passes is a failure, whatever else it does: it ships a product that doesn't work.
- Changing or removing an existing assertion needs a reason tied to an intended behavior change, stated in the commit message.
- A test that can't fail (no assertion, or one that checks only its own mocks) doesn't count as a test.

## Versioning and release

Calendar versions, `YYYY.MM.XX`, in `VERSION` in `roost/core/config.py` and `version` in `plugin/.claude-plugin/plugin.json` (a test fails if they differ). Note changes in `CHANGELOG.md`. A release is a GitHub release (not just a tag) on main: `install.sh` and `roost update` read the latest one with curl, put its `roost/` and `bin/roost` in `~/.roost/app/<version>`, and copy the launcher to `~/.local/bin/roost`. The Homebrew formula lives in `dmcphearson/homebrew-tap` (`Formula/roost.rb`); after a release, update its `url` and `sha256`, and its Textual resources if `TEXTUAL` changed. roost must keep running on the macOS system Python 3.9.

## The Go rewrite (branch `v2`)

On `v2`, a Go rewrite grows beside the Python tree, which stays until launch. Feature branches for it come off `v2` and their PRs target `v2`.

- Build `go build ./cmd/roost`; test `go test ./...` from the repo root. Tests come from the test-writer first, shown red, as for Python.
- Packages live under `internal/` (`store`, `fsx`, `index`, `agent`, `terminal`); the binary is `cmd/roost`. The core library owns every read and write of `~/.roost`; the CLI, TUI and MCP server call it.
- Dependencies: the standard library, `modernc.org/sqlite` (pure Go, so the binary stays static), and Bubble Tea for the TUI. Add no others without asking. The CLI uses the standard `flag` package.
- Go and Python roost run side by side on the same `~/.roost`. The Go store reads everything Python has written, writes only forms Python reads back the same, and takes a lock for every write. Tests that cross that line run the Python side with `/usr/bin/python3`.
- No test reads or writes the real `~/.roost` or `~/.claude`: tests point `HOME` at a temp folder.

## Issues

Plans and tasks are tracked privately, outside this repo. This repo is public: commits, PRs, and code comments name no private plans, people, or companies.
