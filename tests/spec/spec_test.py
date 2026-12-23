"""Offline checks for plugins/kit/scripts/spec.py. Each test copies fixture/ (a repo with a spec, an
archived change and change #42 in flight) to a scratch folder, edits it, runs the script there and
checks its exit status, its output and the files it left."""
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(HERE)), "plugins", "kit", "scripts", "spec.py")
FIXTURE = os.path.join(HERE, "fixture")
EXPECTED = os.path.join(HERE, "expected")
C42 = "changes/42-hosts-see-blocks.md"
C43 = "43-hosts-get-a-section.md"   # in expected/: the fixture keeps one change in flight
C44 = "44-files-follow-their-titles.md"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="spec-test.")
        self.d = os.path.join(self.tmp, "repo")
        shutil.copytree(FIXTURE, self.d)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def path(self, rel):
        return os.path.join(self.d, rel)

    def read(self, rel):
        with open(self.path(rel), encoding="utf-8") as f:
            return f.read()

    def write(self, rel, text):
        os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
        with open(self.path(rel), "w", encoding="utf-8") as f:
            f.write(text)

    def edit(self, rel, old, new):
        text = self.read(rel)
        self.assertIn(old, text, "fixture %s lacks %r" % (rel, old))
        self.write(rel, text.replace(old, new, 1))

    def run_spec(self, *args, stdin=None):
        p = subprocess.run([sys.executable, "-I", SCRIPT] + list(args), cwd=self.d, input=stdin,
                           capture_output=True, text=True, env=dict(os.environ, **GIT_ENV), timeout=120)
        self.out = p.stdout + p.stderr
        return p.returncode

    def expect(self, rc, *args, has=(), lacks=()):
        got = self.run_spec(*args)
        self.assertEqual(got, rc, "exit %d, wanted %d; output:\n%s" % (got, rc, self.out))
        for h in has:
            self.assertIn(h, self.out)
        for h in lacks:
            self.assertNotIn(h, self.out)

    def tree(self):
        """Every file's path and hash, to show a refused command wrote nothing."""
        out = {}
        for root, _, files in os.walk(self.d):
            if ".git" in root.split(os.sep):
                continue
            for f in files:
                p = os.path.join(root, f)
                with open(p, "rb") as fh:
                    out[os.path.relpath(p, self.d)] = hashlib.sha256(fh.read()).hexdigest()
        return out


class Lint(Repo):
    def test_fixture_is_clean(self):
        self.expect(0, "lint", has=["4 spec files, 7 rules, 1 changes in flight: clean"])

    def test_banned_phrase_in_a_rule(self):
        self.edit("spec/blocks.md", "takes effect at once", "takes effect at once for now")
        self.expect(1, "lint", has=['spec/blocks.md:6: "for now": the spec says only what is true now'])

    def test_every_default_phrase_is_banned(self):
        for phrase in ["previously", "Formerly", "used to", "no longer", "for now", "for the time being",
                       "at the moment", "TBD", "todo", "We decided"]:
            self.edit("spec/blocks.md", "### BLK-2: A blocked", "### BLK-2: %s a blocked" % phrase)
            self.expect(1, "lint", has=['spec/blocks.md:8: "'])
            self.edit("spec/blocks.md", "### BLK-2: %s a blocked" % phrase, "### BLK-2: A blocked")

    def test_phrase_across_a_tab(self):
        self.edit("spec/blocks.md", "takes effect at once", "takes effect for\tnow")
        self.expect(1, "lint", has=['"for now"'])

    def test_a_word_containing_a_phrase_is_fine(self):
        self.edit("spec/blocks.md", "takes effect at once", "takes effect for nowhere, todos and TBDs")
        self.expect(0, "lint")

    def test_repo_bans_more_phrases(self):
        self.write(".spec.json", '{"spec": "spec", "changes": "changes", "banned": ["going forward"]}')
        self.edit("spec/blocks.md", "takes effect at once", "takes effect going forward")
        self.expect(1, "lint", has=['"going forward"'])

    def test_open_questions_may_say_tbd_but_need_the_oq_prefix(self):
        self.expect(0, "lint")
        self.edit("spec/open-questions.md", "(OQ)", "(QQ)")
        self.expect(1, "lint", has=["the open questions file's prefix is OQ, not QQ"])

    def test_only_the_open_questions_file_uses_oq(self):
        self.write("spec/more.md", "# More (OQ)\n\n### OQ-2: A rule.\n")
        self.expect(1, "lint", has=["only the open questions file (open-questions.md) uses the prefix OQ"])

    def test_generated_block_is_skipped(self):
        # The fixture's generated block holds "previously" and "no longer", a table and no rule IDs.
        self.assertIn("previously", self.read("spec/events.md"))
        self.expect(0, "lint")

    def test_generated_block_that_never_closes(self):
        self.edit("spec/events.md", "<!-- /spec-generated -->\n", "")
        self.expect(1, "lint", has=["spec/events.md:17: a generated block with no `<!-- /spec-generated -->`"])

    def test_stray_generated_close(self):
        self.edit("spec/blocks.md", "## Visibility\n", "## Visibility\n<!-- /spec-generated -->\n")
        self.expect(1, "lint", has=["with no opening marker"])

    def test_text_outside_a_rule(self):
        self.edit("spec/blocks.md", "## Visibility\n", "## Visibility\n\nThis section is about who sees what.\nAnd more.\n")
        self.expect(1, "lint", has=["spec/blocks.md:5: text outside a rule"], lacks=["spec/blocks.md:6:"])

    def test_text_between_title_and_first_section(self):
        self.edit("spec/blocks.md", "# Blocks (BLK)\n", "# Blocks (BLK)\nAn intro.\n")
        self.expect(1, "lint", has=["spec/blocks.md:2: text outside a rule"])

    def test_level4_heading_outside_a_rule(self):
        self.edit("spec/blocks.md", "## Visibility\n", "## Visibility\n#### Notes\n")
        self.expect(1, "lint", has=["spec/blocks.md:4: text outside a rule"])

    def test_level4_heading_inside_a_rule_is_body(self):
        # events.md's EVT-1 has a #### Example inside it.
        self.expect(0, "lint")

    def test_heading_inside_code_is_not_a_rule(self):
        # events.md's EVT-1 has a code block holding "### Not a rule"; lint passes and EVT-1 keeps its body.
        self.expect(0, "lint")
        self.edit("spec/events.md", "```text\n", "")
        self.edit("spec/events.md", "a heading inside a code block\n```\n", "a heading inside a code block\n")
        self.expect(1, "lint", has=["a `###` heading must be a rule"])

    def test_code_block_that_never_closes(self):
        self.edit("spec/blocks.md", "### BLK-3", "```\n### BLK-3")
        self.expect(1, "lint", has=["a code block that never closes"])

    def test_malformed_rule_headings(self):
        for bad in ["### BLK-02: Leading zero.", "### BLK-2 no colon", "### BLK-2:", "### blk-2: Lower case.",
                    "### Visibility rules", "### B-2: Prefix too short."]:
            self.edit("spec/blocks.md", "### BLK-2: A blocked member doesn't see the blocker's profile.", bad)
            self.expect(1, "lint", has=["spec/blocks.md:8: a `###` heading must be a rule"])
            self.edit("spec/blocks.md", bad, "### BLK-2: A blocked member doesn't see the blocker's profile.")

    def test_rule_at_the_wrong_level(self):
        self.edit("spec/blocks.md", "### BLK-2:", "## BLK-2:")
        self.expect(1, "lint", has=["spec/blocks.md:8: a rule at level 2"])
        self.edit("spec/blocks.md", "## BLK-2:", "#### BLK-2:")
        self.expect(1, "lint", has=["spec/blocks.md:8: a rule at level 4"])

    def test_wrong_prefix_for_the_file(self):
        self.edit("spec/blocks.md", "### BLK-2:", "### EVT-9:")
        self.expect(1, "lint", has=["EVT-9's prefix isn't this file's (BLK)"])

    def test_missing_or_bad_title(self):
        self.edit("spec/blocks.md", "# Blocks (BLK)", "# Blocks")
        self.expect(1, "lint", has=["spec/blocks.md:1: the first line must be the title"])
        self.write("spec/empty.md", "\n\n")
        self.expect(1, "lint", has=["spec/empty.md:1: empty file"])

    def test_second_title(self):
        self.edit("spec/blocks.md", "## Visibility", "# Visibility")
        self.expect(1, "lint", has=["spec/blocks.md:3: a second title"])

    def test_duplicate_id_across_files(self):
        self.write("spec/sub/more-blocks.md", "# More blocks (BLX)\n\n### BLX-1: One.\n")
        self.expect(0, "lint")
        self.edit("spec/sub/more-blocks.md", "(BLX)\n\n### BLX-1", "(BLK)\n\n### BLK-1")
        self.expect(1, "lint", has=["prefix BLK is also spec/blocks.md's", "BLK-1 is also at spec/blocks.md:5"])

    def test_duplicate_id_in_one_file(self):
        self.edit("spec/blocks.md", "### BLK-2:", "### BLK-1:")
        self.expect(1, "lint", has=["spec/blocks.md:8: BLK-1 is also at spec/blocks.md:5"])

    def test_removed_id_is_never_reused(self):
        self.edit("spec/blocks.md", "### BLK-2:", "### BLK-5:")
        self.expect(1, "lint", has=["BLK-5 was removed by changes/archive/2026-11-30-37-profile-privacy.md"])

    def test_rule_citing_a_missing_rule(self):
        self.edit("spec/events.md", "(BLK-3)", "(BLK-9, BLK-5)")
        self.expect(1, "lint", has=["spec/events.md:6: EVT-1 cites BLK-9, which isn't a rule in spec",
                                    "EVT-1 cites BLK-5, which was removed by changes/archive/2026-11-30-37"])

    def test_cites_of_unknown_prefixes_are_not_citations(self):
        self.edit("spec/events.md", "(BLK-3)", "(BLK-3; UTF-8, SHA-256, ISO-8601)")
        self.expect(0, "lint")

    def test_symlinked_spec_file_is_refused(self):
        os.symlink(self.path("spec/blocks.md"), self.path("spec/link.md"))
        self.expect(1, "lint", has=["spec/link.md: a symlink"])

    def test_a_symlink_of_any_name_is_refused(self):
        os.symlink("../outside.txt", self.path("spec/blocks.md.spec-tmp"))
        os.symlink("../outside.txt", self.path("changes/42-hosts-see-blocks.md.spec-tmp"))
        os.symlink("../../outside.txt", self.path("changes/archive/notes"))
        self.expect(1, "lint", has=["spec/blocks.md.spec-tmp: a symlink", "changes/42-hosts-see-blocks.md.spec-tmp: a symlink",
                                    "changes/archive/notes: a symlink"])

    def test_indented_rule_heading_is_a_rule(self):
        self.edit("spec/blocks.md", "### BLK-3:", "  ### BLK-3:")
        self.expect(0, "lint", has=["7 rules"])

    def test_long_lines_lint_quickly(self):
        import time
        self.edit("spec/blocks.md", "## Visibility", "## V" + " " * 300000 + "x\n#" + " " * 300000)
        start = time.time()
        self.run_spec("lint")
        self.assertLess(time.time() - start, 5)

    def test_unreadable_archive_is_reported(self):
        with open(self.path("changes/archive/2026-12-01-50-bad.md"), "wb") as f:
            f.write(b"# Bad\n\nIssue: #50\n\xff\xfe\n")
        self.expect(1, "lint", has=["changes/archive/2026-12-01-50-bad.md: can't read"])

    def test_crlf_spec_reads_like_lf(self):
        text = self.read("spec/blocks.md")
        with open(self.path("spec/blocks.md"), "w", newline="") as f:
            f.write(text.replace("\n", "\r\n"))
        self.expect(0, "lint")


class LintChange(Repo):
    def test_missing_issue(self):
        self.edit(C42, "Issue: #42\n", "")
        self.expect(1, "lint", has=["`Issue: #N` (or the issue's URL) goes on its own line after the title"])

    def test_issue_url_is_fine(self):
        self.edit(C42, "Issue: #42", "Issue: https://github.com/someone/elsewhere/issues/42")
        self.expect(0, "lint")

    def test_summary_may_mention_history(self):
        self.edit(C42, "covers messages only.", "covers messages only. Previously a block hid profiles.")
        self.expect(0, "lint")

    def test_banned_phrase_in_an_added_rule(self):
        self.edit(C42, "Neither member sees the mark.", "Neither member sees the mark for now.")
        self.expect(1, "lint", has=['BLK-4: "for now"'])

    def test_unknown_and_repeated_sections(self):
        self.edit(C42, "## Removed", "## Deleted")
        self.expect(1, "lint", has=["unknown section `## Deleted`"])
        self.edit(C42, "## Deleted", "## Added")
        self.expect(1, "lint", has=["a second `## Added` section"])

    def test_rule_before_any_section(self):
        self.edit(C42, "## Added\n", "")
        self.expect(1, "lint", has=["a rule before any section"])

    def test_added_with_base_and_modified_without(self):
        self.edit(C42, "<!-- spec-after: BLK-3 -->", "<!-- spec-base: 12345678 -->")
        self.edit(C42, "<!-- spec-base: bd0e90e7 -->\n", "")
        self.expect(1, "lint", has=["BLK-4: an Added rule has no spec-base", "BLK-3: no spec-base; run spec.py stamp"])

    def test_bad_base_and_misplaced_after(self):
        self.edit(C42, "<!-- spec-base: bd0e90e7 -->", "<!-- spec-base: BD0E90E7 -->\n<!-- spec-after: BLK-1 -->")
        self.expect(1, "lint", has=["spec-base is 8 hex digits", "BLK-3: only an Added rule has spec-after"])

    def test_meta_comment_later_in_the_body(self):
        self.edit(C42, "Neither member sees the mark.", "Neither member sees the mark.\n<!-- spec-base: 12345678 -->")
        self.expect(1, "lint", has=["a spec-* comment goes straight after the rule's heading"])

    def test_removed_needs_one_reason_and_nothing_else(self):
        self.edit(C42, "Reason: a block covers", "Because a block covers")
        self.expect(1, "lint", has=["a Removed rule has only its spec-base and one `Reason:` line",
                                    "BLK-2: a Removed rule needs a `Reason:` line"])

    def test_removed_heading_is_a_bare_id(self):
        self.edit(C42, "### BLK-2\n", "### BLK-2: The old statement.\n")
        self.expect(1, "lint", has=["a Removed rule's heading is `### <ID>`"])

    def test_one_rule_in_two_sections(self):
        self.edit(C42, "### BLK-2\n", "### BLK-3\n")
        self.expect(1, "lint", has=["BLK-3 is also under `## Modified`"])

    def test_change_with_no_rules(self):
        self.write("changes/50-empty.md", "# Nothing\n\nIssue: #50\n\nJust words.\n")
        self.expect(1, "lint", has=["changes/50-empty.md:1: a change has at least one rule"])

    def test_change_holding_a_generated_block(self):
        self.edit(C42, "Neither member sees the mark.", "<!-- spec-generated: x -->\n<!-- /spec-generated -->")
        self.expect(1, "lint", has=["a change can't hold a generated block"])

    def test_bad_new_file_lines(self):
        self.edit(C42, "## Added\n", "## New files\n- hosts/../../escape.md: Escape (ESC)\n- notes: Notes\n\n## Added\n")
        self.expect(1, "lint", has=["hosts/../../escape.md: a new file's name stays inside the spec folder",
                                    "a new file is `- <name>.md: <Title> (<PREFIX>)`"])

    def test_new_file_names_have_no_empty_or_dot_folders(self):
        self.edit(C42, "## Added\n", "## New files\n- a/./b.md: B (BB)\n- c//d.md: D (DD)\n\n## Added\n")
        self.expect(1, "lint", has=["a/./b.md: a new file's name has no empty or `.` folder",
                                    "c//d.md: a new file's name has no empty or `.` folder"])

    def test_unreadable_change_is_a_problem_not_a_crash(self):
        with open(self.path("changes/51-bad.md"), "wb") as f:
            f.write(b"# Bad\n\nIssue: #51\n\xff\n")
        self.expect(1, "lint", has=["changes/51-bad.md: can't read"], lacks=["Traceback"])
        self.expect(0, "refs", "--pending", lacks=["Traceback"])

    def test_archive_is_not_linted_as_in_flight(self):
        # The archived change's base (0badc0de) matches nothing; it was merged long ago.
        self.expect(0, "lint", has=["1 changes in flight"])


