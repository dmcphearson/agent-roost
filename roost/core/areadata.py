"""Areas and their projects in ~/.roost/areas. An area is a responsibility owned indefinitely: its
own git repository holding AGENTS.md, HANDOFF.md, decisions.md, log/, TASKS.md, inbox.md and
knowledge/. A project has a goal and a definition of done, lives in its area's projects/ with the
same files (no knowledge/), and moves to archive/ when it closes."""
import difflib, json, os, re, stat, subprocess, sys, tempfile, unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path, PurePosixPath

from roost.core import config
from roost.core.mdfiles import frontmatter, yaml_text

NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
GENERAL = "general"
REVIEW_EVERY = 7          # days between an area's reviews, unless its AGENTS.md says otherwise
AGENTS = ("claude", "vibe", "ask")
FALLBACK_AUTHOR = ("Agent Roost", "roost@localhost")   # when git has no identity of its own
STALE_HOURS = 12          # a task claim this old with no refresh can be taken over
CLAIMED = re.compile(r"  - Owner: .* \(claimed (\d{4}-\d{2}-\d{2} \d{2}:\d{2})\)")

RULES = """\
- Read HANDOFF.md first: it says where things stand.
- Read decisions.md before changing anything it covers. Accepted decisions bind: if a task conflicts with one, stop and ask.
- Log every action taken outside these files, one line each, in log/<YYYY-MM>.md. Never edit past lines.
- Tasks are in TASKS.md; change them through roost task.
- Don't edit this file. Propose changes at wrap-up.
"""
SHARED = {
    "HANDOFF.md": "# Handoff\n\nNothing yet.\n",
    "decisions.md": "# Decisions\n\nNewest first. Append only: supersede an entry rather than editing it.\n",
    "TASKS.md": "# Tasks\n",
    "inbox.md": "# Inbox\n",
}


def areas_dir():
    return config.ROOST_HOME / "areas"


def check_name(name, what):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError(f"{what} name {name!r}: use lowercase letters, digits, and hyphens, starting with a letter or digit")


def agents_md(meta, title, intro):
    lines = ["---"] + [f"{k}: {yaml_text(str(v))}" for k, v in meta.items()] + ["---", "", f"# {title}", "", intro, "", RULES]
    return "\n".join(lines)


def scaffold(folder, files, folders):
    folder.mkdir(parents=True)
    for name, text in files.items():
        (folder / name).write_text(text)
    for name in folders:
        (folder / name).mkdir()
        (folder / name / ".gitkeep").write_text("")


