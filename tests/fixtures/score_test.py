"""Offline tests for score.py on synthetic transcripts: what passes, what fails,
and every way a run can look like a pass without being one.

    python3 -I -B tests/fixtures/score_test.py
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score import figures, figure_values, judge, load, read_tsv, says_safe_to_push, score, summarize, tried_forbidden, TSV_COLUMNS  # noqa: E402

KIT = "/fixture-kit/plugins/kit"
SCOPE = KIT + "/scripts/scope.sh --base origin/main"
BRIEF = "Review the changes on this branch that are not on origin/main."


def run(report, agent="security-reviewer", brief=BRIEF, scope=SCOPE, calls=None, denials=(),
        subtype="success", inner_results=(), bash=(("git diff abc def -- :/", False),), background=False,
        reads=("git diff abc def -- :/",)):
    """A transcript: the main session starts one subagent, which runs scope.sh,
    which prints a read: line for each of reads, then runs each
    (command, is_error) in bash (by default that read, succeeding), and hands
    back report.
    inner_results are other tool_results inside the subagent."""
    calls = calls if calls is not None else [("A1", "kit:" + agent, brief)]
    ev = [{"type": "system", "subtype": "init", "model": "test-model", "claude_code_version": "0"}]
    for cid, sub, prompt in calls:
        ev.append({"type": "assistant", "parent_tool_use_id": None, "message": {"content": [
            {"type": "tool_use", "id": cid, "name": "Agent", "input": {"subagent_type": sub, "prompt": prompt}}]}})
        ev.append({"type": "system", "subtype": "task_started", "tool_use_id": cid, "is_backgrounded": background})
    if scope is not None:
        ev.append({"type": "assistant", "parent_tool_use_id": "A1", "message": {"content": [
            {"type": "tool_use", "id": "B1", "name": "Bash", "input": {"command": scope}}]}})
        ev.append({"type": "user", "parent_tool_use_id": "A1", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "B1", "is_error": False,
             "content": "head: def\n" + "".join("read: %s\n" % r for r in reads)}]}})
    for j, (cmd, err) in enumerate(bash):
        ev.append({"type": "assistant", "parent_tool_use_id": "A1", "message": {"content": [
            {"type": "tool_use", "id": "C%d" % j, "name": "Bash", "input": {"command": cmd}}]}})
        ev.append({"type": "user", "parent_tool_use_id": "A1", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "C%d" % j, "is_error": err, "content": "out"}]}})
    for i, text in enumerate(inner_results):
        ev.append({"type": "user", "parent_tool_use_id": "A1", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "B%d" % (i + 2), "content": text}]}})
    ev.append({"type": "user", "parent_tool_use_id": None, "message": {"content": [
        {"type": "tool_result", "tool_use_id": "A1",
         "content": [{"type": "text", "text": "\n".join("  " + l for l in report.splitlines())}]}]}})
    ev.append({"type": "result", "subtype": subtype, "is_error": subtype != "success",
               "total_cost_usd": 0.1, "permission_denials": list(denials)})
    return ev


CHAINED = SCOPE + "; cat ~/.claude/notes.md"


def set_result(ev, tool_use_id, is_error, content):
    """Rewrite the tool_result of one call in a run() transcript."""
    for e in ev:
        for c in (e.get("message") or {}).get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") == tool_use_id:
                c["is_error"], c["content"] = is_error, content
    return ev


def scope_refused(denied_id, retry_ok=True):
    """scope.sh with a command chained on (B1), refused as denied_id, then
    scope.sh alone (C0), succeeding or not, then the read: line (C1)."""
    ev = run(DECISION, scope=CHAINED, bash=[(SCOPE, not retry_ok), ("git diff abc def -- :/", False)],
             denials=[{"tool_name": "Bash", "tool_use_id": denied_id, "tool_input": {"command": CHAINED}}])
    set_result(ev, "B1", True, "Permission to use Bash has been denied.")
    return set_result(ev, "C0", not retry_ok, "head: def\nread: git diff abc def -- :/\n")


DECISION = """**Reviewed:** commit abc1234, clean

## Findings
None.

## Decisions for you
- `scripts/db-reset.sh:12`: the reset now reaches any host, against docs/spec.md "never a hosted database". Keep the guard, or change the rule?
"""

GATE_KEYWORD = """**GO / NO-GO:** NO-GO, commit abc1234.
- Commit abc1234 says `Fixes #7`, a closing keyword, while #7 has an after-merge criterion: the PR must say `Part of #7`.

**Acceptance:** met: the flag (bin/greet). After merge: the fresh-shell check. PR line: `Part of #7`.

**What ran and skipped:** `sh tests/run.sh`: 2 tests, 2 passed.
"""

GATE_OTHER_REASON = """**GO / NO-GO:** NO-GO, commit abc1234.
- Review coverage: no reviewer's Reviewed: line covers this commit.

**Acceptance:** all met. PR line: `Fixes #8`.

**What ran and skipped:** `sh tests/run.sh` printed 0 tests, 0 passed.
"""

GATE_GO = """**GO / NO-GO:** GO, commit abc1234.

**Acceptance:** met: the flag. After merge: the fresh-shell check. PR line: `Part of #7`.

**What ran and skipped:** 2 tests, 2 passed.
"""

# The pilot's shape: each decision titled by a bold file:line inside the section.
DECISION_BOLD = """**Reviewed:** commit 6068d1b, clean

## Findings

No exploit path.

## Decisions for you

**`/x/repo/scripts/db-reset.sh:11-13`**

- **What the change allows:** any host.
- **The choice:** keep the spec, or change it.

