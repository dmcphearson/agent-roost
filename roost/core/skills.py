"""What the bundled skills run: roost pickup (where an area or project stands, for a fresh Session),
roost note (one entry in a folder's inbox.md), and roost setup skills (roost/skills copied into
~/.agents/skills and linked for Claude Code)."""
import os, re, shutil, sys, tempfile, unicodedata
from datetime import datetime
from pathlib import Path

from roost.core import areadata, formatting
from roost.core import taskdata

BUNDLED = Path(__file__).resolve().parent.parent / "skills"
MARKER = ".roost-skill"   # in each copy roost made, so it never replaces a folder someone else put there
DECISIONS_SHOWN = 5
LOG_LINES_SHOWN = 50
DECISION = re.compile(r"## D-\d+\b")


# ---------- roost pickup ----------

def folder_name(folder):
    folder = Path(folder)
    return f"{folder.parent.parent.name}/{folder.name}" if folder.parent.name == "projects" else folder.name


def read(path, default=""):
    try:
        return Path(path).read_text(errors="replace")
    except FileNotFoundError:
        return default


def without_title(text):
    """A file's text minus its first "# " heading line."""
    lines = text.strip("\n").split("\n")
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    return "\n".join(lines).strip()


def task_lines(folder):
    out = []
    for t in taskdata.read_tasks(folder):
        line = f"- {t['id']} {t['priority']} {t['title']}"
        if t["owner"]:
            line += f" (claimed by {t['owner']}" + (f" since {t['claimed']:%Y-%m-%d %H:%M})" if t["claimed"] else ")")
        if t["blocked_by"]:
            line += f", blocked by {', '.join(t['blocked_by'])}"
        out.append(line)
    return out


def recent_decisions(folder):
    """The newest entries of decisions.md, whole; the file keeps them newest first."""
    entries, current = [], None
    for line in read(Path(folder) / "decisions.md").split("\n"):
        if DECISION.match(line):
            current = [line]
            entries.append(current)
        elif current is not None:
            current.append(line)
    return ["\n".join(e).strip() for e in entries[:DECISIONS_SHOWN]]


def month_log(folder, now):
    lines = read(Path(folder) / "log" / f"{now:%Y-%m}.md").split("\n")
    return [l for l in lines if l.strip() and not l.startswith("# ")][-LOG_LINES_SHOWN:]


def project_lines(area):
    out = []
    for p in areadata.subfolders(Path(area) / "projects"):
        if (p / "AGENTS.md").is_file():
            n = areadata.open_tasks(p)
            st = str(areadata.read_meta(p).get("status") or "no status")
            out.append(f"- {p.name}: {st}, {n} open task{'s' if n != 1 else ''}")
    return out


def knowledge_lines(area):
    base = Path(area) / "knowledge"
    return [f"- knowledge/{p.relative_to(base)}" for p in sorted(base.rglob("*.md")) if p.is_file()] if base.is_dir() else []


def pickup_text(folder, now=None):
    """What a fresh Session needs to start work in an area or project, as Markdown."""
    folder, now = Path(folder), now or datetime.now()
    is_project = folder.parent.name == "projects"
    head = [f"# {folder_name(folder)}", f"Folder: {folder}",
            "If this Session didn't start in that folder, read its AGENTS.md now and follow it."]
    if is_project:
        meta = areadata.read_meta(folder)
        head += [f"Goal: {meta.get('goal') or '(none)'}", f"Done when: {meta.get('done_when') or '(none)'}"]

    def section(title, lines, empty="None."):
        return ["", f"## {title}", ""] + (lines or [empty])

    handoff = without_title(read(folder / "HANDOFF.md"))
    decisions = "\n\n".join(recent_decisions(folder))
    out = head
    out += section("Handoff", handoff.split("\n") if handoff else [], "Nothing yet.")
    out += section("Open tasks", task_lines(folder))
    out += section("Recent decisions", decisions.split("\n") if decisions else [])
    out += section(f"Log {now:%Y-%m}", month_log(folder, now), "Nothing logged this month.")
    if not is_project:
        out += section("Projects", project_lines(folder))
        out += section("Knowledge", knowledge_lines(folder))
    return "\n".join(out) + "\n"