def git(folder, *args):
    r = subprocess.run(["git", "-C", str(folder), *args], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if r.returncode:
        raise ValueError(f"git {args[0]} failed in {folder}: {r.stderr.strip()}")
    return r.stdout


def commit(repo, paths, message, agent=None, session=None):
    """Commit just these paths in the area's repo, as roost's own author when git has no identity,
    with Agent and Session trailers when given. The pre-commit hook still runs."""
    identity = []
    if not git_identity(repo):
        name, email = FALLBACK_AUTHOR
        identity = ["-c", f"user.name={name}", "-c", f"user.email={email}"]
    trailers = ["-m", f"Agent: {agent}\nSession: {session}"] if agent else []
    git(repo, "add", "--", *paths)
    git(repo, *identity, "commit", "-q", "-m", message, *trailers, "--", *paths)


def git_identity(repo):
    r = subprocess.run(["git", "-C", str(repo), "config", "user.email"], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() != ""


def new_area(name, today=None):
    """Create an area and its repository; returns its folder."""
    check_name(name, "area")
    folder = areas_dir() / name
    if folder.exists():
        raise ValueError(f"area {name} already exists: {folder}")
    meta = {"kind": "area", "review_every": REVIEW_EVERY, "reviewed": (today or date.today()).isoformat()}
    intro = "How agents work in this area. Keep it short: rules, where things live, and when to read each file."
    scaffold(folder, {"AGENTS.md": agents_md(meta, name, intro), **SHARED}, ("log", "knowledge", "projects", "archive"))
    git(folder, "init", "-q")
    commit(folder, ["."], f"Create area {name}")
    install_pre_commit(folder)
    return folder


def new_project(area, name, goal, done_when, repo=None, today=None):
    """Create a project in an area and commit it to the area's repository; returns its folder."""
    check_name(name, "project")
    home = areas_dir() / area if isinstance(area, str) and NAME.fullmatch(area) else None
    if home is None or not (home / "AGENTS.md").is_file():
        raise ValueError(f"no area {area!r}: create it with roost area new {area}")
    if not (goal or "").strip():
        raise ValueError("a project needs a goal")
    if not (done_when or "").strip():
        raise ValueError("a project needs a definition of done (done_when)")
    folder = home / "projects" / name
    if folder.exists():
        raise ValueError(f"project {area}/{name} already exists: {folder}")
    meta = {"kind": "project", "goal": goal, "done_when": done_when}
    if repo:
        meta["repo"] = repo
    meta.update(tasks="local", status="active")
    intro = "How agents work on this project. It closes when done_when is met."
    scaffold(folder, {"AGENTS.md": agents_md(meta, name, intro), **SHARED}, ("log",))
    commit(home, [f"projects/{name}"], f"Create project {name}")
    return folder


def ensure_general():
    """The catch-all area, created once."""
    if not (areas_dir() / GENERAL).exists():
        new_area(GENERAL)
    return areas_dir() / GENERAL


def open_tasks(folder):
    """Top-level unchecked tasks in the folder's TASKS.md."""
    try:
        lines = (folder / "TASKS.md").read_text().splitlines()
    except FileNotFoundError:
        return 0
    return sum(1 for line in lines if line.startswith("- [ ] "))


def stale_claims(folder, now=None):
    """Claims in the folder's TASKS.md older than STALE_HOURS."""
    now = now or datetime.now()
    try:
        lines = (folder / "TASKS.md").read_text().splitlines()
    except FileNotFoundError:
        return 0
    stamps = [datetime.strptime(m[1], "%Y-%m-%d %H:%M") for m in map(CLAIMED.fullmatch, lines) if m]
    return sum(1 for t in stamps if now - t >= timedelta(hours=STALE_HOURS))


def read_meta(folder):
    try:
        return frontmatter((folder / "AGENTS.md").read_text())
    except FileNotFoundError:
        return {}


def review_due(meta, today):
    try:
        reviewed = date.fromisoformat(meta["reviewed"])
        every = int(meta.get("review_every") or REVIEW_EVERY)
    except (KeyError, TypeError, ValueError):
        return True
    return reviewed + timedelta(days=every) <= today


def subfolders(folder):
    try:
        return sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith("."))
    except FileNotFoundError:
        return []


def status(today=None):
    """Each area, by name, with its own open tasks, whether its review is due, and its projects."""
    today = today or date.today()
    rows = []
    for area in subfolders(areas_dir()):
        projects = []
        for p in subfolders(area / "projects"):
            st = str(read_meta(p).get("status") or "")
            projects.append({"name": p.name, "status": st, "open_tasks": open_tasks(p), "ready_to_close": st == "done",
                             "stale_claims": stale_claims(p)})
        rows.append({"name": area.name, "open_tasks": open_tasks(area), "review_due": review_due(read_meta(area), today),
                     "stale_claims": stale_claims(area), "projects": projects})
    return rows


# ---------- commands ----------

def print_status():
    rows = status()
    if not rows:
        print("No areas yet: run roost setup areas, or roost area new <name>.")
        return 0
    width = max([len(a["name"]) for a in rows] + [len(p["name"]) + 2 for a in rows for p in a["projects"]])
    for a in rows:
        print(f"{a['name'].ljust(width)}  {a['open_tasks']:>3} open" + ("   review due" if a["review_due"] else "")
              + stale_note(a))
        for p in a["projects"]:
            print(f"{('  ' + p['name']).ljust(width)}  {p['open_tasks']:>3} open   {p['status'] or '—'}"
                  + (", ready to close" if p["ready_to_close"] else "") + stale_note(p))
    return 0


def stale_note(row):
    n = row["stale_claims"]
    return f"   {n} stale claim{'s' if n != 1 else ''}" if n else ""


def area_flags(parser):
    sub = parser.add_subparsers(dest="action", metavar="<action>", required=True)
    new = sub.add_parser("new", help="create an area and its git repository", description="Create an area in ~/.roost/areas.")
    new.add_argument("name", help="lowercase letters, digits, and hyphens, e.g. grc")


def area_command(args):
    try:
        print(new_area(args.name))
    except ValueError as e:
        print(f"roost area new: {e}", file=sys.stderr)
        return 1
    return 0


def project_new_command(args):
    try:
        area, sep, name = args.id.partition("/")
        if not sep:
            raise ValueError(f"{args.id}: give <area>/<project>")
        print(new_project(area, name, args.goal, args.done_when, repo=args.repo))
    except ValueError as e:
        print(f"roost project new: {e}", file=sys.stderr)
        return 1
    return 0


def setup_areas():
    """roost setup areas: the default agent for new Sessions, and the general area."""
    while True:
        try:
            answer = input(f"Default agent for new Sessions ({', '.join(AGENTS)}) [ask]: ").strip().lower() or "ask"
        except EOFError:
            answer = "ask"
        if answer in AGENTS:
            break
        print(f"  Choose one of: {', '.join(AGENTS)}.")
    config.save_config(default_agent=answer)
    print(f"  \033[32m✓\033[0m Default agent: {answer}")
    print(f"  \033[32m✓\033[0m Catch-all area: {ensure_general()}")
    return run_setup_hooks()


def run_setup_hooks():
    try:
        script = setup_hooks()
    except ValueError as e:
        print(f"  \033[33m!\033[0m Hooks not set up: {e}")
        return 1
    print(f"  \033[32m✓\033[0m Commit hook {script}, registered with Claude Code and Vibe")
    return 0


# ---------- append-only files and the commit hooks ----------
# decisions.md and every .md file in a log/ folder only grow. The one edit allowed to a decision is
# its Status: line, and review may move superseded entries to decisions-archive.md beside it.

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
LAUNCHER = Path(__file__).resolve().parents[2] / "bin" / "roost"   # the roost these hooks were set up by
PRE_COMMIT = """#!/bin/sh
# Agent Roost: decisions.md and log/ files are append-only. Runs: roost hook pre-commit
ROOST="{launcher}"
[ -x "$ROOST" ] || ROOST=roost
exec "$ROOST" hook pre-commit
"""


def append_only(rel):
    p = PurePosixPath(rel)
    return p.name == "decisions.md" or (p.suffix == ".md" and "log" in p.parts[:-1])


def blob_lines(repo, ref):
    """A file's lines at ref ("HEAD:path", or ":path" for the index) as bytes, split on newlines only
    and read raw: no diff driver, textconv, decoding or binary detection in between. None if git
    can't read it."""
    r = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", ref], stdin=subprocess.DEVNULL, capture_output=True)
    if r.returncode:
        return None
    lines = r.stdout.split(b"\n")
    return lines[:-1] if lines and lines[-1] == b"" else lines


def changed_lines(old, new):
    """(lines of old that new removed or replaced, lines new added), matched line by line."""
    removed, added = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if op in ("delete", "replace"):
            removed += old[i1:i2]
        if op in ("insert", "replace"):
            added += new[j1:j2]
    return removed, added


def append_only_problems(repo):
    """(path, message) for each staged change that removes or edits past lines of an append-only file.
    Fails closed: a file it can't read raises ValueError."""
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q", "HEAD"],
                          stdin=subprocess.DEVNULL, capture_output=True).returncode == 0
    raw = subprocess.run(["git", "-C", str(repo), "diff", "--cached", "--no-renames", "--name-status", "-z",
                          "HEAD" if head else EMPTY_TREE], stdin=subprocess.DEVNULL, capture_output=True)
    if raw.returncode:
        raise ValueError(f"git diff failed in {repo}: {raw.stderr.decode(errors='replace').strip()}")
    fields = [os.fsdecode(f) for f in raw.stdout.split(b"\0")]   # round-trips any path back to git

    def read(ref, required):
        lines = blob_lines(repo, ref)
        if lines is None and required:
            raise ValueError(f"can't read {ref!r} to check it; refusing the commit")
        return lines or []

    out = []
    for status, rel in zip(fields[0::2], fields[1::2]):
        if not rel or not append_only(rel):
            continue
        shown = rel.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
        if status.startswith("D"):
            out.append((rel, f"{shown}: deleted, but it is append-only"))
            continue
        old = read(f"HEAD:{rel}", required=not status.startswith("A")) if head else []
        removed, _ = changed_lines(old, read(f":{rel}", required=True))
        if PurePosixPath(rel).name == "decisions.md":
            archive = str(PurePosixPath(rel).with_name("decisions-archive.md"))
            old_archive = read(f"HEAD:{archive}", required=False) if head else []
            moved = set(changed_lines(old_archive, read(f":{archive}", required=False))[1])
            removed = [l for l in removed if not l.startswith(b"Status:") and l not in moved]
        if removed:
            out.append((rel, f"{shown}: {len(removed)} existing line(s) changed or removed, but it is append-only; add new lines instead"))
    return out


