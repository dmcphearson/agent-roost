# Changelog

## Unreleased

- **Logo:** the wordmark is now Outfit SemiBold, the font all of the author's app logos share; the wren is unchanged

## 2026.11.29

- **License:** the source is now GPL-3.0-only. Releases up to 2026.11.10 stay Apache-2.0, and up to 2026.10.22 MIT

## 2026.11.10

- **Where Sessions open, in sight:** the key bar ends with `ctrl+t new tab` or `ctrl+t new window`, `opens tmux window` in tmux, or `opens here` with no terminal set
- **tmux:** inside tmux, roost opens a Session in a new tmux window named after it and jumps to its window when it's already open, on macOS and Linux. `roost setup` offers tmux when it's installed. On Linux, roost no longer offers the macOS-only terminals, and outside tmux a Session runs in the same terminal
- **Sessions open in a tab:** Ghostty, iTerm2, and Terminal.app open a Session in a new tab of their front window instead of a new window. ctrl+t switches between tab and window from any tab, `roost setup` asks, and the choice is `open_in` in config.json. Terminal.app needs Accessibility permission to open a tab and opens a window without it
- **Named Handoffs:** `/wrap-up roost version 2.5` names that Handoff: roost lists it as roost version 2.5 instead of by the Session's name, and its file name ends with `roost-version-2-5`. `roost handoff --title` does the same; without a name nothing changes
- **Resizable project list:** on the Projects tab, < and > make the list 4 columns narrower or wider, or drag the line between it and the details. It stays at least 24 columns and leaves the details at least 40, and roost keeps the width in config.json as project_list_width
- **Copy and Show in Files off the Mac:** copying uses tmux's clipboard inside tmux (it reaches your own computer's clipboard over SSH), then wl-copy, xclip or xsel, else the terminal itself. Show in Finder says Files and opens it with xdg-open on Linux with a display, and isn't offered without one. Claude Code's managed settings are read from `/etc/claude-code/` on Linux

## 2026.11.02

- **Sessions rows:** the views are words over the table, the current one underlined, each with its count. The table sits in an outline with the view in its top edge. Each Session takes two lines, its row and then its status mark and last message; STATUS is no longer a column, and the panel no longer repeats the last message
- **Live Sessions only:** a project's details list its running Sessions; a closed one a Handoff covers no longer shows (the Sessions tab's Closed view still has it). One closed in the last 7 days with no Handoff shows as closed, no Handoff, and its actions lead with writing its Handoff, then Resume this Session with its context's size and what re-reading it costs (2× on the 1-hour cache, 1.25× on the 5-minute one)
- **Full-width details:** a project's details fill the window beside the list instead of stopping at 80 columns; Next and Current state split the width
- **Outlined details:** each section of a project's details is a rounded outline with its title and count in the top edge. Next and Current state sit side by side, each showing its first lines and `… enter to expand`; with the keys in the details they're the first items, and enter expands one to the full width with all its text, its outline green, and folds it back again. Stats is now This month
- **Lighter lines:** rules, outlines, and the list's divider are drawn a step lighter, so they show on a dark background
- **Fixes:** roost no longer warns that Claude Code "changed its session list (missing id, state)" when no background Session is running; it checks each entry for what it needs, and a background entry for its job id. A long description in a project's Details wraps to the room its outline has, so no line loses its end to "…"
- **Summary strip:** centered under the tabs: on Projects, how many Sessions run, how many projects are ready to pick up, and what was spent today and this month; on Sessions, how many run, closed today, and are unfiled
- **Project rows:** each project in the list takes two lines, its name and then its status, how many Sessions run in it, and when it was last worked
- **Tasks:** a project's or sub-project's tasks are Markdown files in its `tasks/` folder, each with a status (todo, in-progress, in-review, done, blocked), the Session that claimed it, and dated notes. `roost task new`, `list`, `show`, `claim`, `note`, and `status` make and move them

## 2026.10.29

