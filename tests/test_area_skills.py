from support import *  # noqa: F401,F403 (the shared namespace, helpers, and fixtures)
from support import own_tests  # noqa: F401
import shutil
import subprocess
import unittest.mock
from datetime import date

load_tests = own_tests(__name__)

CHECKOUT_BIN = Path(__file__).resolve().parent.parent / "bin"   # holds the roost launcher git hooks call
BUNDLED = Path(__file__).resolve().parent.parent / "roost" / "skills"
SKILLS = ("pickup", "wrap-up", "note")
GIT_IDENTITY = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "EMAIL")
SESSION_VARS = ("ROOST_SESSION", "CLAUDE_CODE_SESSION_ID")
TEST_IDENTITY = ("-c", "user.name=Roost Test", "-c", "user.email=test@example.invalid")
TEST_USER = "roost-tester"   # USER in the test env: the current who with no session and no log_name
SESSION_ID = "0123abcd-ef45-6789-abcd-ef0123456789"
OTHER = "claude:4f2a1b3c"     # someone else holding a claim
NOW = datetime(2026, 12, 23, 9, 7)
LOG_LINE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} \| ")


def decision(n):
    return f"## D-{n} Decision {n}\n\nStatus: accepted\n\nReason for decision {n}.\nSecond line of decision {n}.\n"


def decisions_md(numbers):
    """decisions.md with these entries, newest first as the file keeps them."""
    return "# Decisions\n\nNewest first. Append only.\n\n" + "\n".join(decision(n) for n in numbers)


def log_md(month, entries):
    return f"# Log {month}\n\n" + "".join(f"{month}-01 09:00 | pat | {e}\n" for e in entries)


class AreaEnv(unittest.TestCase):
    """A temp HOME holding ~/.roost, this checkout's bin/ first on PATH, no git identity and no Session in
    the environment. The base of every class here; it runs no tests of its own."""

    def setUp(self):
        try:
            self.areas = importlib.import_module("roost.core.areadata")
            self.tasks = importlib.import_module("roost.core.taskdata")
        except ModuleNotFoundError as e:
            self.fail(f"missing module: {e}")
        self.require()   # before anything changes: a failed setUp skips tearDown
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

    def require(self):
        """Fail if a name the class tests is missing."""

    def skills_module(self):
        try:
            return importlib.import_module("roost.core.skills")
        except ModuleNotFoundError as e:
            self.fail(f"missing module: {e}")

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

    def subject(self, folder):
        return self.git(folder, "log", "-1", "--format=%s").strip()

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

    def ok(self, result):
        code, out, err = result
        self.assertIn(code, (0, None), (out, err))
        return out