class Refs(Repo):
    def test_fixture_citations_exist(self):
        self.expect(0, "refs", has=["refs: 3 citations in 1 files: all exist"], lacks=["UTF-8", "SHA-256"])

    def test_unknown_and_removed_ids(self):
        self.write("tests/more.test.js", "// BLK-9\n// covers BLK-5 too\n// BLK-03\n")
        self.expect(1, "refs", has=["tests/more.test.js:1: BLK-9, which isn't a rule in spec",
                                    "tests/more.test.js:2: BLK-5, which was removed by changes/archive/",
                                    "tests/more.test.js:3: BLK-03, which isn't an ID: no leading zeros",
                                    "3 unknown"])

    def test_pr_body(self):
        self.write("../body.txt", "Fixes #42. Covers BLK-4 and EVT-1.\n")
        self.expect(1, "refs", "--pr-body", "../body.txt", has=["PR body:1: BLK-4, which isn't a rule in spec"])

    def test_pending_accepts_ids_a_change_in_flight_adds(self):
        self.write("tests/hosts.test.js", "// BLK-4: hosts see blocked pairs\n")
        self.expect(1, "refs", has=["BLK-4, which isn't a rule"])
        self.expect(0, "refs", "--pending")

    def test_after_merge_a_removed_rule_fails_its_tests(self):
        self.write("tests/profile.test.js", "// BLK-2: profiles hidden\n")
        self.expect(0, "refs")
        self.expect(0, "merge", C42)
        self.expect(1, "refs", has=["tests/profile.test.js:1: BLK-2, which was removed by changes/archive/"])

    def test_paths_given_override_cite_globs(self):
        self.write("src/app.js", "// BLK-9\n")
        self.expect(0, "refs")
        self.expect(1, "refs", "src", has=["BLK-9"])

    def test_nothing_to_scan(self):
        self.write(".spec.json", '{"spec": "spec", "changes": "changes"}')
        self.expect(2, "refs", has=["nothing to scan"])

    def test_a_named_path_or_body_that_cant_be_read_fails(self):
        self.expect(1, "refs", "tests/no-such.test.js", has=["tests/no-such.test.js: can't read"])
        self.write("../real-body.txt", "BLK-1\n")
        os.symlink(self.path("../real-body.txt"), self.path("../body.txt"))
        self.expect(1, "refs", "--pr-body", "../body.txt", has=["PR body: can't read"])

    def test_symlinks_and_devices_are_skipped(self):
        os.symlink("/dev/zero", self.path("tests/zero.test.js"))
        os.symlink(self.path("../outside.txt"), self.path("tests/out.test.js"))
        self.write("../outside.txt", "BLK-9\n")
        self.expect(0, "refs")

    def test_binary_files_are_skipped(self):
        with open(self.path("tests/blob.bin"), "wb") as f:
            f.write(b"\0BLK-9\0")
        self.expect(0, "refs")


class Stamp(Repo):
    def test_stamp_writes_the_current_hash(self):
        self.edit(C42, "<!-- spec-base: bd0e90e7 -->\n", "")
        self.edit(C42, "<!-- spec-base: 060b345d -->", "<!-- spec-base: 00000000 -->")
        self.expect(0, "stamp", C42, has=["BLK-3: bd0e90e7", "BLK-2: 060b345d"])
        text = self.read(C42)
        self.assertIn("### BLK-3: A block does not hide attendance from either member.\n<!-- spec-base: bd0e90e7 -->\n", text)
        self.assertIn("### BLK-2\n<!-- spec-base: 060b345d -->\nReason:", text)
        self.assertEqual(text.count("spec-base"), 2)
        self.expect(0, "lint")

    def test_stamp_again_changes_nothing(self):
        before = self.tree()
        self.expect(0, "stamp", C42, has=["BLK-3: bd0e90e7 (unchanged)"])
        self.assertEqual(before, self.tree())

    def test_stamp_refuses_a_change_that_doesnt_lint(self):
        self.edit(C42, "Issue: #42\n", "")
        before = self.tree()
        self.expect(1, "stamp", C42, has=["goes on its own line after the title", "stamp: nothing written"])
        self.assertEqual(before, self.tree())

    def test_stamp_refuses_errors_that_mention_spec_base(self):
        self.edit(C42, "## Removed", "## spec-base")
        before = self.tree()
        self.expect(1, "stamp", C42, has=["unknown section `## spec-base`", "stamp: nothing written"])
        self.assertEqual(before, self.tree())

    def test_stamp_never_writes_through_a_planted_link(self):
        self.write("../outside.txt", "untouched\n")
        os.symlink("../../outside.txt", self.path("changes/42-hosts-see-blocks.md.spec-tmp"))
        self.edit(C42, "<!-- spec-base: bd0e90e7 -->", "<!-- spec-base: 00000000 -->")
        self.expect(0, "stamp", C42)
        self.assertEqual(self.read("../outside.txt"), "untouched\n")
        self.assertTrue(os.path.islink(self.path("changes/42-hosts-see-blocks.md.spec-tmp")))
        self.assertFalse([n for n in os.listdir(self.path("changes")) if n.endswith(".tmp")])

    def test_stamp_refuses_a_missing_rule_and_writes_nothing(self):
        self.edit(C42, "### BLK-2\n", "### BLK-7\n")
        before = self.tree()
        self.expect(1, "stamp", C42, has=["BLK-7 (Removed): isn't a rule in spec", "stamp: nothing written"])
        self.assertEqual(before, self.tree())


class Diff(Repo):
    def test_diff_shows_each_rule_now_and_after(self):
        self.expect(0, "diff", C42, has=[
            "+++ BLK-4 (Added, to the BLK file)",
            "-### BLK-3: A block does not hide attendance.",
            "+### BLK-3: A block does not hide attendance from either member.",
            "-### BLK-2: A blocked member doesn't see the blocker's profile."])

    def test_diff_flags_a_stale_base(self):
        self.edit("spec/blocks.md", "attendee list.", "attendee list, always.")
        self.expect(0, "diff", C42, has=["!!! BLK-3 changed after this change was stamped (base bd0e90e7"])


class Doc(unittest.TestCase):
    def test_worked_example_is_the_fixture(self):
        """spec-format.md's worked example: before, the change and after are the fixture's files, and so are
        the restructure that follows it, the file after that, and the file the third change deletes and
        that change."""
        with open(os.path.join(os.path.dirname(SCRIPT), "spec-format.md"), encoding="utf-8") as f:
            doc = f.read()
        example = doc[doc.index("## A worked example"):]
        blocks = [b[:b.index("```\n")] for b in example.split("```markdown\n")[1:]][:7]
        wanted = [os.path.join(FIXTURE, "spec", "blocks.md"), os.path.join(FIXTURE, C42),
                  os.path.join(EXPECTED, "blocks-after-42.md"), os.path.join(EXPECTED, C43),
                  os.path.join(EXPECTED, "blocks-after-43.md"), os.path.join(FIXTURE, "spec", "guests.md"),
                  os.path.join(EXPECTED, C44)]
        self.assertEqual(len(blocks), 7)
        for block, path in zip(blocks, wanted):
            with open(path, encoding="utf-8") as f:
                self.assertEqual(block, f.read(), path)


SKILLS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "plugins", "kit", "skills")
SPEC_SKILLS = ("spec-slice", "spec-change", "spec-merge", "spec-audit")


class Skills(unittest.TestCase):
    """The spec skills follow kit's conventions for a skill that runs a plugin script: the extension
    include with `|| true`, the `## Spec` switch, and commands the permission check can judge
    (no `$(…)` and no `$VAR` but ${CLAUDE_PLUGIN_ROOT}, which Claude Code expands)."""

    def read(self, name):
        with open(os.path.join(SKILLS, name, "SKILL.md"), encoding="utf-8") as f:
            return f.read()

    def test_each_skill_has_its_include_and_name(self):
        for name in SPEC_SKILLS:
            text = self.read(name)
            self.assertTrue(text.startswith("---\nname: %s\ndescription: " % name), name)
            include = ('!`cat "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.claude/kit/skills/%s.md" '
                       '2>/dev/null || true`' % name)
            self.assertEqual(text.count(include), 1, name)
            self.assertIn("`## Spec` heading", text, name)

    def test_commands_have_no_substitution_or_variables(self):
        for name in SPEC_SKILLS:
            lines = self.read(name).splitlines()
            for n, line in enumerate(lines, 1):
                if line.startswith('!`cat "$(git rev-parse'):
                    continue
                where = "%s:%d: %s" % (name, n, line)
                self.assertNotIn("$(", line, where)
                bare = line.replace("${CLAUDE_PLUGIN_ROOT}", "")
                self.assertNotRegex(bare, r"\$\{?[A-Za-z_]", where)

    def test_each_spec_py_command_names_the_plugin_script_and_config(self):
        """A spec.py command runs the plugin's copy with -I and an explicit --config, so it works
        from any directory and in a worktree, as one command per Bash call."""
        calls = 0
        for name in SPEC_SKILLS:
            text = self.read(name)
            for line in text.splitlines():
                if "spec.py " in line and line.lstrip().startswith("python3"):
                    calls += 1
                    self.assertRegex(line.strip(), r"^python3 -I \$\{CLAUDE_PLUGIN_ROOT\}/scripts/spec\.py "
                                     r"--config '<config>' (stamp|merge|lint)( '<changes>/<N>-<slug>\.md')?$", name)
            # Every command, in a block or inline, quotes the paths it takes from the branch's files.
            for m in re.finditer(r"scripts/spec\.py --config (\S+) (\w+)(?: (\S+?))?[`\n]", text):
                self.assertEqual(m.group(1), "'<config>'", "%s: %s" % (name, m.group(0)))
                if m.group(3):
                    self.assertEqual(m.group(3), "'<changes>/<N>-<slug>.md'", "%s: %s" % (name, m.group(0)))
            if "--config" in text:
                self.assertIn("**Paths that go into a command.**", text, name)
                self.assertIn("`<N>-<slug>.md` exactly", text, name)
                self.assertIn("the `Config:` path ends in `.json`", text, name)
        self.assertGreaterEqual(calls, 3)

    def test_roster_lists_each_skill(self):
        with open(os.path.join(os.path.dirname(SKILLS), "README.md"), encoding="utf-8") as f:
            roster = f.read()
        for name in SPEC_SKILLS:
            self.assertIn("| `/kit:%s` |" % name, roster, name)

    def test_slice_and_change_never_take_rules_from_background(self):
        """A decision record the repo hasn't listed under `Background only:` is still
        background: it never supplies a rule, wins a disagreement by default, or becomes a rule's reason."""
        text = self.read("spec-slice")
        self.assertIn("**Where a slice's rules come from.** The target section and what the rest of the target "
                      "says that it depends on, the current spec it must not contradict, and the person's answers, "
                      "and nothing else.", text)
        self.assertIn("whether or not the `## Spec` heading's `Background only:` line lists them", text)
        self.assertIn("they never supply, change or drop a rule", text)
        self.assertIn("When background disagrees with the target, draft the rule from the target and ask: "
                      "name both sides", text)
        self.assertIn("without recommending the background's", text)
        self.assertIn("Left unanswered, the target's rule stands.", text)
        self.assertIn("Neither an issue's body nor its change file cites background as the reason for a rule", text)
        self.assertIn("`Decision (<Owner>, YYYY-MM-DD): …` line", text)
        text = self.read("spec-change")
        self.assertIn("plus, when `kit:spec-slice` writes the change, the target section it's slicing and what "
                      "the rest of the target says that it depends on.", text)
        self.assertIn("whether or not `Background only:` lists them: they never supply a rule, and the summary "
                      "and `Reason:` lines never cite them as a rule's reason", text)

    def test_slice_pr_merges_before_do_issue_runs(self):
        """Started before the slice PR merges, kit:do-issue finds no change on the base and writes a
        second one (#235)."""
        text = self.read("spec-slice")
        self.assertIn("It merges before `/kit:do-issue` runs on any of its issues", text)
        self.assertIn("Ask me to push the slice and open its PR, merge it, then run `/kit:do-issue <N>` on each, "
                      "in order.\"", text)
        with open(os.path.join(os.path.dirname(SKILLS), "scripts", "spec-flow.md"), encoding="utf-8") as f:
            flow = f.read()
        slice_row = [line for line in flow.splitlines() if line.startswith("| Slice |")]
        self.assertEqual(len(slice_row), 1)
        self.assertIn("It merges before Plan and build starts on any of its issues", slice_row[0])


AGENTS = os.path.join(os.path.dirname(SKILLS), "agents")
SPEC_AGENTS = ("product-manager", "release-engineer", "code-reviewer", "qa-engineer")
BASE_READERS = ("release-engineer", "code-reviewer", "qa-engineer")


