---
name: wrap-up
description: Wrap up this Session so it can close without losing anything - propose log lines, decisions, knowledge and AGENTS.md changes as one diff for approval, rewrite HANDOFF.md, and release this Session's task claims. Use when the person runs /wrap-up, or asks to wrap up, hand off, save where things stand, or finish for now.
---

# Wrap up this Session

Wrap-up leaves the folder (the roost area or project this Session worked in) so that a fresh Session can pick up from its files alone. Never end the Session yourself.

1. **Find the folder and what changed.** Run `roost pickup` (or `roost pickup <area>/<project>` if this Session switched to one) for the folder's current state. Then look at what this Session did: the conversation, `git -C <area folder> log --since=<when this Session started>` (agent edits there are committed automatically), and the commits and PRs in any code repo it worked in.

2. **Draft the proposal** from what actually happened, nothing invented:
   - **Log:** one line per action git can't show (changes in outside systems, approvals the person gave, things sent). Skip what's already in this month's log.
   - **Decisions:** what the person decided, as new entries at the top of `decisions.md` in the file's format (`## D-<n> <title>`, `Status: accepted | <date> | by: <who>`, `Supersedes:` when it replaces one, then one sentence of context, decision and trade-off). For a replaced entry, the only change is its `Status:` line: `superseded by D-<n> (<date>)`. Never edit or delete anything else in `decisions.md` or `log/`.
   - **Knowledge:** what this Session learned that will still be true later, as changes to `knowledge/<topic>.md` pages (area only; set `reviewed:` to today on pages you touch). Drop what the page already says or what turned out wrong.
   - **AGENTS.md:** a rule the person stated, or a correction that should hold in every Session here.
   - **Tasks:** new work found (`roost task new "<title>" --done-when "…"`), tasks finished (`roost task done <id>`).

3. **Show it as one diff** (unified diff per file, plus the `roost log` and `roost task` commands you'll run) and ask for approval. Apply nothing to `AGENTS.md`, `decisions.md`, `knowledge/` or the log until the person says yes; they may accept only some parts. Then apply exactly what was approved: log lines through `roost log "<text>" --ref <task or decision>`, file changes by editing.

4. **Rewrite HANDOFF.md** (no approval needed) to where things stand now, not the Session's story, under about 60 lines: `## Goal and approach`, `## Done`, `## In progress`, `## Next` (the next concrete step), `## Open questions` (and who answers each). Leave out what git, the log or decisions already hold. Never paste secrets.

5. **Release claims.** Run `roost task release --mine`. Mention any task still in progress in HANDOFF.md instead of holding it.

6. **Project done?** If this is a project, its TASKS.md is empty and its `done_when` is met, tell the person it looks ready to close and ask; don't close it yourself.

7. **Check and finish.** Run `git -C <area folder> status --short`; if anything is left uncommitted, commit those paths in the area repo. End with the HANDOFF.md path and "Safe to close this Session."