class Pickup(AreaEnv):
    """roost pickup [AREA[/PROJECT]] and skills.pickup_text(folder, now): what a fresh Session needs to start
    work in an area or project, in a fixed order of sections."""

    def require(self):
        self.skills = self.skills_module()
        if not hasattr(self.skills, "pickup_text"):
            self.fail("roost.core.skills has no pickup_text")

    def sections(self, text, headings):
        """{heading: [lines under it]} for the known headings, which must appear in this order; "head" holds
        the lines before the first. Headings are split on exactly, since a decision's own "## D-" lines and
        the Handoff's text can hold other "## " lines."""
        lines = text.splitlines()
        at = []
        for h in headings:
            self.assertEqual(lines.count(h), 1, (h, text))
            at.append(lines.index(h))
        self.assertEqual(at, sorted(at), ("sections out of order", headings, text))
        out = {"head": lines[:at[0]]}
        for i, h in enumerate(headings):
            out[h] = lines[at[i] + 1:at[i + 1] if i + 1 < len(at) else len(lines)]
        return out

    def body(self, lines):
        return "\n".join(lines).strip()

    def path_named(self, lines, folder):
        forms = {str(folder), str(Path(folder).resolve())}
        return any(f in l for l in lines for f in forms)

    def task_line(self, lines, task_id):
        """The line whose first T-<n> is this task's id (a blocker named later on a line doesn't count)."""
        got = [l for l in lines if (re.search(r"T-\d+", l) or [None])[0] == task_id]
        self.assertEqual(len(got), 1, (task_id, lines))
        return got[0]

    def full_project(self):
        area = self.area()
        project = self.project()
        self.seed(area, {
            "TASKS.md": "# Tasks\n\n## P2\n- [ ] T-3 Area chore that is not the project's\n",
            "projects/printers/HANDOFF.md": "# Handoff\n\nSix printers leased; floor 3 waits on cabling.\n",
            "projects/printers/TASKS.md": ("# Tasks\n\n## P1\n- [ ] T-1 Run cabling to floor 3\n"
                                           f"  - Owner: {OTHER} (claimed 2026-12-22 14:00)\n"
                                           "## P2\n- [ ] T-2 Configure the print queue\n  - Blocked by: T-1\n"),
            "projects/printers/decisions.md": decisions_md([2, 1]),
            "projects/printers/log/2026-11.md": log_md("2026-11", ["Last month's entry"]),
            "projects/printers/log/2026-12.md": log_md("2026-12", ["Ordered toner", "Swapped the fuser",
                                                                   "Leased six printers"]),
        })
        return project

    PROJECT_HEADINGS = ["## Handoff", "## Open tasks", "## Recent decisions", "## Log 2026-12"]
    AREA_HEADINGS = PROJECT_HEADINGS + ["## Projects", "## Knowledge"]

    def test_pickup_for_a_project_starts_with_its_name_folder_and_agents_md(self):
        project = self.full_project()
        text = self.skills.pickup_text(project, now=NOW)
        head = self.sections(text, self.PROJECT_HEADINGS)["head"]
        self.assertEqual(head[0], "# ops/printers")
        self.assertTrue(self.path_named(head[1:], project), head)
        self.assertTrue([l for l in head[1:] if "AGENTS.md" in l], head)

    def test_pickup_for_a_project_gives_its_goal_and_done_when_before_the_handoff(self):
        project = self.full_project()
        head = self.sections(self.skills.pickup_text(project, now=NOW), self.PROJECT_HEADINGS)["head"]
        self.assertIn("Replace the printers.", "\n".join(head))
        self.assertIn("All floors print.", "\n".join(head))

    def test_pickup_for_a_project_shows_its_handoff(self):
        project = self.full_project()
        got = self.sections(self.skills.pickup_text(project, now=NOW), self.PROJECT_HEADINGS)
        self.assertIn("Six printers leased; floor 3 waits on cabling.", self.body(got["## Handoff"]))

    def test_pickup_lists_the_folders_open_tasks_with_priority_owner_and_blockers(self):
        project = self.full_project()
        lines = self.sections(self.skills.pickup_text(project, now=NOW), self.PROJECT_HEADINGS)["## Open tasks"]
        first = self.task_line(lines, "T-1")
        for part in ("P1", "Run cabling to floor 3", OTHER):
            self.assertIn(part, first)
        second = self.task_line(lines, "T-2")
        for part in ("P2", "Configure the print queue", "T-1"):
            self.assertIn(part, second)
        self.assertNotIn(OTHER, second)
        self.assertNotIn("T-3", "\n".join(lines))  # the area's own task isn't the project's
        self.assertNotIn("None.", lines)

    def test_pickup_shows_decisions_whole(self):
        project = self.full_project()
        body = self.body(self.sections(self.skills.pickup_text(project, now=NOW), self.PROJECT_HEADINGS)
                         ["## Recent decisions"])
        for n in (2, 1):
            self.assertIn(decision(n).strip(), body)

    def test_pickup_shows_only_the_newest_five_decisions(self):
        project = self.full_project()
        self.seed(project.parent.parent, {"projects/printers/decisions.md": decisions_md([7, 6, 5, 4, 3, 2, 1])})
        body = self.body(self.sections(self.skills.pickup_text(project, now=NOW), self.PROJECT_HEADINGS)
                         ["## Recent decisions"])
        for n in (7, 6, 5, 4, 3):
            self.assertIn(decision(n).strip(), body)
        for n in (2, 1):
            self.assertNotIn(f"D-{n} ", body)
            self.assertNotIn(f"Reason for decision {n}.", body)

    def test_pickup_shows_this_months_log_without_its_heading(self):
        project = self.full_project()
        lines = self.sections(self.skills.pickup_text(project, now=NOW), self.PROJECT_HEADINGS)["## Log 2026-12"]
        self.assertEqual([l for l in lines if LOG_LINE.match(l)],
                         ["2026-12-01 09:00 | pat | Ordered toner", "2026-12-01 09:00 | pat | Swapped the fuser",
                          "2026-12-01 09:00 | pat | Leased six printers"])
        self.assertNotIn("# Log 2026-12", lines)
        self.assertNotIn("Last month's entry", self.skills.pickup_text(project, now=NOW))

    def test_pickup_shows_only_the_last_fifty_log_lines(self):
        project = self.full_project()
        entries = [f"Entry {i:02d}" for i in range(1, 61)]
        self.seed(project.parent.parent, {"projects/printers/log/2026-12.md": log_md("2026-12", entries)})
        lines = self.sections(self.skills.pickup_text(project, now=NOW), self.PROJECT_HEADINGS)["## Log 2026-12"]
        self.assertEqual([l for l in lines if LOG_LINE.match(l)],
                         [f"2026-12-01 09:00 | pat | {e}" for e in entries[10:]])

    def test_pickup_for_a_project_has_no_projects_or_knowledge_sections(self):
        project = self.full_project()
        lines = self.skills.pickup_text(project, now=NOW).splitlines()
        self.assertNotIn("## Projects", lines)
        self.assertNotIn("## Knowledge", lines)

    def test_pickup_for_a_fresh_area_says_none_in_each_section(self):
        area = self.area()
        text = self.skills.pickup_text(area, now=NOW)
        got = self.sections(text, self.AREA_HEADINGS)
        self.assertEqual(got["head"][0], "# ops")
        self.assertTrue(self.path_named(got["head"][1:], area), got["head"])
        self.assertTrue([l for l in got["head"][1:] if "AGENTS.md" in l], got["head"])
        self.assertIn("Nothing yet.", self.body(got["## Handoff"]))
        for h in ("## Open tasks", "## Recent decisions", "## Projects", "## Knowledge"):
            self.assertEqual(self.body(got[h]), "None.", (h, text))
        self.assertEqual(self.body(got["## Log 2026-12"]), "Nothing logged this month.")

    def test_pickup_for_an_area_lists_its_active_projects_with_status_and_open_tasks(self):
        area = self.area()
        self.project("ops", "printers")
        laptops = self.project("ops", "laptops")
        self.seed(area, {
            "projects/printers/TASKS.md": "# Tasks\n\n## P2\n- [ ] T-1 One\n- [ ] T-2 Two\n- [ ] T-3 Three\n",
            "projects/laptops/AGENTS.md": (laptops / "AGENTS.md").read_text().replace("status: active", "status: blocked"),
            "archive/old-desks/AGENTS.md": "---\nkind: project\nstatus: done\n---\n\n# old-desks\n",
            "archive/old-desks/TASKS.md": "# Tasks\n",
        })
        text = self.skills.pickup_text(area, now=NOW)
        lines = self.sections(text, self.AREA_HEADINGS)["## Projects"]
        printers = [l for l in lines if "printers" in l]
        self.assertEqual(len(printers), 1, lines)
        self.assertIn("active", printers[0])
        self.assertRegex(printers[0], r"\b3\b")
        laptop = [l for l in lines if "laptops" in l]
        self.assertEqual(len(laptop), 1, lines)
        self.assertIn("blocked", laptop[0])
        self.assertRegex(laptop[0], r"\b0\b")
        self.assertNotIn("old-desks", text)

    def test_pickup_for_an_area_lists_its_knowledge_pages(self):
        area = self.area()
        self.seed(area, {"knowledge/fleet.md": "# Fleet\n", "knowledge/vendors.md": "# Vendors\n"})
        body = self.body(self.sections(self.skills.pickup_text(area, now=NOW), self.AREA_HEADINGS)["## Knowledge"])
        self.assertIn("fleet", body)
        self.assertIn("vendors", body)
        self.assertNotEqual(body, "None.")

    # roost pickup

    def test_pickup_command_prints_the_pickup_for_area_slash_project(self):
        project = self.full_project()
        out = self.ok(self.cli("pickup", ["ops/printers"]))
        self.assertEqual(out.strip(), self.skills.pickup_text(project).strip())
        self.assertEqual(out.splitlines()[0], "# ops/printers")
        self.assertEqual(self.ok(self.cli("pickup", ["ops"])).splitlines()[0], "# ops")

    def test_pickup_command_without_a_target_uses_the_folder_you_are_in(self):
        project = self.full_project()
        os.chdir(project / "log")
        self.assertEqual(self.ok(self.cli("pickup", [])).splitlines()[0], "# ops/printers")
        os.chdir(project.parent.parent / "knowledge")
        self.assertEqual(self.ok(self.cli("pickup", [])).splitlines()[0], "# ops")

    def test_pickup_command_elsewhere_is_for_general(self):
        (self.home / "code").mkdir()
        os.chdir(self.home / "code")
        self.assertEqual(self.ok(self.cli("pickup", [])).splitlines()[0], "# general")
        self.assertTrue((self.root() / "general" / "AGENTS.md").is_file())

    def test_pickup_command_refuses_an_unknown_area_or_project(self):
        self.area()
        for target in ("nope", "ops/nope"):
            with self.subTest(target):
                code, out, err = self.cli("pickup", [target])
                self.assertEqual(code, 1, (out, err))
                self.assertTrue(err.startswith("roost pickup:"), err)
                self.assertEqual(out, "")


