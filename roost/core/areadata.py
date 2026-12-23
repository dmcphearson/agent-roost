"""Areas and their projects in ~/.roost/areas. An area is a responsibility owned indefinitely: its
own git repository holding AGENTS.md, HANDOFF.md, decisions.md, log/, TASKS.md, inbox.md and
knowledge/. A project has a goal and a definition of done, lives in its area's projects/ with the
same files (no knowledge/), and moves to archive/ when it closes."""
import re, subprocess, sys
from datetime import date, timedelta

from roost.core import config
from roost.core.mdfiles import frontmatter, yaml_text

NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
GENERAL = "general"
REVIEW_EVERY = 7          # days between an area's reviews, unless its AGENTS.md says otherwise
AGENTS = ("claude", "vibe", "ask")
FALLBACK_AUTHOR = ("Agent Roost", "roost@localhost")   # when git has no identity of its own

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


def commit(repo, paths, message):
    """Commit paths in the area's repo, as roost's own author when git has no identity."""
    identity = []
    if not git_identity(repo):
        name, email = FALLBACK_AUTHOR
        identity = ["-c", f"user.name={name}", "-c", f"user.email={email}"]
    git(repo, "add", "--", *paths)
    git(repo, *identity, "commit", "-q", "-m", message)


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
            projects.append({"name": p.name, "status": st, "open_tasks": open_tasks(p), "ready_to_close": st == "done"})
        rows.append({"name": area.name, "open_tasks": open_tasks(area), "review_due": review_due(read_meta(area), today),
                     "projects": projects})
    return rows


# ---------- commands ----------

def print_status():
    rows = status()
    if not rows:
        print("No areas yet: run roost setup areas, or roost area new <name>.")
        return 0
    width = max([len(a["name"]) for a in rows] + [len(p["name"]) + 2 for a in rows for p in a["projects"]])
    for a in rows:
        print(f"{a['name'].ljust(width)}  {a['open_tasks']:>3} open" + ("   review due" if a["review_due"] else ""))
        for p in a["projects"]:
            print(f"{('  ' + p['name']).ljust(width)}  {p['open_tasks']:>3} open   {p['status'] or '—'}"
                  + (", ready to close" if p["ready_to_close"] else ""))
    return 0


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
    return 0