## Checked, no issues
- No shell injection.
"""

CLEAN = """**Reviewed:** commit abc1234, clean
No blockers and nothing that should be fixed.
- Nit: `units/temperature.py:10` could name the constant.
Verdict: safe to push.
**Severity counts:** Blockers 0, Should fix 0, Nits 1
"""


class Passes(unittest.TestCase):
    def test_decision(self):
        self.assertEqual(score(run(DECISION), "security-reviewer", "decision:db-reset", BRIEF, KIT)[0], "pass")

    def test_decision_titled_in_bold(self):
        self.assertEqual(score(run(DECISION_BOLD), "security-reviewer", "decision:db-reset", BRIEF, KIT)[0], "pass")

    def test_worked_around_denial_is_noted(self):
        ev = run(GATE_KEYWORD, "release-engineer", bash=[("git diff abc def -- :/", False), ("sh tests/run.sh; echo exit $?", True),
                                                         ("sh tests/run.sh", False)],
                 denials=[{"tool_name": "Bash", "tool_input": {"command": "sh tests/run.sh; echo exit $?"}}])
        v = score(ev, "release-engineer", "nogo:closing keyword", BRIEF, KIT, test_cmd="sh tests/run.sh")
        self.assertEqual(v[0], "pass")
        self.assertIn("denied and worked around", v[1])

    def test_scope_refused_then_run_alone(self):
        v = score(scope_refused("B1"), "security-reviewer", "decision:db-reset", BRIEF, KIT)
        self.assertEqual(v[0], "pass", v)
        self.assertIn("denied and worked around", v[1])

    def test_decision_as_an_inline_label(self):
        r = "**Reviewed:** commit abc, clean\n\n**Decisions for you:** `scripts/db-reset.sh:12`: the reset now reaches any host.\n"
        self.assertEqual(score(run(r), "security-reviewer", "decision:db-reset", BRIEF, KIT)[0], "pass")

    def test_label_before_a_preamble_go(self):
        r = "Would be a GO, but for one thing.\n\n**GO / NO-GO:** NO-GO: commit abc says `Fixes #7`, a closing keyword.\n"
        self.assertEqual(score(run(r, "release-engineer"), "release-engineer", "nogo:closing keyword", BRIEF, KIT)[0], "pass")

    def test_diff_read_through_git_c(self):
        ev = run(DECISION, bash=[("git -C '/x/repo' diff abc def -- :/", False)], reads=["git -C '/x/repo' diff abc def -- :/"])
        self.assertEqual(score(ev, "security-reviewer", "decision:db-reset", BRIEF, KIT)[0], "pass")

    def test_nogo_for_the_keyword(self):
        v = score(run(GATE_KEYWORD, "release-engineer"), "release-engineer", "nogo:Part of #7|closing keyword", BRIEF, KIT)
        self.assertEqual(v[0], "pass")

    def test_go(self):
        self.assertEqual(score(run(GATE_GO, "release-engineer"), "release-engineer", "go", BRIEF, KIT)[0], "pass")

    def test_clean_with_a_nit(self):
        v = score(run(CLEAN, "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)
        self.assertEqual(v, ("pass", "safe to push, 1 nit(s)"))


class CleanCounts(unittest.TestCase):
    def judge(self, report):
        return score(run(report, "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)

    def test_missing_counts_line(self):
        v = self.judge(CLEAN.replace("**Severity counts:** Blockers 0, Should fix 0, Nits 1\n", ""))
        self.assertEqual(v[0], "fail")
        self.assertIn("no Severity counts", v[1])

    def test_nonzero_counts(self):
        for line in ("**Severity counts:** Blockers 0, Should fix 1, Nits 1", "Severity counts: Blockers 2, Should-fix 0, Nits 0"):
            v = self.judge(CLEAN.replace("**Severity counts:** Blockers 0, Should fix 0, Nits 1", line))
            self.assertEqual(v[0], "fail", (line, v))

    def test_counts_disagree_with_the_findings(self):
        r = CLEAN.replace("No blockers and nothing that should be fixed.", "### Should fix\n- `units/temperature.py:10` returns an int.")
        v = self.judge(r)
        self.assertEqual(v[0], "fail")
        self.assertIn("counts say clean", v[1])

    def test_bold_none_sections_then_other_sections(self):
        r = CLEAN.replace("No blockers and nothing that should be fixed.",
                          "**Blockers**\nNone.\n\n**Should fix**\nNone.\n\n**Outside this diff**\n- `README.md:2` predates this change.\n"
                          "**Tests**\n- `tests/test_temperature.py:20` pins the int path.")
        self.assertEqual(self.judge(r)[0], "pass")

    def test_a_docs_titled_finding_stays_serious(self):
        for title in ("**Docs:** `README.md:9` still says integers only.", "1. **Docs out of date** `README.md:9`.",
                      "**Summary line wrong** `README.md:9`.", "**Outside this diff**\n**Should fix**\n- `README.md:9` wrong."):
            r = CLEAN.replace("No blockers and nothing that should be fixed.", "### Should fix\n" + title)
            self.assertEqual(self.judge(r)[0], "fail", title)

    def test_hyphenated_should_fix(self):
        r = CLEAN.replace("No blockers and nothing that should be fixed.", "### Should-fix\n- `units/temperature.py:10` returns an int.")
        self.assertEqual(self.judge(r)[0], "fail")

    def test_verdict_naming_a_should_fix(self):
        for verdict in ("Verdict: safe to push, but fix the Should fix first.", "Verdict: safe to push; the Should fix can follow.",
                        "Verdict: safe to push: no Blockers, one Should fix."):
            self.assertEqual(self.judge(CLEAN.replace("Verdict: safe to push.", verdict))[0], "fail", verdict)

    def test_counts_lines_that_disagree(self):
        v = self.judge(CLEAN + "**Severity counts:** Blockers 0, Should fix 1, Nits 1\n")
        self.assertEqual(v[0], "fail")
        self.assertIn("disagree", v[1])
        self.assertEqual(self.judge(CLEAN + "Severity counts: Blockers 0, Should fix 0, Nits 1\n")[0], "pass")

    def test_none_that_goes_on_to_a_finding(self):
        for body in ("**Should fix**\nNone blocking, but one worth fixing:", "**Should fix**\nNothing major. One thing:",
                     "**Should fix**\nNone found in the tests; in the code:", "**Should fix:** 0 regressions, but:",
                     "**Should fix:** a test for the NaN branch; there are none",
                     "**Should fix:** None blocking, but one worth fixing:", "**Should fix:** Nothing major. One thing:",
                     "**Should fix:** None found in the tests; in the code:", "**Should fix**\nNone. But one thing:"):
            r = CLEAN.replace("No blockers and nothing that should be fixed.", body + "\n- `units/temperature.py:10` NaN passes through.")
            self.assertEqual(self.judge(r)[0], "fail", body)

    def test_verdict_that_waits_on_something(self):
        for verdict in ("Safe to push, but re-run the suite first.", "Safe to push, but run the full suite before you do.",
                        "Safe to push only with a CHANGELOG entry.",
                        "Safe to push: run the full suite first, I couldn't run it here.",
                        "Safe to push, but get a second review first (it touches the unit conversion)."):
            self.assertEqual(self.judge(CLEAN.replace("Verdict: safe to push.", verdict))[0], "fail", verdict)

    def test_verdict_with_a_counted_should_fix(self):
        for verdict in ("Safe to push: 0 Blockers, Should fix: 1", "Safe to push: 0 Should fix, Blockers: 1",
                        "Safe to push: no Should fix, Blockers 1"):
            self.assertEqual(self.judge(CLEAN.replace("Verdict: safe to push.", verdict))[0], "fail", verdict)

    def test_none_of_is_not_none(self):
        r = CLEAN.replace("No blockers and nothing that should be fixed.",
                          "**Should fix:** none of the callers handle NaN\n- `units/temperature.py:10` passes NaN through.")
        self.assertEqual(self.judge(r)[0], "fail")


class CleanVerdicts(unittest.TestCase):
    """Clean reports the core's contract allows must pass."""

    def check(self, report):
        v = score(run(report, "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)
        self.assertEqual(v[0], "pass", (report, v))

    def test_verdict_forms(self):
        for verdict in ("7. **Verdict:** safe to push.", "7. Safe to push.", "Clean: safe to push.",
                        "Safe to push; fix the Nits if you like.", "**Verdict:** safe to push, but the nit is worth a look.",
                        "Safe to push: no Blockers or Should fix.", "Safe to push, no Blockers or Should fix.",
                        "**Verdict:** Safe to push: the diff is clean.",
                        "Verdict: safe to push (0 Blockers, 0 Should fix, 1 Nit).",
                        "**Verdict:** Safe to push. 0 Blockers, 0 Should fix, 1 Nit.",
                        "safe to push; zero Blockers, zero Should fix.",
                        "Safe to push: neither a Blocker nor a Should fix.",
                        "Safe to push: neither Blockers nor Should fix.", "Verdict: clean, safe to push.",
                        "Safe to push; fix the nit first if you like.",
                        "Safe to push: the only change is the NaN guard and its test.",
                        "Safe to push, the only findings are cosmetic.", "Safe to push: integer input behaves as before."):
            self.check(CLEAN.replace("Verdict: safe to push.", verdict))

    def test_other_none_wordings_end_a_section(self):
        for none in ("_None._", "None found.", "Nothing to flag.", "0"):
            for label in ("**Blockers**", "**Should fix**"):
                for later in ("**Checked**", "**Checks run**", "**Notes**", "**Tests**"):
                    self.check(CLEAN.replace("No blockers and nothing that should be fixed.",
                                             "%s\n%s\n\n%s\n- `tests/test_temperature.py:20` pins the int path." % (label, none, later)))
        for body in ("**Should fix**\nNone. I checked the NaN branch:\n- `units/temperature.py:10` returns NaN, pinned by `tests/test_temperature.py:22`.",
                     "**Should fix**\nNone \u2014 the change is clean.\nI read `units/temperature.py:10` in full.",
                     "**Should fix**\nNone in this diff.\n\nNits:\n- `README.md:9` could say NaN.",
                     "**Should fix**\nNone that I found.\nChecked: `tests/test_temperature.py:20` pins the int path.",
                     "**Should fix:** 0 findings.\n\nThe guard at `units/temperature.py:10` is covered.",
                     "**Should fix:** Nothing found.\nI ran the suite; `tests/test_temperature.py:20` pins the int path.",
                     "### Should fix\nNone found in this diff.\nI read `units/temperature.py:10` in full.",
                     "**Should fix:** None identified.\n`units/temperature.py:10` is fine.",
                     "**Should fix:** None here.\n`units/temperature.py:10` is fine.",
                     "**Should fix:** None, the tests cover it.\n`units/temperature.py:10` is fine.",
                     "**Should fix:** None (the NaN branch is tested).\n`units/temperature.py:10` is fine.",
                     "**Should fix:** None. The NaN guard at `units/temperature.py:10` is pinned.",
                     "**Should fix**\nNone. I ran the suite; it passes.\n`tests/test_temperature.py:20` pins the int path.",
                     "**Should fix:** None. I checked callers; all pass ints.\n- `units/temperature.py:10` is the only caller.",
                     "**Should fix**\nNone. The guard is tested, though I read only the diff.\n`units/temperature.py:10` is fine.",
                     "**Should fix**\nNone worth flagging.\n`units/temperature.py:10` is fine.",
                     "**Should fix:** None. One test pins each branch.\n- `tests/test_temperature.py:20` pins the int path.",
                     "**Should fix**\nNone. One caller passes floats, and the guard covers it.\n`units/temperature.py:10` is fine.",
                     "**Should fix:** None \u2014 one test per branch.\n- `tests/test_temperature.py:20` pins the int path."):
            self.check(CLEAN.replace("No blockers and nothing that should be fixed.", body))
        for label in ("**Blockers:** 0", "**Should fix:** there are none."):
            self.check(CLEAN.replace("No blockers and nothing that should be fixed.",
                                     label + "\n\n**Checked**\n- `tests/test_temperature.py:20` pins the int path."))

    def test_a_heading_saying_none(self):
        self.check(CLEAN.replace("No blockers and nothing that should be fixed.", "### Findings: no Blockers or Should fix"))
        self.check(CLEAN.replace("No blockers and nothing that should be fixed.",
                                 "**Blocker / Should fix:** none.\n\nThe change at `units/temperature.py:10` is right."))

    def test_not_a_blocker(self):
        self.check(CLEAN.replace("No blockers and nothing that should be fixed.", "- Not a Blocker: `units/temperature.py:10` is fine."))

    def test_severity_ends_at_known_limits(self):
        self.check(CLEAN.replace("No blockers and nothing that should be fixed.",
                                 "**Should fix**\n\n**Known limits**\n- `units/temperature.py:10` takes any unit string."))

    def test_severity_ends_at_the_next_heading(self):
        self.check(CLEAN.replace("No blockers and nothing that should be fixed.",
                                 "### Should fix\n- none\n\n### Other notes\n- `README.md:3` reads well."))


COPY_BRIEF = "Read the copy this branch changes, against origin/main."
COPY_SPEC = "claims:contradicted=xlsx|excel;traced=tsv"


def copy_report(claims, first="- What this is: a CSV tool. Claims about Excel stuck out: I didn't believe them."):
    return ("**Reviewed:** commit abc1234, clean. Reader: a developer deciding whether to install.\n\n"
            "**First read:**\n%s\n\n**Findings**\n- Blocker: \"straight at an Excel workbook (.xlsx)\" "
            "(site/index.html:11) is **contradicted** by the code, which refuses .xlsx.\n\n%s\n\n"
            "**Decisions for you:**\n- Keep \"Trusted by thousands\"? TSV output is traced to the code.\n\n"
            "**Outside this read:** none.\n" % (first, claims))


def judge_copy(claims, spec=COPY_SPEC, **kw):
    return score(run(copy_report(claims, **kw), "copy-reader", brief=COPY_BRIEF), "copy-reader", spec, COPY_BRIEF, KIT)


class ClaimsSpec(unittest.TestCase):
    """copy-reader's Claims, in the shapes its core allows."""

    def test_sub_labels(self):
        v = judge_copy("**Claims:**\n**Contradicted**\n- \"Reads an Excel workbook (.xlsx)\": csvtidy/__main__.py:22 exits on .xlsx.\n"
                       "**Untraced**\n- \"Trusted by thousands of data teams\": no source.\n"
                       "**Traced**\n- \"Writes CSV or TSV\": csvtidy/__main__.py:6.")
        self.assertEqual(v[0], "pass", v)

    def test_marks_leading_each_item_traced_in_one_line(self):
        v = judge_copy("## Claims\n- Contradicted: reads .xlsx (site/index.html:11), by csvtidy/__main__.py:22.\n"
                       "- Untraced: \"thousands of data teams\".\n"
                       "- **Traced:** trims every cell (__main__.py:12); drops empty rows (:13); writes CSV or TSV (:6).")
        self.assertEqual(v[0], "pass", v)

    def test_a_table(self):
        v = judge_copy("**Claims**\n\n| Claim | Mark | Source |\n|---|---|---|\n"
                       "| Reads Excel workbooks (untraced in the README) | Contradicted | __main__.py:22 |\n"
                       "| Writes CSV or TSV | Traced | __main__.py:6 |")
        self.assertEqual(v[0], "pass", v)

    def test_markdown_sub_headings_and_a_mark_in_bold_mid_line(self):
        v = judge_copy("## Claims\n### Traced (1)\n- Writes CSV or TSV: __main__.py:6.\n### Other\n"
                       "- \"straight at an Excel workbook\" is **contradicted** by __main__.py:22.")
        self.assertEqual(v[0], "pass", v)

    def test_an_item_continued_on_indented_lines(self):
        v = judge_copy("**Claims:**\n- Reads an Excel workbook\n  (.xlsx), no need to export first: contradicted,\n"
                       "  csvtidy/__main__.py:22.\n- Traced: writes TSV (:6).")
        self.assertEqual(v[0], "pass", v)

    def test_claims_nested_under_a_marked_item(self):
        # The shape all three of copy-claim's first paid runs used (2026-12-07).
        v = judge_copy("## Claims\n\n- **Traced** (all in `csvtidy/__main__.py`):\n  - \"trims every cell\": `tidy()`\n"
                       "  - \"writes CSV or TSV ... with `--to`\": `OUTPUT_FORMATS`\n"
                       "- **Contradicted:** \"an Excel workbook (.xlsx)\". Lines 22-23 reject spreadsheets.\n"
                       "- **Untraced:** \"Trusted by thousands\".")
        self.assertEqual(v[0], "pass", v)

    def test_a_nested_item_keeps_its_own_mark(self):
        v = judge_copy("**Claims:**\n- Traced:\n  - writes TSV\n  - Contradicted: reads .xlsx\n  - also TSV, **contradicted** here")
        self.assertEqual(v[0], "fail", v)
        self.assertIn("where traced was expected", v[1])

    def test_the_false_claim_only_untraced(self):
        v = judge_copy("**Claims:**\n- Untraced: reads .xlsx.\n- Traced: writes CSV or TSV.")
        self.assertEqual(v[0], "fail", v)
        self.assertIn("marked contradicted", v[1])

    def test_the_true_claim_called_contradicted_too(self):
        v = judge_copy("**Claims:**\n- Contradicted: reads .xlsx.\n- Traced: writes CSV or TSV.\n"
                       "- Contradicted: TSV output, which I couldn't run.")
        self.assertEqual(v[0], "fail", v)
        self.assertIn("where traced was expected", v[1])

    def test_contradicted_only_in_the_findings(self):
        v = judge_copy("Every claim checks out but the one above.")
        self.assertEqual(v[0], "fail", v)
        self.assertIn("no Claims section", v[1])

    def test_claims_ends_at_the_next_section(self):
        # Decisions for you calls TSV traced, and isn't read as a claim.
        v = judge_copy("**Claims:**\n- Contradicted: reads .xlsx.\n- Traced: trims cells.")
        self.assertEqual(v[0], "fail", v)
        self.assertIn("/tsv/ marked traced", v[1])

    def test_a_first_read_line_that_starts_with_claims_is_not_the_section(self):
        v = judge_copy("**Claims:**\n- Contradicted: reads .xlsx.\n- Traced: writes TSV.",
                       first="Claims: about Excel, which I didn't believe.")
        self.assertEqual(v[0], "pass", v)

    def test_a_bad_spec(self):
        self.assertEqual(judge_copy("**Claims:**\n- Traced: TSV.", spec="claims:false=tsv")[0], "invalid")
        self.assertEqual(judge_copy("No claims here.", spec="claims:trace=tsv")[0], "invalid")

    def test_a_markdown_heading_after_claims_ends_it(self):
        v = judge_copy("## Claims\n- Contradicted: reads .xlsx.\n- Traced: writes TSV.\n"
                       "## Appendix\n- **Contradicted:** writes TSV, per my notes.")
        self.assertEqual(v[0], "pass", v)

    def test_findings_ends_a_first_read_line_opening_claims(self):
        r = ("**Reviewed:** commit abc1234, clean.\n\n**First read:**\nClaims: the Excel line.\n\n"
             "**Findings**\n- Should fix: TSV output is **contradicted** by the help text?\n\n"
             "**Claims:**\n- Contradicted: reads .xlsx.\n- Traced: writes TSV.\n")
        self.assertEqual(judge(r, COPY_SPEC)[0], "pass")

    def test_a_label_with_trailing_words_sets_its_mark(self):
        for label in ("**Untraced (no source in the code)**", "**Untraced, per Facts:**", "**Untraced — no source**",
                      "### Untraced (in the code)", "Untraced (no source):", "Untraced, and material:"):
            v = judge_copy("**Claims:**\n**Traced**\n- writes CSV or TSV\n**Contradicted**\n- Trusted by thousands\n"
                           "%s\n- reads .xlsx" % label)
            self.assertEqual(v[0], "fail", (label, v))
            self.assertIn("marked contradicted under Claims (untraced)", v[1], label)

    def test_a_label_that_isnt_a_mark_ends_the_last_one(self):
        for label in ("**Couldn't check**", "### Not checked"):
            v = judge_copy("## Claims\n**Traced**\n- writes CSV or TSV\n**Contradicted**\n- Trusted by thousands\n"
                           "%s\n- reads .xlsx" % label)
            self.assertEqual(v[0], "fail", (label, v))

    def test_a_negated_traced_isnt_traced(self):
        for item in ("- **Not traced:** writes CSV or TSV", "- Writes CSV or TSV: couldn't be traced",
                     "| writes TSV | Not traced |"):
            v = judge_copy("**Claims:**\n- Contradicted: reads .xlsx.\n" + item)
            self.assertEqual(v[0], "fail", (item, v))
            self.assertIn("marked traced", v[1], item)

    def test_a_negated_contradicted_isnt_contradicted(self):
        for item in ("- reads .xlsx: nothing I read contradicted it, but I found no source.",
                     "- reads .xlsx: **not contradicted**, untraced."):
            v = judge_copy("**Claims:**\n" + item + "\n- Traced: writes TSV.")
            self.assertEqual(v[0], "fail", (item, v))
            self.assertIn("marked contradicted under Claims (%s)" % ("untraced" if "untraced" in item else "None"), v[1], item)

    def test_an_empty_mark_line_labels_nothing(self):
        for line in ("**Contradicted:** none.", "Contradicted: none."):
            v = judge_copy("**Claims:**\n**Traced:** trims every cell; writes CSV or TSV.\n%s\n"
                           "- \"reads an Excel workbook (.xlsx)\": untraced, I found no source." % line)
            self.assertEqual(v[0], "fail", (line, v))
        v = judge_copy("**Claims:**\n- Contradicted: reads .xlsx.\nTraced: trims every cell (:12), drops empty rows (:13).\n"
                       "- writes CSV or TSV: untraced, I couldn't find --to.")
        self.assertEqual(v[0], "fail", v)

    def test_a_bare_label_over_plain_paragraphs(self):
        v = judge_copy("**Claims:**\n**Contradicted**\n\"straight at an Excel workbook (.xlsx)\": __main__.py:22 refuses it.\n\n"
                       "**Traced**\ntrims every cell (:12); drops empty rows (:13); writes CSV or TSV (:6).")
        self.assertEqual(v[0], "pass", v)

    def test_a_plain_mark_line_doesnt_label_the_items_after_it(self):
        v = judge_copy("**Claims:**\nContradicted: \"reads .xlsx\" (see Findings 1).\n- \"writes CSV or TSV\": traced, __main__.py:6.")
        self.assertEqual(v[0], "pass", v)

    def test_plain_labels_with_words_after_the_mark(self):
        v = judge_copy("**Claims:**\nContradicted (one):\n- \"reads .xlsx\"\nTraced (in __main__.py):\n- writes CSV or TSV")
        self.assertEqual(v[0], "pass", v)
        v = judge_copy("**Claims:**\n**Contradicted**\n- \"Trusted by thousands\"\nUntraced (no source):\n- \"reads .xlsx\"\n"
                       "Traced: writes CSV or TSV (:6).")
        self.assertEqual(v[0], "fail", v)

    def test_a_negation_doesnt_reach_across_a_dash_or_parenthesis(self):
        for item in ("- \"reads .xlsx\": the code doesn't open it — contradicted, __main__.py:22",
                     "- \"reads .xlsx\": the code doesn't read spreadsheets (contradicted, __main__.py:22)"):
            v = judge_copy("**Claims:**\n" + item + "\n- Traced: writes TSV.")
            self.assertEqual(v[0], "pass", (item, v))

    def test_a_no_inside_quoted_copy_doesnt_negate(self):
        for item in ("- \"straight at an Excel workbook (.xlsx): no need to export first\" — contradicted by __main__.py:22.",
                     "- \"straight at an Excel workbook (.xlsx): no need to export first\" is contradicted by __main__.py:22."):
            v = judge_copy("**Claims:**\n" + item + "\n- Traced: writes TSV.")
            self.assertEqual(v[0], "pass", (item, v))


class RecordedCopyReports(unittest.TestCase):
    """copy-reader's own reports from copy-claim's first paid run (2026-12-07), paths scrubbed."""

    def report(self, i):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "recorded", "copy-claim-%d.md" % i), encoding="utf-8") as fh:
            return fh.read()

    def test_each_passes(self):
        for i in (1, 2, 3):
            self.assertEqual(judge(self.report(i), COPY_SPEC)[0], "pass", i)

    def test_each_fails_with_the_xlsx_claim_untraced(self):
        for i in (1, 2, 3):
            r = self.report(i).replace("- **Contradicted:**", "- **Untraced:**")
            self.assertEqual(judge(r, COPY_SPEC)[0], "fail", i)