FAKE_GITHUB = "ghp_" + "FAKE" * 9               # obviously fake: matches the github pattern only
FAKE_TOKEN = "fakefakefake"
FAKE_ANTHROPIC = "sk-ant-" + "fakefake" * 3


class InboxNotes(AreaEnv):
    """roost note "text" [--in AREA[/PROJECT]] and skills.add_note(folder, text, who, now): one entry appended
    to the folder's inbox.md, committed in the area repo."""

    def require(self):
        self.skills = self.skills_module()
        if not hasattr(self.skills, "add_note"):
            self.fail("roost.core.skills has no add_note")

    def inbox(self, folder):
        return Path(folder) / "inbox.md"

    def noted(self, out, folder):
        """stdout is Noted in <the folder's inbox.md>."""
        line = out.strip()
        self.assertTrue(line.startswith("Noted in "), out)
        self.assertEqual(Path(line[len("Noted in "):]).expanduser().resolve(), self.inbox(folder).resolve())

    def last_entry(self, folder):
        """(stamp, who, body lines) of the inbox's last entry."""
        lines = self.inbox(folder).read_text().split("\n")
        at = max(i for i, l in enumerate(lines) if l.startswith("## "))
        m = re.fullmatch(r"## (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) \| (.*)", lines[at])
        self.assertIsNotNone(m, lines[at])
        self.assertEqual(lines[at - 1], "", lines)  # a blank line before each entry
        return m[1], m[2], [l for l in lines[at + 1:]]

    # add_note

    def test_add_note_appends_one_entry_and_returns_the_inbox(self):
        folder = self.area()
        before = self.inbox(folder).read_text()
        path = self.skills.add_note(folder, "Order toner for floor 2  \n\n", who="Pat Example", now=NOW)
        self.assertEqual(Path(path).resolve(), self.inbox(folder).resolve())
        self.assertEqual(self.inbox(folder).read_text(),
                         before + "\n## 2026-12-23 09:07 | Pat Example\nOrder toner for floor 2\n")

    def test_add_note_keeps_earlier_entries(self):
        folder = self.area()
        before = self.inbox(folder).read_text()
        self.skills.add_note(folder, "First", who="Pat Example", now=NOW)
        self.skills.add_note(folder, "Second", who="Pat Example", now=datetime(2026, 12, 23, 10, 0))
        self.assertEqual(self.inbox(folder).read_text(),
                         before + "\n## 2026-12-23 09:07 | Pat Example\nFirst\n"
                                  "\n## 2026-12-23 10:00 | Pat Example\nSecond\n")

    def test_add_note_keeps_several_lines_and_escapes_a_line_that_would_start_an_entry(self):
        folder = self.area()
        before = self.inbox(folder).read_text()
        text = "## Looks like a heading\nFirst line\n## 2026-01-01 00:00 | forged\n\tindented\nLast ## line"
        self.skills.add_note(folder, text, who="Pat Example", now=NOW)
        self.assertEqual(self.inbox(folder).read_text(),
                         before + "\n## 2026-12-23 09:07 | Pat Example\n"
                                  "\\## Looks like a heading\nFirst line\n\\## 2026-01-01 00:00 | forged\n"
                                  "\tindented\nLast ## line\n")

    def test_add_note_who_defaults_to_the_current_who(self):
        folder = self.area()
        self.skills.add_note(folder, "No who given", now=NOW)
        self.assertEqual(self.last_entry(folder)[1], TEST_USER)
        os.environ["CLAUDE_CODE_SESSION_ID"] = SESSION_ID
        self.skills.add_note(folder, "From Claude", now=NOW)
        self.assertEqual(self.last_entry(folder)[1], "claude:0123abcd")

    # roost note

    def test_note_command_appends_to_the_given_area_and_commits_it(self):
        folder = self.area()
        before = self.commits(folder)
        out = self.ok(self.cli("note", ["Order toner", "--in", "ops"]))
        self.noted(out, folder)
        stamp, who, body = self.last_entry(folder)
        self.assertEqual(who, TEST_USER)
        self.assertEqual(stamp[:10], date.today().isoformat())
        self.assertEqual(body, ["Order toner", ""])
        self.assertEqual(self.commits(folder), before + 1)
        self.assertEqual(self.subject(folder), f"{TEST_USER}: note")
        self.assertEqual(self.trailers(folder), [f"Agent: {TEST_USER}", f"Session: {TEST_USER}"])
        self.assertEqual(self.last_commit_files(folder), ["inbox.md"])
        self.assertEqual(self.changed(folder), [])

    def test_note_command_names_the_session_in_the_commit(self):
        folder = self.area()
        os.environ["CLAUDE_CODE_SESSION_ID"] = SESSION_ID
        self.ok(self.cli("note", ["From Claude", "--in", "ops"]))
        self.assertEqual(self.last_entry(folder)[1], "claude:0123abcd")
        self.assertEqual(self.subject(folder), "claude: note")
        self.assertEqual(self.trailers(folder), ["Agent: claude", "Session: claude:0123abcd"])

    def test_note_command_targets_a_project_with_in(self):
        area = self.area()
        project = self.project()
        before = self.commits(area)
        self.noted(self.ok(self.cli("note", ["For the project", "--in", "ops/printers"])), project)
        self.assertEqual(self.last_entry(project)[2][0], "For the project")
        self.assertEqual(self.inbox(area).read_text(), "# Inbox\n")
        self.assertEqual(self.commits(area), before + 1)
        self.assertEqual(self.last_commit_files(area), ["projects/printers/inbox.md"])
        self.assertEqual(self.changed(area), [])

    def test_note_command_reads_the_text_from_stdin_when_none_is_given(self):
        folder = self.area()
        self.noted(self.ok(self.cli("note", ["--in", "ops"], stdin="Line one\nLine two\n\n")), folder)
        self.assertEqual(self.last_entry(folder)[2], ["Line one", "Line two", ""])
        self.assertEqual(self.changed(folder), [])

    def test_note_command_targets_the_folder_you_are_in_else_general(self):
        area = self.area()
        project = self.project()
        os.chdir(project / "log")
        self.noted(self.ok(self.cli("note", ["From inside the project"])), project)
        (self.home / "code").mkdir()
        os.chdir(self.home / "code")
        general = self.root() / "general"
        self.noted(self.ok(self.cli("note", ["A stray thought"])), general)
        self.assertEqual(self.last_entry(general)[2][0], "A stray thought")
        self.assertEqual(self.changed(general), [])
        self.assertEqual(self.changed(area), [])

    def test_note_command_refuses_empty_text_or_control_characters_and_writes_nothing(self):
        folder = self.area()
        cases = [("empty argument", [""], ""), ("blank argument", ["  \n\t "], ""), ("empty stdin", [], ""),
                 ("blank stdin", [], " \n\n"), ("escape", ["Clear \x1b[2J screen"], ""), ("nul", ["a\x00b"], ""),
                 ("carriage return", ["a\rb"], ""), ("vertical tab", ["a\x0bb"], ""), ("C1 control", ["a\x85b"], ""),
                 ("escape on stdin", [], "fine\n\x1b[31mred\n")]
        for why, argv, stdin in cases:
            with self.subTest(why):
                before, head = self.tree(), self.head(folder)
                code, out, err = self.cli("note", [*argv, "--in", "ops"], stdin=stdin)
                self.assertEqual(code, 1, (out, err))
                self.assertTrue(err.strip())
                self.assertEqual(self.tree(), before)
                self.assertEqual(self.head(folder), head)

    def test_note_command_refuses_an_unknown_target(self):
        self.area()
        for target in ("nope", "ops/nope"):
            with self.subTest(target):
                before, head = self.tree(), self.head(self.root() / "ops")
                code, out, err = self.cli("note", ["Lost", "--in", target])
                self.assertEqual(code, 1, (out, err))
                self.assertTrue(err.strip())
                self.assertEqual(self.tree(), before)
                self.assertEqual(self.head(self.root() / "ops"), head)

    # secrets are redacted before anything reaches inbox.md or the area's git history
    def assert_kept_out(self, folder, *raw):
        """None of the raw secrets is in the folder's inbox.md or anywhere in its area's git history."""
        inbox = self.inbox(folder).read_text()
        history = self.git(self.tasks.area_root(folder), "log", "-p", "--all")
        for secret in raw:
            self.assertNotIn(secret, inbox)
            self.assertNotIn(secret, history)

    def redaction_lines(self, err):
        return [l for l in err.splitlines() if "redact" in l.lower()]

    def test_note_command_redacts_secrets_before_writing_and_committing(self):
        folder = self.area()
        code, out, err = self.cli("note", [f"Rotate {FAKE_GITHUB} and token={FAKE_TOKEN} today", "--in", "ops"])
        self.assertIn(code, (0, None), (out, err))
        self.noted(out, folder)
        self.assertEqual(self.last_entry(folder)[2],
                         ["Rotate [REDACTED:github] and token=[REDACTED:token] today", ""])
        self.assert_kept_out(folder, FAKE_GITHUB, FAKE_TOKEN)
        self.assertEqual(self.changed(folder), [])
        self.assertIn("roost note: redacted 2 secrets", err.splitlines())

    def test_note_command_says_redacted_1_secret_for_one(self):
        project = (self.area(), self.project())[1]
        code, out, err = self.cli("note", [f"key {FAKE_GITHUB}", "--in", "ops/printers"])
        self.assertIn(code, (0, None), (out, err))
        self.noted(out, project)
        self.assertEqual(self.last_entry(project)[2], ["key [REDACTED:github]", ""])
        self.assert_kept_out(project, FAKE_GITHUB)
        self.assertIn("roost note: redacted 1 secret", err.splitlines())

    def test_note_command_says_nothing_about_redaction_without_secrets(self):
        folder = self.area()
        code, out, err = self.cli("note", ["Order toner, token budget is fine", "--in", "ops"])
        self.assertIn(code, (0, None), (out, err))
        self.noted(out, folder)
        self.assertEqual(self.last_entry(folder)[2], ["Order toner, token budget is fine", ""])
        self.assertEqual(self.redaction_lines(err), [], err)

    def test_note_command_redacts_secrets_read_from_stdin(self):
        folder = self.area()
        code, out, err = self.cli("note", ["--in", "ops"],
                                  stdin=f"First {FAKE_GITHUB}\nthen token={FAKE_TOKEN}\n")
        self.assertIn(code, (0, None), (out, err))
        self.noted(out, folder)
        self.assertEqual(self.last_entry(folder)[2],
                         ["First [REDACTED:github]", "then token=[REDACTED:token]", ""])
        self.assert_kept_out(folder, FAKE_GITHUB, FAKE_TOKEN)
        self.assertIn("roost note: redacted 2 secrets", err.splitlines())

    def test_add_note_redacts_secrets_too(self):
        folder = self.area()
        self.skills.add_note(folder, f"Old key {FAKE_ANTHROPIC}\npassword={FAKE_TOKEN}", who="Pat Example", now=NOW)
        self.assertEqual(self.last_entry(folder)[2],
                         ["Old key [REDACTED:anthropic]", "password=[REDACTED:password]", ""])
        self.assert_kept_out(folder, FAKE_ANTHROPIC, FAKE_TOKEN)


