"""Tasks in an area's or project's TASKS.md. A task is a top-level "- [ ] T-<n> <title>" line under a
"## P0".."## P3" heading, with indented "  - Owner:", "  - Blocked by:" and "  - Done when:" lines.
Ids are per area and never repeat: closing a task logs its id. Every write takes the area's lock,
so two agents claiming at once can't both win, and commits in the area's repository."""
import contextlib, fcntl, re, sys
from datetime import datetime, timedelta
from pathlib import Path

from roost.core import areadata
from roost.core.mdfiles import write_lines

STALE_HOURS = areadata.STALE_HOURS
PRIORITIES = ("P0", "P1", "P2", "P3")
TASK = re.compile(r"- \[ \] (T-\d+) (.*)")
HEADING = re.compile(r"## (P[0-3])\s*")
FIELD = re.compile(r"  - (Owner|Blocked by|Done when): (.*)")
OWNER = re.compile(r"(.*) \(claimed (\d{4}-\d{2}-\d{2} \d{2}:\d{2})\)")
TASK_ID = re.compile(r"T-\d+")
ID_ANYWHERE = re.compile(r"\bT-(\d+)\b")


# ---------- reading and writing TASKS.md ----------

def parse(text):
    """(preamble lines, {priority: [block, …]}, {priority: [other lines]}) where a block is a task's lines."""
    preamble, sections, extras = [], {p: [] for p in PRIORITIES}, {p: [] for p in PRIORITIES}
    current, block = None, None
    for line in text.split("\n"):   # newlines only, so no other separator can forge a line
        heading = HEADING.fullmatch(line)
        if heading:
            current, block = heading[1], None
            continue
        if current is None:
            preamble.append(line)
        elif TASK.fullmatch(line):
            block = [line]
            sections[current].append(block)
        elif block is not None and line.startswith("  "):
            block.append(line)
        else:
            block = None
            if line.strip():
                extras[current].append(line)
    return preamble, sections, extras


def render(preamble, sections, extras):
    while preamble and not preamble[-1].strip():
        preamble = preamble[:-1]
    out = list(preamble) or ["# Tasks"]
    for p in PRIORITIES:
        if sections[p] or extras[p]:
            out += ["", f"## {p}"] + [l for block in sections[p] for l in block] + extras[p]
    return "\n".join(out) + "\n"


def task_of(block, priority):
    m = TASK.fullmatch(block[0])
    fields = dict(FIELD.fullmatch(l).groups() for l in block[1:] if FIELD.fullmatch(l))
    owner, claimed = None, None
    if "Owner" in fields:
        o = OWNER.fullmatch(fields["Owner"])
        owner, claimed = (o[1], datetime.strptime(o[2], "%Y-%m-%d %H:%M")) if o else (fields["Owner"], None)
    blocked = [b.strip() for b in fields.get("Blocked by", "").split(",") if b.strip()]
    return {"id": m[1], "title": m[2], "priority": priority, "owner": owner, "claimed": claimed,
            "blocked_by": blocked, "done_when": fields.get("Done when")}


def tasks_md(folder):
    return Path(folder) / "TASKS.md"


def read_text(folder):
    try:
        return tasks_md(folder).read_text()
    except FileNotFoundError:
        return "# Tasks\n"


def read_tasks(folder):
    _, sections, _ = parse(read_text(folder))
    return [task_of(b, p) for p in PRIORITIES for b in sections[p]]


def find(sections, task_id):
    for p in PRIORITIES:
        for i, block in enumerate(sections[p]):
            if TASK.fullmatch(block[0])[1] == task_id:
                return p, i, block
    return None, None, None


# ---------- the area around a folder ----------

def area_root(folder):
    area, _ = areadata.area_of(tasks_md(folder))
    if area is None:
        raise ValueError(f"{folder} isn't an area or a project in one")
    return area


