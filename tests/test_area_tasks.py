from support import *  # noqa: F401,F403 (the shared namespace, helpers, and fixtures)
from support import own_tests  # noqa: F401
import subprocess
from datetime import date, timedelta

load_tests = own_tests(__name__)

CHECKOUT_BIN = Path(__file__).resolve().parent.parent / "bin"   # holds the roost launcher git hooks and racers call
GIT_IDENTITY = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "EMAIL")
SESSION_VARS = ("ROOST_SESSION", "CLAUDE_CODE_SESSION_ID")
TEST_IDENTITY = ("-c", "user.name=Roost Test", "-c", "user.email=test@example.invalid")
TEST_USER = "roost-tester"   # USER in the test env: the current who with no session and no log_name
API = ("new_task", "read_tasks", "claim", "release", "done", "ready", "STALE_HOURS")
CLAIMED = datetime(2026, 12, 22, 14, 0)
EXAMPLE = ("# Tasks\n\nNotes kept here.\n\n"
           "## P0\n- [ ] T-3 Rotate the keys\n\n"
           "## P1\n- [ ] T-14 Remove unused SSO apps\n"
           "  - Owner: claude:4f2a1b3c (claimed 2026-12-22 14:00)\n"
           "  - Blocked by: T-12, T-3\n"
           "  - Done when: apps disabled, logged\n"
           "- [ ] T-15 Plain one\n")
NOTES_TOP = "# Tasks\n\nKeep the fleet list in knowledge/.\nSee decisions.md first.\n"
# what a title or done_when may not hold: control characters, Unicode line breaks, and the log's " | "
HOSTILE = ("\x0b", "\x0c", "\x1c", "\x85", "\t", "\x00", "\x1b", "\u2028", "\u2029", " | ")
# characters str.splitlines() breaks on that "\n"-only reading must not
SPLITTERS = ("\x0b", "\x0c", "\x1c", "\x85", "\u2028", "\u2029")


