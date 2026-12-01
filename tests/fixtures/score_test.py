"""Offline tests for score.py on synthetic transcripts: what passes, what fails,
and every way a run can look like a pass without being one.

    python3 -I -B tests/fixtures/score_test.py
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score import score, tried_forbidden  # noqa: E402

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
                  "git -C /x --no-pager remote -v", None):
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
                  "git -P log -S fetch", "git -C /x --no-pager branch --list remote"):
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


if __name__ == "__main__":
    unittest.main()