- **Tabs:** Projects, Sessions, Notes, and Stats, the current one in green; Tab and Shift+Tab move between them, a click on a name switches, and roost opens on the tab you last used. Sessions, Notes, and Stats take the whole window; a thin rule, with a blank row each side, sits under the tabs
- **Projects tab:** your 10 most recently worked open projects, then More projects (the rest, and the closed ones), opened in place with Enter or →, then + New project, every name starting in one column. The selected project's details sit beside the list, one column at most 80 wide: its name with its status in its colour, Next and Current state from its README, Sub-projects, Sessions, Handoffs (the newest with its first 3 lines), Notes, Details (description, repo, category and tags, folder), and its spend this month and over the last 30 days. → moves into the details to pick an item, ← or Esc back. The details scroll with the wheel or Page Up/Down when they don't fit, with ↓ more while there's more below. Sub-projects are in their project's details, not the list, and the table's columns are gone. A search still lists every match
- **Sessions is Running, Closed, and Unfiled:** three views instead of five. Closed lists every closed Session, newest first; Recently closed, Stale, and All are gone. A project's Show its Sessions opens on Running when one of its Sessions runs, else on Closed
- **Unfiled:** the Sessions tab's Unfiled view lists the Sessions no project lists and your notes, so each can be added to a project, made one, or let go
- **Notes no longer lag:** moving through the Notes list shows a long note's first 80 lines (→ reads the whole note), and only once the selection stops, so long notes and recaps no longer hold up every key
- **No background fills:** the top bar, the current tab, and the selected row in every list sit on the window's background. A selected row is marked by a green bar or › at its left and its name in bold green (the bar dims while the keys are in the details or a note). Menus, boxes, and cards keep theirs
- **Fixes:** the Notes tab draws the note beside its list from the first frame, instead of below it for a moment
- **Status bar:** a line above the keys, on every tab, says how many Sessions are running; a click on it opens Sessions on Running
- **Sub-projects:** a project's work splits into sub-projects (feature, bugfix, research, chore) in its `sub/` folder, each with its own README and Handoffs. `roost project new <project>/<slug> --type <type>` makes one; picking one up reads the parent project's README first, then the sub-project's own, then the project's other open sub-projects; wrap-up writes into the sub-project; `roost project list` shows them under their project. On the Projects tab, a project's details list its sub-projects; a project's actions add New sub-project and Start a Session in a sub-project, and search finds sub-projects (`type:bugfix` by type). Sessions know their sub-project: PROJECT, `project:` search, and Add to or Move to a project
- **Delete a project or sub-project:** Delete in its actions asks first, then asks you to type its name, then moves its folder to the Trash (a project's sub-projects go with it). Sub-projects can be renamed, like projects.
- **Grouped action menus:** every row's actions are grouped, a line between them: working on it, organizing it, then removing it (Stop and Delete last). A project's menu no longer offers New project (ctrl+n and + New project do).
- **Descriptions:** a project's or sub-project's summary is now its description (`description:` in the README; an older `summary:` still reads). It's optional when you make one, Edit its description changes it, `roost project description <id> "…"` sets it, and `/wrap-up` writes it from the Session's work when it's empty. `roost project new --summary` still works.
- **Finishing a sub-project:** when `/wrap-up` sets a sub-project to `done`, it writes one roll-up Handoff into the parent project (`roost handoff --roll-up`: what it set out to do, what shipped, decisions to keep, what's left open) and updates the parent README's Current state and Key decisions. `roost ledger` names a roll-up
- **Rename asks for two things:** the label (the name roost shows) and then the folder's name, which follows a new label when it was made from the old one. Sub-project rows show their label.

## 2026.10.25

- **IDE terminals:** in IntelliJ (and the other JetBrains IDEs), VS Code, or Cursor, with no `terminal` in config.json, Open and Start copy the command that runs the Session (`cd <folder> && claude …`) instead of replacing roost in that tab, and say how to open a new tab to paste it in

## 2026.10.24

- **Agent Roost:** the product's name everywhere it's named: the README (its title loses the rooster emoji), NOTICE, TRADEMARKS.md, and the top bar, which now reads "Agent Roost". The command stays `roost`
- **Logo:** a low-poly wren, with lockups, wordmarks, and PNGs in `brand/`
- **The wren in the terminal:** `roost --version`, `roost --help`, and `roost setup` show the wren in color above their text in a 24-bit color terminal (not when piped, or with `NO_COLOR` set), and an empty Projects or Sessions tab shows it under its note when the window has room for all of it

## 2026.10.23

- **License:** Apache License 2.0, with NOTICE and TRADEMARKS.md. Releases up to 2026.10.22 stay MIT
- **Typing no longer lags:** the refresh every few seconds reads Sessions and projects in a background thread, so keys never wait on it (it used to hold the screen for up to half a second, and a prompt being typed in didn't pause it). Pin, Rename, and Stop run in the background too, showing Restarting…, Renaming…, or Stopping… until they're done
- **Sessions tab:** columns size the way the Projects tab's do: each fits its longest value and its header with the sort arrow, a wide window's spare room goes to NAME, then PROJECT, then evenly to every column, and a narrow one takes from PROJECT first and NAME last. CONTEXT's sizes line up under its header. The `name_width` setting is retired
- **Stats:** the Project spend card's names are as wide as the longest one, not cut at 34 characters

## 2026.10.22

- **Dates:** lists and cards show a time for today (2:17 PM) and otherwise the date alone, MM/DD/YY or DD/MM/YY by your locale's date format. The Sessions tab keeps its relative times
- **Projects tab:** NAME is as wide as the longest name, and a wide window's spare room goes to NAME, then CATEGORY and TAGS until their values show whole, then evenly to every column. When the window is narrow the other columns give way first, LAST WORKED first and STATUS last. A project's unwrapped count goes on its own line under the running counts, so those rows take two lines and select, click, and scroll as one
- **Notes:** the card's Created date shows the same short way as Edited
- **README:** every row action (with screenshots of the menus), the Stats tab, and the settings in `config.json`
- **Fixes:** closing roost no longer raises an error when a redraw lands while the screen is being taken down
- **Tests:** split from one file into files by area, with shared helpers in `tests/support.py`
- **Log:** the "Claude Code X is newer than roost was tested with" line is logged once per Claude Code version (kept in `~/.roost/compat-logged.json`), not on every launch

## 2026.10.21

- **Notes tab:** notes are grouped into Backlog (tagged `backlog`), Recaps (tagged `recap`, folded until opened), and Notes. A note tagged both is under Backlog. Search matches a note's tags, so `/backlog` finds them
- **Projects tab:** Sessions no longer show under projects, and projects don't open. The SESSIONS column counts running Sessions, then unwrapped ones (closed, no Handoff covers them, not dismissed), like "○1 · 1 unwrapped". A project's Show its Sessions opens the Sessions tab on All, searching `project:<its id>`; esc clears it
- **Dismiss:** a closed Session's actions on the Sessions tab can dismiss it: it's marked dismissed, listed last, and no longer counted as unwrapped. Undismiss brings it back. Only roost's own list (`~/.roost/dismissed.json`) changes
- **Summaries:** a summary estimated over the cap runs with the cap raised for that run, and the confirm box says so, instead of stopping partway with nothing written
- **roost adopt:** a Move into `handoffs/` or `_archive/` is refused (it could replace an archived file or the First Handoff); a plan shown in a run keeps its new names for the rest of the run, even if skipped; a plan's Status is one or two lowercase words
- **Tests:** written by a separate test-writing agent and shown failing before each change; new tests cover the adopt plan checks, Handoff ownership, redaction, and every key the key bar names

## 2026.10.20

- **Session recaps are notes:** a recap is now a note tagged `recap` in `~/.roost/notes/`, shown on the Notes tab. Recaps in the old `~/.roost/sessions/` folder move there the first time roost runs. Starting a Session from a recap opens it in the recap's folder
- **Wrapping up:** a Session whose Handoff or recap is being written shows in its own section at the bottom of the Sessions tab. Up to three summaries run at once
- **Claude Desktop:** a Session open in Claude Desktop shows as "open in Desktop", and Enter switches to Desktop instead of saying its window wasn't found
- **Copying text:** drag over text and it's copied when you let go of the mouse; ctrl+c copies a selection too. A double or triple click acts on a row and no longer selects a whole panel's text
- **Clicks and boxes:** a triple-click acts once, a confirm box can be answered on any tab, and an error in an action shows as a box instead of closing roost
- **Summaries:** if you edit a project's README while its summary runs, roost keeps your edit and leaves the README alone
- **roost update** now updates Claude Code's copy of the plugin too, so Sessions get the new skills. Updating from 2026.10.19 runs the old update step, so run `roost update` once more afterward (roost reminds you at startup)
- **roost adopt** archives a second adopt on the same day beside the first, and refuses a plan that moves two folders to one path
- **Fixes:** a failed update says what's in place when it stops partway; pricing waits an hour before retrying a failed fetch; a recap marker can't point outside its project's `handoffs/`
- **README** brought up to date, with screenshots; `roost --demo` has its own made-up categories and numbers

## 2026.10.19

The first public release.

- **Sessions:** every Claude Code session in one table, with its state, last use, context size, and whether its prompt cache is still warm. Views for Running, Recently closed, Closed, Stale, and All. Open, pin, stop, restart, rename, or delete a Session from its actions
- **Projects:** project folders with their Sessions and Handoffs, by section, category, and tags. Start a Session for a project, or make one from a Session or a note. `roost adopt` brings existing folders into roost's project layout, planning each one and applying it only after you approve
- **Notes:** a Markdown scratchpad in `~/.roost/notes/`, read in a card beside the list and opened in your editor. `roost note` and `/roost:note` save one from the shell or a Session
- **Stats:** what your Claude work costs at list price, by day, kind, and project, with a calendar, records, and an optional monthly limit
- **ctrl+n, from any tab:** a new Project, Session, or Note; P, S, or N picks
- **The plugin:** `/roost:pickup` and `/roost:wrap-up` carry a Session's work into the next through Handoffs
- **Install** with `brew install dmcphearson/tap/roost`, or the curl script. `roost --demo` shows made-up Sessions, projects, and notes for screenshots