class AreaTasks(unittest.TestCase):
    """Tasks in an area's or project's TASKS.md (roost.core.taskdata): ids T-<n> per area, priorities P0-P3,
    claims with a 12-hour staleness, closing into the log, and roost task. Everything runs under a temp HOME
    with this checkout's bin/ first on PATH, no git identity, and no Session in the environment."""

    def setUp(self):
        try:
            self.areas = importlib.import_module("roost.core.areadata")
            self.tasks = importlib.import_module("roost.core.taskdata")
        except ModuleNotFoundError as e:
            self.fail(f"missing module: {e}")
        missing = [n for n in API if not hasattr(self.tasks, n)]
        if missing:
            self.fail(f"roost.core.taskdata has no {', '.join(missing)}")
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.saved = roost.ROOST_HOME, roost.CONFIG
        roost.ROOST_HOME, roost.CONFIG = self.home / ".roost", self.home / "config.json"
        self.saved_env = dict(os.environ)
        self.saved_cwd = os.getcwd()
        os.environ.update(HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / ".config"), GIT_CONFIG_NOSYSTEM="1",
                          USER=TEST_USER, PATH=f"{CHECKOUT_BIN}{os.pathsep}{os.environ.get('PATH', '')}")
        for name in GIT_IDENTITY + SESSION_VARS:
            os.environ.pop(name, None)

    def tearDown(self):
        os.chdir(self.saved_cwd)
        os.environ.clear()
        os.environ.update(self.saved_env)
        roost.ROOST_HOME, roost.CONFIG = self.saved
        self.tmp.cleanup()

    # helpers

    def root(self):
        return self.home / ".roost" / "areas"

    def area(self, name="ops"):
        return self.areas.new_area(name, today=date(2026, 12, 1))

    def project(self, area="ops", name="printers"):
        return self.areas.new_project(area, name, "Replace the printers.", "All floors print.")

    def git(self, folder, *args):
        r = subprocess.run(["git", "-C", str(folder), *args], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, (args, r.stdout, r.stderr))
        return r.stdout

    def commits(self, folder):
        return int(self.git(folder, "rev-list", "--count", "HEAD").strip())

    def head(self, folder):
        return self.git(folder, "rev-parse", "HEAD").strip()

    def trailers(self, folder):
        return sorted(l for l in self.git(folder, "log", "-1", "--format=%(trailers:only,unfold)").splitlines() if l.strip())

    def last_commit_files(self, folder):
        return sorted(self.git(folder, "show", "--format=", "--name-only", "HEAD").split())

    def changed(self, folder):
        return [l[3:] for l in self.git(folder, "status", "--porcelain", "--untracked-files=all").splitlines()]

    def seed(self, repo, files):
        """Write files and commit them, skipping hooks, so a test starts from that history."""
        for rel, text in files.items():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(text)
        self.git(repo, "add", "-A")
        self.git(repo, *TEST_IDENTITY, "commit", "-q", "--no-verify", "-m", "seed")

    def text(self, folder):
        return (Path(folder) / "TASKS.md").read_text()

    def lines(self, folder):
        """TASKS.md's non-blank lines: the structure, whatever blank lines roost puts between sections."""
        return [l for l in self.text(folder).splitlines() if l.strip()]

    def block(self, folder, task_id):
        """The task's line and the indented lines under it."""
        lines = self.text(folder).splitlines()
        start = next((i for i, l in enumerate(lines) if re.match(rf"- \[ \] {re.escape(task_id)}\b", l)), None)
        self.assertIsNotNone(start, (task_id, lines))
        end = start + 1
        while end < len(lines) and lines[end].startswith("  "):
            end += 1
        return lines[start:end]

    def task(self, folder, task_id):
        got = [t for t in self.tasks.read_tasks(folder) if t["id"] == task_id]
        self.assertEqual(len(got), 1, (task_id, self.tasks.read_tasks(folder)))
        return got[0]

    def ids(self, tasks):
        return [t["id"] for t in tasks]

    def tree(self):
        return {p: (p.read_bytes() if p.is_file() else None) for p in self.home.rglob("*")
                if ".git" not in p.relative_to(self.home).parts}

    def cli(self, argv):
        """(exit code, stdout, stderr) of roost task <argv>; an argparse refusal counts as its exit code."""
        self.assertIn("task", roost.COMMANDS, "no roost task command")
        out, err = io.StringIO(), io.StringIO()
        saved = sys.stdin
        sys.stdin = io.StringIO("")
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = roost.run_command("task", argv)
                except SystemExit as e:
                    code = e.code
        finally:
            sys.stdin = saved
        return code, out.getvalue(), err.getvalue()

    def ok(self, result):
        code, out, err = result
        self.assertIn(code, (0, None), (out, err))
        return out

    def line_for(self, out, task_id):
        got = [l for l in out.splitlines() if re.match(rf"\s*{re.escape(task_id)}\b", l)]  # the id leads its line
        self.assertEqual(len(got), 1, (task_id, out))
        return got[0]

    # the module

    def test_stale_hours_is_twelve(self):
        self.assertEqual(self.tasks.STALE_HOURS, 12)

    # new_task

    def test_new_task_in_a_fresh_area_is_t1_under_its_priority_heading(self):
        folder = self.area()
        self.assertEqual(self.tasks.new_task(folder, "Order toner"), "T-1")
        self.assertEqual(self.lines(folder), ["# Tasks", "## P2", "- [ ] T-1 Order toner"])

    def test_new_task_headings_run_p0_to_p3_and_appear_only_when_used(self):
        folder = self.area()
        for title, priority in [("a", "P3"), ("b", "P1"), ("c", "P2"), ("d", "P1")]:
            self.tasks.new_task(folder, title, priority=priority)
        self.assertEqual(self.lines(folder), ["# Tasks", "## P1", "- [ ] T-2 b", "- [ ] T-4 d",
                                              "## P2", "- [ ] T-3 c", "## P3", "- [ ] T-1 a"])
        self.tasks.new_task(folder, "e", priority="P0")
        self.assertEqual(self.lines(folder)[:3], ["# Tasks", "## P0", "- [ ] T-5 e"])

    def test_new_task_writes_blocked_by_and_done_when_lines(self):
        folder = self.area()
        self.tasks.new_task(folder, "First")
        self.tasks.new_task(folder, "Third")
        tid = self.tasks.new_task(folder, "Remove unused SSO apps", priority="P1", blocked_by=("T-1",),
                                  done_when="apps disabled, logged")
        self.assertEqual(tid, "T-3")
        got = self.block(folder, "T-3")
        self.assertEqual(got[0], "- [ ] T-3 Remove unused SSO apps")
        self.assertEqual(sorted(got[1:]), ["  - Blocked by: T-1", "  - Done when: apps disabled, logged"])
        self.tasks.new_task(folder, "Two blockers", blocked_by=("T-1", "T-2"))
        self.assertRegex("\n".join(self.block(folder, "T-4")), r"\n  - Blocked by: T-1, ?T-2(\n|$)")

    def test_new_task_counts_past_every_task_and_log_in_the_area(self):
        cases = [("area TASKS.md", "TASKS.md", "# Tasks\n\n## P2\n- [ ] T-3 Old\n", 3, "project"),
                 ("project TASKS.md", "projects/printers/TASKS.md", "# Tasks\n\n## P2\n- [ ] T-5 Old\n", 5, "area"),
                 ("archived TASKS.md", "archive/old/TASKS.md", "# Tasks\n\n## P1\n- [ ] T-9 Old\n", 9, "area"),
                 ("area log", "log/2026-11.md", "# Log 2026-11\n\n2026-11-02 09:00 | pat | Closed T-12 Old | T-12\n",
                  12, "project"),
                 ("project log", "projects/printers/log/2026-11.md",
                  "# Log 2026-11\n\n2026-11-02 09:00 | pat | Closed T-14 Old | T-14\n", 14, "area"),
                 ("archived log", "archive/old/log/2026-10.md",
                  "# Log 2026-10\n\n2026-10-02 09:00 | pat | Closed T-17 Old | T-17\n", 17, "project")]
        for i, (why, rel, text, n, target) in enumerate(cases):
            with self.subTest(why):
                folder = self.area(f"a{i}")
                project = self.project(f"a{i}")
                (folder / rel).parent.mkdir(parents=True, exist_ok=True)
                (folder / rel).write_text(text)
                self.assertEqual(self.tasks.new_task(project if target == "project" else folder, "New"), f"T-{n + 1}")

    def test_new_task_ids_are_per_area(self):
        ops = self.area("ops")
        self.tasks.new_task(ops, "One")
        self.tasks.new_task(ops, "Two")
        self.assertEqual(self.tasks.new_task(self.area("home"), "Elsewhere"), "T-1")

    def test_new_task_ids_never_repeat_after_one_is_closed(self):
        folder = self.area()
        self.tasks.new_task(folder, "One")
        self.tasks.new_task(folder, "Two")
        self.tasks.done(folder, "T-2", now=datetime(2026, 12, 23, 9, 0))
        self.assertEqual(self.tasks.new_task(folder, "Three"), "T-3")

    def test_new_task_commits_tasks_md_with_agent_and_session_trailers(self):
        folder = self.area()
        project = self.project()
        os.environ["ROOST_SESSION"] = "claude:4f2a1b3c"
        before = self.commits(folder)
        self.tasks.new_task(folder, "In the area")
        self.assertEqual(self.commits(folder), before + 1)
        self.assertEqual(self.last_commit_files(folder), ["TASKS.md"])
        self.assertEqual(self.trailers(folder), ["Agent: claude", "Session: claude:4f2a1b3c"])
        self.assertEqual(self.changed(folder), [])
        del os.environ["ROOST_SESSION"]
        self.tasks.new_task(project, "In the project")
        self.assertEqual(self.commits(folder), before + 2)
        self.assertEqual(self.last_commit_files(folder), ["projects/printers/TASKS.md"])
        self.assertEqual(self.trailers(folder), [f"Agent: {TEST_USER}", f"Session: {TEST_USER}"])
        self.assertEqual(self.changed(folder), [])

    def test_new_task_refuses_bad_input_and_writes_nothing(self):
        folder = self.area()
        self.tasks.new_task(folder, "Existing")
        cases = [("empty title", ("",), {}), ("blank title", ("   ",), {}), ("two-line title", ("two\nlines",), {}),
                 ("priority P4", ("Fine",), {"priority": "P4"}), ("lowercase priority", ("Fine",), {"priority": "p1"}),
                 ("word priority", ("Fine",), {"priority": "high"}),
                 ("bare number blocker", ("Fine",), {"blocked_by": ("12",)}),
                 ("lowercase blocker", ("Fine",), {"blocked_by": ("t-1",)}),
                 ("non-numeric blocker", ("Fine",), {"blocked_by": ("T-x",)}),
                 ("two ids in one blocker", ("Fine",), {"blocked_by": ("T-1,T-2",)})]
        for why, args, kwargs in cases:
            with self.subTest(why):
                before, head = self.tree(), self.head(folder)
                with self.assertRaises(ValueError):
                    self.tasks.new_task(folder, *args, **kwargs)
                self.assertEqual(self.tree(), before)
                self.assertEqual(self.head(folder), head)

    # read_tasks

    def test_read_tasks_reads_the_documented_format_in_file_order(self):
        folder = self.area()
        (folder / "TASKS.md").write_text(EXAMPLE)
        self.assertEqual(self.tasks.read_tasks(folder), [
            {"id": "T-3", "title": "Rotate the keys", "priority": "P0", "owner": None, "claimed": None,
             "blocked_by": [], "done_when": None},
            {"id": "T-14", "title": "Remove unused SSO apps", "priority": "P1", "owner": "claude:4f2a1b3c",
             "claimed": CLAIMED, "blocked_by": ["T-12", "T-3"], "done_when": "apps disabled, logged"},
            {"id": "T-15", "title": "Plain one", "priority": "P1", "owner": None, "claimed": None,
             "blocked_by": [], "done_when": None}])

    def test_read_tasks_of_a_fresh_folder_is_empty_and_reads_back_new_task(self):
        folder = self.area()
        self.assertEqual(self.tasks.read_tasks(folder), [])
        self.tasks.new_task(folder, "Order toner: the 12A kind", priority="P1", blocked_by=("T-7",), done_when="toner in")
        self.assertEqual(self.tasks.read_tasks(folder), [
            {"id": "T-1", "title": "Order toner: the 12A kind", "priority": "P1", "owner": None, "claimed": None,
             "blocked_by": ["T-7"], "done_when": "toner in"}])

    # claim

    def test_claim_records_the_owner_and_time_and_commits(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner", done_when="toner in")
        before = self.commits(folder)
        self.assertIsNone(self.tasks.claim(folder, "T-1", who="claude:4f2a1b3c", now=CLAIMED))
        self.assertIn("  - Owner: claude:4f2a1b3c (claimed 2026-12-22 14:00)", self.block(folder, "T-1"))
        got = self.task(folder, "T-1")
        self.assertEqual((got["owner"], got["claimed"], got["done_when"]), ("claude:4f2a1b3c", CLAIMED, "toner in"))
        self.assertEqual(self.commits(folder), before + 1)
        self.assertEqual(self.changed(folder), [])

    def test_claim_without_who_uses_the_current_session(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        os.environ["ROOST_SESSION"] = "vibe:9f8e7d6c"
        self.tasks.claim(folder, "T-1", now=CLAIMED)
        self.assertEqual(self.task(folder, "T-1")["owner"], "vibe:9f8e7d6c")

    def test_claim_refuses_a_fresh_claim_by_someone_else_naming_them(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        self.tasks.claim(folder, "T-1", who="claude:4f2a1b3c", now=CLAIMED)
        before, head = self.tree(), self.head(folder)
        with self.assertRaises(ValueError) as caught:
            self.tasks.claim(folder, "T-1", who="vibe:9f8e7d6c", now=CLAIMED + timedelta(hours=11, minutes=59))
        self.assertIn("claude:4f2a1b3c", str(caught.exception))
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.head(folder), head)

    def test_claim_takes_over_a_stale_claim_and_returns_the_previous_owner(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        self.tasks.claim(folder, "T-1", who="claude:4f2a1b3c", now=CLAIMED)
        before = self.commits(folder)
        later = CLAIMED + timedelta(hours=12, minutes=1)
        self.assertEqual(self.tasks.claim(folder, "T-1", who="vibe:9f8e7d6c", now=later), "claude:4f2a1b3c")
        owners = [l for l in self.block(folder, "T-1") if l.startswith("  - Owner:")]
        self.assertEqual(owners, ["  - Owner: vibe:9f8e7d6c (claimed 2026-12-23 02:01)"])
        self.assertEqual(self.commits(folder), before + 1)

    def test_claiming_your_own_task_again_refreshes_the_time(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        self.tasks.claim(folder, "T-1", who="claude:4f2a1b3c", now=CLAIMED)
        self.tasks.claim(folder, "T-1", who="claude:4f2a1b3c", now=CLAIMED + timedelta(hours=1, minutes=30))
        owners = [l for l in self.block(folder, "T-1") if l.startswith("  - Owner:")]
        self.assertEqual(owners, ["  - Owner: claude:4f2a1b3c (claimed 2026-12-22 15:30)"])

    def test_claim_of_an_unknown_id_or_one_in_another_folder_raises(self):
        folder = self.area()
        project = self.project()
        self.tasks.new_task(project, "In the project")
        for why, target, tid in [("unknown id", folder, "T-9"), ("id in the project, claimed in the area", folder, "T-1"),
                                 ("not an id", project, "1")]:
            with self.subTest(why):
                before, head = self.tree(), self.head(folder)
                with self.assertRaises(ValueError):
                    self.tasks.claim(target, tid, who="claude:4f2a1b3c", now=CLAIMED)
                self.assertEqual(self.tree(), before)
                self.assertEqual(self.head(folder), head)

    # release

    def test_release_by_the_owner_removes_the_owner_line_and_commits(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner", done_when="toner in")
        self.tasks.claim(folder, "T-1", who="claude:4f2a1b3c", now=CLAIMED)
        before = self.commits(folder)
        self.tasks.release(folder, "T-1", who="claude:4f2a1b3c")
        self.assertEqual(self.block(folder, "T-1"), ["- [ ] T-1 Order toner", "  - Done when: toner in"])
        self.assertIsNone(self.task(folder, "T-1")["owner"])
        self.assertEqual(self.commits(folder), before + 1)
        self.assertEqual(self.changed(folder), [])

    def test_release_without_who_uses_the_current_session(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        self.tasks.claim(folder, "T-1", who="vibe:9f8e7d6c", now=CLAIMED)
        os.environ["ROOST_SESSION"] = "vibe:9f8e7d6c"
        self.tasks.release(folder, "T-1")
        self.assertIsNone(self.task(folder, "T-1")["owner"])

    def test_release_by_someone_else_is_refused_naming_the_owner_unless_forced(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        self.tasks.claim(folder, "T-1", who="claude:4f2a1b3c", now=CLAIMED)
        before, head = self.tree(), self.head(folder)
        with self.assertRaises(ValueError) as caught:
            self.tasks.release(folder, "T-1", who="vibe:9f8e7d6c")
        self.assertIn("claude:4f2a1b3c", str(caught.exception))
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.head(folder), head)
        commits = self.commits(folder)
        self.tasks.release(folder, "T-1", who="vibe:9f8e7d6c", force=True)
        self.assertIsNone(self.task(folder, "T-1")["owner"])
        self.assertEqual(self.commits(folder), commits + 1)

    def test_release_of_an_unknown_id_raises(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        before = self.tree()
        with self.assertRaises(ValueError):
            self.tasks.release(folder, "T-9", who="claude:4f2a1b3c", force=True)
        self.assertEqual(self.tree(), before)

    # done

    def test_done_removes_the_block_and_logs_it_in_one_commit(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner", priority="P1", done_when="toner in")
        self.tasks.new_task(folder, "Keep this", priority="P1", blocked_by=("T-1",))
        self.tasks.claim(folder, "T-1", who="claude:4f2a1b3c", now=CLAIMED)
        os.environ["ROOST_SESSION"] = "claude:4f2a1b3c"
        before = self.commits(folder)
        self.tasks.done(folder, "T-1", now=datetime(2026, 12, 23, 14, 5))
        self.assertEqual(self.lines(folder), ["# Tasks", "## P1", "- [ ] T-2 Keep this", "  - Blocked by: T-1"])
        log = (folder / "log" / "2026-12.md").read_text()
        self.assertEqual(log.splitlines()[-1], "2026-12-23 14:05 | claude:4f2a1b3c | Closed T-1 Order toner | T-1")
        self.assertEqual(self.commits(folder), before + 1)
        self.assertEqual(self.last_commit_files(folder), ["TASKS.md", "log/2026-12.md"])
        self.assertEqual(self.changed(folder), [])

    def test_done_takes_who_when_given(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        self.tasks.done(folder, "T-1", who="Pat Example", now=datetime(2026, 12, 23, 14, 5))
        self.assertEqual((folder / "log" / "2026-12.md").read_text().splitlines()[-1],
                         "2026-12-23 14:05 | Pat Example | Closed T-1 Order toner | T-1")

    def test_done_drops_a_priority_heading_it_leaves_empty(self):
        folder = self.area()
        self.tasks.new_task(folder, "Urgent", priority="P1")
        self.tasks.new_task(folder, "Later", priority="P2")
        self.tasks.done(folder, "T-1", now=datetime(2026, 12, 23, 14, 5))
        self.assertEqual(self.lines(folder), ["# Tasks", "## P2", "- [ ] T-2 Later"])

    def test_done_in_a_project_logs_in_the_project(self):
        folder = self.area()
        project = self.project()
        self.tasks.new_task(project, "Lease printers")
        self.tasks.done(project, "T-1", now=datetime(2026, 12, 23, 14, 5))
        self.assertEqual(self.tasks.read_tasks(project), [])
        self.assertEqual((project / "log" / "2026-12.md").read_text().splitlines()[-1],
                         f"2026-12-23 14:05 | {TEST_USER} | Closed T-1 Lease printers | T-1")
        self.assertFalse((folder / "log" / "2026-12.md").exists())
        self.assertEqual(self.last_commit_files(folder),
                         ["projects/printers/TASKS.md", "projects/printers/log/2026-12.md"])
        self.assertEqual(self.changed(folder), [])

    def test_done_of_an_unknown_id_changes_nothing(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        before, head = self.tree(), self.head(folder)
        with self.assertRaises(ValueError):
            self.tasks.done(folder, "T-9", now=datetime(2026, 12, 23, 14, 5))
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.head(folder), head)

    # text outside task blocks

    def test_every_write_keeps_the_text_outside_task_blocks(self):
        folder = self.area()
        self.seed(folder, {"TASKS.md": NOTES_TOP + "\n## P1\n- [ ] T-1 First\n"})
        steps = [lambda: self.tasks.new_task(folder, "Second", priority="P2"),
                 lambda: self.tasks.claim(folder, "T-1", who="claude:4f2a1b3c", now=CLAIMED),
                 lambda: self.tasks.release(folder, "T-1", who="claude:4f2a1b3c"),
                 lambda: self.tasks.done(folder, "T-1", now=datetime(2026, 12, 23, 14, 5))]
        for i, step in enumerate(steps):
            step()
            self.assertTrue(self.text(folder).startswith(NOTES_TOP), (i, self.text(folder)))
        self.assertEqual(self.ids(self.tasks.read_tasks(folder)), ["T-2"])

    # ready

    def test_ready_lists_unowned_or_stale_tasks_whose_blockers_are_closed(self):
        folder = self.area()
        project = self.project()
        now = datetime.now()
        new = lambda title, **kw: self.tasks.new_task(folder, title, **kw)
        self.tasks.new_task(project, "Project work")   # T-1, in the project
        new("Free")                                    # T-2: ready
        new("Waits on T-2", blocked_by=("T-2",))       # T-3: blocked by an open task
        new("Freshly claimed")                         # T-4: a live owner
        new("Stale claim")                             # T-5: owner's claim has gone stale
        new("Waits on the project", blocked_by=("T-1",))  # T-6: blocked by an open task in a project
        new("Waits on a closed id", blocked_by=("T-99",))  # T-7: its blocker is in no TASKS.md
        self.tasks.claim(folder, "T-4", who="claude:4f2a1b3c", now=now - timedelta(hours=1))
        self.tasks.claim(folder, "T-5", who="claude:4f2a1b3c", now=now - timedelta(hours=13))
        self.assertEqual(self.ids(self.tasks.ready(folder)), ["T-2", "T-5", "T-7"])
        self.tasks.done(folder, "T-2")
        self.assertEqual(self.ids(self.tasks.ready(folder)), ["T-3", "T-5", "T-7"])
        self.tasks.done(project, "T-1")
        self.assertEqual(self.ids(self.tasks.ready(folder)), ["T-3", "T-5", "T-6", "T-7"])

    # roost task new

    def test_task_new_command_prints_the_id_and_writes_the_task(self):
        folder = self.area()
        out = self.ok(self.cli(["new", "Order toner", "--priority", "P1", "--blocked-by", "T-3",
                                "--done-when", "toner in", "--in", "ops"]))
        self.assertRegex(out, r"\bT-1\b")
        self.assertEqual(self.tasks.read_tasks(folder), [
            {"id": "T-1", "title": "Order toner", "priority": "P1", "owner": None, "claimed": None,
             "blocked_by": ["T-3"], "done_when": "toner in"}])
        self.assertEqual(self.changed(folder), [])

    def test_task_new_command_targets_in_then_the_current_folder_then_general(self):
        folder = self.area()
        project = self.project()
        self.ok(self.cli(["new", "Via --in", "--in", "ops/printers"]))
        self.assertEqual([t["title"] for t in self.tasks.read_tasks(project)], ["Via --in"])
        os.chdir(project / "log")
        self.ok(self.cli(["new", "From the project folder"]))
        os.chdir(folder / "knowledge")
        self.ok(self.cli(["new", "From the area folder"]))
        self.assertEqual([t["title"] for t in self.tasks.read_tasks(project)], ["Via --in", "From the project folder"])
        self.assertEqual([t["title"] for t in self.tasks.read_tasks(folder)], ["From the area folder"])
        (self.home / "code").mkdir()
        os.chdir(self.home / "code")
        out = self.ok(self.cli(["new", "A stray task"]))
        self.assertRegex(out, r"\bT-1\b")
        general = self.root() / "general"
        self.assertEqual([t["title"] for t in self.tasks.read_tasks(general)], ["A stray task"])

    def test_task_new_command_refuses_bad_input_and_writes_nothing(self):
        folder = self.area()
        for why, argv in [("unknown area", ["new", "Lost", "--in", "nope"]),
                          ("unknown project", ["new", "Lost", "--in", "ops/nope"]),
                          ("two-line title", ["new", "two\nlines", "--in", "ops"]),
                          ("bad priority", ["new", "Fine", "--priority", "P9", "--in", "ops"]),
                          ("bad blocker", ["new", "Fine", "--blocked-by", "3", "--in", "ops"])]:
            with self.subTest(why):
                before, head = self.tree(), self.head(folder)
                code, out, err = self.cli(argv)
                self.assertNotIn(code, (0, None), (out, err))
                self.assertTrue(err.strip())
                self.assertEqual(self.tree(), before)
                self.assertEqual(self.head(folder), head)

    # roost task list

    def test_task_list_command_shows_id_priority_title_owner_and_blockers(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner", priority="P1")
        self.tasks.new_task(folder, "Swap the fuser", priority="P3", blocked_by=("T-1",))
        self.tasks.claim(folder, "T-1", who="claude:4f2a1b3c", now=datetime.now())
        out = self.ok(self.cli(["list", "--in", "ops"]))
        first, second = self.line_for(out, "T-1"), self.line_for(out, "T-2")
        for word in ("P1", "Order toner", "claude:4f2a1b3c"):
            self.assertIn(word, first)
        self.assertNotIn("blocked by", first)
        for word in ("P3", "Swap the fuser", "blocked by T-1"):
            self.assertIn(word, second)
        self.assertNotIn("claude:4f2a1b3c", second)

    def test_task_list_ready_shows_only_ready_tasks(self):
        folder = self.area()
        self.tasks.new_task(folder, "Free")
        self.tasks.new_task(folder, "Blocked", blocked_by=("T-1",))
        self.tasks.new_task(folder, "Taken")
        self.tasks.claim(folder, "T-3", who="claude:4f2a1b3c", now=datetime.now())
        out = self.ok(self.cli(["list", "--ready", "--in", "ops"]))
        self.line_for(out, "T-1")
        self.assertNotRegex(out, r"\bT-2\b")
        self.assertNotRegex(out, r"\bT-3\b")

    # roost task claim, release, done

    def test_task_claim_release_and_done_commands(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        before = self.commits(folder)
        self.ok(self.cli(["claim", "T-1", "--in", "ops"]))
        self.assertEqual(self.task(folder, "T-1")["owner"], TEST_USER)
        self.ok(self.cli(["release", "T-1", "--in", "ops"]))
        self.assertIsNone(self.task(folder, "T-1")["owner"])
        self.ok(self.cli(["done", "T-1", "--in", "ops"]))
        self.assertEqual(self.tasks.read_tasks(folder), [])
        month = datetime.now().strftime("%Y-%m")
        self.assertRegex((folder / "log" / f"{month}.md").read_text().splitlines()[-1],
                         rf"^\d{{4}}-\d\d-\d\d \d\d:\d\d \| {TEST_USER} \| Closed T-1 Order toner \| T-1$")
        self.assertEqual(self.commits(folder), before + 3)
        self.assertEqual(self.changed(folder), [])

    def test_task_commands_refuse_on_stderr_with_exit_1_and_write_nothing(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        os.environ["ROOST_SESSION"] = "claude:4f2a1b3c"
        self.ok(self.cli(["claim", "T-1", "--in", "ops"]))
        os.environ["ROOST_SESSION"] = "vibe:9f8e7d6c"
        for why, argv, named in [("claimed by someone else", ["claim", "T-1", "--in", "ops"], "claude:4f2a1b3c"),
                                 ("released by someone else", ["release", "T-1", "--in", "ops"], "claude:4f2a1b3c"),
                                 ("unknown id to claim", ["claim", "T-9", "--in", "ops"], None),
                                 ("unknown id to release", ["release", "T-9", "--in", "ops"], None),
                                 ("unknown id to close", ["done", "T-9", "--in", "ops"], None),
                                 ("unknown area", ["claim", "T-1", "--in", "nope"], None)]:
            with self.subTest(why):
                before, head = self.tree(), self.head(folder)
                code, out, err = self.cli(argv)
                self.assertEqual(code, 1, (out, err))
                self.assertTrue(err.strip())
                if named:
                    self.assertIn(named, err)
                self.assertEqual(self.tree(), before)
                self.assertEqual(self.head(folder), head)
        self.ok(self.cli(["release", "T-1", "--force", "--in", "ops"]))
        self.assertIsNone(self.task(folder, "T-1")["owner"])

    def test_the_old_task_actions_are_gone(self):
        folder = self.area()
        self.tasks.new_task(folder, "Order toner")
        for action in ("show", "note", "status"):
            with self.subTest(action):
                before = self.tree()
                code, out, err = self.cli([action, "T-1", "--in", "ops"])
                self.assertNotIn(code, (0, None), (out, err))
                self.assertEqual(self.tree(), before)

    # hostile text in titles and done_when

    def test_new_task_refuses_control_characters_line_separators_and_the_log_separator(self):
        folder = self.area()
        self.tasks.new_task(folder, "Existing")
        for ch in HOSTILE:
            for field in ("title", "done_when"):
                with self.subTest(field=field, ch=repr(ch)):
                    title = f"Order{ch}toner" if field == "title" else "Order toner"
                    done_when = f"toner{ch}in" if field == "done_when" else "toner in"
                    before, head = self.tree(), self.head(folder)
                    with self.assertRaises(ValueError):
                        self.tasks.new_task(folder, title, done_when=done_when)
                    self.assertEqual(self.tree(), before)
                    self.assertEqual(self.head(folder), head)

    def test_task_new_command_refuses_control_characters_line_separators_and_the_log_separator(self):
        folder = self.area()
        for ch in HOSTILE:
            for why, argv in [("title", ["new", f"Order{ch}toner", "--in", "ops"]),
                              ("done when", ["new", "Order toner", "--done-when", f"toner{ch}in", "--in", "ops"])]:
                with self.subTest(why, ch=repr(ch)):
                    before, head = self.tree(), self.head(folder)
                    code, out, err = self.cli(argv)
                    self.assertNotIn(code, (0, None), (out, err))
                    self.assertTrue(err.strip())
                    self.assertEqual(self.tree(), before)
                    self.assertEqual(self.head(folder), head)

    def test_read_tasks_splits_a_hand_written_file_on_newlines_only(self):
        folder = self.area()
        for ch in SPLITTERS:
            with self.subTest(ch=repr(ch)):
                forged = f"Swap{ch}  - Owner: claude:4f2a1b3c (claimed 2026-12-22 14:00)"
                (folder / "TASKS.md").write_text(f"# Tasks\n\n## P1\n- [ ] T-1 Order{ch}toner\n- [ ] T-2 {forged}\n",
                                                 encoding="utf-8")
                self.assertEqual(self.tasks.read_tasks(folder), [
                    {"id": "T-1", "title": f"Order{ch}toner", "priority": "P1", "owner": None, "claimed": None,
                     "blocked_by": [], "done_when": None},
                    {"id": "T-2", "title": forged, "priority": "P1", "owner": None, "claimed": None,
                     "blocked_by": [], "done_when": None}])

    def test_status_stale_claims_are_not_fooled_by_line_separators_in_a_title(self):
        folder = self.area()
        project = self.project()
        for ch in SPLITTERS:
            with self.subTest(ch=repr(ch)):
                forged = f"- [ ] T-1 Swap{ch}  - Owner: claude:4f2a1b3c (claimed 2020-01-01 00:00)\n"
                for where in (folder, project):
                    (where / "TASKS.md").write_text(f"# Tasks\n\n## P1\n{forged}", encoding="utf-8")
                row = self.areas.status(today=date(2026, 12, 2))[0]
                self.assertEqual((row["open_tasks"], row["stale_claims"]), (1, 0))
                self.assertEqual([(p["name"], p["stale_claims"]) for p in row["projects"]], [("printers", 0)])
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    roost.run_command("status", [])
                self.assertNotIn("stale claim", out.getvalue())

    def test_a_bare_pipe_in_a_title_is_accepted_and_closes(self):
        folder = self.area()
        tid = self.tasks.new_task(folder, "Fix the a|b printers", done_when="both|print")
        self.assertEqual((self.task(folder, tid)["title"], self.task(folder, tid)["done_when"]),
                         ("Fix the a|b printers", "both|print"))
        self.tasks.done(folder, tid, now=datetime(2026, 12, 23, 14, 5))
        self.assertEqual(self.tasks.read_tasks(folder), [])
        self.assertEqual((folder / "log" / "2026-12.md").read_text().splitlines()[-1],
                         f"2026-12-23 14:05 | {TEST_USER} | Closed {tid} Fix the a|b printers | {tid}")
        self.assertEqual(self.changed(folder), [])

    # claims racing

    def racers(self, claims):
        """Run roost task claim <id> --in ops once per (who, id), all released at the same moment;
        returns [(who, id, exit code, stdout, stderr)]."""
        go = self.home / f"go-{len(list(self.home.glob('go-*')))}"
        procs = []
        for who, tid in claims:
            env = dict(os.environ, ROOST_SESSION=who)
            # each racer spins until the go file appears, so they start together
            script = f'while [ ! -e "{go}" ]; do :; done; exec "{CHECKOUT_BIN / "roost"}" task claim {tid} --in ops'
            procs.append((who, tid, subprocess.Popen(["sh", "-c", script], env=env, cwd=str(self.home),
                                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                     stderr=subprocess.PIPE, text=True)))
        go.touch()
        return [(who, tid, p.wait(timeout=60), *p.communicate()) for who, tid, p in procs]

    def test_racing_claims_of_different_tasks_all_succeed(self):
        folder = self.area()
        claims = [(f"claude:{n:08x}", f"T-{n}") for n in range(1, 7)]
        for n in range(1, 7):
            self.tasks.new_task(folder, f"Task {n}")
        before = self.commits(folder)
        results = self.racers(claims)
        self.assertEqual([code for _, _, code, _, _ in results], [0] * len(claims), results)
        self.assertEqual({t["id"]: t["owner"] for t in self.tasks.read_tasks(folder)}, {tid: who for who, tid in claims})
        self.assertEqual(self.commits(folder), before + len(claims))
        self.assertEqual(self.changed(folder), [])

    def test_racing_claims_let_exactly_one_win(self):
        folder = self.area()
        racers = ("claude:4f2a1b3c", "vibe:9f8e7d6c", "claude:77aa88bb", "vibe:1234abcd")
        for n in range(1, 4):
            self.tasks.new_task(folder, f"Contested {n}")
        for n in range(1, 4):
            tid = f"T-{n}"
            results = self.racers([(who, tid) for who in racers])
            winners = [who for who, _, code, _, _ in results if code == 0]
            self.assertEqual(len(winners), 1, (tid, results))
            for who, _, code, out, err in results:
                if who != winners[0]:
                    self.assertEqual(code, 1, (tid, who, out, err))
                    self.assertIn(winners[0], err, (tid, who))
            owners = [l for l in self.block(folder, tid) if l.startswith("  - Owner:")]
            self.assertEqual(len(owners), 1, (tid, self.text(folder)))
            self.assertIn(winners[0], owners[0])
        self.assertEqual(self.changed(folder), [])
