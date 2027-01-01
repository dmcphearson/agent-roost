---
name: note
description: Capture an idea or a note in the current roost area's inbox.md, to be filed later. Use when the person runs /note, or asks to save, jot down, park, or note something for later.
argument-hint: "[what to save]"
---

# Save a note

What to save: `$ARGUMENTS`. If that's empty, it's what the person just asked you to save; if it's still unclear, ask.

1. **Write it** in the person's words, then only the context needed to understand it weeks from now (what prompted it, a file or link, an open question). A few lines; no secrets.
2. **Save it** in the folder this Session works in (or `--in <area>[/<project>]` when the person names one; outside any area it goes to `general`):

   ```
   roost note <<'EOF'
   <text>
   EOF
   ```

   It prints `Noted in <path>`. Tell the person where it went. If it fails, show the error.

A note is a capture, not a decision or a task: don't also add it to TASKS.md, decisions.md or a knowledge page. Review files the inbox later.