def append_only_violations(repo):
    """What the staged changes do to append-only files, as messages; empty when they only append."""
    return [message for _, message in append_only_problems(repo)]


def install_pre_commit(repo):
    hook = Path(repo) / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(PRE_COMMIT.format(launcher=LAUNCHER))
    hook.chmod(0o755)


def area_of(path):
    """(area folder, path relative to it) for a path inside an area, else (None, None)."""
    try:
        rel = Path(path).resolve().relative_to(areas_dir().resolve())
    except ValueError:
        return None, None
    if len(rel.parts) < 2:
        return None, None
    area = areas_dir().resolve() / rel.parts[0]
    return (area, str(PurePosixPath(*rel.parts[1:]))) if (area / ".git").exists() else (None, None)


def commit_edit(path, agent, session):
    """Commit one edited file inside an area. False when it's outside any area or unchanged; raises
    ValueError (committing nothing) when the edit breaks an append-only file."""
    area, rel = area_of(path)
    if area is None or not git(area, "status", "--porcelain", "--", rel).strip():
        return False
    git(area, "add", "--", rel)
    problems = append_only_violations_for(area, rel)
    if problems:
        git(area, "reset", "-q", "--", rel)
        raise ValueError("; ".join(problems))
    commit(area, [rel], f"{agent}: {rel}", agent, session)
    return True


