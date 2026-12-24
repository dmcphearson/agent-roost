from support import *  # noqa: F401,F403 (the shared namespace, helpers, and fixtures)
from support import own_tests  # noqa: F401
import subprocess
from datetime import date, datetime, timedelta

load_tests = own_tests(__name__)

FALLBACK_AUTHOR = "Agent Roost <roost@localhost>"
AREA_FILES = ("AGENTS.md", "HANDOFF.md", "decisions.md", "TASKS.md", "inbox.md")
AREA_FOLDERS = ("log", "knowledge", "projects", "archive")
BAD_NAMES = ("Ops", "-ops", "ops_1", "ops.x", "", "ops x", "../ops", "a/b", "..", "ops/")
GIT_IDENTITY = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "EMAIL")


def body_after_frontmatter(text):
    lines = text.splitlines()
    return lines[lines.index("---", 1) + 1:]


class Areas(unittest.TestCase):
    """Areas and their projects (roost.core.areadata), in ~/.roost/areas under a temp HOME. Git sees the temp
    HOME too, so it has no user.name or user.email and commits fall back to roost's own author."""

    def setUp(self):
        try:
            self.areas = importlib.import_module("roost.core.areadata")
        except ModuleNotFoundError:
            self.fail("no roost.core.areadata module")
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.saved = roost.ROOST_HOME, roost.CONFIG
        roost.ROOST_HOME, roost.CONFIG = self.home / ".roost", self.home / "config.json"
        self.saved_env = dict(os.environ)
        os.environ.update(HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / ".config"), GIT_CONFIG_NOSYSTEM="1")
        for name in GIT_IDENTITY:
            os.environ.pop(name, None)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved_env)
        roost.ROOST_HOME, roost.CONFIG = self.saved
        self.tmp.cleanup()

    # helpers

    def root(self):
        return self.home / ".roost" / "areas"

    def git(self, folder, *args):
        r = subprocess.run(["git", "-C", str(folder), *args], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, (args, r.stderr))
        return r.stdout

    def commits(self, folder):
        return int(self.git(folder, "rev-list", "--count", "HEAD").strip())

    def subjects(self, folder):
        return self.git(folder, "log", "--format=%s").splitlines()

    def clean(self, folder):
        return self.git(folder, "status", "--porcelain", "--untracked-files=all") == ""

    def meta(self, folder):
        return roost.frontmatter((Path(folder) / "AGENTS.md").read_text())

    def tree(self):
        return {p: (p.read_bytes() if p.is_file() else None) for p in self.home.rglob("*")
                if ".git" not in p.relative_to(self.home).parts}

    def cli(self, name, argv, stdin=""):
        """(exit code, stdout, stderr) of roost <name> <argv>; an argparse refusal counts as its exit code."""
        self.assertIn(name, roost.COMMANDS, f"no roost {name} command")
        out, err = io.StringIO(), io.StringIO()
        saved = sys.stdin
        sys.stdin = io.StringIO(stdin)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = roost.run_command(name, argv)
                except SystemExit as e:
                    code = e.code
        finally:
            sys.stdin = saved
        return code, out.getvalue(), err.getvalue()

    def write_tasks(self, folder, text):
        (Path(folder) / "TASKS.md").write_text(text)

    # the module and where areas live

    def test_taskdata_comes_after_areadata_in_modules(self):
        self.assertIn("core.areadata", package.MODULES)
        self.assertGreater(package.MODULES.index("core.taskdata"), package.MODULES.index("core.areadata"))
        self.assertIn("core.skills", package.MODULES)
        self.assertEqual(package.MODULES.index("core.skills"), package.MODULES.index("core.taskdata") + 1)

    def test_areas_live_in_roost_home(self):
        self.assertEqual(self.areas.areas_dir(), self.home / ".roost" / "areas")

    # new_area

    def test_new_area_writes_its_files_and_folders(self):
        folder = self.areas.new_area("ops", today=date(2026, 12, 1))
        self.assertEqual(folder, self.root() / "ops")
        for name in AREA_FILES:
            self.assertTrue((folder / name).is_file(), name)
        for name in AREA_FOLDERS:
            self.assertTrue((folder / name).is_dir(), name)

    def test_new_area_agents_md_says_it_is_an_area_reviewed_today(self):
        folder = self.areas.new_area("ops", today=date(2026, 12, 1))
        meta = self.meta(folder)
        self.assertEqual((meta.get("kind"), meta.get("review_every"), meta.get("reviewed")), ("area", "7", "2026-12-01"))
        body = [l for l in body_after_frontmatter((folder / "AGENTS.md").read_text()) if l.strip()]
        self.assertEqual(body[0], "# ops")

    def test_new_area_reviewed_defaults_to_today(self):
        folder = self.areas.new_area("home")
        self.assertEqual(self.meta(folder).get("reviewed"), date.today().isoformat())

    def test_new_area_is_its_own_repo_with_one_clean_commit(self):
        folder = self.areas.new_area("ops", today=date(2026, 12, 1))
        self.assertTrue((folder / ".git").exists())
        self.assertEqual(self.git(folder, "rev-parse", "--show-toplevel").strip(), str(folder.resolve()))
        self.assertEqual(self.commits(folder), 1)
        self.assertEqual(self.subjects(folder), ["Create area ops"])
        self.assertTrue(self.clean(folder), self.git(folder, "status", "--porcelain"))
        tracked = self.git(folder, "ls-files").splitlines()
        for name in AREA_FILES:
            self.assertIn(name, tracked)
        for name in AREA_FOLDERS:  # git keeps no empty folder, so each holds a .gitkeep
            self.assertIn(f"{name}/.gitkeep", tracked)

    def test_new_area_commits_as_roost_when_git_has_no_identity(self):
        folder = self.areas.new_area("ops", today=date(2026, 12, 1))
        self.assertEqual(self.git(folder, "log", "-1", "--format=%an <%ae>").strip(), FALLBACK_AUTHOR)

    def test_new_area_accepts_lowercase_digits_and_hyphens(self):
        for name in ("a", "2nd-desk", "it-ops-9"):
            self.assertEqual(self.areas.new_area(name), self.root() / name)

    def test_new_area_refuses_a_bad_name_and_creates_nothing(self):
        for name in BAD_NAMES:
            before = self.tree()
            with self.assertRaises(ValueError, msg=repr(name)):
                self.areas.new_area(name)
            self.assertEqual(self.tree(), before, repr(name))

    def test_new_area_refuses_an_existing_area_and_leaves_it(self):
        folder = self.areas.new_area("ops", today=date(2026, 12, 1))
        (folder / "inbox.md").write_text("mine\n")
        before = self.tree()
        with self.assertRaises(ValueError):
            self.areas.new_area("ops")
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.commits(folder), 1)

    # new_project

    def test_new_project_writes_its_files_and_no_knowledge_folder(self):
        self.areas.new_area("ops")
        folder = self.areas.new_project("ops", "printers", "Replace the printers.", "All floors print.")
        self.assertEqual(folder, self.root() / "ops" / "projects" / "printers")
        for name in AREA_FILES:
            self.assertTrue((folder / name).is_file(), name)
        self.assertTrue((folder / "log").is_dir())
        self.assertFalse((folder / "knowledge").exists())

    def test_new_project_agents_md_frontmatter(self):
        self.areas.new_area("ops")
        folder = self.areas.new_project("ops", "printers", "Replace the printers.", "All floors print.")
        self.assertEqual(self.meta(folder), {"kind": "project", "goal": "Replace the printers.",
                                             "done_when": "All floors print.", "tasks": "local", "status": "active"})

    def test_new_project_records_a_repo_only_when_given(self):
        self.areas.new_area("ops")
        repo = str(self.home / "code" / "printer-tool")
        with_repo = self.areas.new_project("ops", "tool", "Build it.", "It ships.", repo=repo)
        self.assertEqual(self.meta(with_repo).get("repo"), repo)
        without = self.areas.new_project("ops", "plain", "Do it.", "It's done.")
        self.assertNotIn("repo", self.meta(without))

    def test_new_project_values_with_colons_and_quotes_read_back_exactly(self):
        self.areas.new_area("ops")
        goal, done = '"v2" printers: ship them', "'Fleet' at 100%: every floor # green "
        folder = self.areas.new_project("ops", "fleet", goal, done)
        meta = self.meta(folder)
        self.assertEqual((meta.get("goal"), meta.get("done_when")), (goal, done))

    def test_new_project_adds_one_clean_commit_to_the_area(self):
        area = self.areas.new_area("ops")
        folder = self.areas.new_project("ops", "printers", "Replace the printers.", "All floors print.")
        self.assertFalse((folder / ".git").exists())  # the area's repo holds it
        self.assertEqual(self.commits(area), 2)
        self.assertEqual(self.subjects(area)[0], "Create project printers")
        self.assertEqual(self.git(area, "log", "-1", "--format=%an <%ae>").strip(), FALLBACK_AUTHOR)
        self.assertTrue(self.clean(area), self.git(area, "status", "--porcelain"))
        tracked = self.git(area, "ls-files", "projects/printers").splitlines()
        for name in AREA_FILES:
            self.assertIn(f"projects/printers/{name}", tracked)
        self.assertTrue(any(t.startswith("projects/printers/log/") for t in tracked), tracked)

    def test_new_project_refuses_and_creates_nothing(self):
        area = self.areas.new_area("ops")
        self.areas.new_project("ops", "taken", "First.", "Done.")
        cases = [(("nope", "printers", "g", "d"), "missing area"),
                 (("ops", "taken", "g", "d"), "existing project"),
                 (("ops", "printers", "", "d"), "empty goal"),
                 (("ops", "printers", "g", ""), "empty done_when")]
        cases += [(("ops", name, "g", "d"), f"bad name {name!r}") for name in BAD_NAMES]
        for args, why in cases:
            before = self.tree()
            with self.assertRaises(ValueError, msg=why):
                self.areas.new_project(*args)
            self.assertEqual(self.tree(), before, why)
        self.assertEqual(self.commits(area), 2)

    # ensure_general

    def test_ensure_general_creates_general(self):
        self.areas.ensure_general()
        folder = self.root() / "general"
        self.assertEqual(self.meta(folder).get("kind"), "area")
        self.assertEqual(self.subjects(folder), ["Create area general"])

    def test_ensure_general_leaves_an_existing_general_alone(self):
        self.areas.ensure_general()
        folder = self.root() / "general"
        (folder / "inbox.md").write_text("A thought kept here.\n")  # uncommitted work survives
        before = self.tree()
        self.areas.ensure_general()
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.commits(folder), 1)

    # open_tasks

    def test_open_tasks_counts_top_level_unchecked_boxes(self):
        folder = self.home / "somewhere"
        folder.mkdir()
        self.write_tasks(folder, "# Tasks\n\n- [ ] one\n- [ ] two: with a colon\n  - [ ] nested\n- [x] done\n"
                                 "- [X] also done\n* [ ] star bullet\n-[ ] no space\ntext - [ ] mid line\n- [ ] three\n")
        self.assertEqual(self.areas.open_tasks(folder), 3)

    def test_open_tasks_is_zero_without_tasks_md(self):
        folder = self.home / "empty"
        folder.mkdir()
        self.assertEqual(self.areas.open_tasks(folder), 0)

    # status

    def test_status_without_areas_is_empty(self):
        self.assertEqual(self.areas.status(today=date(2026, 12, 1)), [])

    def test_status_lists_areas_by_name_with_their_projects(self):
        ops = self.areas.new_area("ops", today=date(2026, 12, 1))
        self.areas.new_area("general", today=date(2026, 12, 1))
        self.write_tasks(self.root() / "general", "- [ ] a\n- [ ] b\n- [x] c\n")
        beta = self.areas.new_project("ops", "beta", "B.", "B done.")
        alpha = self.areas.new_project("ops", "alpha", "A.", "A done.")
        self.write_tasks(alpha, "- [ ] one\n")
        self.write_tasks(beta, "- [x] all done\n")
        text = (beta / "AGENTS.md").read_text()
        self.assertIn("status: active", text)
        (beta / "AGENTS.md").write_text(text.replace("status: active", "status: done"))
        (ops / "archive" / "old").mkdir()
        (ops / "archive" / "old" / "AGENTS.md").write_text("---\nkind: project\nstatus: done\n---\n")

        got = self.areas.status(today=date(2026, 12, 2))
        self.assertEqual([a["name"] for a in got], ["general", "ops"])
        general, ops_row = got
        self.assertEqual(general, {"name": "general", "open_tasks": 2, "review_due": False, "stale_claims": 0,
                                   "projects": []})
        self.assertFalse(ops_row["review_due"])
        self.assertEqual(ops_row["projects"],
                         [{"name": "alpha", "status": "active", "open_tasks": 1, "ready_to_close": False,
                           "stale_claims": 0},
                          {"name": "beta", "status": "done", "open_tasks": 0, "ready_to_close": True,
                           "stale_claims": 0}])

    def claimed_tasks(self, *ages):
        """A TASKS.md with one task per age in hours: owned, claimed that long ago (None: not owned)."""
        now = datetime.now()
        text = "# Tasks\n\n## P1\n"
        for n, age in enumerate(ages, 1):
            text += f"- [ ] T-{n} Task {n}\n"
            if age is not None:
                text += f"  - Owner: claude:4f2a1b3c (claimed {now - timedelta(hours=age):%Y-%m-%d %H:%M})\n"
        return text

    def test_status_counts_claims_older_than_twelve_hours(self):
        ops = self.areas.new_area("ops", today=date(2026, 12, 1))
        printers = self.areas.new_project("ops", "printers", "P.", "P done.")
        self.areas.new_project("ops", "quiet", "Q.", "Q done.")
        self.write_tasks(ops, self.claimed_tasks(13, 30, 1, None))
        self.write_tasks(printers, self.claimed_tasks(1, 24))
        row = self.areas.status(today=date(2026, 12, 2))[0]
        self.assertEqual((row["open_tasks"], row.get("stale_claims")), (4, 2))
        self.assertEqual([(p["name"], p.get("stale_claims")) for p in row["projects"]], [("printers", 1), ("quiet", 0)])

    def test_status_command_shows_stale_claims_only_when_there_are_some(self):
        ops = self.areas.new_area("ops")
        self.areas.new_area("general")
        printers = self.areas.new_project("ops", "printers", "P.", "P done.")
        self.write_tasks(ops, self.claimed_tasks(13, 30, 1))
        self.write_tasks(printers, self.claimed_tasks(24))
        self.write_tasks(self.root() / "general", self.claimed_tasks(1, None))
        code, out, err = self.cli("status", [])
        self.assertIn(code, (0, None), err)
        line = lambda word: next((l for l in out.splitlines() if re.search(rf"\b{word}\b", l)), None)
        self.assertRegex(line("ops") or "", r"\b2 stale claim", out)
        self.assertRegex(line("printers") or "", r"\b1 stale claim", out)
        self.assertNotIn("stale claim", line("general") or "general missing")

    def test_status_review_due_from_reviewed_and_review_every(self):
        folder = self.areas.new_area("ops", today=date(2026, 12, 1))
        due = lambda d: self.areas.status(today=d)[0]["review_due"]
        self.assertFalse(due(date(2026, 12, 7)))
        self.assertTrue(due(date(2026, 12, 8)))
        (folder / "AGENTS.md").write_text("---\nkind: area\nreview_every: 30\nreviewed: 2026-11-10\n---\n\n# ops\n")
        self.assertFalse(due(date(2026, 12, 9)))
        self.assertTrue(due(date(2026, 12, 10)))
        (folder / "AGENTS.md").write_text("---\nkind: area\nreview_every: 7\n---\n\n# ops\n")
        self.assertTrue(due(date(2026, 12, 1)))

    # roost area new

    def test_area_new_command_creates_it_and_prints_its_path(self):
        code, out, err = self.cli("area", ["new", "ops"])
        self.assertEqual(code, 0, err)
        self.assertTrue((self.root() / "ops" / "AGENTS.md").is_file())
        self.assertIn(str(self.root() / "ops"), out)

    def test_area_new_command_refuses_with_the_reason_on_stderr(self):
        self.assertEqual(self.cli("area", ["new", "ops"])[0], 0)
        for name in ("ops", "Bad_Name"):
            before = self.tree()
            code, out, err = self.cli("area", ["new", name])
            self.assertEqual(code, 1, (name, out, err))
            self.assertTrue(err.strip(), name)
            self.assertEqual(self.tree(), before, name)

    # roost project new <area>/<project>

    def test_project_new_command_takes_area_slash_project(self):
        self.areas.new_area("ops")
        repo = str(self.home / "code" / "tool")
        code, out, err = self.cli("project", ["new", "ops/printers", "--goal", "Replace: the printers.",
                                              "--done-when", 'All "floors" print.', "--repo", repo])
        self.assertEqual(code, 0, err)
        meta = self.meta(self.root() / "ops" / "projects" / "printers")
        self.assertEqual({k: meta.get(k) for k in ("kind", "goal", "done_when", "repo")},
                         {"kind": "project", "goal": "Replace: the printers.", "done_when": 'All "floors" print.',
                          "repo": repo})
        code, _, err = self.cli("project", ["new", "ops/plain", "--goal", "G.", "--done-when", "D."])
        self.assertEqual(code, 0, err)
        self.assertNotIn("repo", self.meta(self.root() / "ops" / "projects" / "plain"))

    def test_project_new_command_refuses_and_creates_nothing(self):
        self.areas.new_area("ops")
        refused = [(["new", "nope/printers", "--goal", "g", "--done-when", "d"], "missing area"),
                   (["new", "ops/Bad", "--goal", "g", "--done-when", "d"], "bad name"),
                   (["new", "ops/printers", "--goal", "", "--done-when", "d"], "empty goal"),
                   (["new", "ops/printers", "--goal", "g"], "no --done-when"),
                   (["new", "ops/printers", "--done-when", "d"], "no --goal"),
                   (["new", "printers", "--goal", "g", "--done-when", "d"], "no area"),
                   (["new", "2026-10-x", "--summary", "The old form."], "the old project new form")]
        for argv, why in refused:
            before = self.tree()
            code, out, err = self.cli("project", argv)
            self.assertNotIn(code, (0, None), why)
            self.assertTrue(err.strip(), why)
            self.assertEqual(self.tree(), before, why)

    # roost status

    def test_status_command_prints_areas_and_their_projects(self):
        self.areas.new_area("ops", today=date(2020, 1, 1))  # long overdue
        self.areas.new_area("general")  # reviewed today
        self.write_tasks(self.root() / "ops", "- [ ] a\n- [ ] b\n- [ ] c\n")
        alpha = self.areas.new_project("ops", "alpha", "A.", "A done.")
        beta = self.areas.new_project("ops", "beta", "B.", "B done.")
        self.write_tasks(alpha, "- [ ] one\n- [ ] two\n")
        (beta / "AGENTS.md").write_text((beta / "AGENTS.md").read_text().replace("status: active", "status: done"))
        code, out, err = self.cli("status", [])
        self.assertEqual(code in (0, None), True, err)
        lines = out.splitlines()
        line = lambda word: next((l for l in lines if re.search(rf"\b{word}\b", l)), None)
        ops, general, a, b = line("ops"), line("general"), line("alpha"), line("beta")
        for got, word in [(ops, "ops"), (general, "general"), (a, "alpha"), (b, "beta")]:
            self.assertIsNotNone(got, (word, out))
        self.assertRegex(ops, r"\b3\b")
        self.assertIn("review due", ops)
        self.assertNotIn("review due", general)
        for project in (a, b):
            self.assertRegex(project, r"^\s+\S", out)  # indented under its area
        self.assertLess(lines.index(ops), lines.index(a))
        self.assertIn("active", a)
        self.assertRegex(a, r"\b2\b")
        self.assertNotIn("ready to close", a)
        self.assertIn("done", b)
        self.assertRegex(b, r"\b0\b")
        self.assertIn("ready to close", b)

    # roost setup areas

    def test_setup_areas_saves_the_default_agent_and_makes_general(self):
        for answer, saved in [("claude\n", "claude"), ("vibe\n", "vibe"), ("ask\n", "ask"), ("\n", "ask")]:
            code, out, err = self.cli("setup", ["areas"], stdin=answer)
            self.assertEqual(code in (0, None), True, (answer, out, err))
            self.assertEqual(roost.read_config().get("default_agent"), saved, answer)
            self.assertEqual(json.loads(roost.CONFIG.read_text()).get("default_agent"), saved, answer)
        self.assertEqual(self.meta(self.root() / "general").get("kind"), "area")
        self.assertEqual(self.commits(self.root() / "general"), 1)  # made once, left alone after

    def test_setup_areas_asks_again_after_an_invalid_answer(self):
        code, out, err = self.cli("setup", ["areas"], stdin="bogus\nclaud\nvibe\n")
        self.assertEqual(code in (0, None), True, (out, err))
        self.assertEqual(roost.read_config().get("default_agent"), "vibe")
        self.assertTrue((self.root() / "general" / "AGENTS.md").is_file())