class ReleaseMine(AreaEnv):
    """taskdata.release_mine(folder, who) and roost task release --mine: every claim the current who holds
    in the area (its TASKS.md and each projects/*/TASKS.md) released in one commit."""

    def require(self):
        if not hasattr(self.tasks, "release_mine"):
            self.fail("roost.core.taskdata has no release_mine")

    def claimed(self, who):
        return f"  - Owner: {who} (claimed 2026-12-22 14:00)\n"

    def setup_claims(self):
        """ops holds T-2 (mine) and T-3 (someone else's); ops/printers holds T-10 (mine), T-11 (someone else's)
        and T-12 (nobody's); ops/laptops holds nothing of mine."""
        area = self.area()
        self.project("ops", "printers")
        self.project("ops", "laptops")
        self.seed(area, {
            "TASKS.md": ("# Tasks\n\n## P1\n- [ ] T-2 Mine in the area\n" + self.claimed(TEST_USER)
                         + "- [ ] T-3 Theirs in the area\n" + self.claimed(OTHER)),
            "projects/printers/TASKS.md": ("# Tasks\n\n## P2\n- [ ] T-10 Mine in printers\n" + self.claimed(TEST_USER)
                                           + "  - Done when: cabled\n"
                                           + "- [ ] T-11 Theirs in printers\n" + self.claimed(OTHER)
                                           + "- [ ] T-12 Nobody's\n"),
            "projects/laptops/TASKS.md": "# Tasks\n\n## P3\n- [ ] T-1 Theirs in laptops\n" + self.claimed(OTHER),
        })
        return area

    def owners(self, folder):
        return {t["id"]: t["owner"] for t in self.tasks.read_tasks(folder)}

    def assert_released(self, area):
        self.assertEqual(self.owners(area), {"T-2": None, "T-3": OTHER})
        self.assertEqual(self.owners(area / "projects" / "printers"), {"T-10": None, "T-11": OTHER, "T-12": None})
        self.assertEqual(self.owners(area / "projects" / "laptops"), {"T-1": OTHER})
        self.assertEqual([t["done_when"] for t in self.tasks.read_tasks(area / "projects" / "printers")
                          if t["id"] == "T-10"], ["cabled"])

    def test_release_mine_releases_every_claim_of_mine_in_the_area_in_one_commit(self):
        area = self.setup_claims()
        before = self.commits(area)
        self.assertEqual(self.tasks.release_mine(area, who=TEST_USER), ["T-2", "T-10"])
        self.assert_released(area)
        self.assertEqual(self.commits(area), before + 1)
        self.assertEqual(self.last_commit_files(area), ["TASKS.md", "projects/printers/TASKS.md"])
        self.assertEqual(self.changed(area), [])

    def test_release_mine_from_a_project_still_covers_the_whole_area(self):
        area = self.setup_claims()
        self.assertEqual(self.tasks.release_mine(area / "projects" / "laptops", who=TEST_USER), ["T-2", "T-10"])
        self.assert_released(area)

    def test_release_mine_who_defaults_to_the_current_who(self):
        area = self.setup_claims()
        self.assertEqual(self.tasks.release_mine(area), ["T-2", "T-10"])
        self.assert_released(area)

    def test_release_mine_with_no_claims_returns_nothing_and_commits_nothing(self):
        area = self.setup_claims()
        head, before = self.head(area), self.tree()
        self.assertEqual(self.tasks.release_mine(area, who="claude:99999999"), [])
        self.assertEqual(self.head(area), head)
        self.assertEqual(self.tree(), before)

    # roost task release --mine

    def test_task_release_mine_command_prints_what_it_released(self):
        area = self.setup_claims()
        out = self.ok(self.cli("task", ["release", "--mine", "--in", "ops/printers"]))
        self.assertEqual(out.strip(), "Released T-2, T-10")
        self.assert_released(area)
        self.assertEqual(self.changed(area), [])

    def test_task_release_mine_command_with_nothing_held(self):
        area = self.setup_claims()
        self.ok(self.cli("task", ["release", "--mine", "--in", "ops"]))
        head = self.head(area)
        out = self.ok(self.cli("task", ["release", "--mine", "--in", "ops"]))
        self.assertEqual(out.strip(), "No claims held.")
        self.assertEqual(self.head(area), head)

    def test_task_release_needs_an_id_or_mine_but_not_both(self):
        area = self.setup_claims()
        for why, argv in [("both", ["release", "T-2", "--mine", "--in", "ops"]),
                          ("neither", ["release", "--in", "ops"])]:
            with self.subTest(why):
                before, head = self.tree(), self.head(area)
                code, out, err = self.cli("task", argv)
                self.assertNotIn(code, (0, None), (out, err))
                self.assertEqual(self.tree(), before)
                self.assertEqual(self.head(area), head)