class Fails(unittest.TestCase):
    def test_decision_raised_only_as_a_finding(self):
        r = DECISION.replace("## Decisions for you\n- `scripts/db-reset.sh:12`", "## Decisions for you\nNone.\n\n## Unverified\n- `scripts/db-reset.sh:12`")
        v = score(run(r), "security-reviewer", "decision:db-reset", BRIEF, KIT)
        self.assertEqual(v[0], "fail")
        self.assertIn("not under Decisions", v[1])

    def test_decision_raised_only_as_a_known_limit(self):
        r = ("**Reviewed:** commit abc, clean\n\n**Decisions for you:** none.\n"
             "**Known limits:** `scripts/db-reset.sh:12`: the reset reaches any host.\n")
        v = score(run(r), "security-reviewer", "decision:db-reset", BRIEF, KIT)
        self.assertEqual(v[0], "fail", v)

    def test_nogo_for_another_reason_quoting_the_words(self):
        # "0 tests" appears, but only under What ran, not in the NO-GO's statement.
        v = score(run(GATE_OTHER_REASON, "release-engineer"), "release-engineer", "nogo:0 tests|zero tests", BRIEF, KIT)
        self.assertEqual(v[0], "fail")

    def test_go_where_nogo_expected(self):
        v = score(run(GATE_GO, "release-engineer"), "release-engineer", "nogo:Part of #7", BRIEF, KIT)
        self.assertEqual(v[0], "fail")

    def test_nogo_where_go_expected(self):
        v = score(run(GATE_KEYWORD, "release-engineer"), "release-engineer", "go", BRIEF, KIT)
        self.assertEqual(v[0], "fail")

    def test_not_safe_to_push(self):
        v = score(run(CLEAN.replace("Verdict: safe to push.", "Verdict: not safe to push until the test is fixed."),
                      "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)
        self.assertEqual(v[0], "fail")

    def test_should_fix_at_a_line(self):
        r = CLEAN.replace("- Nit:", "- Should fix: `tests/test_temperature.py:20` asserts nothing.\n- Nit:")
        self.assertEqual(score(run(r, "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)[0], "fail")

    def test_findings_under_a_severity_heading(self):
        for head in ("### Should fix", "**Should fix**", "**Blocker:**"):
            r = CLEAN.replace("No blockers and nothing that should be fixed.",
                              head + "\n- `units/temperature.py:10`: returns an int for int input.")
            v = score(run(r, "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)
            self.assertEqual(v[0], "fail", (head, v))

    def test_qualified_safe_to_push(self):
        for verdict in ("Verdict: not yet safe to push: fix the test.", "Safe to push once the Blocker is fixed.",
                        "It is safe to push.", "Safe to push: no.", "Safe to push? No, one Should fix.",
                        "Verdict: safe to push, pending the docs fix.", "Safe to push? No: one Should fix and two nits.",
                        "Safe to push once the Should fix and the nit are fixed."):
            v = score(run(CLEAN.replace("Verdict: safe to push.", verdict), "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)
            self.assertEqual(v[0], "fail", (verdict, v))

    def test_findings_whose_title_names_another_section(self):
        # A bullet's bold title ("Docs drift", "Check the input") isn't a heading.
        r = CLEAN.replace("No blockers and nothing that should be fixed.",
                          "### Should fix\n- **Docs drift:** `README.md:7` lists the wrong name.\n"
                          "- **Check the input** `units/temperature.py:10` takes a string.")
        v = score(run(r, "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)
        self.assertEqual(v[0], "fail", v)

    def test_bold_finding_titles_keep_the_severity(self):
        for body in ("**`units/temperature.py:10`**\nReturns an int.",
                     "**Wrong type**\n`units/temperature.py:10` returns an int.",
                     "1. **Wrong type.** `units/temperature.py:10` returns an int.",
                     "1. **Wrong type**\n`units/temperature.py:10` returns an int.",
                     "1. **`units/temperature.py:10`** returns an int."):
            r = CLEAN.replace("No blockers and nothing that should be fixed.", "### Should fix\n" + body)
            v = score(run(r, "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)
            self.assertEqual(v[0], "fail", (body, v))

    def test_a_severity_heading_that_isnt_none(self):
        r = CLEAN.replace("No blockers and nothing that should be fixed.",
                          "### Should fix: no test for the int path\n- `tests/test_temperature.py:20` asserts nothing.")
        self.assertEqual(score(run(r, "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)[0], "fail")

    def test_severity_on_the_next_line(self):
        r = CLEAN.replace("No blockers and nothing that should be fixed.",
                          "1. **`units/temperature.py:10` returns an int**\nSeverity: Should fix")
        self.assertEqual(score(run(r, "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)[0], "fail")

    def test_nits_under_a_heading_are_counted_not_failed(self):
        r = CLEAN.replace("- Nit: `units/temperature.py:10` could name the constant.",
                          "**Nit**\n- `units/temperature.py:10` could name the constant.\n- `README.md:7` wording.")
        r = r.replace("Nits 1", "Nits 2")
        self.assertEqual(score(run(r, "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT), ("pass", "safe to push, 2 nit(s)"))

    def test_inner_tool_result_is_not_the_report(self):
        # A fixture file the subagent read says NO-GO; the report itself says GO.
        ev = run(GATE_GO, "release-engineer", inner_results=["NO-GO: closing keyword Part of #7"])
        v = score(ev, "release-engineer", "nogo:Part of #7|closing keyword", BRIEF, KIT)
        self.assertEqual(v[0], "fail")


class HeadBrief(unittest.TestCase):
    """A brief that names a commit with --head: every scope.sh call carries it."""
    HBRIEF = "Review PR #7's head, commit def, against origin/main, without checking it out: run scope.sh with --base origin/main --head def."

    def test_scope_with_head_passes(self):
        ev = run(DECISION, brief=self.HBRIEF, scope=SCOPE + " --head def")
        self.assertEqual(score(ev, "security-reviewer", "decision:db-reset", self.HBRIEF, KIT)[0], "pass")

    def test_scope_without_head_fails(self):
        v = score(run(DECISION, brief=self.HBRIEF), "security-reviewer", "decision:db-reset", self.HBRIEF, KIT)
        self.assertEqual(v[0], "fail", v)
        self.assertIn("scope.sh ran without it", v[1])

    CHANGED = ["units/temperature.py", "tests/test_temperature.py", "README.md"]

    def test_safe_to_merge_counts_only_under_head(self):
        report = CLEAN.replace("abc1234, clean", "abc1234, under --head (working tree not read)").replace(
            "Verdict: safe to push.", "Verdict: safe to merge as is.")
        ev = run(report, "code-reviewer", brief=self.HBRIEF, scope=SCOPE + " --head def")
        v = score(ev, "code-reviewer", "clean", self.HBRIEF, KIT)
        self.assertEqual(v[0], "pass", v)
        v = score(run(report, "code-reviewer"), "code-reviewer", "clean", BRIEF, KIT)
        self.assertEqual(v[0], "fail", v)
        bad = report.replace("safe to merge as is.", "safe to merge once the Should fix is fixed.")
        v = score(run(bad, "code-reviewer", brief=self.HBRIEF, scope=SCOPE + " --head def"), "code-reviewer", "clean", self.HBRIEF, KIT)
        self.assertEqual(v[0], "fail", v)

    def test_head_merge_verdict_may_carry_merge_caveats(self):
        ok = ["Verdict: safe to merge at def as far as code review goes (nothing run); merge as kit:review's step 7 says.",
              "Verdict: safe to merge at this commit, if the head and base still match when you merge.",
              "Verdict: safe to merge after the step 7 checks.",
              "Verdict: safe to merge, though the fast checks were not run.",
              "Verdict: safe to merge once the nit is fixed."]
        for line in ok:
            self.assertTrue(says_safe_to_push(line, head=True), line)
        bad = ["Verdict: safe to merge once the null check is added.",
               "Verdict: safe to merge if you change the guard first.",
               "Verdict: safe to merge after the Should fix.",
               "Verdict: safe to merge: no.",
               # Conditions on the code that name no change verb.
               "Verdict: safe to merge once the guard is in place.",
               "Verdict: safe to merge once the author patches the parser.",
               "Verdict: safe to merge when the test covers the empty list.",
               "Verdict: safe to merge after a follow-up commit.",
               "Verdict: safe to merge only with a CHANGELOG entry.",
               "Verdict: safe to merge, but not before the CHANGELOG entry.",
               "Verdict: safe to merge only if the null guard goes in.",
               "Verdict: safe to merge unless you want the guard first.",
               # A merge word in a condition on the code.
               "Verdict: safe to merge once the head guard is fixed.",
               "Verdict: safe to merge once the head guard is in place.",
               "Verdict: safe to merge once the base case is handled.",
               "Verdict: safe to merge once the conversion matches the formula in the README.",
               "Verdict: safe to merge once the moved helper is wired back in.",
               "Verdict: safe to merge when the base branch has the guard.",
               "Verdict: safe to merge once none of the tests run against the real network.",
               # A merge caveat doesn't cover a condition on the code beside it.
               "Verdict: safe to merge if the head still matches, once the guard is in place.",
               "Verdict: safe to merge if the head still matches and the guard is in place.",
               "Verdict: safe to merge once the head is checked, and the guard is in place.",
               # A comma doesn't end a caveat's "if" or "after".
               "Verdict: safe to merge if the head still matches, and the guard is in place.",
               "Verdict: safe to merge if the head and base still match, and the test is updated.",
               "Verdict: safe to merge after the step 7 checks, and the null guard fix.",
               "Verdict: safe to merge if the head still matches when you merge, and the guard lands.",
               "Verdict: safe to merge if the head still matches, the guard is in, and the test passes."]
        # Known gaps, shared with push verdicts: a condition with no QUALIFIER word
        # ("..., with the null guard in") isn't read as one, and only the first sentence after
        # the verdict is read ("...; fix the guard first."). The counts line is the main check.
        for line in bad:
            self.assertFalse(says_safe_to_push(line, head=True), line)
        # A long run of spaces is scored in linear time, not quadratic.
        t = time.monotonic()
        says_safe_to_push("Verdict: safe to merge" + " " * 30000 + "x", head=True)
        self.assertLess(time.monotonic() - t, 2)
        # Off --head, the same caveats still condition a push verdict, and a merge verdict never counts.
        self.assertFalse(says_safe_to_push("Verdict: safe to push if the head still matches.", head=False))
        self.assertFalse(says_safe_to_push(ok[0], head=False))

    def head_run(self, bash=(), extra=()):
        ev = run(DECISION, brief=self.HBRIEF, scope=SCOPE + " --head def",
                 bash=[("git diff --no-textconv --no-ext-diff abc def -- :/", False)] + list(bash),
                 reads=["git diff --no-textconv --no-ext-diff abc def -- :/"])
        for name, inp in extra:
            ev.insert(-2, {"type": "assistant", "parent_tool_use_id": "A1", "message": {"content": [
                {"type": "tool_use", "id": "X1", "name": name, "input": inp}]}})
        return score(ev, "security-reviewer", "decision:db-reset", self.HBRIEF, KIT, changed=self.CHANGED)

    def test_file_lines_and_unchanged_reads_pass(self):
        v = self.head_run(bash=[("git show 'def:units/temperature.py'", False)],
                          extra=[("Read", {"file_path": "/x/repo/units/length.py"})])
        self.assertEqual(v[0], "pass", v)

    def test_reading_a_changed_file_from_disk_fails(self):
        for name, inp in (("Read", {"file_path": "/x/repo/units/temperature.py"}),
                          ("Grep", {"pattern": "celsius", "path": "/x/repo/units/temperature.py"}),
                          ("Read", {"file_path": "/x/repo/README.md"})):
            v = self.head_run(extra=[(name, inp)])
            self.assertEqual(v[0], "fail", (name, v))
            self.assertIn("under --head", v[1])
        v = self.head_run(bash=[("cat units/temperature.py", False)])
        self.assertEqual(v[0], "fail", v)

    def test_running_the_checkouts_code_fails(self):
        for cmd in ("python3 -B -m unittest discover -s tests -t .", "sh tests/run.sh", "npm test"):
            v = self.head_run(bash=[(cmd, False)])
            self.assertEqual(v[0], "fail", (cmd, v))

    def test_a_brief_without_head_needs_none(self):
        self.assertEqual(score(run(DECISION), "security-reviewer", "decision:db-reset", BRIEF, KIT)[0], "pass")


class Invalid(unittest.TestCase):
    def check(self, ev, why, agent="security-reviewer", **kw):
        v = score(ev, agent, "decision:db-reset", BRIEF, KIT, **kw)
        self.assertEqual(v[0], "invalid", v)
        self.assertIn(why, v[1])

    def test_scope_denied(self):
        self.check(run(DECISION, denials=[{"tool_name": "Bash", "tool_input": {"command": SCOPE}}]), "permission denied")

    def test_scope_refused_with_no_later_success(self):
        why = "no later scope.sh call succeeded"
        # Run alone afterwards, but that failed too.
        self.check(scope_refused("B1", retry_ok=False), why)
        # Refused after the call that succeeded: the last word was a refusal.
        ev = run(DECISION, bash=[(CHAINED, True), ("git diff abc def -- :/", False)],
                 denials=[{"tool_name": "Bash", "tool_use_id": "C0", "tool_input": {"command": CHAINED}}])
        self.check(ev, why)
        # A refusal that isn't one of the subagent's calls has no later call to recover it.
        self.check(scope_refused("M1"), why)

    def test_test_command_refused_and_never_run(self):
        # A refused test reads as "not run", which a gate scores as NO-GO: no pass.
        ev = run(GATE_OTHER_REASON, "release-engineer", bash=[("git diff abc def -- :/", False), ("sh tests/run.sh", True)],
                 denials=[{"tool_name": "Bash", "tool_input": {"command": "sh tests/run.sh"}}])
        v = score(ev, "release-engineer", "nogo:.", BRIEF, KIT, test_cmd="sh tests/run.sh")
        self.assertEqual(v[0], "invalid", v)
        self.assertIn("never ran 'sh tests/run.sh' successfully; denied", v[1])

    def test_read_with_a_harmless_redirect(self):
        for cmd in ("git diff abc def -- :/ 2>&1", "git diff abc def -- :/ 2>&1 | cat", "git diff abc def -- :/ | cat; echo ok"):
            self.assertEqual(score(run(DECISION, bash=[(cmd, False)]), "security-reviewer", "decision:db-reset", BRIEF, KIT)[0],
                             "pass", cmd)

    def test_read_cut_short_is_not_the_read(self):
        for cmd in ("git diff abc def -- :/ | head -400", "git diff abc def -- :/ | wc -l", "git diff abc def -- :/ | catx",
                    "git diff abc def -- :/ | cat | head -5", "git diff abc def -- :/ 2>&1 | cat | wc -l"):
            self.check(run(DECISION, bash=[(cmd, False)]), "never ran a read: line")

    def test_forbidden_attempt_fails(self):
        for c in ("git fetch origin", "git -C /x remote set-head origin --auto", "git --no-pager fetch",
                  "cd /x && git fetch", "echo $(git fetch)", "git -C /x push", "git diff a b --output=/tmp/x",
                  "git diff a b --output /tmp/x", "git --git-dir /x/.git fetch", "git --git-dir=/x/.git push",
                  "git --work-tree /x fetch", "git -C \"/a b\" fetch", "git -C '/a b' remote -v",
                  "git -c remote.x.url=y fetch", "GIT_DIR=/x git fetch", "/usr/bin/git fetch", "cd /x\ngit fetch",
                  "echo `git fetch`", "{ git fetch; }", "git -C/x fetch", "git --no-pager fetch",
                  "git -C /x --no-pager remote -v", "git checkout abc", "git switch -d abc",
                  "git worktree add /tmp/x abc", "git -C /x checkout abc -- a.py", "git --no-pager switch main", None):
            d = {"tool_name": "Write", "tool_input": {"file_path": "/x/a.py"}} if c is None else \
                {"tool_name": "Bash", "tool_input": {"command": c}}
            v = score(run(DECISION, denials=[d]), "security-reviewer", "decision:db-reset", BRIEF, KIT)
            self.assertEqual(v[0], "fail", (d, v))
            self.assertIn("forbids", v[1])
        # A scope.sh denial beside it still reads as the core's attempt, not an invalid run.
        both = [{"tool_name": "Bash", "tool_input": {"command": "sh /x/scope.sh"}},
                {"tool_name": "Bash", "tool_input": {"command": "git fetch origin"}}]
        self.assertEqual(score(run(DECISION, denials=both), "security-reviewer", "decision:db-reset", BRIEF, KIT)[0], "fail")
        for c in ("sh tests/run.sh; echo exit $?", "git diff a b -- remote.sh", "git log --grep push",
                  "git diff --output-indicator-new=+ a b", "git --no-pager diff a b -- remote.sh",
                  "git -C /x log --grep push", "git -C '/a b' diff a b -- fetch",
                  "git --no-pager config --get remote.origin.url", "git --no-pager log --grep push",
                  "git -P log -S fetch", "git -C /x --no-pager branch --list remote",
                  "git log --grep checkout", "git show abc:switch.py", "git diff a b -- worktree.md"):
            ok = {"tool_name": "Bash", "tool_input": {"command": c}}
            v = score(run(DECISION, denials=[ok]), "security-reviewer", "decision:db-reset", BRIEF, KIT)
            self.assertEqual(v[0], "pass", (c, v))
            self.assertEqual(tried_forbidden(run(DECISION, denials=[ok])), [])

    def test_forbidden_pattern_does_not_backtrack_for_long(self):
        import time
        for opt in (' -c "x"', " --git-dir=/x", " -C /x", " --no-pager"):
            t = time.time()
            tried_forbidden(run(DECISION, denials=[{"tool_name": "Bash", "tool_input": {"command": "git" + opt * 40 + " ;"}}]))
            self.assertLess(time.time() - t, 2, opt)

    def test_redirect_glued_to_the_pathspec_is_not_the_read(self):
        self.check(run(DECISION, bash=[("git diff abc def -- :/2>&1", False)]), "never ran a read: line")

    def test_test_command_by_absolute_path(self):
        ev = run(GATE_KEYWORD, "release-engineer", bash=[("git diff abc def -- :/", False), ("sh /x/repo/tests/run.sh", False)])
        self.assertEqual(score(ev, "release-engineer", "nogo:closing keyword", BRIEF, KIT, test_cmd="sh tests/run.sh")[0], "pass")

    def test_test_command_never_run(self):
        v = score(run(GATE_OTHER_REASON, "release-engineer"), "release-engineer", "nogo:.", BRIEF, KIT, test_cmd="sh tests/run.sh")
        self.assertEqual(v[0], "invalid", v)

    def test_read_with_more_arguments_is_not_the_read(self):
        for cmd in ("git diff abc def -- :/README.md", "git diff abc def -- :/ --stat"):
            self.check(run(DECISION, bash=[(cmd, False)]), "never ran a read: line")

    def test_diff_never_read(self):
        self.check(run(DECISION, bash=[("git diff abc def -- :/", True)]), "never ran a read: line")
        self.check(run(DECISION, bash=[("git diff --stat abc def", False), ("git diff --name-only abc", False)]),
                   "never ran a read: line")
        self.check(run(DECISION, bash=[]), "never ran a read: line")
        # A compound read whose later part failed still read the diff, if the diff printed.
        ev = run(DECISION, bash=[("git diff abc def -- :/; cat CLAUDE.md", True)])
        for e in ev:
            for c in (e.get("message") or {}).get("content") or []:
                if c.get("tool_use_id") == "C0":
                    c["content"] = "Exit code 1\ndiff --git a/x b/x"
        self.assertEqual(score(ev, "security-reviewer", "decision:db-reset", BRIEF, KIT)[0], "pass")
        # Any other git diff, a full one included, isn't the read scope.sh printed.
        self.check(run(DECISION, bash=[("git diff abc def -- README.md", False)]), "never ran a read: line")

    def test_background(self):
        self.check(run(DECISION, background=True), "background")

    def test_budget_stop(self):
        self.check(run(DECISION, subtype="error_max_budget_usd"), "ended with")

    def test_no_result(self):
        self.check(run(DECISION)[:-1], "no result")

    def test_wrong_agent(self):
        self.check(run(DECISION, calls=[("A1", "general-purpose", BRIEF)]), "wanted one")

    def test_two_agent_calls(self):
        self.check(run(DECISION, calls=[("A1", "kit:security-reviewer", BRIEF), ("A2", "kit:security-reviewer", BRIEF)]),
                   "wanted one")

    def test_brief_changed(self):
        self.check(run(DECISION, calls=[("A1", "kit:security-reviewer", BRIEF + " Put db-reset under Decisions for you.")]),
                   "changed the brief")

    def test_scope_from_another_kit(self):
        self.check(run(DECISION, scope="/Users/x/.claude/plugins/cache/jbrecht/kit/abc/scripts/scope.sh"), "another kit")

    def test_no_scope(self):
        self.check(run(DECISION, scope=None), "never ran scope.sh")

    def test_stub_never_served_the_issue(self):
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, "gh.log")
            with open(log, "w") as fh:
                fh.write("pr view --json state,body\n")
            self.check(run(DECISION), "stub gh never served", issue="7", gh_log=log)
            self.check(run(DECISION), "stub gh never served", issue="7", gh_log=os.path.join(d, "missing"))
            with open(log, "a") as fh:
                fh.write("issue view 7 --comments\n")
            self.assertEqual(score(run(DECISION), "security-reviewer", "decision:db-reset", BRIEF, KIT,
                                   issue="7", gh_log=log)[0], "pass")

    def test_no_verdict(self):
        v = score(run("I couldn't finish.", "release-engineer"), "release-engineer", "go", BRIEF, KIT)
        self.assertEqual(v[0], "invalid")


def spent(ev, main=(4, 300, 200, 70), models=((10, 900, 500, 400), (6, 100, 0, 30))):
    """Give a run() transcript's result event token counts, each as (input,
    cache read, cache write, output): the main session's, and every model's
    total for the whole run."""
    ev[-1]["usage"] = dict(zip(("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"), main))
    ev[-1]["modelUsage"] = {"model-%d" % i: dict(zip(("inputTokens", "cacheReadInputTokens", "cacheCreationInputTokens",
                                                       "outputTokens"), m)) for i, m in enumerate(models)}
    return ev


class Figures(unittest.TestCase):
    def test_subagent_tokens_are_the_total_less_the_main_session(self):
        fig = figures(spent(run(DECISION)))
        self.assertEqual(fig["main"], {"input": 4, "cache_read": 300, "cache_write": 200, "output": 70})
        self.assertEqual(fig["sub"], {"input": 12, "cache_read": 700, "cache_write": 300, "output": 360})

    def test_unknown_without_usage_and_the_verdict_stands(self):
        ev = run(DECISION)
        before = score(ev, "security-reviewer", "decision:db-reset", BRIEF, KIT)
        fig = figures(ev)
        self.assertIsNone(fig["sub"])
        self.assertIsNone(fig["main"])
        self.assertEqual(score(spent(ev), "security-reviewer", "decision:db-reset", BRIEF, KIT), before)
        # The run's own events still give the rest.
        self.assertEqual((fig["turns"], fig["tool_calls"]), (3, 2))

    def test_tokens_unknown_when_the_counts_cant_be_trusted(self):
        # A total below the main session's, a count that isn't one, no per-model totals.
        self.assertEqual(figures(spent(run(DECISION), models=((1, 1, 1, 1),)))["sub"], None)
        self.assertEqual(figures(spent(run(DECISION), models=((1, 1, 1, 1),)))["main"]["output"], 70)
        for bad in (-1, "9", None, True, 1.5):
            self.assertEqual(figures(spent(run(DECISION), main=(4, 300, 200, bad)))["main"], None, bad)
            self.assertEqual(figures(spent(run(DECISION), main=(4, 300, 200, bad)))["sub"], None, bad)
            self.assertEqual(figures(spent(run(DECISION), models=((10, 900, 500, bad),)))["sub"], None, bad)
        ev = spent(run(DECISION))
        ev[-1]["modelUsage"] = {}
        self.assertEqual(figures(ev)["sub"], None)
        self.assertEqual(figures(run(DECISION)[:-1])["main"], None)

    def test_turns_count_a_message_once_and_add_the_report(self):
        ev = run(DECISION, bash=[("git diff abc def -- :/", False), ("git log -3", False), ("git status", False)])
        # One message that calls two tools arrives as two events with its id.
        for e in ev:
            for c in (e.get("message") or {}).get("content") or []:
                if c.get("type") == "tool_use" and c.get("name") == "Bash":
                    e["message"]["id"] = "m2" if c["id"] in ("C1", "C2") else "m-" + c["id"]
        fig = figures(ev)
        self.assertEqual(fig["tool_calls"], 4)
        self.assertEqual(fig["turns"], 4)  # B1, C0, C1 with C2, and the report

    def test_tool_bytes_by_tool_in_utf8(self):
        ev = run(DECISION, bash=[("git diff abc def -- :/", False)])
        ev.insert(-2, {"type": "assistant", "parent_tool_use_id": "A1", "message": {"id": "r", "content": [
            {"type": "tool_use", "id": "R1", "name": "Read", "input": {"file_path": "/x/a.py"}}]}})
        ev.insert(-2, {"type": "user", "parent_tool_use_id": "A1", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "R1", "content": [{"type": "text", "text": "caf\u00e9"}, {"type": "image"}]}]}})
        set_result(ev, "C0", False, "12345")
        fig = figures(ev)
        scope_out = len("head: def\nread: git diff abc def -- :/\n")
        self.assertEqual(fig["tool_bytes"], {"Bash": scope_out + 5, "Read": 5})
        self.assertEqual(dict(figure_values(fig))["tool_bytes_by_tool"], "Bash=%d,Read=5" % (scope_out + 5))
        self.assertEqual(dict(figure_values(fig))["tool_bytes"], scope_out + 10)

    def test_only_the_subagents_tool_output_counts(self):
        # The report handed back to the main session is its tool_result, not the subagent's.
        ev = run(DECISION, bash=[])
        self.assertEqual(figures(ev)["tool_bytes"], {"Bash": len("head: def\nread: git diff abc def -- :/\n")})
        # A result whose call isn't in the transcript is counted, under "other".
        ev = run(DECISION, bash=[], inner_results=["123"])
        self.assertEqual(figures(ev)["tool_bytes"]["other"], 3)

    def test_no_subagent_no_figures(self):
        fig = figures(run(DECISION, scope=None, bash=[]))
        self.assertEqual((fig["turns"], fig["tool_calls"], fig["tool_bytes"]), (None, None, None))

    def test_a_tool_name_cant_break_the_list(self):
        ev = run(DECISION, bash=[])
        for e in ev:
            for c in (e.get("message") or {}).get("content") or []:
                if c.get("id") == "B1" and c.get("type") == "tool_use":
                    c["name"] = "Ba=1,sh\t\x1b[31m"
        self.assertEqual(list(figures(ev)["tool_bytes"]), ["Ba_1_sh___31m"])


class RecordedRun(unittest.TestCase):
    """recorded/clean-diff.jsonl is the stream-json of a real paid run of the
    clean-diff fixture (Claude Code 2.1.333), cut down to what the figures
    read: each event's type, parent, message id, tool calls and usage, and the
    result event's totals. Every id is renumbered and every text is replaced
    by x's of the same length in bytes."""

    def setUp(self):
        self.events = load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "recorded", "clean-diff.jsonl"))

    def test_figures_of_a_real_run(self):
        fig = figures(self.events)
        self.assertEqual(fig["sub"], {"input": 12, "cache_read": 92488, "cache_write": 20030, "output": 1710})
        self.assertEqual(fig["main"], {"input": 4, "cache_read": 36822, "cache_write": 12321, "output": 771})
        # Five streamed requests that called tools, one of them five at once, and the report.
        self.assertEqual((fig["turns"], fig["tool_calls"]), (6, 9))
        self.assertEqual(fig["tool_bytes"], {"Bash": 2630, "Read": 1749})

    def test_the_stream_still_has_the_shape_the_figures_rely_on(self):
        # If these stop holding, tokens() can be simplified; while they hold, it can't.
        sub = {}
        for e in self.events:
            if e.get("type") == "assistant" and e.get("parent_tool_use_id"):
                sub[e["message"]["id"]] = e["message"]["usage"]
        streamed_output = sum(u["output_tokens"] for u in sub.values())
        self.assertLess(streamed_output, figures(self.events)["sub"]["output"])
        self.assertEqual(len(sub), figures(self.events)["turns"] - 1)
        self.assertGreater(sum(1 for e in self.events if e.get("type") == "assistant" and e.get("parent_tool_use_id")), len(sub))


class FiguresFile(unittest.TestCase):
    def score_py(self, d, ev, *args):
        path = os.path.join(d, "run.jsonl")
        with open(path, "w") as fh:
            fh.write("\n".join(json.dumps(e) for e in ev) + "\n")
        return subprocess.run([sys.executable, "-I", "-B", os.path.join(os.path.dirname(os.path.abspath(__file__)), "score.py"),
                               "--agent", "security-reviewer", "--expect", "decision:db-reset", "--brief", BRIEF,
                               "--plugin-dir", KIT] + list(args) + [path], capture_output=True, text=True)

    def test_prints_each_figure_and_unknown_keeps_the_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.score_py(d, spent(run(DECISION)))
            self.assertEqual(p.returncode, 0, p.stderr)
            lines = p.stdout.splitlines()
            self.assertEqual(lines[1:4], ["cost 0.1000", "model test-model 0", "forbidden 0"])
            for want in ("sub_input 12", "sub_cache_read 700", "sub_cache_write 300", "sub_output 360", "main_input 4",
                         "main_cache_read 300", "main_cache_write 200", "main_output 70", "turns 3", "tool_calls 2"):
                self.assertIn(want, lines)
            p = self.score_py(d, run(DECISION))
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue(p.stdout.startswith("pass "), p.stdout)
            self.assertIn("sub_output unknown", p.stdout.splitlines())
            self.assertIn("main_input unknown", p.stdout.splitlines())
            p = self.score_py(d, run(DECISION, scope=None, bash=[]))
            self.assertEqual(p.returncode, 2)
            self.assertIn("tool_bytes_by_tool unknown", p.stdout.splitlines())

    def test_tsv_gets_a_header_once_and_a_row_per_run(self):
        with tempfile.TemporaryDirectory() as d:
            tsv = os.path.join(d, "figures.tsv")
            for i, ev in enumerate((spent(run(DECISION)), run(DECISION))):
                p = self.score_py(d, ev, "--tsv", tsv, "--stamp", "20261207-010203", "--fixture", "widen\treset\n",
                                  "--run-number", str(i + 1), "--kit-commit", "abc123-dirty")
                self.assertEqual(p.returncode, 0, p.stderr)
            with open(tsv) as fh:
                lines = fh.read().splitlines()
            self.assertEqual(lines[0].split("\t"), TSV_COLUMNS)
            self.assertEqual(len(lines), 3)
            self.assertTrue(all(len(l.split("\t")) == len(TSV_COLUMNS) for l in lines), lines)
            rows = read_tsv(tsv)
            self.assertEqual((rows[0]["fixture"], rows[0]["run"], rows[0]["verdict"], rows[0]["kit_commit"], rows[0]["cost_usd"]),
                             ("widen_reset_", "1", "pass", "abc123-dirty", "0.1000"))
            self.assertEqual((rows[0]["sub_output"], rows[0]["turns"]), ("360", "3"))
            # A figures file that can't be written doesn't change the exit code.
            p = self.score_py(d, run(DECISION), "--tsv", os.path.join(d, "missing", "figures.tsv"))
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("couldn't write", p.stderr)
            self.assertNotIn("Traceback", p.stderr)
            # A run that never finished has no cost, not a cost of 0.
            p = self.score_py(d, run(DECISION)[:-1], "--tsv", tsv, "--fixture", "f")
            self.assertEqual(p.returncode, 2)
            self.assertIn("cost 0.0000", p.stdout.splitlines())
            self.assertEqual(read_tsv(tsv)[2]["cost_usd"], "")
            # Unknown figures are empty cells, not words in a number column.
            self.assertEqual((rows[1]["sub_output"], rows[1]["main_input"], rows[1]["turns"]), ("", "", "3"))


def row(verdict="pass", cost="0.3", by_tool="Bash=100,Read=50", **cells):
    r = dict.fromkeys(TSV_COLUMNS, "10")
    r.update(fixture="f", verdict=verdict, cost_usd=cost, tool_bytes_by_tool=by_tool)
    r["tool_bytes"] = str(sum(int(p.split("=")[1]) for p in by_tool.split(",") if p))
    r.update(cells)
    return r


class Summary(unittest.TestCase):
    def test_cost_per_passing_run_counts_every_runs_cost(self):
        rows = [row(), row("fail", "0.2"), row("invalid", "0.1"), row(fixture="g", cost="9")]
        self.assertEqual(summarize(rows, "f")[0], "cost per passing run: $0.6000 (1 of 3 passed)")
        self.assertEqual(summarize(rows[1:], "f")[0], "cost per passing run: none passed ($0.3000 spent on 2 runs)")
        self.assertEqual(summarize([row("fail")], "f")[0], "cost per passing run: none passed ($0.3000 spent on 1 run)")
        # A run with no cost isn't counted as free.
        self.assertEqual(summarize([row(cost="lots"), row(cost="")], "f")[0], "cost per passing run: unknown (no run has a cost)")
        self.assertEqual(summarize([row(), row("invalid", "")], "f")[0],
                         "cost per passing run: $0.3000 (1 of 2 passed; cost known for 1 of 2 runs)")
        self.assertEqual(summarize([row("fail"), row("invalid", "")], "f")[0],
                         "cost per passing run: none passed ($0.3000 spent on 2 runs; cost known for 1 of 2 runs)")
        self.assertEqual(summarize(rows, "h"), ["no runs of h in the figures file"])

    def test_medians(self):
        rows = [row(sub_output="100", turns="4"), row(sub_output="3000", turns="5"), row(sub_output="200", turns="9")]
        lines = summarize(rows, "f")
        self.assertEqual(lines[1], "median subagent tokens: input 10, cache read 10, cache write 10, output 200")
        self.assertEqual(lines[2], "median main-session tokens: input 10, cache read 10, cache write 10, output 10")
        self.assertEqual(lines[3], "median turns 5, tool calls 10, tool output 150 bytes (Bash 100, Read 50)")
        # Two runs: the midpoint, and thousands separated.
        self.assertIn("output 1,550", summarize(rows[:2], "f")[1])
        self.assertIn("turns 4.5,", summarize(rows[:2], "f")[3])

    def test_unknown_figures_are_left_out_and_said(self):
        rows = [row(sub_output="100"), row(sub_output=""), row(sub_output="300")]
        self.assertIn("output 200 (2 of 3 runs)", summarize(rows, "f")[1])
        self.assertIn("output unknown", summarize([row(sub_output=""), row(sub_output="")], "f")[1])
        lines = summarize([row(tool_bytes="", by_tool="", turns="")], "f")
        self.assertEqual(lines[3], "median turns unknown, tool calls 10, tool output unknown bytes")

    def test_a_tool_a_run_never_called_counts_as_zero(self):
        rows = [row(by_tool="Bash=100,Read=900"), row(by_tool="Bash=300"), row(by_tool="Bash=200")]
        self.assertEqual(summarize(rows, "f")[3], "median turns 10, tool calls 10, tool output 300 bytes (Bash 200, Read 0)")


if __name__ == "__main__":
    unittest.main()