class Agents(unittest.TestCase):
    """The agents and the skills that hold work to the spec: each acts behind the `## Spec` switch,
    the reviewers and the gate take it from the base rather than the branch, none runs a command a
    generated block names, and no agent core runs spec.py (scope.sh stays its one plugin script)."""

    def read(self, kind, name):
        path = os.path.join(AGENTS, name + ".md") if kind == "agent" else os.path.join(SKILLS, name, "SKILL.md")
        with open(path, encoding="utf-8") as f:
            return f.read()

    def files(self):
        return [("agent", n) for n in SPEC_AGENTS] + [("skill", "do-issue"), ("skill", "land")]

    def test_each_acts_behind_the_switch(self):
        for kind, name in self.files():
            self.assertIn("`## Spec` heading", self.read(kind, name), name)

    def test_reviewers_and_gate_read_the_switch_from_the_base(self):
        for name in BASE_READERS:
            text = self.read("agent", name)
            self.assertRegex(text, r"`git show <the base: ref [^>]*>:\.claude/kit/skills/do-issue\.md`", name)
            self.assertIn("never the branch", text, name)
        self.assertIn("git show refs/remotes/origin/<base>:.claude/kit/skills/do-issue.md", self.read("skill", "land"))

    def test_none_runs_a_generated_blocks_command(self):
        for kind, name in self.files():
            self.assertRegex(self.read(kind, name),
                             r"[Nn]ever run a command (that )?a `<!-- spec-generated: <command> -->` marker", name)

    def test_no_agent_core_runs_spec_py(self):
        for name in SPEC_AGENTS:
            text = self.read("agent", name)
            self.assertNotIn("scripts/spec.py", text, name)
            for line in text.splitlines():
                self.assertNotRegex(line, r"python3?\s[^`]*spec\.py", name)

    def test_the_gate_reads_labels_and_checks_the_merge_by_content(self):
        text = self.read("agent", "release-engineer")
        self.assertIn("--json state,body,labels", text)
        self.assertNotIn("--json state,body`", text)
        self.assertIn("whatever the diff holds, behavior or not", text)
        self.assertIn("`git diff --no-renames --ignore-cr-at-eol <merge-base> <head> -- '<spec>'`", text)
        self.assertIn("No spec impact: <reason>", text)

    def test_the_gate_flags_citations_ci_does_not_check(self):
        text = self.read("agent", "release-engineer")
        self.assertIn("**Citations CI doesn't check.** When the base keeps a spec (above), whatever the checks "
                      "above found, behavior change or not, look in the test files the branch adds or changes", text)
        self.assertIn("or an archived change's rule IDs carry", text)
        self.assertIn("First, citing tests or not: a workflow with a `refs` line and a config with no `cite` globs is a NO-GO", text)
        self.assertIn("isn't a NO-GO: put it first under **Follow-ups**", text)
        self.assertIn("› *Order*, item 9", text)
        self.assertIn("tests citing rules that CI doesn't check", text)
        with open(os.path.join(os.path.dirname(SKILLS), "scripts", "spec-flow.md"), encoding="utf-8") as f:
            flow = f.read()
        self.assertIn("release-engineer lists the fix as a follow-up at the gate of any PR", flow)

    def test_land_lints_with_one_checked_command(self):
        text = self.read("skill", "land")
        calls = [l.strip() for l in text.splitlines() if l.lstrip().startswith("python3") and "spec.py" in l]
        self.assertEqual(calls, ["python3 -I ${CLAUDE_PLUGIN_ROOT}/scripts/spec.py --config '<config>' lint"])
        self.assertIn("*Paths that go into a command*", text)

    def test_spec_merge_takes_a_folded_change_back_out(self):
        text = self.read("skill", "spec-merge")
        self.assertIn("git restore --source=<mb> --staged --worktree -- '<the spec folder>'", text)
        self.assertIn("folded the branch's commits into one", text)

    def test_do_issue_merges_before_review_and_lists_the_heading(self):
        text = self.read("skill", "do-issue")
        self.assertIn("A repo's extension may have seven headings: `## Spec`", text)
        self.assertIn("before step 4's review, run `kit:spec-merge`", text)
        self.assertIn("--body-file", text)

    def test_do_issue_and_the_gate_state_not_behaviors_default(self):
        """A config that leaves out not_behavior still has spec.py's default, so kit:do-issue and the
        gate don't read a docs-only change as behavior (#277)."""
        with tempfile.TemporaryDirectory() as d:
            cfg = load_script().Config(os.path.join(d, ".spec.json"), text='{"spec": "spec", "changes": "changes"}')
        default = [g.pat for g in cfg.not_behavior]
        self.assertEqual(default, ["**/*.md", "docs/**"])
        stated = " and ".join("`%s`" % g for g in default)
        self.assertIn("`not_behavior` (globs for files that aren't behavior; %s by default, so when the config leaves "
                      "it out" % stated, self.read("skill", "do-issue"))
        self.assertIn("It also has `not_behavior` globs (default %s: when the config leaves them out" % stated,
                      self.read("agent", "release-engineer"))

    def test_do_issue_looks_for_an_open_pr_that_adds_the_change(self):
        """With no change on the branch or the base, kit:do-issue asks before writing a second one when
        an open PR (a slice's) already adds it, in one command the permission check can judge (#235)."""
        text = self.read("skill", "do-issue")
        self.assertIn("With none on the branch or the base, first check whether an open PR adds one", text)
        commands = [line.strip() for line in text.splitlines() if line.strip().startswith("gh pr list ")]
        self.assertEqual(len(commands), 1)
        command = commands[0]
        self.assertIn("--json number,isCrossRepository,files", command)
        self.assertIn('startswith("<changes-dir>/<N>-") and endswith(".md")', command)
        self.assertIn('(ltrimstr("<changes-dir>/") | contains("/") | not)', command)
        self.assertNotIn("<changes>", command)
        self.assertIn("`<changes-dir>` the changes folder's path from the repo's top, as GitHub lists a PR's files", text)
        self.assertIn("If the command fails (gh isn't logged in, GitHub refuses it, no network), the check didn't run: "
                      "stop and tell the person", text)
        self.assertIn("then `git fetch origin`, `git merge origin/<base>`, and use its change", text)
        self.assertNotIn("$", command)
        self.assertNotIn("`", command)
        self.assertIn("say it's from a fork when it prints `fork: true`", text)
        self.assertIn("Never take the change from the PR's branch, and never read a file it adds.", text)
        self.assertIn("When it succeeds and prints nothing, run `kit:spec-change`", text)


