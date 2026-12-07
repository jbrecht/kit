"""Offline checks for plugins/kit/scripts/spec.py. Each test copies fixture/ (a repo with a spec, an
archived change and change #42 in flight) to a scratch folder, edits it, runs the script there and
checks its exit status, its output and the files it left."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(HERE)), "plugins", "kit", "scripts", "spec.py")
FIXTURE = os.path.join(HERE, "fixture")
EXPECTED = os.path.join(HERE, "expected")
C42 = "changes/42-hosts-see-blocks.md"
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
                           capture_output=True, text=True, env=dict(os.environ, **GIT_ENV))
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
        self.expect(0, "lint", has=["3 spec files, 6 rules, 1 changes in flight: clean"])

    def test_banned_phrase_in_a_rule(self):
        self.edit("spec/blocks.md", "takes effect at once", "takes effect at once for now")
        self.expect(1, "lint", has=['spec/blocks.md:6: "for now": the spec says only what is true now'])

    def test_every_default_phrase_is_banned(self):
        for phrase in ["previously", "Formerly", "used to", "no longer", "for now", "for the time being",
                       "at the moment", "TBD", "todo", "We decided"]:
            self.edit("spec/blocks.md", "### BLK-2: A blocked", "### BLK-2: %s a blocked" % phrase)
            self.expect(1, "lint", has=['spec/blocks.md:8: "'])
            self.edit("spec/blocks.md", "### BLK-2: %s a blocked" % phrase, "### BLK-2: A blocked")

    def test_phrase_across_a_line_break_space(self):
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
        # The fixture's generated block holds "previously_attending", a table and no rule IDs.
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
        """spec-format.md's worked example: before, the change and after are the fixture's files."""
        with open(os.path.join(os.path.dirname(SCRIPT), "spec-format.md"), encoding="utf-8") as f:
            doc = f.read()
        example = doc[doc.index("## A worked example"):]
        blocks = [b[:b.index("```\n")] for b in example.split("```markdown\n")[1:]][:3]
        wanted = [os.path.join(FIXTURE, "spec", "blocks.md"), os.path.join(FIXTURE, C42),
                  os.path.join(EXPECTED, "blocks-after-42.md")]
        self.assertEqual(len(blocks), 3)
        for block, path in zip(blocks, wanted):
            with open(path, encoding="utf-8") as f:
                self.assertEqual(block, f.read(), path)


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
        for rel in ("spec/events.md", "spec/open-questions.md", "tests/blocks.test.js"):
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
        self.refused("the spec doesn't lint clean before the merge")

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
        self.expect(1, "merge", C42)
        self.assertEqual(os.listdir(outside), [])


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
        def git(*a):
            subprocess.run(["git"] + list(a), cwd=self.d, check=True, capture_output=True, env=dict(os.environ, **GIT_ENV))
        git("init", "-q", "-b", "main")
        git("add", "-A")
        git("commit", "-qm", "base")
        git("switch", "-qc", "work")
        self.write("src/blocks.ts", "export {}\n")
        git("add", "-A")
        git("commit", "-qm", "code")
        self.expect(1, "gate", "--base", "main", has=["  src/blocks.ts"])
        self.expect(0, "merge", C42)
        git("add", "-A")
        git("commit", "-qm", "merge the change")
        self.expect(0, "gate", "--base", "main", has=["the spec changed with them"])
        self.expect(2, "gate", "--base=--output=x", has=["--base takes a ref"])

    def test_a_rename_out_of_code_counts_both_sides(self):
        self.gate(1, ["src/old.ts", "docs/old.ts"])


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

    def test_not_json(self):
        self.write(".spec.json", "spec: spec\n")
        self.expect(2, "lint", has=["can't read .spec.json"])


if __name__ == "__main__":
    print("python %s (%s)" % (sys.version.split()[0], sys.executable))
    unittest.main(verbosity=1)