def append_only_violations_for(area, rel):
    return [message for path, message in append_only_problems(area) if path == rel]


def hook_flags(parser):
    sub = parser.add_subparsers(dest="action", metavar="<action>", required=True)
    sub.add_parser("pre-commit", help="refuse staged edits to past lines of decisions.md and log/ (git runs this)")
    c = sub.add_parser("commit", help="commit an agent's edit inside an area, from hook JSON on stdin")
    c.add_argument("agent", help="claude or vibe")


def hook_command(args):
    if args.action == "pre-commit":
        problems = append_only_violations(Path.cwd())
        for p in problems:
            print(f"roost: {p}", file=sys.stderr)
        return 1 if problems else 0
    try:
        event = json.loads(sys.stdin.read() or "{}")
        tool_input = event.get("tool_input") or {}
        path = tool_input.get("file_path") or tool_input.get("path")
    except (ValueError, AttributeError):
        return 0
    if not path:
        return 0
    session = os.environ.get("ROOST_SESSION") or f"{args.agent}:{str(event.get('session_id') or 'unknown')[:8]}"
    try:
        commit_edit(path, args.agent, session)
    except ValueError as e:
        print(f"roost: not committed: {e}", file=sys.stderr)
        return 2
    return 0


# ---------- roost log ----------

def append_log(folder, text, refs, who, now=None):
    """Add one line to the folder's log for this month; returns the file. Doesn't commit."""
    if not text.strip():
        raise ValueError("a log line needs text")
    for what, value in [("text", text), ("who", who)] + [("ref", r) for r in refs]:
        check_log_field(what, value)
    now = now or datetime.now()
    path = Path(folder) / "log" / f"{now:%Y-%m}.md"
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        path.write_text(f"# Log {now:%Y-%m}\n\n")
    line = f"{now:%Y-%m-%d %H:%M} | {who} | {text.strip()}" + (f" | {', '.join(refs)}" if refs else "")
    with open(path, "a") as fh:
        fh.write(line + "\n")
    return path


def check_log_field(what, value):
    """One field of a log line: no line breaks or other control characters, and no " | " separator,
    so a value can't forge or split an entry."""
    if any(unicodedata.category(c) in ("Cc", "Zl", "Zp") for c in value) or " | " in value:
        raise ValueError(f"the log {what} {value!r} has a line break, a control character or \" | \"")