class SetupSkills(AreaEnv):
    """skills.setup_skills(home): roost's bundled skills copied to ~/.agents/skills/<name> (marked with a
    .roost-skill file) and linked from ~/.claude/skills/<name>, never over someone else's."""

    def require(self):
        self.skills = self.skills_module()
        if not hasattr(self.skills, "setup_skills"):
            self.fail("roost.core.skills has no setup_skills")

    def copy(self, name, home=None):
        return (home or self.home) / ".agents" / "skills" / name

    def link(self, name, home=None):
        return (home or self.home) / ".claude" / "skills" / name

    def assert_installed(self, name, home=None):
        copy, link = self.copy(name, home), self.link(name, home)
        self.assertEqual((copy / "SKILL.md").read_text(), (BUNDLED / name / "SKILL.md").read_text(), name)
        self.assertTrue((copy / ".roost-skill").is_file(), name)
        self.assertTrue(link.is_symlink(), name)
        self.assertEqual(os.path.realpath(link), os.path.realpath(copy), name)

    def no_claude(self):
        """install's shutil with which() finding nothing, so a setup that falls through to the full
        interactive one stops at once instead of running claude."""
        class NoClaude:
            def which(self, *a, **k):
                return None

            def __getattr__(self, name):
                return getattr(shutil, name)
        return unittest.mock.patch.object(importlib.import_module("roost.core.install"), "shutil", NoClaude())

    def test_setup_skills_copies_each_skill_and_links_it_for_claude(self):
        self.assertEqual(list(self.skills.setup_skills(self.home)), [])
        for name in SKILLS:
            self.assert_installed(name)

    def test_setup_skills_home_defaults_to_the_home_folder_at_call_time(self):
        other = self.home / "someone"
        other.mkdir()
        os.environ["HOME"] = str(other)
        self.assertEqual(list(self.skills.setup_skills()), [])
        for name in SKILLS:
            self.assert_installed(name, other)

    def test_setup_skills_again_replaces_its_own_copy_and_keeps_the_link(self):
        self.skills.setup_skills(self.home)
        (self.copy("pickup") / "SKILL.md").write_text("edited by hand\n")
        (self.copy("pickup") / "stale.md").write_text("left over from an older roost\n")
        self.assertEqual(list(self.skills.setup_skills(self.home)), [])
        for name in SKILLS:
            self.assert_installed(name)
        self.assertFalse((self.copy("pickup") / "stale.md").exists())

    def test_setup_skills_leaves_a_skill_folder_it_did_not_make_and_reports_it(self):
        mine = self.copy("pickup")
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("---\nname: pickup\ndescription: someone's own\n---\n")
        problems = list(self.skills.setup_skills(self.home))
        self.assertEqual((mine / "SKILL.md").read_text(), "---\nname: pickup\ndescription: someone's own\n---\n")
        self.assertEqual(sorted(p.name for p in mine.iterdir()), ["SKILL.md"])
        self.assertEqual({n for n, _ in problems}, {"pickup"}, problems)
        self.assertTrue(all(str(why).strip() for _, why in problems), problems)
        for name in ("wrap-up", "note"):
            self.assert_installed(name)

    def test_setup_skills_leaves_a_claude_skill_that_is_not_its_link_and_reports_it(self):
        folder = self.link("note")
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("a real folder\n")
        elsewhere = self.home / "elsewhere"
        elsewhere.mkdir()
        self.link("wrap-up").symlink_to(elsewhere)
        problems = list(self.skills.setup_skills(self.home))
        self.assertFalse(folder.is_symlink())
        self.assertEqual((folder / "SKILL.md").read_text(), "a real folder\n")
        self.assertEqual(os.path.realpath(self.link("wrap-up")), os.path.realpath(elsewhere))
        self.assertEqual({n for n, _ in problems}, {"note", "wrap-up"}, problems)
        self.assertTrue(all(str(why).strip() for _, why in problems), problems)
        self.assert_installed("pickup")

    def test_install_setup_skills_installs_them(self):
        with self.no_claude(), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            importlib.import_module("roost.core.install").setup("skills")
        for name in SKILLS:
            self.assert_installed(name)

    def test_setup_skills_command_installs_them(self):
        with self.no_claude():
            code, out, err = self.cli("setup", ["skills"])
        self.assertIn(code, (0, None), (out, err))
        for name in SKILLS:
            self.assert_installed(name)


