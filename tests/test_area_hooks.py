from support import *  # noqa: F401,F403 (the shared namespace, helpers, and fixtures)
from support import own_tests  # noqa: F401
import subprocess
from datetime import date

load_tests = own_tests(__name__)

CHECKOUT_BIN = Path(__file__).resolve().parent.parent / "bin"   # holds the roost launcher the git hooks call
FALLBACK_AUTHOR = "Agent Roost <roost@localhost>"
GIT_IDENTITY = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "EMAIL")
SESSION_VARS = ("ROOST_SESSION", "CLAUDE_CODE_SESSION_ID")
TEST_IDENTITY = ("-c", "user.name=Roost Test", "-c", "user.email=test@example.invalid")
SESSION_ID = "0123abcd-ef45-6789-abcd-ef0123456789"
TEST_USER = "roost-tester"   # USER in the test env: roost log's <who> with no session and no log_name
LOG_SEED = "# Log 2026-12\n\n2026-12-01 09:00 | pat | Ordered toner\n2026-12-02 10:30 | pat | Swapped the fuser\n"
DECISIONS_SEED = ("# Decisions\n\n## 2026-12-01 Lease the printers\n\nStatus: accepted\n\n"
                  "Leasing costs less than buying over three years.\n")


class AreaHooks(unittest.TestCase):
    """Area repos guard their append-only files (decisions.md, log/*.md) with a pre-commit check, agents'
    edits are committed with Agent and Session trailers, roost log appends to the month's log, and
    roost setup hooks registers the commit hook with Claude and Vibe. Everything runs under a temp HOME,
    with this checkout's bin/ first on PATH so every git hook runs this roost."""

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
        self.saved_cwd = os.getcwd()
        self.started = date.today()
        os.environ.update(HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / ".config"), GIT_CONFIG_NOSYSTEM="1",
                          USER=TEST_USER,
                          PATH=f"{CHECKOUT_BIN}{os.pathsep}{os.environ.get('PATH', '')}")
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

    def run_git(self, folder, *args, check=True):
        r = subprocess.run(["git", "-C", str(folder), *args], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if check:
            self.assertEqual(r.returncode, 0, (args, r.stdout, r.stderr))
        return r

    def git(self, folder, *args):
        return self.run_git(folder, *args).stdout

    def commits(self, folder):
        return int(self.git(folder, "rev-list", "--count", "HEAD").strip())

    def head(self, folder):
        return self.git(folder, "rev-parse", "HEAD").strip()

    def trailers(self, folder):
        return sorted(l for l in self.git(folder, "log", "-1", "--format=%(trailers:only,unfold)").splitlines() if l.strip())

    def changed(self, folder):
        """Paths git sees as changed or untracked in the working tree."""
        return [l[3:] for l in self.git(folder, "status", "--porcelain", "--untracked-files=all").splitlines()]

    def seed(self, repo, files):
        """Write files and commit them, skipping hooks, so a test starts from that history."""
        for rel, text in files.items():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(text)
        self.git(repo, "add", "-A")
        self.git(repo, *TEST_IDENTITY, "commit", "-q", "--no-verify", "-m", "seed")

    def plain_repo(self, files):
        repo = Path(tempfile.mkdtemp(dir=self.home))   # a fresh one each call, so subtests don't share
        self.git(repo, "init", "-q")
        self.seed(repo, files)
        return repo

    def area(self, name="ops"):
        """An area with a December log and a decision already committed."""
        folder = self.areas.new_area(name, today=date(2026, 12, 1))
        self.seed(folder, {"log/2026-12.md": LOG_SEED, "decisions.md": DECISIONS_SEED})
        return folder

    def write(self, repo, rel, text):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)

    def append(self, repo, rel, text):
        with open(repo / rel, "a") as fh:
            fh.write(text)

    def stage(self, repo, *rels):
        self.git(repo, "add", "-A", "--", *(rels or ["."]))

    def violations(self, repo):
        got = self.areas.append_only_violations(repo)
        self.assertIsInstance(got, list)
        for v in got:
            self.assertIsInstance(v, str)
        return got

    def assert_names(self, violations, rel):
        self.assertTrue(any(rel in v for v in violations), (rel, violations))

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

    # append_only_violations: what passes

    def test_appending_to_append_only_files_is_fine(self):
        repo = self.plain_repo({"log/2026-12.md": LOG_SEED, "decisions.md": DECISIONS_SEED,
                                "projects/x/log/2026-12.md": LOG_SEED, "projects/x/decisions.md": DECISIONS_SEED})
        for rel in ("log/2026-12.md", "projects/x/log/2026-12.md"):
            self.append(repo, rel, "2026-12-03 11:00 | pat | Tested every floor\n")
        for rel in ("decisions.md", "projects/x/decisions.md"):
            self.append(repo, rel, "\n## 2026-12-03 Keep a spare fuser\n\nStatus: accepted\n")
        self.write(repo, "log/2027-01.md", "# Log 2027-01\n\n2027-01-02 09:00 | pat | New month\n")
        self.stage(repo)
        self.assertEqual(self.violations(repo), [])

    def test_other_files_may_change_or_go_freely(self):
        repo = self.plain_repo({"HANDOFF.md": "# Handoff\n\nOld state.\n", "TASKS.md": "# Tasks\n\n- [ ] one\n",
                                "AGENTS.md": "# ops\n\nRules.\n", "knowledge/printers.md": "Model A.\n",
                                "catalog/2026-12.md": "line one\n", "old-decisions.md": "kept\n",
                                "log/.gitkeep": "", "logs/2026-12.md": "plural folder\n"})
        self.write(repo, "HANDOFF.md", "# Handoff\n\nNew state.\n")
        self.write(repo, "TASKS.md", "# Tasks\n\n- [x] one\n")
        self.write(repo, "AGENTS.md", "# ops\n\nNew rules.\n")
        self.write(repo, "knowledge/printers.md", "Model B.\n")
        self.write(repo, "catalog/2026-12.md", "line changed\n")
        self.write(repo, "logs/2026-12.md", "changed\n")
        (repo / "old-decisions.md").unlink()
        self.stage(repo)
        self.assertEqual(self.violations(repo), [])

    def test_only_staged_changes_count(self):
        repo = self.plain_repo({"log/2026-12.md": LOG_SEED, "decisions.md": DECISIONS_SEED})
        self.write(repo, "log/2026-12.md", LOG_SEED.replace("Ordered toner", "Ordered paper"))
        (repo / "decisions.md").unlink()
        self.assertEqual(self.violations(repo), [])

    # append_only_violations: what is refused

    def test_changing_or_deleting_a_past_log_line_is_a_violation_naming_the_file(self):
        for rel in ("log/2026-12.md", "projects/printers/log/2026-12.md", "knowledge/old/log/2026-11.md"):
            for how, text in [("changed", LOG_SEED.replace("Ordered toner", "Ordered paper")),
                              ("deleted", LOG_SEED.replace("2026-12-01 09:00 | pat | Ordered toner\n", ""))]:
                with self.subTest(rel=rel, how=how):
                    repo = self.plain_repo({rel: LOG_SEED})
                    self.write(repo, rel, text + "2026-12-03 11:00 | pat | An append alongside\n")
                    self.stage(repo)
                    self.assert_names(self.violations(repo), rel)

    def test_changing_or_deleting_a_decision_line_is_a_violation_naming_the_file(self):
        for rel in ("decisions.md", "projects/printers/decisions.md"):
            for how, text in [("changed", DECISIONS_SEED.replace("costs less", "costs more")),
                              ("deleted", DECISIONS_SEED.replace("Leasing costs less than buying over three years.\n", ""))]:
                with self.subTest(rel=rel, how=how):
                    repo = self.plain_repo({rel: DECISIONS_SEED})
                    self.write(repo, rel, text)
                    self.stage(repo)
                    self.assert_names(self.violations(repo), rel)

    def test_deleting_an_append_only_file_is_a_violation_naming_it(self):
        for rel, text in [("log/2026-12.md", LOG_SEED), ("decisions.md", DECISIONS_SEED),
                          ("projects/printers/log/2026-12.md", LOG_SEED)]:
            with self.subTest(rel=rel):
                repo = self.plain_repo({rel: text, "HANDOFF.md": "# Handoff\n"})
                (repo / rel).unlink()
                self.stage(repo)
                self.assert_names(self.violations(repo), rel)

    def test_every_violated_file_is_named(self):
        repo = self.plain_repo({"log/2026-12.md": LOG_SEED, "projects/x/decisions.md": DECISIONS_SEED})
        self.write(repo, "log/2026-12.md", LOG_SEED.replace("Ordered toner", "Ordered paper"))
        self.write(repo, "projects/x/decisions.md", DECISIONS_SEED.replace("costs less", "costs more"))
        self.stage(repo)
        got = self.violations(repo)
        self.assert_names(got, "log/2026-12.md")
        self.assert_names(got, "projects/x/decisions.md")

    def test_inserting_a_new_decision_at_the_top_is_fine(self):
        repo = self.plain_repo({"decisions.md": DECISIONS_SEED, "projects/x/decisions.md": DECISIONS_SEED})
        newest = "## 2026-12-20 Keep a spare fuser\n\nStatus: accepted\n\nFusers fail without warning.\n\n"
        for rel in ("decisions.md", "projects/x/decisions.md"):
            self.write(repo, rel, DECISIONS_SEED.replace("## 2026-12-01", newest + "## 2026-12-01"))
        self.stage(repo)
        self.assertEqual(self.violations(repo), [])

    # bypasses: lines that look like diff headers, binary attributes, non-ASCII paths

    def test_past_lines_starting_with_dashes_are_still_guarded(self):
        dashed = LOG_SEED + "-- note from the vendor\n--- divider\n+++ plus line\n"
        decisions = DECISIONS_SEED + "\n-- aside on leasing\n--- divider\n"
        cases = [("log/2026-12.md", dashed, "removed '-- ' line", dashed.replace("-- note from the vendor\n", "")),
                 ("log/2026-12.md", dashed, "edited '--- ' line", dashed.replace("--- divider", "--- moved")),
                 ("log/2026-12.md", dashed, "removed '+++ ' line", dashed.replace("+++ plus line\n", "")),
                 ("decisions.md", decisions, "removed '-- ' line", decisions.replace("-- aside on leasing\n", "")),
                 ("decisions.md", decisions, "edited '--- ' line", decisions.replace("--- divider", "+++ divider")),
                 ("projects/x/log/2026-12.md", dashed, "removed '--- ' line", dashed.replace("--- divider\n", ""))]
        for rel, seed, why, text in cases:
            with self.subTest(rel=rel, why=why):
                repo = self.plain_repo({rel: seed})
                self.write(repo, rel, text)
                self.stage(repo)
                self.assert_names(self.violations(repo), rel)

    def test_gitattributes_marking_logs_binary_does_not_hide_a_removed_line(self):
        for attributes in ("log/*.md binary\n", "*.md -diff\n", "* binary\n", "decisions.md binary\n"):
            for staged_with_it in (False, True):
                for rel, seed in [("log/2026-12.md", LOG_SEED), ("decisions.md", DECISIONS_SEED)]:
                    with self.subTest(attributes=attributes, staged_with_it=staged_with_it, rel=rel):
                        files = {rel: seed}
                        if not staged_with_it:
                            files[".gitattributes"] = attributes
                        repo = self.plain_repo(files)
                        if staged_with_it:
                            self.write(repo, ".gitattributes", attributes)
                        self.write(repo, rel, seed.replace("Ordered toner", "Ordered paper").replace("costs less", "costs more"))
                        self.stage(repo)
                        self.assert_names(self.violations(repo), rel)

    def test_non_ascii_log_names_are_checked_and_named(self):
        for rel in ("log/café.md", "projects/x/log/ünï.md", "knowledge/日誌/log/2026-12.md"):
            with self.subTest(rel=rel):
                repo = self.plain_repo({rel: LOG_SEED})
                self.write(repo, rel, LOG_SEED.replace("Ordered toner", "Ordered paper"))
                self.stage(repo)
                self.assert_names(self.violations(repo), rel)

    def test_non_ascii_log_names_may_still_be_appended_to(self):
        repo = self.plain_repo({"log/café.md": LOG_SEED})
        self.append(repo, "log/café.md", "2026-12-03 11:00 | pat | Appended\n")
        self.stage(repo)
        self.assertEqual(self.violations(repo), [])

    # bytes, not decoded text

    def raw_git(self, repo, *args, input=b""):
        r = subprocess.run(["git", "-C", str(repo), *args], input=input, capture_output=True)
        self.assertEqual(r.returncode, 0, (args, r.stderr))
        return r.stdout

    def test_editing_a_past_line_with_invalid_utf8_is_a_violation(self):
        seed = b"# Log 2026-12\n\n2026-12-01 09:00 | pat | \xff old\n2026-12-02 10:30 | pat | kept\n"
        for rel in ("log/2026-12.md", "decisions.md"):
            with self.subTest(rel=rel):
                repo = self.plain_repo({"HANDOFF.md": "# Handoff\n"})
                (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                (repo / rel).write_bytes(seed)
                self.git(repo, "add", "-A")
                self.git(repo, *TEST_IDENTITY, "commit", "-q", "--no-verify", "-m", "binary-ish seed")
                (repo / rel).write_bytes(seed.replace(b"\xff old", b"\xfe old"))
                self.stage(repo)
                self.assert_names(self.violations(repo), rel)

    def test_only_newline_ends_a_line_when_comparing(self):
        # Each old line holds a character str.splitlines() treats as a line break. Rearranging or splitting
        # it keeps the same pieces but removes the original line, so it must be caught.
        for sep in ("\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029", "\r"):
            old = f"2026-12-01 09:00 | pat | paid{sep}2026-12-01 09:05 | pat | refunded"
            for how, new in [("reordered", f"2026-12-01 09:05 | pat | refunded{sep}2026-12-01 09:00 | pat | paid"),
                             ("split onto two lines", "2026-12-01 09:00 | pat | paid\n2026-12-01 09:05 | pat | refunded")]:
                for rel in ("log/2026-12.md", "decisions.md"):
                    with self.subTest(sep=repr(sep), how=how, rel=rel):
                        seed = f"# Log 2026-12\n\n{old}\nkept\n".encode()
                        repo = self.plain_repo({"HANDOFF.md": "# Handoff\n"})
                        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                        (repo / rel).write_bytes(seed)
                        self.git(repo, "add", "-A")
                        self.git(repo, *TEST_IDENTITY, "commit", "-q", "--no-verify", "-m", "seed")
                        (repo / rel).write_bytes(seed.replace(old.encode(), new.encode()))
                        self.stage(repo)
                        self.assert_names(self.violations(repo), rel)

    def test_a_staged_append_only_file_with_a_non_utf8_path_never_passes_silently(self):
        # Built in the index directly, so no filesystem has to accept the name.
        repo = self.plain_repo({"HANDOFF.md": "# Handoff\n"})
        path = b"log/\xff.md"
        old = self.raw_git(repo, "hash-object", "-w", "--stdin", input=LOG_SEED.encode()).strip()
        self.raw_git(repo, "update-index", "--index-info", input=b"100644 " + old + b"\t" + path + b"\n")
        self.git(repo, *TEST_IDENTITY, "commit", "-q", "--no-verify", "-m", "odd name")
        new = self.raw_git(repo, "hash-object", "-w", "--stdin",
                           input=LOG_SEED.replace("Ordered toner", "Ordered paper").encode()).strip()
        self.raw_git(repo, "update-index", "--index-info", input=b"100644 " + new + b"\t" + path + b"\n")
        staged = self.raw_git(repo, "diff", "--cached", "--name-only", "-z")
        self.assertEqual(staged, path + b"\0")  # the edit is staged
        try:
            got = self.areas.append_only_violations(repo)
        except ValueError:
            return
        self.assertIsInstance(got, list)
        self.assertNotEqual(got, [])

    # the two exceptions

    def test_rewriting_a_status_line_in_decisions_is_allowed(self):
        repo = self.plain_repo({"decisions.md": DECISIONS_SEED, "projects/x/decisions.md": DECISIONS_SEED})
        for rel in ("decisions.md", "projects/x/decisions.md"):
            self.write(repo, rel, DECISIONS_SEED.replace("Status: accepted", "Status: superseded by 2026-12-20")
                       + "\n## 2026-12-20 Buy the printers\n\nStatus: accepted\n")
        self.stage(repo)
        self.assertEqual(self.violations(repo), [])

    def test_the_status_exception_is_only_for_decisions(self):
        log = LOG_SEED + "Status: open\n"
        repo = self.plain_repo({"log/2026-12.md": log})
        self.write(repo, "log/2026-12.md", log.replace("Status: open", "Status: closed"))
        self.stage(repo)
        self.assert_names(self.violations(repo), "log/2026-12.md")

    def test_moving_decision_lines_to_the_archive_beside_it_is_allowed(self):
        entry = "## 2026-12-01 Lease the printers\n\nStatus: superseded\n\nLeasing costs less than buying over three years.\n"
        kept = "# Decisions\n\n## 2026-12-20 Buy the printers\n\nStatus: accepted\n\n"
        for rel, archive in [("decisions.md", "decisions-archive.md"),
                             ("projects/x/decisions.md", "projects/x/decisions-archive.md")]:
            for existing in (None, "# Decisions archive\n\n"):
                with self.subTest(rel=rel, archive_existed=existing is not None):
                    seed = {rel: kept + entry}
                    if existing is not None:
                        seed[archive] = existing
                    repo = self.plain_repo(seed)
                    self.write(repo, rel, kept)
                    self.write(repo, archive, (existing or "") + entry)
                    self.stage(repo)
                    self.assertEqual(self.violations(repo), [])

    def test_the_archive_exception_needs_the_same_lines_in_the_same_folder(self):
        entry = "## 2026-12-01 Lease the printers\n\nStatus: superseded\n\nLeasing costs less than buying over three years.\n"
        kept = "# Decisions\n\n## 2026-12-20 Buy the printers\n\nStatus: accepted\n\n"
        cases = [("archive in another folder", "projects/x/decisions-archive.md", entry),
                 ("archive file under another name", "archive.md", entry),
                 ("one line left out of the archive", "decisions-archive.md",
                  entry.replace("Leasing costs less than buying over three years.\n", "")),
                 ("line changed on the way", "decisions-archive.md", entry.replace("costs less", "costs more"))]
        for why, archive, archived in cases:
            with self.subTest(why):
                repo = self.plain_repo({"decisions.md": kept + entry, "projects/x/decisions.md": kept})
                self.write(repo, "decisions.md", kept)
                self.write(repo, archive, archived)
                self.stage(repo)
                self.assert_names(self.violations(repo), "decisions.md")

    # roost hook pre-commit

    def test_hook_pre_commit_command_passes_clean_changes_and_refuses_violations(self):
        repo = self.plain_repo({"log/2026-12.md": LOG_SEED})
        os.chdir(repo)
        self.append(repo, "log/2026-12.md", "2026-12-03 11:00 | pat | Appended\n")
        self.stage(repo)
        code, out, err = self.cli("hook", ["pre-commit"])
        self.assertIn(code, (0, None), (out, err))
        self.write(repo, "log/2026-12.md", LOG_SEED.replace("Ordered toner", "Ordered paper"))
        self.stage(repo)
        expected = self.violations(repo)
        self.assertTrue(expected)
        code, out, err = self.cli("hook", ["pre-commit"])
        self.assertEqual(code, 1, (out, err))
        for v in expected:
            self.assertIn(v, err)

    # new_area installs the pre-commit hook

    def test_new_area_installs_an_executable_pre_commit_hook(self):
        folder = self.areas.new_area("ops")
        hook = folder / ".git" / "hooks" / "pre-commit"
        self.assertTrue(hook.is_file())
        self.assertTrue(os.access(hook, os.X_OK))
        self.assertIn("roost hook pre-commit", hook.read_text())

    def test_git_refuses_a_commit_that_edits_a_past_log_line(self):
        folder = self.area()
        before = self.head(folder)
        self.write(folder, "log/2026-12.md", LOG_SEED.replace("Ordered toner", "Ordered paper"))
        r = self.run_git(folder, *TEST_IDENTITY, "commit", "-q", "-am", "rewrite history", check=False)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.head(folder), before)

    def test_git_accepts_a_commit_that_appends_to_the_log(self):
        folder = self.area()
        before = self.commits(folder)
        self.append(folder, "log/2026-12.md", "2026-12-03 11:00 | pat | Appended\n")
        r = self.run_git(folder, *TEST_IDENTITY, "commit", "-q", "-am", "append", check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.commits(folder), before + 1)

    # commit_edit

    def test_commit_edit_commits_the_file_with_agent_and_session_trailers(self):
        folder = self.area()
        before = self.commits(folder)
        self.write(folder, "HANDOFF.md", "# Handoff\n\nPrinters leased.\n")
        self.assertIs(self.areas.commit_edit(str(folder / "HANDOFF.md"), "claude", "claude:0123abcd"), True)
        self.assertEqual(self.commits(folder), before + 1)
        self.assertEqual(self.git(folder, "log", "-1", "--format=%s").strip(), "claude: HANDOFF.md")
        self.assertEqual(self.trailers(folder), ["Agent: claude", "Session: claude:0123abcd"])
        self.assertEqual(self.git(folder, "log", "-1", "--format=%an <%ae>").strip(), FALLBACK_AUTHOR)
        self.assertEqual(self.git(folder, "show", "--format=", "--name-only", "HEAD").split(), ["HANDOFF.md"])
        self.assertEqual(self.changed(folder), [])

    def test_commit_edit_commits_only_the_one_file(self):
        folder = self.area()
        self.write(folder, "HANDOFF.md", "# Handoff\n\nMine.\n")
        self.write(folder, "TASKS.md", "# Tasks\n\n- [ ] someone else's\n")
        self.write(folder, "inbox.md", "# Inbox\n\nstaged by hand\n")
        self.git(folder, "add", "inbox.md")
        self.assertIs(self.areas.commit_edit(str(folder / "HANDOFF.md"), "vibe", "s1"), True)
        self.assertEqual(self.git(folder, "show", "--format=", "--name-only", "HEAD").split(), ["HANDOFF.md"])
        self.assertEqual(sorted(self.changed(folder)), ["TASKS.md", "inbox.md"])

    def test_commit_edit_names_a_project_file_or_new_file_relative_to_the_area(self):
        folder = self.area()
        self.areas.new_project("ops", "printers", "Replace the printers.", "All floors print.")
        self.write(folder, "projects/printers/HANDOFF.md", "# Handoff\n\nHalf done.\n")
        self.assertIs(self.areas.commit_edit(str(folder / "projects/printers/HANDOFF.md"), "claude", "s1"), True)
        self.assertEqual(self.git(folder, "log", "-1", "--format=%s").strip(), "claude: projects/printers/HANDOFF.md")
        self.write(folder, "knowledge/toner.md", "Model 12A.\n")
        self.assertIs(self.areas.commit_edit(str(folder / "knowledge/toner.md"), "vibe", "s2"), True)
        self.assertEqual(self.git(folder, "log", "-1", "--format=%s").strip(), "vibe: knowledge/toner.md")
        self.assertEqual(self.trailers(folder), ["Agent: vibe", "Session: s2"])

    def test_commit_edit_outside_an_area_or_with_nothing_to_commit_returns_false(self):
        folder = self.area()
        before = self.commits(folder)
        elsewhere = self.home / "code" / "notes.md"
        self.write(self.home, "code/notes.md", "not in an area\n")
        self.assertIs(self.areas.commit_edit(str(elsewhere), "claude", "s1"), False)
        self.assertIs(self.areas.commit_edit(str(folder / "HANDOFF.md"), "claude", "s1"), False)  # unchanged
        self.assertEqual(self.commits(folder), before)

    def test_commit_edit_refused_by_the_check_raises_and_commits_nothing(self):
        folder = self.area()
        before = self.head(folder)
        changed = LOG_SEED.replace("Ordered toner", "Ordered paper")
        self.write(folder, "log/2026-12.md", changed)
        with self.assertRaises(ValueError) as caught:
            self.areas.commit_edit(str(folder / "log/2026-12.md"), "claude", "s1")
        self.assertEqual(self.head(folder), before)
        self.assertEqual((folder / "log/2026-12.md").read_text(), changed)
        self.stage(folder, "log/2026-12.md")
        expected = self.violations(folder)
        self.assertTrue(expected)
        for v in expected:
            self.assertIn(v, str(caught.exception))

    def test_commit_edit_refuses_an_edit_to_a_non_ascii_log(self):
        folder = self.areas.new_area("ops", today=date(2026, 12, 1))
        self.areas.new_project("ops", "printers", "Replace the printers.", "All floors print.")
        for rel in ("log/café.md", "projects/printers/log/ünï.md"):
            with self.subTest(rel=rel):
                self.seed(folder, {rel: LOG_SEED})
                before = self.head(folder)
                changed = LOG_SEED.replace("Ordered toner", "Ordered paper")
                self.write(folder, rel, changed)
                with self.assertRaises(ValueError) as caught:
                    self.areas.commit_edit(str(folder / rel), "claude", "s1")
                self.assertIn(rel, str(caught.exception))
                self.assertEqual(self.head(folder), before)
                self.assertEqual((folder / rel).read_text(), changed)
                self.git(folder, "checkout", "--", rel)

    # roost hook commit <agent>

    def hook_input(self, path, key="file_path", tool="Edit"):
        return json.dumps({"session_id": SESSION_ID, "tool_name": tool, "tool_input": {key: str(path)}})

    def test_hook_commit_commits_a_claude_edit(self):
        folder = self.area()
        self.write(folder, "HANDOFF.md", "# Handoff\n\nFrom Claude.\n")
        self.ok(self.cli("hook", ["commit", "claude"], stdin=self.hook_input(folder / "HANDOFF.md")))
        self.assertEqual(self.git(folder, "log", "-1", "--format=%s").strip(), "claude: HANDOFF.md")
        self.assertEqual(self.trailers(folder), ["Agent: claude", "Session: claude:0123abcd"])

    def test_hook_commit_session_is_roost_session_when_set(self):
        folder = self.area()
        os.environ["ROOST_SESSION"] = "ops-printers-1"
        self.write(folder, "HANDOFF.md", "# Handoff\n\nFrom a roost Session.\n")
        self.ok(self.cli("hook", ["commit", "claude"], stdin=self.hook_input(folder / "HANDOFF.md")))
        self.assertEqual(self.trailers(folder), ["Agent: claude", "Session: ops-printers-1"])

    def test_hook_commit_reads_vibes_path_key(self):
        folder = self.area()
        self.write(folder, "knowledge/toner.md", "Model 12A.\n")
        self.ok(self.cli("hook", ["commit", "vibe"],
                         stdin=self.hook_input(folder / "knowledge/toner.md", key="path", tool="write_file")))
        self.assertEqual(self.git(folder, "log", "-1", "--format=%s").strip(), "vibe: knowledge/toner.md")
        self.assertEqual(self.trailers(folder), ["Agent: vibe", "Session: vibe:0123abcd"])

    def test_hook_commit_with_nothing_to_commit_exits_zero(self):
        folder = self.area()
        self.write(folder, "HANDOFF.md", "# Handoff\n\nUncommitted.\n")
        self.write(self.home, "code/notes.md", "elsewhere\n")
        before = self.commits(folder)
        for why, stdin in [("invalid JSON", "{not json"), ("empty input", ""),
                           ("no tool_input", json.dumps({"session_id": SESSION_ID, "tool_name": "Edit"})),
                           ("no path", json.dumps({"session_id": SESSION_ID, "tool_name": "Edit", "tool_input": {}})),
                           ("outside any area", self.hook_input(self.home / "code/notes.md"))]:
            with self.subTest(why):
                self.ok(self.cli("hook", ["commit", "claude"], stdin=stdin))
                self.assertEqual(self.commits(folder), before)

    def test_hook_commit_refused_exits_two_with_the_reason(self):
        folder = self.area()
        before = self.head(folder)
        self.write(folder, "log/2026-12.md", LOG_SEED.replace("Ordered toner", "Ordered paper"))
        code, out, err = self.cli("hook", ["commit", "claude"], stdin=self.hook_input(folder / "log/2026-12.md"))
        self.assertEqual(code, 2, (out, err))
        self.assertIn("log/2026-12.md", err)
        self.assertEqual(self.head(folder), before)

    # append_log

    def test_append_log_creates_the_months_file_with_its_heading(self):
        folder = self.areas.new_area("ops")
        path = self.areas.append_log(folder, "Ordered toner", [], "pat", now=datetime(2026, 12, 23, 14, 5))
        self.assertEqual(Path(path), folder / "log" / "2026-12.md")
        self.assertEqual(Path(path).read_text(), "# Log 2026-12\n\n2026-12-23 14:05 | pat | Ordered toner\n")

    def test_append_log_appends_with_refs_joined(self):
        folder = self.area()
        self.areas.append_log(folder, "Swapped the drum", ["TASK-12", "https://example.com/t/1"], "claude:0123abcd",
                              now=datetime(2026, 12, 23, 9, 7))
        self.assertEqual((folder / "log/2026-12.md").read_text(),
                         LOG_SEED + "2026-12-23 09:07 | claude:0123abcd | Swapped the drum | TASK-12, https://example.com/t/1\n")

    def test_append_log_does_not_commit(self):
        folder = self.area()
        before = self.head(folder)
        path = self.areas.append_log(folder, "Not committed yet", [], "pat", now=datetime(2026, 12, 23, 9, 7))
        self.assertEqual(self.head(folder), before)
        self.assertEqual(self.changed(folder), [str(Path(path).relative_to(folder))])

    def test_append_log_uses_the_month_of_now(self):
        folder = self.area()
        path = self.areas.append_log(folder, "Late entry", [], "pat", now=datetime(2026, 11, 30, 23, 59))
        self.assertEqual(Path(path), folder / "log" / "2026-11.md")
        self.assertEqual(Path(path).read_text(), "# Log 2026-11\n\n2026-11-30 23:59 | pat | Late entry\n")
        self.assertEqual((folder / "log/2026-12.md").read_text(), LOG_SEED)

    def test_append_log_refuses_a_ref_or_who_that_would_break_the_line(self):
        folder = self.area()
        bad = ["two\nlines", "carriage\rreturn", "escape\x1b[31m", "tab\there", "bell\x07", "a | b", "nul\x00"]
        for value in bad:
            for field in ("ref", "who"):
                with self.subTest(field=field, value=value):
                    before = self.tree()
                    refs, who = ([value], "pat") if field == "ref" else (["TASK-1"], value)
                    with self.assertRaises(ValueError):
                        self.areas.append_log(folder, "Fine text", refs, who, now=datetime(2026, 12, 23, 9, 7))
                    self.assertEqual(self.tree(), before)

    def test_append_log_refuses_unicode_line_separators_in_text_ref_or_who(self):
        folder = self.area()
        for ch in ("\u2028", "\u2029", "\x85"):
            for field in ("text", "ref", "who"):
                with self.subTest(field=field, ch=repr(ch)):
                    value = f"before{ch}after"
                    text = value if field == "text" else "Fine text"
                    refs = [value] if field == "ref" else ["TASK-1"]
                    who = value if field == "who" else "pat"
                    before = self.tree()
                    with self.assertRaises(ValueError):
                        self.areas.append_log(folder, text, refs, who, now=datetime(2026, 12, 23, 9, 7))
                    self.assertEqual(self.tree(), before)

    def test_append_log_accepts_ordinary_refs_and_who(self):
        folder = self.area()
        self.areas.append_log(folder, "Fine", ["https://example.com/a|b", "TASK-1"], "Pat Example",
                              now=datetime(2026, 12, 23, 9, 7))
        self.assertEqual((folder / "log/2026-12.md").read_text().splitlines()[-1],
                         "2026-12-23 09:07 | Pat Example | Fine | https://example.com/a|b, TASK-1")

    # roost log

    def last_log_line(self, folder):
        month = datetime.now().strftime("%Y-%m")
        path = Path(folder) / "log" / f"{month}.md"
        self.assertTrue(path.is_file(), path)
        text = path.read_text()
        self.assertTrue(text.startswith(f"# Log {month}\n\n"), text)
        return text.splitlines()[-1]

    def assert_line(self, line, who, text, refs=None):
        stamp, rest = line[:16], line[16:]
        self.assertRegex(stamp, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
        self.assertIn(stamp[:10], {self.started.isoformat(), date.today().isoformat()})
        expected = f" | {who} | {text}" + (f" | {', '.join(refs)}" if refs else "")
        self.assertEqual(rest, expected)

    def test_log_command_appends_to_the_given_area_and_commits(self):
        folder = self.areas.new_area("ops")
        before = self.commits(folder)
        self.ok(self.cli("log", ["Ordered toner", "--in", "ops"]))
        self.assert_line(self.last_log_line(folder), TEST_USER, "Ordered toner")
        self.assertEqual(self.commits(folder), before + 1)
        self.assertEqual(self.changed(folder), [])
        month = datetime.now().strftime("%Y-%m")
        self.assertIn(f"log/{month}.md", self.git(folder, "show", "--format=", "--name-only", "HEAD").split())

    def test_log_command_joins_refs(self):
        folder = self.areas.new_area("ops")
        self.ok(self.cli("log", ["Swapped the drum", "--ref", "TASK-12", "--ref", "PR-3", "--in", "ops"]))
        self.assert_line(self.last_log_line(folder), TEST_USER, "Swapped the drum", ["TASK-12", "PR-3"])

    def test_log_command_targets_a_project_with_in(self):
        area = self.areas.new_area("ops")
        project = self.areas.new_project("ops", "printers", "Replace the printers.", "All floors print.")
        before = self.commits(area)
        self.ok(self.cli("log", ["Leased six printers", "--in", "ops/printers"]))
        self.assert_line(self.last_log_line(project), TEST_USER, "Leased six printers")
        self.assertEqual(self.commits(area), before + 1)
        self.assertEqual(self.changed(area), [])

    def test_log_command_targets_the_folder_holding_the_current_directory(self):
        area = self.areas.new_area("ops")
        project = self.areas.new_project("ops", "printers", "Replace the printers.", "All floors print.")
        before = self.commits(area)
        os.chdir(area / "knowledge")
        self.ok(self.cli("log", ["From the area"]))
        self.assert_line(self.last_log_line(area), TEST_USER, "From the area")
        os.chdir(project / "log")
        self.ok(self.cli("log", ["From the project"]))
        self.assert_line(self.last_log_line(project), TEST_USER, "From the project")
        self.assertNotIn("From the project", self.last_log_line(area))
        self.assertEqual(self.commits(area), before + 2)
        self.assertEqual(self.changed(area), [])

    def test_log_command_elsewhere_goes_to_general_creating_it(self):
        (self.home / "code").mkdir()
        os.chdir(self.home / "code")
        self.ok(self.cli("log", ["A stray thought"]))
        general = self.root() / "general"
        self.assertEqual(roost.frontmatter((general / "AGENTS.md").read_text()).get("kind"), "area")
        self.assert_line(self.last_log_line(general), TEST_USER, "A stray thought")
        self.assertEqual(self.changed(general), [])

    def test_log_command_who_comes_from_the_session(self):
        folder = self.areas.new_area("ops")
        os.environ["CLAUDE_CODE_SESSION_ID"] = SESSION_ID
        self.ok(self.cli("log", ["From Claude", "--in", "ops"]))
        self.assert_line(self.last_log_line(folder), "claude:0123abcd", "From Claude")
        self.assertEqual(self.trailers(folder), ["Agent: claude", "Session: claude:0123abcd"])
        os.environ["ROOST_SESSION"] = "vibe:9f8e7d6c"
        self.ok(self.cli("log", ["From a roost Session", "--in", "ops"]))
        self.assert_line(self.last_log_line(folder), "vibe:9f8e7d6c", "From a roost Session")
        self.assertEqual(self.trailers(folder), ["Agent: vibe", "Session: vibe:9f8e7d6c"])
        os.environ["ROOST_SESSION"] = "ops-printers-1"
        self.ok(self.cli("log", ["From a plain-named Session", "--in", "ops"]))
        self.assert_line(self.last_log_line(folder), "ops-printers-1", "From a plain-named Session")
        self.assertEqual(self.trailers(folder), ["Agent: ops-printers-1", "Session: ops-printers-1"])

    def test_log_command_who_without_a_session_is_log_name_then_user_then_me(self):
        folder = self.areas.new_area("ops")
        roost.CONFIG.write_text(json.dumps({"log_name": "Pat Example", "default_agent": "claude"}))
        self.ok(self.cli("log", ["Named in config", "--in", "ops"]))
        self.assert_line(self.last_log_line(folder), "Pat Example", "Named in config")
        self.assertEqual(self.trailers(folder), ["Agent: Pat Example", "Session: Pat Example"])
        roost.CONFIG.write_text(json.dumps({"default_agent": "claude"}))
        self.ok(self.cli("log", ["Named by USER", "--in", "ops"]))
        self.assert_line(self.last_log_line(folder), TEST_USER, "Named by USER")
        self.assertEqual(self.trailers(folder), [f"Agent: {TEST_USER}", f"Session: {TEST_USER}"])
        del os.environ["USER"]
        self.ok(self.cli("log", ["Nobody named", "--in", "ops"]))
        self.assert_line(self.last_log_line(folder), "me", "Nobody named")
        self.assertEqual(self.trailers(folder), ["Agent: me", "Session: me"])

    def test_log_command_refuses_an_unknown_target_or_a_newline(self):
        self.areas.new_area("ops")
        for why, argv in [("unknown area", ["Lost", "--in", "nope"]),
                          ("unknown project", ["Lost", "--in", "ops/nope"]),
                          ("newline in text", ["Two\nlines", "--in", "ops"])]:
            with self.subTest(why):
                before = self.tree()
                head = self.head(self.root() / "ops")
                code, out, err = self.cli("log", argv)
                self.assertEqual(code, 1, (out, err))
                self.assertTrue(err.strip())
                self.assertEqual(self.tree(), before)
                self.assertEqual(self.head(self.root() / "ops"), head)

    def test_log_command_refuses_a_bad_ref_or_who_and_writes_nothing(self):
        folder = self.areas.new_area("ops")
        cases = [("ref with newline", ["--ref", "a\nb"], {}),
                 ("ref with carriage return", ["--ref", "a\rb"], {}),
                 ("ref with escape", ["--ref", "a\x1b[2Jb"], {}),
                 ("ref with separator", ["--ref", "a | b"], {}),
                 ("ROOST_SESSION with newline", [], {"ROOST_SESSION": "ops-1\n2026-01-01 00:00 | forged | entry"}),
                 ("ROOST_SESSION with separator", [], {"ROOST_SESSION": "ops-1 | forged"}),
                 ("ROOST_SESSION with escape", [], {"ROOST_SESSION": "ops\x1b[31m"}),
                 ("USER with separator", [], {"USER": "pat | forged"}),
                 ("log_name with newline", [], {"log_name": "Pat\nExample"})]
        for why, extra, env in cases:
            with self.subTest(why):
                saved = dict(os.environ)
                if "log_name" in env:
                    roost.CONFIG.write_text(json.dumps({"log_name": env["log_name"]}))
                else:
                    os.environ.update(env)
                try:
                    before, head = self.tree(), self.head(folder)
                    code, out, err = self.cli("log", ["Fine text", "--in", "ops", *extra])
                    self.assertEqual(code, 1, (out, err))
                    self.assertTrue(err.strip())
                    self.assertEqual(self.tree(), before)
                    self.assertEqual(self.head(folder), head)
                finally:
                    os.environ.clear()
                    os.environ.update(saved)
                    roost.CONFIG.unlink(missing_ok=True)

    def test_log_command_refuses_unicode_line_separators_and_writes_nothing(self):
        folder = self.areas.new_area("ops")
        for ch in ("\u2028", "\u2029", "\x85"):
            cases = [("text", [f"one{ch}two", "--in", "ops"], {}),
                     ("ref", ["Fine text", "--in", "ops", "--ref", f"a{ch}b"], {}),
                     ("ROOST_SESSION", ["Fine text", "--in", "ops"], {"ROOST_SESSION": f"ops-1{ch}forged"})]
            for why, argv, env in cases:
                with self.subTest(why, ch=repr(ch)):
                    saved = dict(os.environ)
                    os.environ.update(env)
                    try:
                        before, head = self.tree(), self.head(folder)
                        code, out, err = self.cli("log", argv)
                        self.assertEqual(code, 1, (out, err))
                        self.assertTrue(err.strip())
                        self.assertEqual(self.tree(), before)
                        self.assertEqual(self.head(folder), head)
                    finally:
                        os.environ.clear()
                        os.environ.update(saved)

    # roost setup hooks

    def script(self):
        return self.home / ".agents" / "hooks" / "roost-commit"

    def claude_settings(self):
        return self.home / ".claude" / "settings.json"

    def vibe_hooks(self):
        return self.home / ".vibe" / "hooks.toml"

    def claude_entry(self):
        return {"matcher": "Edit|Write|MultiEdit",
                "hooks": [{"type": "command", "command": f"{self.home}/.agents/hooks/roost-commit claude"}]}

    def assert_vibe_block(self, text):
        for key, value in [("name", "roost-commit"), ("type", "post_tool"), ("match", "re:edit|write_file"),
                           ("command", f"{self.home}/.agents/hooks/roost-commit vibe")]:
            self.assertRegex(text, rf"(?m)^\s*{key}\s*=\s*[\"']{re.escape(value)}[\"']\s*$", key)
        self.assertEqual(len(re.findall(r"(?m)^\s*name\s*=\s*[\"']roost-commit[\"']\s*$", text)), 1, text)

    def test_setup_hooks_writes_an_executable_script_that_commits_an_edit(self):
        self.ok(self.cli("setup", ["hooks"]))
        self.assertTrue(os.access(self.script(), os.X_OK))
        folder = self.area()
        self.write(folder, "HANDOFF.md", "# Handoff\n\nVia the script.\n")
        r = subprocess.run([str(self.script()), "claude"], input=self.hook_input(folder / "HANDOFF.md"),
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git(folder, "log", "-1", "--format=%s").strip(), "claude: HANDOFF.md")
        self.assertEqual(self.trailers(folder), ["Agent: claude", "Session: claude:0123abcd"])

    def test_setup_hooks_creates_claude_settings(self):
        self.ok(self.cli("setup", ["hooks"]))
        self.assertEqual(json.loads(self.claude_settings().read_text()), {"hooks": {"PostToolUse": [self.claude_entry()]}})

    def test_setup_hooks_keeps_existing_claude_settings(self):
        other_post = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo after-bash"}]}
        stop = [{"hooks": [{"type": "command", "command": "echo stopped"}]}]
        existing = {"model": "opus", "permissions": {"allow": ["Bash(ls:*)"]},
                    "hooks": {"PostToolUse": [other_post], "Stop": stop}}
        self.claude_settings().parent.mkdir(parents=True)
        self.claude_settings().write_text(json.dumps(existing, indent=2))
        self.ok(self.cli("setup", ["hooks"]))
        got = json.loads(self.claude_settings().read_text())
        self.assertEqual({k: got.get(k) for k in ("model", "permissions")}, {k: existing[k] for k in ("model", "permissions")})
        self.assertEqual(got["hooks"]["Stop"], stop)
        self.assertEqual(len(got["hooks"]["PostToolUse"]), 2)
        self.assertIn(other_post, got["hooks"]["PostToolUse"])
        self.assertIn(self.claude_entry(), got["hooks"]["PostToolUse"])
        self.assertEqual(set(got), {"model", "permissions", "hooks"})
        self.assertEqual(set(got["hooks"]), {"PostToolUse", "Stop"})

    def test_setup_hooks_creates_vibe_hooks(self):
        self.ok(self.cli("setup", ["hooks"]))
        self.assert_vibe_block(self.vibe_hooks().read_text())

    def test_setup_hooks_appends_to_vibe_hooks_keeping_them_byte_for_byte(self):
        existing = ('# my hooks\n[[hooks]]\nname = "fmt"\ntype = "post_tool"\nmatch = "re:edit"\n'
                    'command = "echo  formatted"   # trailing comment\n')
        self.vibe_hooks().parent.mkdir(parents=True)
        self.vibe_hooks().write_bytes(existing.encode())
        self.ok(self.cli("setup", ["hooks"]))
        got = self.vibe_hooks().read_text()
        self.assertTrue(got.startswith(existing), got)
        self.assert_vibe_block(got[len(existing):])

    def test_setup_hooks_twice_registers_once(self):
        self.ok(self.cli("setup", ["hooks"]))
        claude, vibe = self.claude_settings().read_bytes(), self.vibe_hooks().read_bytes()
        self.ok(self.cli("setup", ["hooks"]))
        got = json.loads(self.claude_settings().read_text())
        self.assertEqual(got["hooks"]["PostToolUse"].count(self.claude_entry()), 1)
        self.assertEqual(json.loads(claude), got)
        self.assertEqual(self.vibe_hooks().read_bytes(), vibe)
        self.assert_vibe_block(vibe.decode())

    def test_setup_hooks_finds_an_existing_vibe_registration_by_name(self):
        existing = '[[hooks]]\nname = "roost-commit"\ntype = "post_tool"\nmatch = "re:edit"\ncommand = "/old/roost-commit vibe"\n'
        self.vibe_hooks().parent.mkdir(parents=True)
        self.vibe_hooks().write_text(existing)
        self.ok(self.cli("setup", ["hooks"]))
        self.assertEqual(self.vibe_hooks().read_text(), existing)

    def test_setup_areas_also_registers_the_hooks(self):
        self.ok(self.cli("setup", ["areas"], stdin="claude\n"))
        self.assertIn(self.claude_entry(), json.loads(self.claude_settings().read_text())["hooks"]["PostToolUse"])
        self.assert_vibe_block(self.vibe_hooks().read_text())
        self.assertTrue(os.access(self.script(), os.X_OK))