def log_who():
    if os.environ.get("ROOST_SESSION"):
        return os.environ["ROOST_SESSION"]
    if os.environ.get("CLAUDE_CODE_SESSION_ID"):
        return f"claude:{os.environ['CLAUDE_CODE_SESSION_ID'][:8]}"
    return config.read_config().get("log_name") or os.environ.get("USER") or "me"


def log_target(where):
    """The area or project folder roost log writes to."""
    if where:
        area, _, project = where.partition("/")
        folder = areas_dir() / area
        if not NAME.fullmatch(area) or not (folder / "AGENTS.md").is_file():
            raise ValueError(f"no area {area!r}")
        if project:
            folder = folder / "projects" / project
            if not NAME.fullmatch(project) or not (folder / "AGENTS.md").is_file():
                raise ValueError(f"no project {where!r}")
        return folder
    try:
        rel = Path.cwd().resolve().relative_to(areas_dir().resolve())
    except (ValueError, FileNotFoundError):
        return ensure_general()
    if not rel.parts:
        return ensure_general()
    folder = areas_dir() / rel.parts[0]
    if len(rel.parts) >= 3 and rel.parts[1] == "projects" and (folder / "projects" / rel.parts[2] / "AGENTS.md").is_file():
        return folder / "projects" / rel.parts[2]
    return folder if (folder / "AGENTS.md").is_file() else ensure_general()


def log_flags(parser):
    parser.add_argument("text", help="what happened, one line")
    parser.add_argument("--ref", action="append", default=[], help="a task, decision, file or link it relates to (repeatable)")
    parser.add_argument("--in", dest="where", metavar="AREA[/PROJECT]", help="where to log it (default: the folder you're in, else general)")


def log_command(args):
    try:
        folder = log_target(args.where)
        who = log_who()
        path = append_log(folder, args.text, args.ref, who)
        area, rel = area_of(path)
        commit(area, [rel], f"{who.split(':')[0]}: log", who.split(":")[0], who)
    except ValueError as e:
        print(f"roost log: {e}", file=sys.stderr)
        return 1
    print(f"Logged in {path}")
    return 0


# ---------- roost setup hooks ----------

COMMIT_SCRIPT = """#!/bin/sh
# Agent Roost: commit an agent's edit inside ~/.roost/areas. Usage: roost-commit claude|vibe, hook JSON on stdin.
# Runs: roost hook commit "$1"
ROOST="{launcher}"
[ -x "$ROOST" ] || ROOST=roost
exec "$ROOST" hook commit "$1"
"""
VIBE_BLOCK = """
[[hooks]]
name = "roost-commit"
type = "post_tool"
match = "re:edit|write_file"
command = "{command}"
timeout = 30.0
description = "Agent Roost: commit edits inside ~/.roost/areas"
"""


def private_replace(path, text):
    """Replace a settings file in one step, keeping its permissions (owner-only for a new one), since
    it can hold secrets."""
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        mode = 0o600
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def setup_hooks():
    """Write ~/.agents/hooks/roost-commit and register it with Claude Code and Vibe, once each."""
    home = Path.home()   # read now, from $HOME, never fixed at import
    script = home / ".agents" / "hooks" / "roost-commit"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(COMMIT_SCRIPT.format(launcher=LAUNCHER))
    script.chmod(0o755)

    settings = home / ".claude" / "settings.json"
    try:
        data = json.loads(settings.read_text())
    except FileNotFoundError:
        data = {}
    except ValueError:
        raise ValueError(f"{settings} isn't valid JSON; fix it, then run roost setup hooks again")
    command = f"{script} claude"
    post = data.setdefault("hooks", {}).setdefault("PostToolUse", [])
    if not any(h.get("command") == command for e in post for h in e.get("hooks", [])):
        post.append({"matcher": "Edit|Write|MultiEdit", "hooks": [{"type": "command", "command": command}]})
        settings.parent.mkdir(parents=True, exist_ok=True)
        private_replace(settings, json.dumps(data, indent=2) + "\n")

    hooks_toml = home / ".vibe" / "hooks.toml"
    text = hooks_toml.read_text() if hooks_toml.exists() else ""
    if 'name = "roost-commit"' not in text:
        hooks_toml.parent.mkdir(parents=True, exist_ok=True)
        with open(hooks_toml, "a") as fh:
            fh.write(("\n" if text and not text.endswith("\n") else "") + VIBE_BLOCK.format(command=f"{script} vibe"))
    return script