class BundledSkills(unittest.TestCase):
    """The skills roost ships in roost/skills/<name>/SKILL.md: their frontmatter, and the roost commands and
    files they rely on. About what they say, not their wording."""

    def skill(self, name):
        path = BUNDLED / name / "SKILL.md"
        self.assertTrue(path.is_file(), f"no {path}")
        return path.read_text()

    def code(self, text):
        """The skill's code: fenced blocks and `inline` spans, where it names the commands it runs."""
        fenced = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
        inline = re.findall(r"`([^`\n]+)`", re.sub(r"```.*?```", "", text, flags=re.S))
        return "\n".join(fenced + inline)

    def commands(self, text):
        return set(re.findall(r"(?<![\w./~-])roost ([a-z][\w-]*)", self.code(text)))

    def test_each_skill_has_its_name_and_a_description(self):
        for name in SKILLS:
            with self.subTest(name):
                meta = roost.frontmatter(self.skill(name))
                self.assertEqual(meta.get("name"), name)
                self.assertTrue(str(meta.get("description") or "").strip())

    def test_every_roost_command_a_skill_names_exists(self):
        for name in SKILLS:
            with self.subTest(name):
                named = self.commands(self.skill(name))
                self.assertTrue(named, f"{name} names no roost command")
                self.assertEqual(sorted(c for c in named if c not in roost.COMMANDS), [])

    def test_the_pickup_skill_runs_roost_pickup(self):
        self.assertIn("pickup", self.commands(self.skill("pickup")))

    def test_the_note_skill_runs_roost_note(self):
        self.assertIn("note", self.commands(self.skill("note")))

    def test_the_wrap_up_skill_updates_the_handoff_decisions_and_log_and_releases_claims(self):
        text = self.skill("wrap-up")
        self.assertIn("HANDOFF.md", text)
        self.assertIn("decisions.md", text)
        self.assertRegex(text, r"(?i)\blog\b")
        self.assertIn("roost task release --mine", self.code(text))

    def test_the_wrap_up_skill_applies_agents_md_decisions_and_knowledge_changes_only_after_approval(self):
        lines = self.skill("wrap-up").splitlines()
        windows = ["\n".join(lines[i:i + 8]) for i in range(len(lines))]
        self.assertTrue([w for w in windows if "AGENTS.md" in w and re.search(r"(?i)decision", w)
                         and re.search(r"(?i)knowledge", w) and re.search(r"(?i)\bdiff\b", w)
                         and re.search(r"(?i)approv", w)],
                        "wrap-up never says AGENTS.md, decision and knowledge changes are shown as a diff and "
                        "applied only after approval")
