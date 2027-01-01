---
name: wrap-up
description: Wrap up this Session so it can be closed without losing what it learned - write its Handoff through roost handoff and rewrite the project's README to the current state. Use when the person runs /wrap-up, or asks to wrap up, hand off, save where things stand, or finish for now.
---

# Wrap up this Session

The Handoff's name: `$ARGUMENTS` (if that's empty, the Handoff has no name and is listed by the Session's).

Wrap-up leaves the next Session everything it needs: a Handoff in the project, and a README that says where the work stands. The Session itself stays open; never end it, run `/exit` or `/clear`, or close it for the person.

1. **Draft the summary** from this Session's conversation, in Markdown, with these headings (the Handoff puts it under `## Summary`, so use `###`):

   - `### What I did`: the work, in a few bullets.
   - `### What worked`
   - `### What failed and why`: dead ends, errors, and wrong turns, with the reason, so nobody repeats them. Write "Nothing" if nothing failed.
   - `### Decisions`: what the person decided, in their terms. Don't record your own guesses as decisions.
   - `### Open questions`: anything unresolved, and who has to answer it.
   - `### Next`: the next concrete step.

   Leave out what roost adds itself (date, model, tokens, cost, files changed, failed commands, commits, PRs). Never paste secrets, tokens, or passwords, even redacted.

2. **Write the Handoff.** Pipe the summary in through a quoted heredoc, so the shell doesn't expand anything in it:

   ```
   roost handoff --session ${CLAUDE_SESSION_ID} <<'ROOST_SUMMARY'
   …the summary…
   ROOST_SUMMARY
   ```

   With a name, add it as `--title`, so roost lists the Handoff by it rather than by the Session's name:

   ```
   roost handoff --session ${CLAUDE_SESSION_ID} --title "<the name>" <<'ROOST_SUMMARY'
   ```

   - It prints `Wrote <path>`. The project folder is the folder above `handoffs/`; in a sub-project (`<project>/sub/<slug>/`) that's the sub-project's folder, and its parent project isn't touched until the sub-project is finished (step 4). A path in `~/.roost/notes/` is a Session recap: skip steps 3 and 4, since a recap has no README or status.
   - If it says it redacted secrets, tell the person what kinds, and that they should check the Handoff and rotate anything real.
   - **"no project lists Session …":** this Session has no project or recap. Ask the person which they want:
     - **A Session recap**, for one-off work: suggest it when the work has no finish line. Run the handoff again with `--recap --summary "<one sentence>"` added. The recap is a note in `~/.roost/notes/`, named after the Session and tagged `recap`, so it shows on roost's Notes tab; later wrap-ups add to it, and it can become a project from roost (enter on the recap, then Make it a project).
     - **A new project**, when the work has a finish line: suggest an area, a project name, a goal and what counts as done. Run `roost project new <area>/<project> --goal "…" --done-when "…"`, then `roost project brief <id> --session ${CLAUDE_SESSION_ID}` to list this Session in it, then run the handoff again.
     Don't pick for them.
   - Any other error ("more than one project lists this Session", "already exists"): show it to the person and stop. Don't work around it.

3. **Rewrite the README body** so it describes the project now, not its history. Read `README.md` first.

   - Edit only below the frontmatter's closing `---`. Never change the frontmatter (`description`, `status`, `sessions`, `category`) by hand; roost commands own it.
   - Keep it under about 100 lines, in these sections: `## Current state`, `## Next`, `## Key decisions` (dated, newest kept; drop ones that no longer matter), and `## Files` (every other file in the folder, one line each saying what it is; skip `handoffs/` and `sub/`).
   - Keep any other section the person wrote that still holds.
   - The Handoff holds the story of this Session. The README holds only where things stand.

4. **Status.** Run `roost project status <id>` (a sub-project's id is `<project>/<slug>`; its statuses are active, blocked, and done). If this Session's work changes it (done, blocked, or back to active), propose the new value and ask. Only after a yes, run `roost project status <id> <value>`. Closing a project (`closed`) hides it on the home screen, so say that when you propose it. If nothing changed, leave it and don't ask.

   **Finishing a sub-project.** When a sub-project's status has just been set to `done`, tell its parent what it did, without its history:

   - Read the sub-project's README and its Handoffs in `handoffs/`, so the roll-up covers the whole sub-project, not only this Session.
   - Write the roll-up with these headings, short, about 30 lines in all: `### What it set out to do`, `### What shipped` (with PRs and commits by name), `### Decisions to keep` (the ones the parent should know), and `### Left open` ("Nothing" if nothing is). Pipe it in the same way as step 2, with `--roll-up` added:

     ```
     roost handoff --session ${CLAUDE_SESSION_ID} --roll-up <<'ROOST_SUMMARY'
     …the roll-up…
     ROOST_SUMMARY
     ```

     It prints `Wrote <path>` in the parent's `handoffs/`. An error (not a sub-project, not done, already exists): show it and skip the rest of this step.
   - Update the parent's `README.md` (the folder above `sub/`) under the same rules as step 3, but only two sections: `## Current state` (what the sub-project's work changed) and `## Key decisions` (the roll-up's Decisions to keep, dated). Leave its other sections alone.
   - Finishing doesn't remove the sub-project's worktree or branch.

5. **Description.** Run `roost project description <id>`. If it prints `(no description)`, write one sentence saying what the project (or sub-project) is, from this Session's work, and set it with `roost project description <id> "<sentence>"`. If it has one and this Session's work changed what the project is about, propose a new sentence and ask; set it only after a yes. Otherwise leave it.

6. **Finish** with the Handoff's path (and the roll-up's, if step 4 wrote one) and this line: "Safe to /clear or exit." Then stop.

For flags, run `roost handoff --help` or `roost project --help`.