def pickup_flags(parser):
    parser.add_argument("where", nargs="?", metavar="AREA[/PROJECT]",
                        help="the area or project (default: the folder you're in, else general)")


def pickup_command(args):
    try:
        text = pickup_text(areadata.log_target(args.where))
    except ValueError as e:
        print(f"roost pickup: {e}", file=sys.stderr)
        return 1
    sys.stdout.write(text)
    return 0


# ---------- roost note ----------

def check_note(text):
    """The note's body: trailing space and blank lines trimmed, no control characters but newline and tab."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("a note needs text")
    bad = [c for c in text if c not in "\n\t" and unicodedata.category(c) in ("Cc", "Zl", "Zp")]
    if bad:
        raise ValueError(f"the note has a control character ({bad[0]!r}); remove it and try again")
    return text.rstrip().lstrip("\n")


def add_note(folder, text, who=None, now=None):
    """Append one entry to the folder's inbox.md and commit it in the area repo; returns the file.
    Secrets are redacted first; a body line that would start an entry ("## ") is written as "\\## "."""
    body, _ = formatting.redact(check_note(text))
    who = taskdata.who_or_session(who)
    now = now or datetime.now()
    area = taskdata.area_root(folder)
    path = Path(folder) / "inbox.md"
    lines = [("\\" + l if l.startswith("## ") else l) for l in body.split("\n")]
    entry = f"\n## {now:%Y-%m-%d %H:%M} | {who}\n" + "\n".join(lines) + "\n"
    before = path.read_text() if path.exists() else None
    with taskdata.area_lock(area):
        with open(path, "a") as fh:
            if before is None:
                fh.write("# Inbox\n")
            fh.write(entry)
        _, rel = areadata.area_of(path)
        agent = who.split(":")[0]
        try:
            areadata.commit(area, [rel], f"{agent}: note", agent, who)
        except ValueError:
            if before is None:
                path.unlink()
            else:
                path.write_text(before)
            raise
    return path


def note_flags(parser):
    parser.add_argument("text", nargs="?", help="the note (or pipe it in on stdin)")
    parser.add_argument("--in", dest="where", metavar="AREA[/PROJECT]",
                        help="whose inbox.md (default: the folder you're in, else general)")


def note_command(args):
    text = args.text
    if text is None:
        text = "" if sys.stdin.isatty() else sys.stdin.read()
    try:
        text, kinds = formatting.redact(check_note(text))   # before anything is touched, even the general area
        path = add_note(areadata.log_target(args.where), text)
    except ValueError as e:
        print(f"roost note: {e}", file=sys.stderr)
        return 1
    if kinds:
        print(f"roost note: redacted {len(kinds)} secret{'s' if len(kinds) != 1 else ''}", file=sys.stderr)
    print(f"Noted in {path}")
    return 0


# ---------- roost setup skills ----------

def setup_skills(home=None):
    """Copy each bundled skill to ~/.agents/skills/<name> and link ~/.claude/skills/<name> to it.
    Replaces only copies roost made; returns (name, problem) for each one it had to leave alone."""
    home = Path(home) if home else Path.home()   # read now, from $HOME, never fixed at import
    problems = []
    for src in sorted(p for p in BUNDLED.iterdir() if (p / "SKILL.md").is_file()):
        name = src.name
        copy = home / ".agents" / "skills" / name
        link = home / ".claude" / "skills" / name
        if os.path.lexists(copy) and not (copy.is_dir() and not copy.is_symlink() and (copy / MARKER).is_file()):
            problems.append((name, f"{copy} isn't roost's copy; left it alone"))
            continue
        copy.parent.mkdir(parents=True, exist_ok=True)
        fresh = Path(tempfile.mkdtemp(dir=copy.parent, prefix=f".{name}."))
        shutil.copytree(src, fresh, dirs_exist_ok=True)
        (fresh / MARKER).write_text("Installed by roost setup skills; replaced on the next run.\n")
        if copy.exists():
            shutil.rmtree(copy)   # roost's own marked copy
        os.replace(fresh, copy)
        if link.is_symlink() and os.path.realpath(link) == os.path.realpath(copy):
            continue
        if os.path.lexists(link):
            problems.append((name, f"{link} is already there and isn't roost's link; left it alone"))
            continue
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(copy)
    return problems
