---
name: pickup
description: Catch this Session up on a roost area or project, from its HANDOFF.md, open tasks, recent decisions and this month's log. Use when the person runs /pickup, asks to pick up or continue an area or project, or wants to switch this Session to another one.
argument-hint: "[area or area/project]"
---

# Pick up an area or project

What to pick up: `$ARGUMENTS`. If that's empty, use the folder this Session is working in.

1. **Load it.** Run `roost pickup <area>/<project>`, `roost pickup <area>`, or plain `roost pickup` for the current folder. It prints the folder's path, its Handoff, open tasks, newest decisions and this month's log; for an area, also its projects and knowledge pages. If it fails, show the error and stop. If you don't know which area the person means, run `roost status` and ask.
2. **Read the rules.** If this Session didn't start in that folder, read its `AGENTS.md` now and follow it as if it were loaded at start.
3. **Read only what's pointed to.** Open a knowledge page or an older log month only when the work needs it (`grep` the `log/` folder rather than reading it whole).
4. **Report back in a few lines:** where things stand, the next step, open questions, and any task already claimed by someone else. Then ask what to work on, unless the person already said.

Accepted decisions bind: if the work would go against one, stop and ask. Before working a task, claim it with `roost task claim <id>`; if someone else holds it, say who and don't work it.