@contextlib.contextmanager
def area_lock(area):
    """The area's write lock, held across read, write and commit."""
    with open(Path(area) / ".git" / "roost-tasks.lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def area_files(area, pattern):
    for base in [area] + sorted((area / "projects").glob("*")) + sorted((area / "archive").glob("*")):
        yield from sorted(base.glob(pattern))


def next_id(area):
    """One more than the highest T-<n> in any TASKS.md or log in the area."""
    highest = 0
    for path in list(area_files(area, "TASKS.md")) + list(area_files(area, "log/*.md")):
        try:
            highest = max([highest] + [int(n) for n in ID_ANYWHERE.findall(path.read_text(errors="replace"))])
        except OSError:
            continue
    return f"T-{highest + 1}"


def open_ids(area):
    return {t["id"] for path in area_files(area, "TASKS.md") for t in read_tasks(path.parent)}


def who_or_session(who):
    who = who or areadata.log_who()
    areadata.check_log_field("who", who)
    return who


def save(folder, area, text, message, who, extra=()):
    """Write TASKS.md and commit it (with extra paths); if the commit fails, put TASKS.md back."""
    path = tasks_md(folder)
    before = path.read_text() if path.exists() else None
    write_lines(path, [text])
    _, rel = areadata.area_of(path)
    agent = who.split(":")[0]
    try:
        areadata.commit(area, [rel, *extra], f"{agent}: {message}", agent, who)
    except ValueError:
        if before is None:
            path.unlink()
        else:
            write_lines(path, [before])
        raise


def stale(task, now):
    return task["claimed"] is not None and now - task["claimed"] >= timedelta(hours=STALE_HOURS)


# ---------- changes ----------

def new_task(folder, title, priority="P2", blocked_by=(), done_when=None, now=None):
    """Add a task; returns its id."""
    if not isinstance(title, str) or not title.strip():
        raise ValueError("a task needs a title")
    areadata.check_log_field("title", title)   # it ends up in the log when the task closes
    if priority not in PRIORITIES:
        raise ValueError(f"priority {priority!r}: one of {', '.join(PRIORITIES)}")
    blocked_by = list(blocked_by or [])
    for b in blocked_by:
        if not TASK_ID.fullmatch(str(b)):
            raise ValueError(f"blocked by {b!r}: give task ids like T-3")
    if done_when is not None:
        areadata.check_log_field("done when", done_when)
    area = area_root(folder)
    who = who_or_session(None)
    with area_lock(area):
        preamble, sections, extras = parse(read_text(folder))
        tid = next_id(area)
        block = [f"- [ ] {tid} {title.strip()}"]
        if blocked_by:
            block.append(f"  - Blocked by: {', '.join(blocked_by)}")
        if done_when:
            block.append(f"  - Done when: {done_when.strip()}")
        sections[priority].append(block)
        save(folder, area, render(preamble, sections, extras), f"new {tid} {title.strip()}", who)
    return tid


def claim(folder, task_id, who=None, now=None):
    """Claim a task. Returns the previous owner when a stale claim was taken over, else None."""
    area = area_root(folder)
    who = who_or_session(who)
    now = now or datetime.now()
    with area_lock(area):
        preamble, sections, extras = parse(read_text(folder))
        priority, i, block = find(sections, task_id)
        if block is None:
            raise ValueError(f"no task {task_id} in {folder}")
        task = task_of(block, priority)
        previous = None
        if task["owner"] and task["owner"] != who:
            if not stale(task, now):
                raise ValueError(f"{task_id} is claimed by {task['owner']} (since {task['claimed']:%Y-%m-%d %H:%M})"
                                 if task["claimed"] else f"{task_id} is claimed by {task['owner']}")
            previous = task["owner"]
        rest = [l for l in block[1:] if not l.startswith("  - Owner:")]
        sections[priority][i] = [block[0], f"  - Owner: {who} (claimed {now:%Y-%m-%d %H:%M})"] + rest
        save(folder, area, render(preamble, sections, extras), f"claim {task_id}", who)
    return previous


def release(folder, task_id, who=None, force=False):
    area = area_root(folder)
    who = who_or_session(who)
    with area_lock(area):
        preamble, sections, extras = parse(read_text(folder))
        priority, i, block = find(sections, task_id)
        if block is None:
            raise ValueError(f"no task {task_id} in {folder}")
        owner = task_of(block, priority)["owner"]
        if owner is None:
            raise ValueError(f"{task_id} isn't claimed")
        if owner != who and not force:
            raise ValueError(f"{task_id} is claimed by {owner}; only they can release it (or use --force)")
        sections[priority][i] = [l for l in block if not l.startswith("  - Owner:")]
        save(folder, area, render(preamble, sections, extras), f"release {task_id}", who)


def release_mine(folder, who=None):
    """Release every claim who holds in the folder's area (its TASKS.md and each project's), in one
    commit. Returns the released ids, lowest first; commits nothing when there are none."""
    area = area_root(folder)
    who = who_or_session(who)
    with area_lock(area):
        changed, released = {}, []
        for base in [area] + sorted((area / "projects").glob("*")):
            if not tasks_md(base).is_file():
                continue
            preamble, sections, extras = parse(read_text(base))
            mine = [(p, i, b) for p in PRIORITIES for i, b in enumerate(sections[p]) if task_of(b, p)["owner"] == who]
            for p, i, block in mine:
                sections[p][i] = [l for l in block if not l.startswith("  - Owner:")]
                released.append(TASK.fullmatch(block[0])[1])
            if mine:
                changed[base] = (read_text(base), render(preamble, sections, extras))
        if not released:
            return []
        released.sort(key=lambda t: int(t[2:]))
        for base, (_, text) in changed.items():
            write_lines(tasks_md(base), [text])
        agent = who.split(":")[0]
        try:
            areadata.commit(area, [areadata.area_of(tasks_md(b))[1] for b in changed],
                            f"{agent}: release {', '.join(released)}", agent, who)
        except ValueError:
            for base, (before, _) in changed.items():
                write_lines(tasks_md(base), [before])
            raise
    return released


def done(folder, task_id, who=None, now=None):
    """Close a task: remove it from TASKS.md and log it, in one commit."""
    area = area_root(folder)
    who = who_or_session(who)
    with area_lock(area):
        preamble, sections, extras = parse(read_text(folder))
        priority, i, block = find(sections, task_id)
        if block is None:
            raise ValueError(f"no task {task_id} in {folder}")
        title = task_of(block, priority)["title"]
        del sections[priority][i]
        log = areadata.append_log(folder, f"Closed {task_id} {title}", [task_id], who, now=now)
        _, log_rel = areadata.area_of(log)
        save(folder, area, render(preamble, sections, extras), f"done {task_id}", who, extra=[log_rel])


def ready(folder, now=None):
    """Tasks nobody holds (or whose claim went stale) and whose blockers are all closed."""
    now = now or datetime.now()
    still_open = open_ids(area_root(folder))
    return [t for t in read_tasks(folder)
            if (t["owner"] is None or stale(t, now)) and not any(b in still_open for b in t["blocked_by"])]


# ---------- roost task ----------

def task_flags(parser):
    sub = parser.add_subparsers(dest="action", metavar="<action>", required=True)
    where = dict(dest="where", metavar="AREA[/PROJECT]", help="the area or project (default: the folder you're in, else general)")
    n = sub.add_parser("new", help="add a task", description="Add a task to an area's or project's TASKS.md.")
    n.add_argument("title")
    n.add_argument("--priority", default="P2", choices=PRIORITIES)
    n.add_argument("--blocked-by", action="append", default=[], metavar="ID", help="a task this waits on (repeatable, or comma-separated)")
    n.add_argument("--done-when", help="how you'll know it's done")
    n.add_argument("--in", **where)
    ls = sub.add_parser("list", help="list tasks")
    ls.add_argument("--ready", action="store_true", help="only tasks nobody holds whose blockers are closed")
    ls.add_argument("--in", **where)
    for action, text in [("claim", "claim a task (refused while someone else holds it)"),
                         ("release", "release your claim"), ("done", "close a task and log it")]:
        p = sub.add_parser(action, help=text)
        p.add_argument("id", nargs="?" if action == "release" else None, help="T-<n>")
        if action == "release":
            p.add_argument("--mine", action="store_true", help="release every claim you hold in the area")
            p.add_argument("--force", action="store_true", help="release someone else's claim")
        p.add_argument("--in", **where)


def task_command(args):
    try:
        folder = areadata.log_target(args.where)
        if args.action == "new":
            blocked = [b.strip() for v in args.blocked_by for b in v.split(",") if b.strip()]
            print(new_task(folder, args.title, args.priority, blocked, args.done_when))
        elif args.action == "list":
            for t in (ready(folder) if args.ready else read_tasks(folder)):
                print(f"{t['id']}  {t['priority']}  {t['title']}" + (f"  @{t['owner']}" if t["owner"] else "")
                      + (f"  blocked by {', '.join(t['blocked_by'])}" if t["blocked_by"] else ""))
        elif args.action == "claim":
            previous = claim(folder, args.id)
            print(f"Claimed {args.id}" + (f" (took over a stale claim from {previous})" if previous else ""))
        elif args.action == "release" and args.mine:
            if args.id:
                raise ValueError("give a task id or --mine, not both")
            released = release_mine(folder)
            print(f"Released {', '.join(released)}" if released else "No claims held.")
        elif args.action == "release":
            if not args.id:
                raise ValueError("give a task id, or --mine for every claim you hold")
            release(folder, args.id, force=args.force)
            print(f"Released {args.id}")
        else:
            done(folder, args.id)
            print(f"Closed {args.id}")
    except ValueError as e:
        print(f"roost task {args.action}: {e}", file=sys.stderr)
        return 1
    return 0