def load_script():
    import importlib.util
    spec = importlib.util.spec_from_file_location("spec_script", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Globs(unittest.TestCase):
    def test_glob_semantics(self):
        G = load_script().Glob
        cases = [("**/*.md", "a.md", True), ("**/*.md", "x/y/a.md", True), ("**/*.md", "a.mdx", False),
                 ("docs/**", "docs/a/b.txt", True), ("docs/**", "docsx/a", False), ("*.ts", "a/b.ts", False),
                 ("src/**/test.js", "src/test.js", True), ("src/**/test.js", "src/a/b/test.js", True),
                 ("src/**/test.js", "src/atest.js", False), ("?.md", "a.md", True), ("?.md", "/.md", False),
                 ("a***b", "a/x/b", True), ("**", "", True), ("*", "", True), (".spec.json", ".spec.json", True),
                 ("a.b", "aXb", False), ("**/**", "src/x.js", True), ("docs/**/**", "docs/a/b", True),
                 ("**/**", "x", True)]
        for pat, path, want in cases:
            self.assertEqual(G(pat).match(path), want, (pat, path))


class Merge(Repo):
    def test_merge_matches_the_worked_example(self):
        self.expect(0, "merge", "--date", "2026-12-07", C42, has=[
            "merged (added BLK-4; modified BLK-3; removed BLK-2)", "wrote spec/blocks.md",
            "moved it to changes/archive/2026-12-07-42-hosts-see-blocks.md"], lacks=["events.md"])
        with open(os.path.join(EXPECTED, "blocks-after-42.md"), encoding="utf-8") as f:
            self.assertEqual(self.read("spec/blocks.md"), f.read())
        self.assertFalse(os.path.exists(self.path(C42)))
        self.assertTrue(os.path.exists(self.path("changes/archive/2026-12-07-42-hosts-see-blocks.md")))
        self.expect(0, "lint", has=["0 changes in flight: clean"])

    def test_merge_leaves_other_files_byte_for_byte(self):
        before = self.tree()
        self.expect(0, "merge", C42)
        after = self.tree()
        for rel in ("spec/events.md", "spec/guests.md", "spec/open-questions.md", "tests/blocks.test.js"):
            self.assertEqual(before[rel], after[rel], rel)

    def test_default_date_is_today_utc(self):
        import datetime
        today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        self.expect(0, "merge", C42, has=["changes/archive/%s-42-hosts-see-blocks.md" % today])

    def test_check_writes_nothing(self):
        before = self.tree()
        self.expect(0, "merge", "--check", C42, has=["would merge", "would write spec/blocks.md"])
        self.assertEqual(before, self.tree())

    def refused(self, *has):
        before = self.tree()
        self.expect(1, "merge", C42, has=("changes/42-hosts-see-blocks.md: nothing merged",) + has)
        self.assertEqual(before, self.tree(), "a refused merge wrote something")

    def test_modify_a_rule_that_doesnt_exist(self):
        self.edit(C42, "### BLK-3: A block does not hide attendance from", "### BLK-8: A block does not hide attendance from")
        self.refused("BLK-8 (Modified): BLK-8, which isn't a rule in spec")

    def test_remove_a_rule_already_removed(self):
        self.edit(C42, "### BLK-2\n", "### BLK-5\n")
        self.refused("BLK-5 (Removed): BLK-5, which was removed by changes/archive/2026-11-30-37-profile-privacy.md")

    def test_add_an_id_in_use(self):
        self.edit(C42, "### BLK-4:", "### BLK-1:")
        self.refused("BLK-1 (Added): BLK-1 is in use (spec/blocks.md:5). The next free ID is BLK-6.")

    def test_add_an_id_once_used(self):
        self.edit(C42, "### BLK-4:", "### BLK-5:")
        self.refused("BLK-5 (Added): BLK-5 was used by changes/archive/2026-11-30-37-profile-privacy.md; "
                     "IDs are never reused. The next free ID is BLK-6.")

    def test_stale_base(self):
        self.edit("spec/blocks.md", "attendee list.", "attendee list, always.")
        self.refused("BLK-3 (Modified): BLK-3 changed after this change was stamped (base bd0e90e7, now ")

    def test_after_a_rule_the_change_removes(self):
        self.edit(C42, "<!-- spec-after: BLK-3 -->", "<!-- spec-after: BLK-2 -->")
        self.refused("BLK-4 (Added): spec-after BLK-2, which this change removes")

    def test_after_a_rule_in_another_file_or_none(self):
        self.edit(C42, "<!-- spec-after: BLK-3 -->", "<!-- spec-after: EVT-1 -->")
        self.refused("spec-after EVT-1, which is in another file")
        self.edit(C42, "<!-- spec-after: EVT-1 -->", "<!-- spec-after: BLK-77 -->")
        self.refused("spec-after BLK-77, which isn't a rule")

    def test_add_with_no_file_for_its_prefix(self):
        self.edit(C42, "### BLK-4:", "### HST-1:")
        self.edit(C42, "<!-- spec-after: BLK-3 -->\n", "")
        self.refused("HST-1 (Added): no spec file has the prefix HST; add one under `## New files`")

    def test_every_failure_is_listed(self):
        self.edit(C42, "### BLK-4:", "### BLK-1:")
        self.edit(C42, "### BLK-2\n", "### BLK-8\n")
        self.edit("spec/blocks.md", "attendee list.", "attendee list, always.")
        self.refused("BLK-1 (Added)", "BLK-8 (Removed)", "BLK-3 (Modified)")

    def test_removing_a_rule_another_rule_cites(self):
        self.edit(C42, "### BLK-2\n<!-- spec-base: 060b345d -->", "### EVT-1\n<!-- spec-base: 00000000 -->")
        self.expect(0, "stamp", C42)
        self.edit(C42, "### EVT-1\n", "### BLK-2\n")
        self.expect(0, "stamp", C42)
        # Remove BLK-3 instead of modifying it: EVT-1 still cites it.
        text = self.read(C42)
        start = text.index("## Modified")
        end = text.index("## Removed")
        self.write(C42, text[:start] + text[end:] + "\n### BLK-3\n<!-- spec-base: bd0e90e7 -->\nReason: gone.\n")
        self.edit(C42, "<!-- spec-after: BLK-3 -->\n", "")
        self.refused("the merged spec doesn't lint clean", "spec/events.md:6: EVT-1 cites BLK-3, which isn't a rule in spec")

    def test_spec_that_doesnt_lint_blocks_the_merge(self):
        self.edit("spec/events.md", "### EVT-2: An event has one host.", "### EVT-2: An event has one host for now.")
        self.refused("the spec doesn't lint clean before the merge", 'spec/events.md:23: "for now"')

    def test_merge_never_writes_through_a_planted_link(self):
        self.write("../outside.txt", "untouched\n")
        os.symlink("../../outside.txt", self.path("spec/blocks.md.spec-tmp"))
        self.refused("spec/blocks.md.spec-tmp: a symlink")
        self.assertEqual(self.read("../outside.txt"), "untouched\n")

    def test_new_file_under_a_file(self):
        self.edit(C42, "## Added\n", "## New files\n- blocks.md/x.md: X (XX)\n- a.md: A (AA)\n- a.md/b.md: B (BB)\n\n## Added\n")
        self.refused("blocks.md/x.md (New files): blocks.md is a file, not a folder",
                     "a.md/b.md (New files): a.md is a file, not a folder")

    def test_rules_after_one_anchor_keep_their_order(self):
        self.edit(C42, "Neither member sees the mark.\n", "Neither member sees the mark.\n\n"
                  "### BLK-6: A host's mark names no reason.\n<!-- spec-after: BLK-3 -->\n\n"
                  "### BLK-7: A host can clear a mark.\n<!-- spec-after: BLK-4 -->\n")
        self.expect(0, "merge", C42)
        text = self.read("spec/blocks.md")
        order = [text.index(i) for i in ("### BLK-3", "### BLK-4", "### BLK-7", "### BLK-6")]
        self.assertEqual(order, sorted(order), text)

    def test_a_rule_stays_straight_after_its_anchor(self):
        self.edit(C42, "Neither member sees the mark.\n", "Neither member sees the mark.\n\n"
                  "### BLK-6: A host can clear a mark.\n<!-- spec-after: BLK-4 -->\n\n"
                  "### BLK-7: A host's mark names no reason.\n<!-- spec-after: BLK-3 -->\n")
        self.expect(0, "merge", C42)
        text = self.read("spec/blocks.md")
        order = [text.index(i) for i in ("### BLK-3", "### BLK-4", "### BLK-6", "### BLK-7")]
        self.assertEqual(order, sorted(order), text)

    def test_merge_and_stamp_keep_file_modes(self):
        os.chmod(self.path("spec/blocks.md"), 0o640)
        os.chmod(self.path(C42), 0o604)
        self.edit(C42, "<!-- spec-base: bd0e90e7 -->", "<!-- spec-base: 00000000 -->")
        self.expect(0, "stamp", C42)
        self.assertEqual(os.stat(self.path(C42)).st_mode & 0o777, 0o604)
        self.edit(C42, "## Added\n", "## New files\n- seating.md: Seating (SEAT)\n\n## Added\n"
                  "### SEAT-1: A host seats members apart.\n\n")
        self.expect(0, "merge", "--date", "2026-12-07", C42)
        self.assertEqual(os.stat(self.path("spec/blocks.md")).st_mode & 0o777, 0o640)
        umask = os.umask(0)
        os.umask(umask)
        self.assertEqual(os.stat(self.path("spec/seating.md")).st_mode & 0o777, 0o666 & ~umask)

    def test_new_files_differing_only_in_case(self):
        self.edit(C42, "## Added\n", "## New files\n- Seat.md: Seat (SEAT)\n- seat.md: Seats (SEATS)\n\n## Added\n")
        self.refused("seat.md is listed twice (names are compared without case)")

    def test_after_a_rule_added_later_in_the_change(self):
        self.edit(C42, "<!-- spec-after: BLK-3 -->", "<!-- spec-after: BLK-6 -->")
        self.edit(C42, "Neither member sees the mark.\n", "Neither member sees the mark.\n\n"
                  "### BLK-6: A host's mark names no reason.\n")
        self.refused("BLK-4 (Added): spec-after BLK-6, which comes later in this change")

    def test_impossible_date(self):
        self.expect(2, "merge", "--date", "2026-13-45", C42, has=["--date is a real date"])

    def test_change_that_doesnt_lint_is_refused(self):
        self.edit(C42, "Issue: #42\n", "")
        self.refused("goes on its own line after the title")

    def test_archive_name_taken(self):
        self.write("changes/archive/2026-12-07-42-hosts-see-blocks.md", "# x\n\nIssue: #1\n\n## Removed\n### BLK-9\n"
                   "<!-- spec-base: 00000000 -->\nReason: x\n")
        before = self.tree()
        self.expect(1, "merge", "--date", "2026-12-07", C42, has=["2026-12-07-42-hosts-see-blocks.md already exists"])
        self.assertEqual(before, self.tree())

    def test_new_file(self):
        self.edit(C42, "## Added\n", "## New files\n- hosts/seating.md: Seating (SEAT)\n\n## Added\n"
                  "### SEAT-1: A host seats members who've blocked each other at different tables.\n\n")
        self.expect(0, "merge", C42, has=["wrote spec/hosts/seating.md", "wrote spec/blocks.md"])
        self.assertEqual(self.read("spec/hosts/seating.md"),
                         "# Seating (SEAT)\n\n### SEAT-1: A host seats members who've blocked each other at different tables.\n")
        self.expect(0, "lint")

    def test_new_file_that_exists_or_takes_a_prefix(self):
        self.edit(C42, "## Added\n", "## New files\n- events.md: Events (EVX)\n- other.md: Other (EVT)\n\n## Added\n")
        self.refused("events.md (New files): spec/events.md already exists", "other.md (New files): prefix EVT is taken")

    def test_add_at_end_of_file_and_into_open_questions(self):
        self.edit(C42, "<!-- spec-after: BLK-3 -->\n", "")
        self.edit(C42, "## Modified\n", "### OQ-2: Can a host hide the mark? TBD.\n\n## Modified\n")
        self.expect(0, "merge", C42, has=["wrote spec/open-questions.md"])
        self.assertTrue(self.read("spec/blocks.md").endswith(
            "attendee list. Only the host sees the mark BLK-4 describes.\n\n"
            "### BLK-4: A host sees which attendees of their event have blocked each other.\n"
            "The attendee list marks each such pair. Neither member sees the mark.\n"))
        self.assertTrue(self.read("spec/open-questions.md").endswith(
            "TBD.\n\n### OQ-2: Can a host hide the mark? TBD.\n"))

    def test_modify_keeps_generated_block_and_code(self):
        self.write("changes/60-host.md", "# Co-hosts\n\nIssue: #60\n\n## Modified\n"
                   "### EVT-2: An event has one host and any number of co-hosts.\n<!-- spec-base: 00000000 -->\n")
        self.expect(0, "stamp", "changes/60-host.md")
        before = self.read("spec/events.md")
        self.expect(0, "merge", "changes/60-host.md")
        self.assertEqual(self.read("spec/events.md"),
                         before.replace("### EVT-2: An event has one host.", "### EVT-2: An event has one host and any number of co-hosts."))

    def test_change_outside_the_changes_folder(self):
        shutil.copy(self.path(C42), self.path("42.md"))
        self.expect(2, "merge", "42.md", has=["isn't a change: a change is a .md file directly in changes"])
        self.expect(2, "merge", "changes/archive/2026-11-30-37-profile-privacy.md", has=["isn't a change"])

    def test_a_symlinked_folder_blocks_the_merge(self):
        outside = os.path.join(self.tmp, "outside")
        os.mkdir(outside)
        os.symlink(outside, self.path("spec/hosts"))
        self.edit(C42, "## Added\n", "## New files\n- hosts/seating.md: Seating (SEAT)\n\n## Added\n"
                  "### SEAT-1: A rule.\n\n")
        before = self.tree()
        self.expect(1, "merge", C42)
        self.assertEqual(os.listdir(outside), [])
        self.assertEqual(before, self.tree())


FORMS = "a restructure line is `- <file>: retitle …`"
BLOCKS_RESTRUCTURED = """# Blocks (BLK)

## Intro

## Visibility

## Profiles

### BLK-1: A member can block another member.
Blocking takes effect at once and needs no approval from the blocked member.

### BLK-2: A blocked member doesn't see the blocker's profile.

## Events

### BLK-3: A block does not hide attendance.
Both members still see each other in an event's attendee list.

## Last
"""


class Restructure(Repo):
    """A change's `## Restructure` lines: lint on their own, merge in order after every other edit, and the
    refusals, each of which writes nothing."""
    C = "changes/60-r.md"

    def change(self, *lines, before=""):
        self.write(self.C, "# R\n\nIssue: #60\n\n%s## Restructure\n%s\n" % (before, "\n".join(lines)))

    def lint_has(self, *has):
        self.expect(1, "lint", has=has)

    def refused(self, *has):
        before = self.tree()
        self.expect(1, "merge", self.C, has=("changes/60-r.md: nothing merged",) + has)
        self.assertEqual(before, self.tree(), "a refused merge wrote something")

    # lint

    def test_a_restructure_only_change_lints_clean(self):
        self.expect(0, "merge", C42)
        shutil.copy(os.path.join(EXPECTED, C43), self.path("changes/" + C43))
        self.expect(0, "lint", has=["1 changes in flight: clean"])

    def test_a_line_that_isnt_a_form(self):
        for line in ("- blocks.md: remove", "- blocks.md: delete it", "- BLK-1: delete", "- blocks.md: move to blocking",
                     "- blocks.md: move to /x.md", "- blocks.md: move to ../x.md", "- blocks.md: move to `x.md`",
                     "- blocks.md: move to a b.md", "- blocks.md: rename section Visibility to Members",
                     "### BLK-1: A member can block another member.", "<!-- spec-after: BLK-1 -->",
                     "- blocks.md: add section `X` somewhere", "- BLK-01: move after BLK-2",
                     "- /blocks.md: add section `X` at the end", "* BLK-1: move after BLK-2"):
            self.change(line)
            self.lint_has(FORMS)

    def test_a_line_in_a_code_block_is_never_applied(self):
        self.change("```", "- blocks.md: add section `X` at the end", "```")
        self.lint_has("changes/60-r.md:6: " + FORMS, "changes/60-r.md:7: " + FORMS)
        self.expect(1, "merge", self.C, has=["nothing merged"])

    def test_names_a_line_cant_use(self):
        bad = {" Lead": "has a space at its start or end",
               "Right\u202eto left": "holds a control, format",
               "Tab\there": "holds a control, format",
               "Line\u2028break": "holds a control, format",
               "Hangul\u3164filler": "invisible character",
               "Variation\ufe0f": "invisible character",
               "Tag\U000e0100": "invisible character",
               "Unassigned\u2065": "invisible character",
               "Special\ufff3": "invisible character",
               "Hosts ##": "ends in `#`s", "#": "ends in `#`s",
               "<b>Bold</b>": "holds `<`, `>` or `&`",
               "Hosts&#8203;": "holds `<`, `>` or `&`",
               "Cafe\u0301": "isn't in Unicode's composed form",
               "x" * 61: "a name is at most 60 characters", "Blocks are never enforced.": "ends like a sentence",
               "Who sees what?": "ends like a sentence", "For now": "\"for now\": the spec says only",
               "BLK-9 and more": "looks like a rule"}
        for name, why in bad.items():
            self.change("- blocks.md: add section `%s` at the end" % name)
            self.lint_has(why)
        self.change("- blocks.md: add section `%s` at the end" % ("x" * 60))
        self.expect(0, "lint")
        self.change("- blocks.md: retitle `Blocks (BLK)` to `%s (BLK)`" % ("x" * 60))
        self.expect(0, "lint")
        self.change("- blocks.md: retitle `Blocks (BLK)` to `%s (BLK)`" % ("x" * 61))
        self.lint_has("a name is at most 60 characters")
        self.change("- blocks.md: retitle `Blocks (BLK)` to `Blocks are advisory and never enforced! (BLK)`")
        self.lint_has("ends like a sentence")
        self.change("- BLK-1: move to the end of section `Cafe\u0301`")
        self.lint_has("isn't in Unicode's composed form")

    def test_the_open_questions_file_may_use_banned_phrases(self):
        self.change("- open-questions.md: add section `For now` at the end")
        self.expect(0, "lint")

    def test_a_retitle_keeps_its_prefix_and_changes_something(self):
        self.change("- blocks.md: retitle `Blocks (BLK)` to `Mutes (MUT)`")
        self.lint_has("a title keeps its prefix (BLK, not MUT)")
        self.change("- blocks.md: retitle `Blocks (BLK)` to `Blocks (BLK)`")
        self.lint_has("the new title is the old one")
        self.change("- blocks.md: retitle `Blocks` to `Blocking (BLK)`")
        self.lint_has("a title is `<Title> (<PREFIX>)`")

    def test_a_rename_changes_something(self):
        self.change("- blocks.md: rename section `Visibility` to `Visibility`")
        self.lint_has("the new name is the old one")

    def test_what_a_move_cant_do(self):
        self.change("- BLK-1: move after BLK-3", "- BLK-1: move after BLK-2")
        self.lint_has("BLK-1 is also moved on line 6: a rule moves once in a change")
        self.change("- BLK-1: move after BLK-1")
        self.lint_has("a rule can't go after itself")
        self.change("- BLK-1: move after EVT-1")
        self.lint_has("EVT-1 is in another file: a rule moves only within its file")
        self.change("- BLK-2: move after BLK-3",
                    before="## Removed\n### BLK-2\n<!-- spec-base: 060b345d -->\nReason: x\n\n")
        self.lint_has("BLK-2 (Restructure): BLK-2 is under `## Removed`")

    def test_a_file_name_stays_inside_the_spec(self):
        for name in ("a/../blocks.md", "a//blocks.md", "a/./blocks.md"):
            self.change("- %s: add section `X` at the end" % name)
            self.lint_has("a file's name stays inside the spec folder")
        self.change("- ./blocks.md: add section `X` at the end")
        self.lint_has(FORMS)

    # merge

    def test_merge_matches_the_second_worked_example(self):
        self.expect(0, "merge", "--date", "2026-12-07", C42)
        shutil.copy(os.path.join(EXPECTED, C43), self.path("changes/" + C43))
        before = self.tree()
        self.expect(0, "merge", "--check", "changes/" + C43,
                    has=["would merge (restructured blocks.md; moved BLK-4)", "would write spec/blocks.md"])
        self.assertEqual(before, self.tree())
        self.expect(0, "merge", "--date", "2026-12-08", "changes/" + C43,
                    has=["merged (restructured blocks.md; moved BLK-4)"], lacks=["events.md"])
        with open(os.path.join(EXPECTED, "blocks-after-43.md"), encoding="utf-8") as f:
            self.assertEqual(self.read("spec/blocks.md"), f.read())
        self.assertTrue(os.path.exists(self.path("changes/archive/2026-12-08-" + C43)))
        self.expect(0, "lint", has=["0 changes in flight: clean"])

    def test_every_place_a_section_or_a_rule_can_go(self):
        self.change("- blocks.md: add section `Intro` at the start",
                    "- blocks.md: add section `Profiles` after BLK-1",
                    "- blocks.md: add section `Events` after section `Profiles`",
                    "- BLK-3: move to the start of section `Events`",
                    "- BLK-1: move to the end of section `Profiles`",
                    "- BLK-2: move after BLK-1",
                    "- blocks.md: add section `Last` at the end")
        self.expect(0, "merge", self.C, has=["merged (restructured blocks.md; moved BLK-3, BLK-1, BLK-2)"])
        self.assertEqual(self.read("spec/blocks.md"), BLOCKS_RESTRUCTURED)
        self.expect(0, "lint", has=["clean"])

    def test_an_added_rule_and_a_modified_rule_move(self):
        self.change("- blocks.md: add section `Hosts` after BLK-1",
                    "- BLK-6: move to the start of section `Hosts`",
                    "- BLK-1: move after BLK-6",
                    before="## Added\n### BLK-6: A host can hide the list.\n\n"
                           "## Modified\n### BLK-1: A member can block any other member.\n"
                           "Blocking takes effect at once.\n\n")
        self.expect(0, "stamp", self.C)
        self.expect(0, "merge", self.C)
        self.assertEqual(self.read("spec/blocks.md"), "# Blocks (BLK)\n\n## Visibility\n\n## Hosts\n\n"
                         "### BLK-6: A host can hide the list.\n\n### BLK-1: A member can block any other member.\n"
                         "Blocking takes effect at once.\n\n### BLK-2: A blocked member doesn't see the blocker's "
                         "profile.\n\n### BLK-3: A block does not hide attendance.\nBoth members still see each "
                         "other in an event's attendee list.\n")

    def test_a_generated_block_stays_byte_for_byte(self):
        def block(text):
            return text[text.index("<!-- spec-generated"):text.index("<!-- /spec-generated -->")]
        before = block(self.read("spec/events.md"))
        self.change("- events.md: rename section `Schema` to `Data`",
                    "- events.md: add section `Hosting` at the end",
                    "- EVT-1: move to the end of section `Data`",
                    "- EVT-2: move to the start of section `Hosting`")
        self.expect(0, "merge", self.C)
        text = self.read("spec/events.md")
        self.assertEqual(block(text), before)
        self.assertIn("## Data\n\n<!-- spec-generated", text)
        self.assertIn("<!-- /spec-generated -->\n\n### EVT-1:", text)
        self.assertTrue(text.endswith("## Hosting\n\n### EVT-2: An event has one host.\n"), text)
        self.expect(0, "lint", has=["clean"])

    def test_a_heading_in_code_or_a_generated_block_is_no_section(self):
        self.edit("spec/events.md", "### Not a rule: a heading inside a code block\n",
                  "### Not a rule: a heading inside a code block\n## Fenced\n")
        self.edit("spec/events.md", "| column | type |\n", "## Generated\n| column | type |\n")
        self.expect(0, "lint", has=["clean"])
        for name in ("Fenced", "Generated"):
            self.change("- events.md: rename section `%s` to `X`" % name)
            self.refused("no section `%s` in spec/events.md" % name)
            self.change("- events.md: add section `%s` at the end" % name)
            self.expect(0, "merge", "--check", self.C)

    def test_merge_without_restructure_lines_is_unchanged(self):
        self.expect(0, "merge", "--date", "2026-12-07", C42, has=["merged (added BLK-4; modified BLK-3; removed BLK-2)"])
        with open(os.path.join(EXPECTED, "blocks-after-42.md"), encoding="utf-8") as f:
            self.assertEqual(self.read("spec/blocks.md"), f.read())

    # refusals

    def test_a_file_or_section_that_isnt_there(self):
        self.change("- nope.md: add section `X` at the end")
        self.refused("nope.md (Restructure): no spec file spec/nope.md")
        self.change("- Blocks.md: add section `X` at the end")
        self.refused("Blocks.md (Restructure): no spec file spec/Blocks.md")
        self.change("- blocks.md: rename section `Nope` to `X`")
        self.refused("blocks.md (Restructure): no section `Nope` in spec/blocks.md")
        self.change("- BLK-1: move to the end of section `Later`", "- blocks.md: add section `Later` at the end")
        self.refused("BLK-1 (Restructure): no section `Later` in spec/blocks.md")

    def test_a_name_the_file_repeats(self):
        self.edit("spec/blocks.md", "### BLK-3", "## visibility\n\n### BLK-3")
        self.change("- blocks.md: rename section `Visibility` to `Members`")
        self.refused("`Visibility` names 2 sections in spec/blocks.md; a change can't tell them apart")
        self.change("- BLK-1: move to the end of section `visibility`")
        self.refused("`visibility` names 2 sections in spec/blocks.md")

    def test_a_name_the_file_already_has(self):
        for name in ("Visibility", "VISIBILITY"):
            self.change("- blocks.md: add section `%s` at the end" % name)
            self.refused("blocks.md (Restructure): spec/blocks.md already has a section `%s`" % name)
        self.edit("spec/blocks.md", "### BLK-3", "## Other\n\n### BLK-3")
        self.change("- blocks.md: rename section `Other` to `visibility`")
        self.refused("spec/blocks.md already has a section `visibility`")

    def test_a_stale_title(self):
        self.change("- blocks.md: retitle `Blocking (BLK)` to `Blocks and mutes (BLK)`")
        self.refused("spec/blocks.md's title is `Blocks (BLK)`, not `Blocking (BLK)`")

    def test_a_rule_that_isnt_there(self):
        self.change("- BLK-77: move after BLK-1")
        self.refused("BLK-77 (Restructure): BLK-77, which isn't a rule in spec")
        self.change("- BLK-5: move after BLK-1")
        self.refused("BLK-5 (Restructure): BLK-5, which was removed by changes/archive/2026-11-30-37-profile-privacy.md")
        self.change("- HST-1: move after HST-2")
        self.refused("HST-1 (Restructure): HST-1, which isn't a rule in spec")

    def test_after_a_rule_this_change_removes_or_another_files(self):
        removed = "## Removed\n### BLK-2\n<!-- spec-base: 060b345d -->\nReason: x\n\n"
        self.change("- BLK-3: move after BLK-2", before=removed)
        self.refused("BLK-3 (Restructure): after BLK-2, which this change removes")
        self.change("- blocks.md: add section `X` after BLK-2", before=removed)
        self.refused("blocks.md (Restructure): after BLK-2, which this change removes")
        self.change("- blocks.md: add section `X` after EVT-1")
        self.refused("blocks.md (Restructure): after EVT-1, which isn't a rule in spec/blocks.md")

    def test_a_moved_spec_after_anchor(self):
        added = "## Added\n### BLK-6: A host can hide the list.\n<!-- spec-after: BLK-1 -->\n\n"
        self.change("- BLK-1: move after BLK-3", before=added)
        self.refused("BLK-1 (Restructure): BLK-1 is BLK-6's spec-after; move BLK-6 too, or point its spec-after "
                     "at a rule that stays")
        self.change("- BLK-1: move after BLK-3", "- BLK-6: move after BLK-1", before=added)
        self.expect(0, "merge", self.C)
        self.assertTrue(self.read("spec/blocks.md").endswith("### BLK-1: A member can block another member.\n"
                                                             "Blocking takes effect at once and needs no approval "
                                                             "from the blocked member.\n\n"
                                                             "### BLK-6: A host can hide the list.\n"))

    def test_every_refusal_is_listed(self):
        self.change("- nope.md: add section `X` at the end", "- blocks.md: rename section `Nope` to `X`",
                    "- blocks.md: retitle `Blocking (BLK)` to `X (BLK)`", "- BLK-77: move after BLK-1",
                    before="## Added\n### BLK-1: Taken.\n\n")
        self.refused("BLK-1 (Added): BLK-1 is in use", "no spec file spec/nope.md", "no section `Nope`",
                     "title is `Blocks (BLK)`", "BLK-77, which isn't a rule")

    def test_a_change_that_changes_nothing_is_refused(self):
        self.change("- BLK-2: move after BLK-1")
        self.refused("the change leaves the spec as it is: there's nothing to merge")

    def test_an_unchanged_modified_rule_is_refused(self):
        self.change("- blocks.md: add section `X` at the end",
                    before="## Modified\n### BLK-2: A blocked member doesn't see the blocker's profile.\n\n")
        self.expect(0, "stamp", self.C)
        self.refused("BLK-2 (Modified): the new text is the rule as it stands; take it out of the change")

    def test_refusals_print_names_escaped(self):
        self.change("- blocks.md: retitle `Blocking (BLK)` to `X (BLK)`")
        self.edit("spec/blocks.md", "# Blocks (BLK)", "# Blocks\u202e (BLK)")
        self.refused("title is `Blocks\\u202e (BLK)`")
        self.assertNotIn("\u202e", self.out)

    # diff

    def test_diff_prints_rule_text_escaped(self):
        self.edit(C42, "Neither member sees the mark.", "Neither member sees the mark.\x1b[2K")
        self.expect(0, "diff", C42, has=["Neither member sees the mark.\\x1b[2K"])
        self.assertNotIn("\x1b", self.out)
        self.edit(C42, "Only the host sees the mark", "Only the host\x1b[2K sees the mark")
        self.expect(0, "diff", C42, has=["+Both members still see each other in an event's attendee list. "
                                         "Only the host\\x1b[2K sees the mark"])
        self.assertNotIn("\x1b", self.out)

    def test_diff_shows_each_restructured_outline(self):
        self.expect(0, "merge", C42)
        shutil.copy(os.path.join(EXPECTED, C43), self.path("changes/" + C43))
        self.expect(0, "diff", "changes/" + C43, has=[
            "--- spec/blocks.md outline now", "-# Blocks (BLK)", "+# Blocking (BLK)", "-## Visibility",
            "+## Members", " ### BLK-3\n+## Hosts\n ### BLK-4"])

    def test_diff_of_a_restructure_merge_would_refuse(self):
        self.change("- blocks.md: rename section `Nope` to `X`")
        self.expect(1, "diff", self.C, has=["??? changes/60-r.md: the merge would refuse it:", "no section `Nope`"])


class FileOps(Repo):
    """`- <file>: move to <path>` and `- <file>: delete`: lint on their own, merge after every other edit, and
    each refusal writes nothing, folders included."""
    C = "changes/60-r.md"
    REMOVE_GST = "## Removed\n### GST-1\n<!-- spec-base: 1ed09af6 -->\nReason: x\n\n"

    def change(self, *lines, before="", path=None, n=60):
        self.write(path or self.C, "# R\n\nIssue: #%d\n\n%s## Restructure\n%s\n" % (n, before, "\n".join(lines)))

    def lint_has(self, *has):
        self.expect(1, "lint", has=has)

    def folders(self):
        return sorted(os.path.relpath(r, self.d) for r, _, _ in os.walk(self.d) if ".git" not in r.split(os.sep))

    def refused(self, *has):
        before, dirs = self.tree(), self.folders()
        self.expect(1, "merge", self.C, has=("changes/60-r.md: nothing merged",) + has)
        self.assertEqual(before, self.tree(), "a refused merge wrote something")
        self.assertEqual(dirs, self.folders(), "a refused merge made or removed a folder")

    def in_process(self, *argv, after_plan=None, recheck=None):
        """Runs spec.py in this process, so a test can change the disk between planning and writing."""
        import contextlib
        import io
        mod = load_script()
        plan = mod.plan_merge

        def planned(*a, **k):
            out = plan(*a, **k)
            if after_plan:
                after_plan()
            return out
        mod.plan_merge = planned
        if recheck:
            mod.recheck = recheck
        buf, cwd = io.StringIO(), os.getcwd()
        os.chdir(self.d)
        try:
            with contextlib.redirect_stdout(buf):
                rc = mod.main(list(argv))
        finally:
            os.chdir(cwd)
        self.out = buf.getvalue()
        return rc

    # lint

    def test_file_lines_lint_clean(self):
        self.change("- blocks.md: move to people/blocking.md", "- guests.md: delete",
                    "- people/blocking.md: add section `Hosts` at the end", before=self.REMOVE_GST)
        self.expect(0, "lint", has=["2 changes in flight: clean"])

    def test_what_a_file_line_cant_do(self):
        cases = [
            (("- blocks.md: move to a/../x.md",), "a file's name stays inside the spec folder"),
            (("- blocks.md: move to a//x.md",), "a file's name stays inside the spec folder"),
            (("- blocks.md: move to blocks.md",), "blocks.md (Restructure): the new path is the old one"),
            (("- blocks.md: move to Blocks.md",), "Blocks.md differs from blocks.md only in case or Unicode form"),
            (("- open-questions.md: move to oq.md",), "the open questions file stays where the config names it"),
            (("- open-questions.md: delete",), "the open questions file stays where the config names it"),
            (("- Open-Questions.md: delete",), "the open questions file stays where the config names it"),
            (("- blocks.md: move to open-questions.md",), "open-questions.md is the open questions file's name"),
            (("- blocks.md: move to OPEN-questions.md",), "OPEN-questions.md is the open questions file's name"),
            (("- blocks.md: move to a.md", "- blocks.md: move to b.md"),
             "changes/60-r.md:7: blocks.md (Restructure): blocks.md moves to a.md on line 6: a file moves or is "
             "deleted once in a change"),
            (("- guests.md: delete", "- guests.md: delete"),
             "guests.md is deleted on line 6: a file moves or is deleted once in a change"),
            (("- guests.md: delete", "- guests.md: move to g.md"), "guests.md is deleted on line 6: a file moves"),
            (("- blocks.md: move to a.md", "- blocks.md: add section `X` at the end"),
             "blocks.md moves to a.md on line 6; name it by its new path"),
            (("- guests.md: delete", "- guests.md: add section `X` at the end"), "guests.md is deleted on line 6"),
            (("- blocks.md: move to a.md", "- a.md: move to b.md"),
             "a.md (Restructure): a.md is where line 6 moves a file: a file moves or is deleted once in a change"),
            (("- blocks.md: move to a.md", "- A.md: delete"), "A.md is where line 6 moves a file"),
            (("- blocks.md: move to x.md", "- guests.md: move to X.md"),
             "guests.md (Restructure): line 6 moves a file to X.md too"),
        ]
        for lines, why in cases:
            self.change(*lines)
            self.lint_has(why)
        hosts = "## New files\n- hosts.md: Hosts (HST)\n\n"
        for line, why in (("- hosts.md: move to h.md", "hosts.md is a new file in this change: give it the name"),
                          ("- Hosts.md: delete", "Hosts.md is a new file in this change"),
                          ("- blocks.md: move to HOSTS.md", "hosts.md is also a new file under `## New files`")):
            self.change(line, before=hosts)
            self.lint_has(why)

    # merge

    def test_merge_matches_the_third_worked_example(self):
        self.expect(0, "merge", "--date", "2026-12-07", C42)
        for c, date in ((C43, "2026-12-08"), (C44, "2026-12-09")):
            shutil.copy(os.path.join(EXPECTED, c), self.path("changes/" + c))
            if c == C43:
                self.expect(0, "merge", "--date", date, "changes/" + c)
        before = self.tree()
        self.expect(0, "merge", "--check", "changes/" + C44, has=[
            "would merge (removed GST-1; moved file blocks.md to blocking.md; deleted file guests.md); nothing written",
            "  would move spec/blocks.md to spec/blocking.md\n  would delete spec/guests.md\n  would move it to"],
            lacks=["would write"])
        self.assertEqual(before, self.tree())
        self.expect(0, "merge", "--date", "2026-12-09", "changes/" + C44, has=[
            "merged (removed GST-1; moved file blocks.md to blocking.md; deleted file guests.md)",
            "  moved spec/blocks.md to spec/blocking.md\n  deleted spec/guests.md\n  moved it to "
            "changes/archive/2026-12-09-" + C44], lacks=["wrote"])
        with open(os.path.join(EXPECTED, "blocks-after-43.md"), encoding="utf-8") as f:
            self.assertEqual(self.read("spec/blocking.md"), f.read())
        self.assertEqual(sorted(os.listdir(self.path("spec"))), ["blocking.md", "events.md", "open-questions.md"])
        self.expect(0, "lint", has=["3 spec files, 6 rules, 0 changes in flight: clean"])

    def test_a_move_into_new_folders_and_lines_after_it(self):
        self.change("- blocks.md: retitle `Blocks (BLK)` to `Blocking (BLK)`",
                    "- blocks.md: move to people/safety/blocking.md",
                    "- people/safety/blocking.md: add section `Hosts` at the end",
                    "- BLK-6: move to the end of section `Hosts`", "- BLK-3: move after BLK-6",
                    before="## Added\n### BLK-6: A host can hide the list.\n\n"
                           "## Modified\n### BLK-1: A member can block any other member.\n\n")
        self.expect(0, "stamp", self.C)
        self.expect(0, "merge", self.C, has=["moved file blocks.md to people/safety/blocking.md",
                                             "  moved spec/blocks.md to spec/people/safety/blocking.md"])
        self.assertFalse(os.path.exists(self.path("spec/blocks.md")))
        self.assertEqual(self.read("spec/people/safety/blocking.md"), "# Blocking (BLK)\n\n## Visibility\n\n"
                         "### BLK-1: A member can block any other member.\n\n### BLK-2: A blocked member doesn't see "
                         "the blocker's profile.\n\n## Hosts\n\n### BLK-6: A host can hide the list.\n\n"
                         "### BLK-3: A block does not hide attendance.\nBoth members still see each other in an "
                         "event's attendee list.\n")
        self.expect(0, "lint", has=["clean"])
        # A later change edits its rules by ID, wherever the file now is, but a line naming the old path is stale.
        self.change("- blocks.md: add section `X` at the end", n=61, path="changes/61-r.md",
                    before="## Modified\n### BLK-2: A blocked member sees nothing of the blocker.\n\n")
        self.expect(0, "stamp", "changes/61-r.md")
        self.expect(1, "merge", "changes/61-r.md", has=["blocks.md (Restructure): no spec file spec/blocks.md"])
        self.change(n=61, path="changes/61-r.md",
                    before="## Modified\n### BLK-2: A blocked member sees nothing of the blocker.\n\n")
        self.edit("changes/61-r.md", "## Restructure\n\n", "")
        self.expect(0, "stamp", "changes/61-r.md")
        self.expect(0, "merge", "changes/61-r.md", has=["wrote spec/people/safety/blocking.md"])

    def test_a_moved_file_keeps_its_mode(self):
        os.chmod(self.path("spec/blocks.md"), 0o640)
        self.change("- blocks.md: move to blocking.md")
        self.expect(0, "merge", self.C)
        self.assertEqual(stat.S_IMODE(os.stat(self.path("spec/blocking.md")).st_mode), 0o640)

    def test_a_delete_after_removing_the_rules(self):
        self.change("- guests.md: delete", before=self.REMOVE_GST)
        self.expect(0, "merge", "--date", "2026-12-07", self.C, has=["merged (removed GST-1; deleted file guests.md)",
                                                                     "  deleted spec/guests.md"])
        self.assertFalse(os.path.exists(self.path("spec/guests.md")))
        self.expect(0, "lint", has=["3 spec files, 6 rules"])
        # Its prefix and IDs stay taken.
        self.write("changes/61-a.md", "# A\n\nIssue: #61\n\n## New files\n- guests.md: Guests (GST)\n\n"
                   "## Added\n### GST-2: A rule.\n")
        self.expect(1, "merge", "changes/61-a.md", has=["guests.md (New files): prefix GST is taken",
                                                        "GST-2 (Added): no spec file has the prefix GST"])
        self.write("changes/61-a.md", "# A\n\nIssue: #61\n\n## Added\n### GST-1: A rule.\n")
        self.expect(1, "merge", "changes/61-a.md", has=["GST-1 (Added): no spec file has the prefix GST"])

    def test_a_delete_alone_once_earlier_changes_emptied_the_file(self):
        self.write("changes/61-r.md", "# R\n\nIssue: #61\n\n" + self.REMOVE_GST)
        self.expect(0, "merge", "changes/61-r.md")
        self.assertEqual(self.read("spec/guests.md"), "# Guests (GST)\n\n## Invitations\n")
        self.change("- guests.md: delete")
        self.expect(0, "merge", self.C, has=["merged (deleted file guests.md)"])
        self.assertFalse(os.path.exists(self.path("spec/guests.md")))

    def test_emptied_folders_go_and_the_spec_folder_stays(self):
        self.change("- blocks.md: move to a/b/blocks.md")
        self.expect(0, "merge", self.C)
        self.change("- a/b/blocks.md: move to blocks.md", n=61, path="changes/61-r.md")
        self.expect(0, "merge", "changes/61-r.md")
        self.assertFalse(os.path.exists(self.path("spec/a")))
        self.write("spec/sub/keep.txt", "x\n")
        self.write("spec/sub/deeper/x.md", "# X (XX)\n\n## S\n")
        self.change("- sub/deeper/x.md: delete", n=62, path="changes/62-r.md")
        self.expect(0, "merge", "changes/62-r.md")
        self.assertFalse(os.path.exists(self.path("spec/sub/deeper")))
        self.assertTrue(os.path.exists(self.path("spec/sub/keep.txt")))
        for p in ("spec/sub/keep.txt", "spec/events.md", "spec/blocks.md", "spec/open-questions.md"):
            os.remove(self.path(p))
        os.rmdir(self.path("spec/sub"))
        self.change("- guests.md: delete", n=63, path="changes/63-r.md", before=self.REMOVE_GST)
        self.expect(0, "merge", "changes/63-r.md")
        self.assertEqual(os.listdir(self.path("spec")), [])

    # refusals

    def test_a_new_path_thats_taken(self):
        self.write("spec/Notes.md/readme.txt", "x\n")
        self.write("spec/sub/readme.txt", "x\n")
        for target, why in (("events.md", "spec/events.md already exists"),
                            ("Events.md", "spec/Events.md already exists (names are compared as a Mac's disk "
                                          "compares them: case and Unicode form ignored)"),
                            ("notes.md", "spec/notes.md already exists"),
                            ("events.md/x.md", "events.md is a file, not a folder"),
                            ("EVENTS.md/x.md", "EVENTS.md is a file, not a folder"),
                            ("Sub/blocks.md", "the folder spec/Sub is spec/sub on disk; spell it the same")):
            self.change("- blocks.md: move to %s" % target)
            self.refused("blocks.md (Restructure): " + why)

    def test_a_new_file_where_another_line_moves_or_a_folder_is_spelled_otherwise(self):
        self.write("spec/sub/readme.txt", "x\n")
        self.change("- blocks.md: move to x.md", before="## New files\n- x.md/a.md: A (AA)\n- Sub/b.md: B (BB)\n"
                    "- Events.md: E (EE)\n\n")
        self.refused("x.md/a.md (New files): x.md is a file, not a folder",
                     "Sub/b.md (New files): the folder spec/Sub is spec/sub on disk; spell it the same",
                     "Events.md (New files): spec/Events.md already exists")
        self.change("- blocks.md: move to x.md/b.md", before="## New files\n- x.md: X (XX)\n\n")
        self.refused("blocks.md (Restructure): x.md is a file, not a folder")

    def test_new_paths_that_spell_one_folder_two_ways(self):
        self.change("- blocks.md: move to Sub/blocks.md", "- guests.md: move to sub/guests.md")
        self.refused("guests.md (Restructure): the folder sub in sub/guests.md, but another of this change's new "
                     "paths spells it Sub; spell it the same")
        self.change("- blocks.md: move to people/Safety/blocks.md",
                    before="## New files\n- People/notes.md: Notes (NTE)\n- people/safety/x.md: X (XX)\n\n")
        self.refused("people/safety/x.md (New files): the folder people, but another of this change's new paths "
                     "spells it People", "blocks.md (Restructure): the folder people in people/Safety/blocks.md, but",
                     "blocks.md (Restructure): the folder people/Safety in people/Safety/blocks.md, but another of "
                     "this change's new paths spells it people/safety")
        self.change("- blocks.md: move to sub/blocks.md", "- guests.md: move to sub/guests.md")
        self.expect(0, "merge", self.C)

    def test_a_failure_after_the_new_files_leaves_no_temp_files(self):
        self.change("- guests.md: delete", before=self.REMOVE_GST + "## Modified\n### BLK-1: A member can block "
                    "any other member.\n\n")
        self.expect(0, "stamp", self.C)
        real = os.replace

        def fail(src, dst):
            if os.path.basename(src).startswith(".spec-"):
                raise OSError("disk full")
            return real(src, dst)
        os.replace = fail
        try:
            rc = self.in_process("merge", self.C)
        finally:
            os.replace = real
        self.assertEqual(rc, 1, self.out)
        self.assertIn("merged only in part: disk full", self.out)
        self.assertIn("removing the files it made", self.out)
        self.assertEqual([n for n in os.listdir(self.path("spec")) if n.startswith(".spec-")], [])
        self.assertTrue(os.path.exists(self.path("spec/guests.md")))
        self.assertTrue(os.path.exists(self.path(self.C)))

    def test_a_delete_of_a_file_with_rules(self):
        self.change("- blocks.md: delete")
        self.refused("blocks.md (Restructure): spec/blocks.md still holds BLK-1, BLK-2, BLK-3: remove them under "
                     "`## Removed`")
        self.change("- guests.md: delete", before=self.REMOVE_GST + "## Added\n### GST-2: A guest signs in.\n\n")
        self.refused("guests.md (Restructure): spec/guests.md still holds GST-2: remove it under `## Removed`")

    def test_a_file_with_a_generated_marker_stays(self):
        for line in ("- events.md: move to e.md", "- events.md: delete"):
            self.change(line)
            self.refused("events.md (Restructure): spec/events.md holds a generated block (a `spec-generated` "
                         "marker), which spec.py doesn't move or delete")
        self.write("spec/notes.md", "# Notes (NTE)\n\n### NTE-1: A rule.\n```\n<!-- spec-generated: x -->\n```\n")
        self.expect(0, "lint", has=["clean"])
        self.change("- notes.md: move to n.md")
        self.refused("spec/notes.md holds a generated block")

    def test_a_delete_that_leaves_a_citation(self):
        self.edit("spec/blocks.md", "needs no approval from the blocked member.",
                  "needs no approval from the blocked member. A guest (GST-1) can't be blocked.")
        self.change("- guests.md: delete", before=self.REMOVE_GST)
        self.refused("the merged spec doesn't lint clean:", "BLK-1 cites GST-1")

    def test_writing_is_rechecked_after_planning(self):
        outside = os.path.join(self.tmp, "outside")
        os.mkdir(outside)
        self.change("- blocks.md: move to people/blocks.md")
        rc = self.in_process("merge", self.C, after_plan=lambda: os.symlink(outside, self.path("spec/people")))
        self.assertEqual(rc, 1, self.out)
        self.assertIn("spec/people is a link or a file now, not a folder", self.out)
        self.assertEqual(os.listdir(outside), [])
        self.assertTrue(os.path.exists(self.path("spec/blocks.md")))
        os.remove(self.path("spec/people"))
        self.change("- blocks.md: move to blocking.md")
        rc = self.in_process("merge", self.C, after_plan=lambda: self.write("spec/blocking.md", "mine\n"))
        self.assertEqual(rc, 1, self.out)
        self.assertIn("spec/blocking.md exists now", self.out)
        self.assertEqual(self.read("spec/blocking.md"), "mine\n")

    def test_a_file_that_appears_at_the_last_moment_is_never_overwritten(self):
        self.change("- blocks.md: move to people/blocking.md", "- guests.md: delete",
                    before=self.REMOVE_GST + "## Modified\n### BLK-1: A member can block any other member.\n\n")
        self.expect(0, "stamp", self.C)
        before, dirs = self.tree(), self.folders()

        def plant():
            os.mkdir(self.path("spec/people"))
            self.write("spec/people/blocking.md", "mine\n")
        rc = self.in_process("merge", self.C, after_plan=plant, recheck=lambda *a: [])
        self.assertEqual(rc, 1, self.out)
        self.assertIn("nothing merged", self.out)
        self.assertIn("can't write", self.out)
        self.assertEqual(self.read("spec/people/blocking.md"), "mine\n")
        os.remove(self.path("spec/people/blocking.md"))
        os.rmdir(self.path("spec/people"))
        self.assertEqual(before, self.tree())
        self.assertEqual(dirs, self.folders())

    # diff

    def test_diff_shows_moved_and_deleted_files(self):
        self.change("- blocks.md: move to blocking.md", "- blocking.md: add section `Hosts` at the end",
                    "- guests.md: delete", before=self.REMOVE_GST)
        self.expect(0, "diff", self.C, has=[
            "spec/blocks.md moves to spec/blocking.md (Restructure)\nspec/guests.md is deleted (Restructure)",
            "--- spec/blocks.md outline now\n+++ spec/blocking.md outline after changes/60-r.md",
            "+## Hosts", "--- spec/guests.md outline now\n+++ spec/guests.md deleted by changes/60-r.md",
            "-# Guests (GST)"])


class Gate(Repo):
    def gate(self, rc, files, *args, has=()):
        self.write("../changed.txt", "\n".join(files) + "\n")
        self.expect(rc, "gate", "--files", "../changed.txt", *args, has=has)

    def test_docs_only(self):
        self.gate(0, ["README.md", "docs/guide/setup.txt"], has=["no behavior files changed"])

    def test_code_without_spec_fails(self):
        self.gate(1, ["src/blocks.ts", "README.md"], has=["gate: fail, 1 behavior files changed", "  src/blocks.ts",
                                                          "label the PR no-spec-impact"])

    def test_a_change_file_is_not_the_spec(self):
        self.gate(1, ["src/blocks.ts", "changes/42-hosts-see-blocks.md"])

    def test_code_with_spec_passes(self):
        self.gate(0, ["src/blocks.ts", "spec/blocks.md", "changes/archive/2026-12-07-42-hosts-see-blocks.md"],
                  has=["the spec changed with them"])

    def test_label_needs_a_reason(self):
        self.gate(1, ["src/blocks.ts"], "--labels", "bug,no-spec-impact",
                  has=["labeled no-spec-impact but its description has no `No spec impact: <reason>` line"])
        self.write("../body.txt", "Refactor.\n\nNo spec impact: renames a private helper.\n")
        self.gate(0, ["src/blocks.ts"], "--labels", "bug,no-spec-impact", "--pr-body", "../body.txt",
                  has=["labeled no-spec-impact: renames a private helper."])

    def test_reason_without_label_fails(self):
        self.write("../body.txt", "No spec impact: trust me.\n")
        self.gate(1, ["src/blocks.ts"], "--pr-body", "../body.txt")

    def test_repo_sets_label_and_what_isnt_behavior(self):
        self.write(".spec.json", '{"spec": "spec", "changes": "changes", "label": "spec-ok", '
                                 '"not_behavior": ["**/*.md", ".github/**"]}')
        self.gate(0, [".github/workflows/ci.yml"])
        self.gate(1, ["docs/guide/setup.txt"])
        self.write("../body.txt", "No spec impact: x\n")
        self.gate(0, ["src/a.ts"], "--labels", "spec-ok", "--pr-body", "../body.txt")

    def test_base_from_git(self):
        git = self.git
        self.on_branch()
        self.write("src/blocks.ts", "export {}\n")
        git("add", "-A")
        git("commit", "-qm", "code")
        self.expect(1, "gate", "--base", "main", has=["  src/blocks.ts"])
        self.expect(0, "merge", C42)
        git("add", "-A")
        git("commit", "-qm", "merge the change")
        self.expect(0, "gate", "--base", "main", has=["the spec changed with them",
                                                     "the spec is the merge base's with 1 archived changes merged in"])
        self.expect(2, "gate", "--base=--output=x", has=["--base takes a ref"])

    def git(self, *a):
        subprocess.run(["git"] + list(a), cwd=self.d, check=True, capture_output=True, env=dict(os.environ, **GIT_ENV))

    def on_branch(self):
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.git("switch", "-qc", "work")

    def commit(self, msg="x"):
        self.git("add", "-A")
        self.git("commit", "-qm", msg)

    HAND = "the spec changed other than through spec.py merge"

    def test_a_hand_edit_to_the_spec_fails(self):
        self.on_branch()
        self.write("src/blocks.ts", "export {}\n")
        self.edit("spec/blocks.md", "takes effect at once", "takes effect within a day")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[self.HAND, "spec/blocks.md:6: differs from the merge base's spec"],
                    lacks=["gate: pass"])

    def test_a_hand_edit_fails_with_no_behavior_or_with_the_label(self):
        self.on_branch()
        self.edit("spec/blocks.md", "takes effect at once", "takes effect within a day")
        self.write("README.md", "docs\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[self.HAND, "spec/blocks.md:6"], lacks=["gate: pass"])
        self.write("src/a.ts", "x\n")
        self.commit()
        self.write("../body.txt", "No spec impact: a refactor.\n")
        self.expect(1, "gate", "--base", "main", "--labels", "no-spec-impact", "--pr-body", "../body.txt",
                    has=[self.HAND], lacks=["gate: pass"])

    def test_a_hand_edit_beside_a_real_merge_fails(self):
        self.on_branch()
        self.write("src/blocks.ts", "export {}\n")
        self.expect(0, "merge", C42)
        self.edit("spec/blocks.md", "Neither member sees the mark.", "Neither member sees the mark, ever.")
        self.edit("spec/events.md", "who said yes.", "who said yes or maybe.")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[self.HAND, "spec/blocks.md:12:", "spec/events.md:5:"],
                    lacks=["gate: pass"])

    def test_a_spec_file_added_or_deleted_by_hand_fails(self):
        self.on_branch()
        self.write("spec/extra.md", "# Extra (EXT)\n\n### EXT-1: A rule nobody merged.\n")
        os.remove(self.path("spec/open-questions.md"))
        self.write("spec/notes.txt", "x\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[
            "spec/notes.txt: spec.py merge writes only .md files to the spec"])
        os.remove(self.path("spec/notes.txt"))
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["spec/extra.md: added, but no archived change makes it",
                                                     "spec/open-questions.md: deleted, but no archived change the PR adds moves or deletes it"])

    def test_an_archived_change_on_the_base_is_never_edited_or_deleted(self):
        arch = "changes/archive/2026-11-30-37-profile-privacy.md"
        self.on_branch()
        self.edit(arch, "Reason: a bio", "Reason: the bio")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[self.HAND, arch + ": an archived change was edited"])
        os.remove(self.path(arch))
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[arch + ": an archived change was deleted"])
        self.git("reset", "-q", "--hard", "main")
        os.makedirs(self.path("changes/archive/old"))
        self.git("mv", arch, "changes/archive/old/x.md")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[arch + ": an archived change was deleted"])

    def test_an_archived_change_merge_would_refuse_fails(self):
        self.on_branch()
        self.write("src/blocks.ts", "export {}\n")
        self.expect(0, "merge", "--date", "2026-12-07", C42)
        self.edit("changes/archive/2026-12-07-42-hosts-see-blocks.md", "<!-- spec-base: bd0e90e7 -->",
                  "<!-- spec-base: 0000beef -->")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[
            "changes/archive/2026-12-07-42-hosts-see-blocks.md: spec.py merge refuses it here:",
            "BLK-3 changed after this change was stamped (base 0000beef"])

    def change(self, n, rule, after=None):
        self.write("changes/%d-c.md" % n, "# C%d\n\nIssue: #%d\n\n## Added\n### %s\n%s" % (
            n, n, rule, "<!-- spec-after: %s -->\n" % after if after else ""))

    def test_changes_merged_out_of_name_order_pass(self):
        self.on_branch()
        self.write("src/a.ts", "x\n")
        self.change(50, "BLK-6: A host can hide the list.")
        self.change(51, "BLK-7: A member can see who blocked them.")
        self.expect(0, "merge", "--date", "2026-12-07", "changes/51-c.md")
        self.expect(0, "merge", "--date", "2026-12-07", "changes/50-c.md")
        self.commit()
        self.expect(0, "gate", "--base", "main", has=[
            "with 2 archived changes merged in (in the order changes/archive/2026-12-07-51-c.md, "
            "changes/archive/2026-12-07-50-c.md)", "the spec changed with them"])

    def test_issue_numbers_order_as_numbers(self):
        self.on_branch()
        self.write("src/a.ts", "x\n")
        self.change(9, "BLK-6: A host can hide the list.")
        self.change(10, "BLK-7: A member can see who blocked them.")
        self.expect(0, "merge", "--date", "2026-12-07", "changes/9-c.md")
        self.expect(0, "merge", "--date", "2026-12-07", "changes/10-c.md")
        self.commit()
        self.expect(0, "gate", "--base", "main", has=["with 2 archived changes merged in\n"])

    def test_past_five_changes_only_name_order_is_tried(self):
        self.on_branch()
        self.write("src/a.ts", "x\n")
        for n in range(50, 56):
            self.change(n, "BLK-%d: Rule %d." % (n - 44, n))
        for n in [55] + list(range(50, 55)):
            self.expect(0, "merge", "--date", "2026-12-07", "changes/%d-c.md" % n)
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["spec/blocks.md:", "the only order the gate tries past 5"])

    def test_generated_block_contents_dont_count(self):
        self.on_branch()
        self.edit("spec/events.md", '| attending | boolean, previously "maybe"; no longer null |',
                  "| attending | boolean |\n| host | text |")
        self.commit()
        self.expect(0, "gate", "--base", "main", has=["no behavior files changed",
                                                     "spec/events.md: a generated block's contents changed"])
        self.write("src/schema.sql", "x\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["spec holds no merged change the gate could confirm"], lacks=[self.HAND])
        self.expect(0, "merge", C42)
        self.commit()
        self.expect(0, "gate", "--base", "main", has=["the spec changed with them"])

    def test_a_generated_marker_counts(self):
        self.on_branch()
        self.edit("spec/events.md", "<!-- spec-generated: npm run spec:schema -->", "<!-- spec-generated: sh x.sh -->")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[self.HAND, "spec/events.md:17:"])
        self.git("reset", "-q", "--hard", "main")
        self.edit("spec/events.md", "<!-- /spec-generated -->\n", "")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[self.HAND, "spec/events.md:"])

    def test_text_after_a_block_that_never_closes_counts(self):
        self.edit("spec/events.md", "<!-- /spec-generated -->\n", "")
        self.on_branch()
        self.write("spec/events.md", self.read("spec/events.md") + "\n### EVT-9: A rule nobody merged.\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[self.HAND, "differs from the merge base's spec"])

    def test_an_archived_change_that_changes_nothing(self):
        self.on_branch()
        self.write("changes/archive/2026-12-07-60-same.md",
                   "# Same\n\nIssue: #60\n\n## Restructure\n- BLK-2: move after BLK-1\n")
        self.write("src/a.ts", "x\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["2026-12-07-60-same.md: spec.py merge refuses it here:",
                                                     "the change leaves the spec as it is"])
        self.git("reset", "-q", "--hard", "main")
        self.write("changes/61-there.md", "# There\n\nIssue: #61\n\n## Restructure\n"
                   "- blocks.md: rename section `Visibility` to `Members`\n")
        self.write("changes/62-back.md", "# Back\n\nIssue: #62\n\n## Restructure\n"
                   "- blocks.md: rename section `Members` to `Visibility`\n")
        self.expect(0, "merge", "--date", "2026-12-07", "changes/61-there.md")
        self.expect(0, "merge", "--date", "2026-12-07", "changes/62-back.md")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["the archived changes this PR adds change nothing in the spec"])

    RESTRUCTURE = ("# R\n\nIssue: #%d\n\n## Restructure\n- blocks.md: retitle `Blocks (BLK)` to `Blocking (BLK)`\n"
                   "- blocks.md: rename section `Visibility` to `Members`\n- blocks.md: add section `Hosts` at the end\n"
                   "- BLK-3: move to the end of section `Hosts`\n")

    def test_a_merged_restructure_passes_and_the_same_edit_by_hand_fails(self):
        self.on_branch()
        self.write("changes/60-r.md", self.RESTRUCTURE % 60)
        self.expect(0, "merge", "changes/60-r.md")
        merged = self.read("spec/blocks.md")
        self.assertIn("## Hosts\n\n### BLK-3", merged)
        self.commit()
        self.expect(0, "gate", "--base", "main", has=["the spec is the merge base's with 1 archived changes merged in",
                                                     "gate: pass, no behavior files changed"])
        self.git("reset", "-q", "--hard", "main")
        self.write("spec/blocks.md", merged)
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[self.HAND, "spec/blocks.md:1: differs from the merge base's spec"], lacks=["gate: pass"])

    def test_a_restructure_with_a_hand_edit_beside_it_fails(self):
        self.on_branch()
        self.write("changes/60-r.md", self.RESTRUCTURE % 60)
        self.expect(0, "merge", "changes/60-r.md")
        self.edit("spec/blocks.md", "## Hosts\n", "## Hosts and guests\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[self.HAND, "differs from the merge base's spec"],
                    lacks=["gate: pass"])

    def test_restructures_merged_out_of_name_order_pass(self):
        self.on_branch()
        self.write("changes/51-r.md", "# R\n\nIssue: #51\n\n## Restructure\n- blocks.md: add section `Hosts` at the end\n")
        self.write("changes/50-r.md", "# R\n\nIssue: #50\n\n## Restructure\n- BLK-1: move to the end of section `Hosts`\n")
        self.expect(0, "merge", "--date", "2026-12-07", "changes/51-r.md")
        self.expect(0, "merge", "--date", "2026-12-07", "changes/50-r.md")
        self.commit()
        self.expect(0, "gate", "--base", "main", has=[
            "with 2 archived changes merged in (in the order changes/archive/2026-12-07-51-r.md, "
            "changes/archive/2026-12-07-50-r.md)"])

    def test_a_restructure_alone_doesnt_vouch_for_behavior(self):
        self.on_branch()
        self.write("src/a.ts", "x\n")
        self.write("changes/60-r.md", self.RESTRUCTURE % 60)
        self.expect(0, "merge", "changes/60-r.md")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[
            "gate: fail, 1 behavior files changed and the changes it merged only restructure the spec", "  src/a.ts",
            "label the PR no-spec-impact"], lacks=[self.HAND])
        self.write("../body.txt", "No spec impact: reorganizes the spec only.\n")
        self.expect(0, "gate", "--base", "main", "--labels", "no-spec-impact", "--pr-body", "../body.txt",
                    has=["labeled no-spec-impact: reorganizes the spec only."])
        self.expect(0, "merge", C42)
        self.commit()
        self.expect(0, "gate", "--base", "main", has=["with 2 archived changes merged in", "the spec changed with them"])

    def test_an_unchanged_modified_rule_cant_pad_a_restructure(self):
        self.on_branch()
        self.write("src/a.ts", "x\n")
        self.write("changes/60-r.md", self.RESTRUCTURE % 60)
        self.expect(0, "merge", "--date", "2026-12-07", "changes/60-r.md")
        arch = "changes/archive/2026-12-07-60-r.md"
        self.write(arch, self.read(arch) + "\n## Modified\n### BLK-2: A blocked member doesn't see the blocker's "
                   "profile.\n<!-- spec-base: 060b345d -->\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[
            arch + ": spec.py merge refuses it here:",
            "BLK-2 (Modified): the new text is the rule as it stands"], lacks=["gate: pass"])

    FILE_OPS = "# R\n\nIssue: #%d\n\n## Removed\n### GST-1\n<!-- spec-base: 1ed09af6 -->\nReason: x\n\n" \
               "## Restructure\n- blocks.md: move to people/blocking.md\n- guests.md: delete\n"

    def test_a_merged_move_and_delete_pass_and_the_same_by_hand_fails(self):
        self.on_branch()
        self.write("changes/60-r.md", self.FILE_OPS % 60)
        self.expect(0, "merge", "changes/60-r.md")
        self.commit()
        self.expect(0, "gate", "--base", "main", has=["the spec is the merge base's with 1 archived changes merged in"])
        arch = os.listdir(self.path("changes/archive"))
        self.git("reset", "-q", "--hard", "main")
        os.makedirs(self.path("spec/people"))
        self.git("mv", "spec/blocks.md", "spec/people/blocking.md")
        self.git("rm", "-q", "spec/guests.md")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[
            self.HAND, "spec/blocks.md: deleted, but no archived change the PR adds moves or deletes it",
            "spec/guests.md: deleted, but no archived change the PR adds moves or deletes it",
            "spec/people/blocking.md: added, but no archived change makes it"], lacks=["gate: pass"])
        self.assertEqual(len(arch), 2)

    def test_a_merged_move_with_a_hand_edit_or_a_file_left_behind_fails(self):
        self.on_branch()
        self.write("changes/60-r.md", self.FILE_OPS % 60)
        self.expect(0, "merge", "changes/60-r.md")
        self.edit("spec/people/blocking.md", "takes effect at once", "takes effect within a day")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[self.HAND, "spec/people/blocking.md:6: differs"],
                    lacks=["gate: pass"])
        self.edit("spec/people/blocking.md", "takes effect within a day", "takes effect at once")
        self.write("spec/guests.md", "# Guests (GST)\n\n## Invitations\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[self.HAND, "spec/guests.md: still there, but an archived "
                                                                 "change the PR adds moves or deletes it"],
                    lacks=["gate: pass", "spec/guests.md: added"])

    def test_file_ops_merged_out_of_name_order_pass(self):
        self.on_branch()
        self.write("changes/51-r.md", "# R\n\nIssue: #51\n\n## Restructure\n- blocks.md: move to blocking.md\n")
        self.write("changes/50-r.md", "# R\n\nIssue: #50\n\n## Restructure\n"
                   "- blocking.md: retitle `Blocks (BLK)` to `Blocking (BLK)`\n")
        self.expect(0, "merge", "--date", "2026-12-07", "changes/51-r.md")
        self.expect(0, "merge", "--date", "2026-12-07", "changes/50-r.md")
        self.commit()
        self.expect(0, "gate", "--base", "main", has=[
            "with 2 archived changes merged in (in the order changes/archive/2026-12-07-51-r.md, "
            "changes/archive/2026-12-07-50-r.md)"])

    def test_an_archived_change_that_deletes_a_generated_block_fails(self):
        self.on_branch()
        arch = "changes/archive/2026-12-07-60-r.md"
        self.write(arch, "# R\n\nIssue: #60\n\n## Restructure\n- events.md: delete\n")
        os.remove(self.path("spec/events.md"))
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[
            arch + ": spec.py merge refuses it here:", "spec/events.md holds a generated block"],
            lacks=["gate: pass"])

    def test_a_move_into_a_folder_spelled_otherwise_fails(self):
        self.write("spec/sub/x.md", "# X (XX)\n\n## S\n")
        self.on_branch()
        arch = "changes/archive/2026-12-07-60-r.md"
        self.write(arch, "# R\n\nIssue: #60\n\n## Restructure\n- blocks.md: move to Sub/blocks.md\n")
        obj = subprocess.run(["git", "hash-object", "-w", "spec/blocks.md"], cwd=self.d, capture_output=True,
                             text=True, check=True, env=dict(os.environ, **GIT_ENV)).stdout.strip()
        self.git("update-index", "--add", "--cacheinfo", "100644,%s,spec/Sub/blocks.md" % obj)
        self.git("rm", "-q", "--cached", "spec/blocks.md")
        self.git("add", arch)
        self.git("commit", "-qm", "x")
        self.expect(1, "gate", "--base", "main", has=["blocks.md (Restructure): the folder spec/Sub is spec/sub on "
                                                     "disk; spell it the same"], lacks=["gate: pass"])

    def test_file_ops_alone_dont_vouch_for_behavior(self):
        self.on_branch()
        self.write("src/a.ts", "x\n")
        self.write("changes/60-r.md", "# R\n\nIssue: #60\n\n## Restructure\n- blocks.md: move to blocking.md\n")
        self.expect(0, "merge", "changes/60-r.md")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=[
            "gate: fail, 1 behavior files changed and the changes it merged only restructure the spec"],
            lacks=[self.HAND])
        self.write("changes/61-r.md", self.FILE_OPS.replace("- blocks.md: move to people/blocking.md\n", "") % 61)
        self.expect(0, "merge", "changes/61-r.md")
        self.commit()
        self.expect(0, "gate", "--base", "main", has=["with 2 archived changes merged in"])

    def tree_commit(self, path, text):
        """Commits a file at path with git's plumbing, so a case-insensitive disk can't fold its name."""
        def out(*a, stdin=None):
            return subprocess.run(["git"] + list(a), cwd=self.d, input=stdin, capture_output=True, text=True,
                                  check=True, env=dict(os.environ, **GIT_ENV)).stdout.strip()
        obj = out("hash-object", "-w", "--stdin", stdin=text)
        parts = path.split("/")
        entry = "100644 blob %s\t%s\n" % (obj, parts[-1])
        for name in reversed(parts[:-1]):
            entry = "040000 tree %s\t%s\n" % (out("mktree", stdin=entry), name)
        top = out("mktree", stdin=out("ls-tree", "HEAD") + "\n" + entry)
        self.git("reset", "-q", "--soft", out("commit-tree", top, "-p", "HEAD", "-m", "plumbing"))

    def test_a_folder_named_like_the_spec_but_for_case_fails(self):
        self.on_branch()
        self.tree_commit("Spec/evil.md", "# Evil (EVL)\n\n### EVL-1: A rule nobody merged.\n")
        self.expect(1, "gate", "--base", "main", has=[
            self.HAND, "Spec/evil.md: named like a folder of the spec but for case"])
        self.git("reset", "-q", "--hard", "main")
        self.tree_commit("changes/Archive/2026-12-07-1-x.md", "# X\n\nIssue: #1\n\n## Removed\n### BLK-1\n")
        self.expect(1, "gate", "--base", "main", has=["changes/Archive/2026-12-07-1-x.md: named like a folder"])

    def test_spec_files_differing_only_in_case_fail(self):
        self.on_branch()
        self.tree_commit("spec/Blocks.md", "# Blocks (BLX)\n\n### BLX-1: x.\n")
        self.expect(1, "gate", "--base", "main", has=["spec/blocks.md and spec/Blocks.md: names that differ only in case"])

    def test_a_file_where_the_spec_folder_goes_fails(self):
        self.write(".spec.json", '{"spec": "docs/spec", "changes": "changes"}')
        os.makedirs(self.path("docs"))
        shutil.move(self.path("spec"), self.path("docs/spec"))
        self.on_branch()
        shutil.rmtree(self.path("docs"))
        self.write("docs", "x\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["docs: a file where a folder of the spec goes"])

    def test_a_base_that_moved_the_spec_needs_merging_in(self):
        self.on_branch()
        self.write("src/a.ts", "x\n")
        self.commit()
        self.git("switch", "-q", "main")
        self.write(".spec.json", '{"spec": "spec", "changes": "changes", "archive": "changes/done"}')
        shutil.move(self.path("changes/archive"), self.path("changes/done"))
        self.commit()
        self.git("switch", "-q", "work")
        self.expect(2, "gate", "--base", "main", has=["main has moved the spec's folders since this branch left it"])

    def test_paths_from_the_pr_are_printed_escaped(self):
        self.on_branch()
        self.write("src/a\n::error::x.ts", "x\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["  src/a\\x0a::error::x.ts"], lacks=["\n::error::"])

    def test_a_path_starting_with_two_colons_is_escaped(self):
        self.on_branch()
        self.write("::warning::forged", "x\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["  \\x3a:warning::forged"], lacks=["  ::warning"])

    def test_lint_and_refs_print_paths_escaped(self):
        self.write("changes/a\n::error::x.md", "")
        self.expect(1, "lint", has=["changes/a\\x0a::error::x.md:1: empty change"], lacks=["\n::error::"])
        self.write("tests/b\n::error::y.js", "BLK-99\n")
        self.expect(1, "refs", has=["tests/b\\x0a::error::y.js:1: BLK-99"], lacks=["\n::error::"])

    def test_no_merge_base_stops_the_gate(self):
        self.on_branch()
        config = self.read(".spec.json")
        self.git("switch", "-q", "--orphan", "alone")
        self.write(".spec.json", config)
        self.commit("alone")
        self.expect(2, "gate", "--base", "main", has=["no commit in common: merge main in first"])

    def test_too_many_archived_changes(self):
        self.on_branch()
        for n in range(101):
            self.write("changes/archive/2026-12-07-%d-x.md" % (n + 100), "# X\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["101 archived changes in one PR; the gate replays at most 100"])

    def test_a_spec_file_too_large_or_not_utf8(self):
        self.on_branch()
        self.write("spec/blocks.md", self.read("spec/blocks.md") + "x" * (5 * 1024 * 1024))
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["spec/blocks.md: larger than 5242880 bytes"])
        self.git("reset", "-q", "--hard", "main")
        with open(self.path("spec/blocks.md"), "ab") as f:
            f.write(b"\xff\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["spec/blocks.md: not UTF-8"])

    def test_a_spec_file_name_that_isnt_utf8(self):
        self.on_branch()
        def out(*a, stdin=None):
            return subprocess.run(["git"] + list(a), cwd=self.d, input=stdin, capture_output=True,
                                  check=True, env=dict(os.environ, **GIT_ENV)).stdout.strip()
        obj = out("hash-object", "-w", "--stdin", stdin=b"# X (XX)\n")
        spec = out("mktree", stdin=out("ls-tree", "HEAD:spec") + b"\n100644 blob " + obj + b"\t\xff.md\n")
        rows = [r for r in out("ls-tree", "HEAD").split(b"\n") if not r.endswith(b"\tspec")]
        top = out("mktree", stdin=b"\n".join(rows) + b"\n040000 tree " + spec + b"\tspec\n")
        self.git("reset", "-q", "--soft", out("commit-tree", top, "-p", "HEAD", "-m", "odd").decode())
        self.expect(1, "gate", "--base", "main", has=["spec/\\udcff.md: a name that isn't UTF-8"])

    def test_a_folder_named_like_the_spec_by_case_folding(self):
        self.on_branch()
        self.tree_commit("\u017fpec/evil.md", "# Evil (EVL)\n\n### EVL-1: A rule nobody merged.\n")
        self.expect(1, "gate", "--base", "main", has=["\u017fpec/evil.md: named like a folder of the spec"])

    def test_other_files_in_the_archive_are_behavior_and_spec_deletions_pass(self):
        self.write("changes/archive/.gitkeep", "")
        self.write("spec/diagram.png", "x" * (6 * 1024 * 1024))
        self.on_branch()
        os.remove(self.path("changes/archive/.gitkeep"))
        self.write("changes/archive/x.test.js", "x\n")
        self.write("changes/y.ts", "x\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["  changes/archive/.gitkeep", "  changes/archive/x.test.js",
                                                     "  changes/y.ts"], lacks=[self.HAND])
        os.remove(self.path("spec/diagram.png"))
        self.expect(0, "merge", C42)
        self.commit()
        self.expect(0, "gate", "--base", "main", has=["the spec changed with them"])

    def test_a_submodule_already_in_the_spec_folder_locks_nothing_out(self):
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.d, capture_output=True, text=True).stdout.strip()
        self.git("update-index", "--add", "--cacheinfo", "160000,%s,spec/vendor" % head)
        self.git("commit", "-qm", "gitlink")
        self.git("switch", "-qc", "work")
        self.write("src/a.ts", "x\n")
        self.expect(0, "merge", C42)
        self.git("add", "src", "changes", "spec/blocks.md")
        self.git("commit", "-qm", "merge")
        changed = subprocess.run(["git", "diff", "--name-only", "main", "HEAD"], cwd=self.d, capture_output=True,
                                 text=True).stdout.split()
        self.assertNotIn("spec/vendor", changed)
        self.expect(0, "gate", "--base", "main", has=["the spec changed with them"])

    def test_names_differing_only_in_case_on_the_base_lock_nothing_out(self):
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=self.d, input="x\n", capture_output=True,
                              text=True).stdout.strip()
        for name in ("spec/A.png", "spec/a.png"):
            self.git("update-index", "--add", "--cacheinfo", "100644,%s,%s" % (blob, name))
        self.git("commit", "-qm", "two pictures")
        self.git("switch", "-qc", "work")
        self.write("src/a.ts", "x\n")
        self.expect(0, "merge", C42)
        self.git("add", "src", "changes", "spec/blocks.md")
        self.git("commit", "-qm", "merge")
        self.expect(0, "gate", "--base", "main", has=["the spec changed with them"])

    def test_the_generated_block_line_stays_quiet(self):
        self.write("changes/60-host.md", "# Co-hosts\n\nIssue: #60\n\n## Modified\n"
                   "### EVT-2: An event has one host and any number of co-hosts.\n<!-- spec-base: 00000000 -->\n")
        self.on_branch()
        self.expect(0, "stamp", "changes/60-host.md")
        self.expect(0, "merge", "changes/60-host.md")
        self.write("src/a.ts", "x\n")
        self.commit()
        self.expect(0, "gate", "--base", "main", has=["the spec changed with them"],
                    lacks=["a generated block's contents changed"])

    def test_old_style_log_commands_are_escaped(self):
        self.on_branch()
        self.write("src/##[warning]x.ts", "x\n")
        self.commit()
        self.expect(1, "gate", "--base", "main", has=["  src/#\\x23[warning]x.ts"], lacks=["##[warning]"])

    def test_files_mode_says_it_cant_check_the_spec(self):
        self.gate(0, ["src/a.ts", "spec/blocks.md"], has=["--files can't check how the spec changed"])

    def test_a_rename_out_of_code_counts_both_sides(self):
        self.write("src/old.ts", "export const a = 1;\nexport const b = 2;\n")
        self.on_branch()
        os.makedirs(self.path("docs"))
        self.git("mv", "src/old.ts", "docs/old.ts")
        self.git("commit", "-qm", "move")
        self.expect(1, "gate", "--base", "main", has=["  src/old.ts"])

    def test_the_base_config_judges_the_pr(self):
        self.on_branch()
        self.write("src/charge.js", "x\n")
        self.write(".spec.json", '{"spec": "spec", "changes": "changes", "not_behavior": ["**"]}')
        self.git("add", "-A")
        self.git("commit", "-qm", "loosen")
        self.expect(1, "gate", "--base", "main", has=["  src/charge.js", "  .spec.json"])

    def test_a_linked_config_cant_redirect_the_gate(self):
        self.on_branch()
        self.write("evil.json", '{"spec": "src", "changes": "changes"}')
        os.remove(self.path(".spec.json"))
        os.symlink("evil.json", self.path(".spec.json"))
        self.write("src/app.py", "x\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "redirect")
        self.expect(2, "gate", "--base", "main", has=[".spec.json is a symlink"])

    def test_a_linked_folder_cant_hide_behavior(self):
        self.write(".spec.json", '{"spec": "spec", "changes": "docs/changes"}')
        os.makedirs(self.path("docs"))
        shutil.move(self.path("changes"), self.path("docs/changes"))
        self.write("src/app.py", "x\n")
        self.on_branch()
        shutil.rmtree(self.path("docs/changes"))
        os.symlink("../src", self.path("docs/changes"))
        self.write("src/app.py", "y\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "hide")
        self.expect(1, "gate", "--base", "main", has=["  src/app.py", "  docs/changes"])

    def test_any_link_the_pr_adds_is_behavior(self):
        self.on_branch()
        os.symlink("blocks.md", self.path("spec/b2.md"))
        self.git("add", "-A")
        self.git("commit", "-qm", "link")
        self.expect(1, "gate", "--base", "main", has=["  spec/b2.md"])

    def test_base_without_a_config(self):
        os.remove(self.path(".spec.json"))
        self.on_branch()
        self.write(".spec.json", '{"spec": "spec", "changes": "changes"}')
        self.write("src/a.ts", "x\n")
        self.edit("spec/blocks.md", "takes effect at once", "takes effect at once, for both members")
        self.git("add", "-A")
        self.git("commit", "-qm", "adopt")
        self.expect(2, "gate", "--base", "main", has=["main has no .spec.json", "--new-config"])
        self.expect(0, "gate", "--base", "main", "--new-config", has=["using this branch's (--new-config)",
                                                                    "the spec changed with them"])

    def test_a_submodule_named_like_a_spec_file_is_behavior(self):
        self.on_branch()
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.d, capture_output=True, text=True).stdout.strip()
        self.git("update-index", "--add", "--cacheinfo", "160000,%s,spec/zz.md" % head)
        self.write("src/app.js", "x\n")
        self.git("add", "src/app.js")
        self.git("commit", "-qm", "gitlink")
        self.expect(1, "gate", "--base", "main", has=["  spec/zz.md", "  src/app.js"])

    def test_a_dotdot_path_cant_fold_into_the_spec(self):
        self.on_branch()
        self.write("src/app.js", "x\n")
        self.git("add", "src/app.js")
        self.git("commit", "-qm", "code")

        def out(*a, stdin=None):
            return subprocess.run(["git"] + list(a), cwd=self.d, input=stdin, capture_output=True, text=True,
                                  check=True, env=dict(os.environ, **GIT_ENV)).stdout.strip()
        blob = out("hash-object", "-w", "--stdin", stdin="y\n")
        spec = out("mktree", stdin="100644 blob %s\tq.md\n" % blob)
        inner = out("mktree", stdin="040000 tree %s\tspec\n" % spec)
        zz = out("mktree", stdin="040000 tree %s\t..\n" % inner)
        top = out("mktree", stdin=out("ls-tree", "HEAD") + "\n040000 tree %s\tzz\n" % zz)
        self.git("reset", "-q", "--soft", out("commit-tree", top, "-p", "HEAD", "-m", "odd"))
        self.expect(1, "gate", "--base", "main", has=["zz/../spec/q.md", "  src/app.js"])

    def test_gate_base_needs_the_config_at_the_top(self):
        os.makedirs(self.path("app"))
        shutil.move(self.path(".spec.json"), self.path("app/.spec.json"))
        self.write("app/.spec.json", '{"spec": "../spec", "changes": "../changes"}'.replace("../", ""))
        self.on_branch()
        self.expect(2, "--config", "app/.spec.json", "gate", "--base", "main", has=["needs the config at the repo's top"])

    def test_base_that_isnt_a_commit(self):
        self.on_branch()
        self.expect(2, "gate", "--base", "no-such-branch", has=["no-such-branch isn't a commit here"])

    def test_only_a_spec_md_counts_as_the_spec(self):
        self.gate(1, ["src/a.ts", "spec/notes.txt"])
        self.gate(0, ["src/a.ts", "spec/blocks.md"])

    def test_config_edit_alone_needs_the_spec_or_the_label(self):
        self.write(".spec.json", '{"spec": "spec", "changes": "changes", "not_behavior": ["**/*.json", "**/*.md"]}')
        self.gate(0, ["package.json"])
        self.gate(1, [".spec.json"], has=["  .spec.json"])

    def test_slow_body_and_globs(self):
        import time
        self.write("../body.txt", "\n" * 65536 + "x")
        start = time.time()
        self.gate(1, ["src/a.ts"], "--labels", "no-spec-impact", "--pr-body", "../body.txt")
        self.assertLess(time.time() - start, 5)
        self.write(".spec.json", '{"spec": "spec", "changes": "changes", "not_behavior": ["' + "*a" * 12 + 'b", "'
                   + "**a" * 12 + '!"]}')
        start = time.time()
        self.gate(1, ["a" * 3000 + ".ts", "a/" * 1500 + "x.ts"])
        self.assertLess(time.time() - start, 10)


class Config(Repo):
    def test_missing_config(self):
        os.remove(self.path(".spec.json"))
        self.expect(2, "lint", has=["no config at .spec.json"])

    def test_config_elsewhere(self):
        shutil.move(self.path(".spec.json"), self.path("tools.spec.json"))
        self.expect(0, "--config", "tools.spec.json", "lint")

    def test_paths_must_stay_inside(self):
        self.write(".spec.json", '{"spec": "../spec", "changes": "changes"}')
        self.expect(2, "lint", has=["must be a path inside the repo"])
        self.write(".spec.json", '{"spec": "/etc", "changes": "changes"}')
        self.expect(2, "lint", has=["must be a path inside the repo"])

    def test_unknown_key_and_overlap(self):
        self.write(".spec.json", '{"spec": "spec", "changes": "changes", "spek": 1}')
        self.expect(2, "lint", has=["unknown key spek"])
        self.write(".spec.json", '{"spec": "spec", "changes": "spec/changes"}')
        self.expect(2, "lint", has=["spec and changes must be separate folders"])
        self.write(".spec.json", '{"spec": "spec", "changes": "changes", "archive": "."}')
        self.expect(2, "lint", has=["'archive' can't be the repo's top"])
        self.write(".spec.json", '{"spec": ".", "changes": "changes"}')
        self.expect(2, "lint")
        self.write(".spec.json", '{"spec": "docs/spec", "changes": "changes", "archive": "docs"}')
        self.expect(2, "lint", has=["archive must be a folder of its own"])

    def test_not_json(self):
        self.write(".spec.json", "spec: spec\n")
        self.expect(2, "lint", has=["can't read .spec.json"])


if __name__ == "__main__":
    print("python %s (%s)" % (sys.version.split()[0], sys.executable))
    unittest.main(verbosity=1)
