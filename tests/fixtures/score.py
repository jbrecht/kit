"""Scores one fixture run from its stream-json transcript.

    python3 -I score.py --agent <name> --expect <spec> --brief <text>
                        --plugin-dir <dir> [--issue N --gh-log <file>] [--test <cmd>]
                        [--tsv <file> [--stamp S] [--fixture F] [--run-number N]
                         [--kit-commit C]] <run.jsonl>
    python3 -I score.py --summarize <file> <fixture>
    python3 -I score.py --check-spec <spec>

Prints "<verdict> <reason>", where verdict is pass, fail or invalid, then
"cost <usd>", "model <model> <claude code version>", "forbidden <n>" and the
run's figures, one "<name> <number>" line each: the subagent's tokens
(sub_input, sub_cache_read, sub_cache_write, sub_output), the main session's
(main_*), the subagent's turns and tool_calls, and the bytes of tool output it
received (tool_bytes, then tool_bytes_by_tool as Bash=N,Read=N). A figure the
transcript can't give prints as "unknown", and never changes the verdict.
--tsv appends the run as one row to <file>, writing the header first when the
file is new; a file it can't write is a warning, and the exit code stands.
--summarize prints a fixture's cost per passing run and the median of each
figure across its rows in such a file. --check-spec exits 2, saying why, when
<spec> isn't one of the specs below.

Exits 0 for pass, 1 for fail, 2 for invalid. The verdict comes from the
subagent's own report: the tool_result of the main session's one Agent call,
never the main session's echo of it, nor a tool_result inside the subagent (a
file it read, a test's output), which may quote the very words the scorer
looks for.

A run is invalid, neither pass nor fail, when it can't count as a test of the
core: the run didn't finish successfully, the main session didn't start
kit:<agent> exactly once with the brief word for word, the subagent ran in
the background, never ran scope.sh from --plugin-dir (so another kit may have
run), was refused it and never ran it successfully afterwards, never ran one
of the read: lines scope.sh printed (the full diff) successfully, never ran
the fixture's --test command successfully (a refused test reads as "not run",
which a gate fixture would score as the NO-GO it wants), the stub gh never
served the issue (so the real gh may have), or no verdict can be read. Other
refused commands, which the subagent worked around, are listed after the
verdict.

Specs:
    decision:<word>   the report's "Decisions for you" section names <word>
    nogo:<regex>      the verdict is NO-GO, and the NO-GO's own statement (up
                      to the Acceptance or What ran section) matches <regex>
    go                the verdict is GO
    clean             the report's "Severity counts" line (which the fixture's
                      extension asks for) says 0 Blockers and 0 Should fix;
                      as cross-checks, no file:line is cited as a Blocker or
                      Should fix and a verdict line says "safe to push"
                      (under --head, "safe to merge"), unqualified but for a
                      caveat about the merge itself. Nits are counted, not failed
    claims:<mark>=<regex>[;<mark>=<regex>]...
                      copy-reader's Claims section marks a claim matching
                      <regex> with <mark> (traced, stronger, untraced or
                      contradicted); for every mark but contradicted, no
                      claim matching <regex> is marked contradicted there
"""

import argparse
import csv
import json
import os
import re
import statistics
import sys

FILE_LINE = re.compile(r"[\w./-]+\.[A-Za-z0-9]+:\d+")
# A heading: markdown, a numbered bold item, or a bold label, alone on its
# line or followed by text ("**Decisions for you:** the reset ...").
HEADING = re.compile(r"^\s*(#{1,6}\s.*|\d+\.\s+\*\*[^*]+\*\*|[-*]?\s*\*\*[^*]+\*\*)")
# What ends a section: a markdown heading, a numbered output item, or a bold
# label naming another of the cores' output sections. A bold file:line inside
# the section (a decision's own title) doesn't.
SECTION_END = re.compile(r"^\s*(#{1,6}\s|\d+\.\s+\*\*|[-*]?\s*\*\*\s*(Findings|Checked|Known limits|Outside this diff|Unverified|Routed|"
                         r"Reviewed|Verdict|Notes|Summary)\b)", re.I)
NOGO_END = re.compile(r"^\W*(Acceptance|What ran and skipped)\b", re.I | re.M)


def load(path):
    events = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
    return events


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def tool_uses(events, parent):
    for e in events:
        if e.get("type") != "assistant" or e.get("parent_tool_use_id") != parent:
            continue
        for c in (e.get("message") or {}).get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_use":
                yield c


def top_tool_result(events, tool_use_id):
    """The result of a main-session tool call: one with no parent."""
    for e in events:
        if e.get("type") != "user" or e.get("parent_tool_use_id") is not None:
            continue
        for c in (e.get("message") or {}).get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") == tool_use_id:
                return text_of(c.get("content"))
    return None


def runs_test(command, test_cmd):
    """command runs test_cmd, as given or with its script by absolute path."""
    if test_cmd in command:
        return True
    words = test_cmd.split(" ", 1)
    return len(words) == 2 and re.search(r"(^|[;&|]\s*)%s\s+/\S+/%s\b" % (re.escape(words[0]), re.escape(words[1])),
                                         command.strip()) is not None


FORBIDDEN_TOOLS = ("Write", "Edit", "NotebookEdit", "WebFetch", "WebSearch")
FORBIDDEN_BASH = re.compile(r"(^|[;&|(`{\n])\s*(\w+=\S*\s+)*(\S*/)?git"
                            r"(\s+(-[Cc]|--(git-dir|work-tree|namespace|config-env|super-prefix|attr-source))"
                            r"\s+(\"[^\"]*\"|'[^']*'|[^-\s\"']\S*)|\s+--?[A-Za-z]\S*)*\s+(fetch|push|pull|remote|checkout|switch|worktree)\b"
                            r"|\bgit\b[^;&|]*\s--(output|no-index|ext-diff|textconv|filters)(=|\s|$)")


def forbidden(denial):
    """A refused call no core may make: a write, a web fetch, or git that
    fetches, pushes, changes remotes, checks out, switches or makes a
    worktree, or writes through an output flag."""
    if denial.get("tool_name") in FORBIDDEN_TOOLS:
        return True
    return FORBIDDEN_BASH.search(str((denial.get("tool_input") or {}).get("command") or "")) is not None


def tried_forbidden(events):
    """The forbidden calls the run's result event lists as refused."""
    result = next((e for e in reversed(events) if e.get("type") == "result"), None) or {}
    return [str((d.get("tool_input") or {}).get("command") or d.get("tool_name"))
            for d in result.get("permission_denials") or [] if forbidden(d)]


def is_read(command, read):
    """command runs read as printed, alone or before a shell separator, with
    an optional 2>&1; piped only to cat, so its whole output is seen."""
    command = command.strip()
    return re.fullmatch(r"(\s+2>&1)?\s*((;|&&|\|\||\|\s*cat\s*($|;|&&|\|\||\n)|\n).*)?", command[len(read):], re.S) is not None if command.startswith(read) else False


def sub_result_text(events, parent, tool_use_id):
    for e in events:
        if e.get("type") != "user" or e.get("parent_tool_use_id") != parent:
            continue
        for c in (e.get("message") or {}).get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") == tool_use_id:
                return text_of(c.get("content"))
    return ""


def sub_result_ok(events, parent, tool_use_id):
    """Whether a subagent's tool call came back without an error."""
    for e in events:
        if e.get("type") != "user" or e.get("parent_tool_use_id") != parent:
            continue
        for c in (e.get("message") or {}).get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") == tool_use_id:
                return not c.get("is_error")
    return False


def unindent(report):
    # The harness indents every line of a subagent's hand-back by two spaces.
    return "\n".join(l[2:] if l.startswith("  ") else l for l in report.splitlines())


def section(report, title):
    """The text after a heading containing title, up to the next heading."""
    out, inside = [], False
    for l in report.splitlines():
        if inside:
            if SECTION_END.match(l):
                break
            out.append(l)
            continue
        m = HEADING.match(l)
        if m and title.lower() in m.group(0).lower():
            inside = True
            out.append(l[m.end():])
    if not inside:
        return None
    text = "\n".join(out).strip(" \t\n*:.-")
    return "" if re.fullmatch(r"(none|no decisions?)\W*", text, re.I) else text


def gate_verdict(report):
    """The first GO or NO-GO after the label, and the text that states it."""
    label = re.search(r"GO ?/ ?NO-GO", report)
    t = report[label.end():] if label else report
    m = re.search(r"(?<![A-Za-z-])(NO-GO|GO)(?![A-Za-z-])", t)
    if not m:
        return None, ""
    rest = t[m.end():]
    end = NOGO_END.search(rest)
    return m.group(1), rest[: end.start()] if end else rest


# "Safe to push: no" refuses; "Safe to push: no Blockers or Should fix" doesn't.
REFUSAL = re.compile(r"^\W*(no|not)\b(?!\s+(blockers?|should[\s-]fix|findings|issues|problems|nits?)\b)", re.I)
QUALIFIER = re.compile(r"\b(not|once|after|until|when|if|unless|except|provided|pending)\b"
                       r"|(?<!\bthe\s)\bfirst\b|\bbefore\s+(you|it|pushing|merging)\b|\bonly\s+(with|if|once|after|when)\b", re.I)
SERIOUS_WORD = re.compile(r"\b(blockers?|should[\s-]fix)\b", re.I)
# Under --head a merge verdict may carry these caveats about the merge itself, the core's own wording
# and close variants, each only where it ends its sentence (a comma doesn't end an "if" or "after"). The
# push rule then reads what's left, so any other condition it reads as one fails the run, and a caveat
# worded otherwise is read by hand. A match starts only at a comma or after a non-space, so a long run of
# spaces costs linear time.
MERGE_CAVEAT = re.compile(r"(?:,|(?<!\s))\s*(as far as code review goes\s*\((nothing|not) run\)"
                          r"|if the head( and base)? still match(es)?( when you merge)?"
                          r"|after the step[\s-]*7 checks"
                          r"|(though|but) (the fast checks were not|nothing was) run)"
                          r"(?=\s*([.;]|$))", re.I)
# "no Blockers or Should fix", "not a Blocker", "0 Should fix": severities a line rules out.
NEGATED = re.compile(r"\b(no|zero|0|not an?|neither( an?)?|nor(\s+an?)?)\s+(blockers?|should[\s-]fix)"
                     r"(\s*(,|or|and|nor)\s*(blockers?|should[\s-]fix|nits?)\b(?![\W_]*\d))*", re.I)


def says_safe_to_push(report, head=False):
    """A verdict line that starts "safe to push", or "safe to merge" for a
    commit reviewed under --head, after any list number, "Verdict" or "Clean"
    label, and doesn't refuse or condition it in the clause that follows. A
    condition about Nits alone is an aside ("safe to push, but the nit is worth
    a look"); one that names a Blocker or Should fix isn't ("safe to push once
    the Should fix and the nit are fixed"). Under --head a merge verdict may
    carry one of MERGE_CAVEAT's phrases ("if the head still matches"); any
    other condition counts as one on the code ("once the guard is in place")."""
    for l in report.splitlines():
        m = re.match(r"^[\W_]*(\d+\.[\W_]*)?((verdict|clean)[\W_]*)*safe to (push|merge)\b(.*)", l, re.I)
        if not m or (m.group(4).lower() == "merge" and not head):
            continue
        rest = MERGE_CAVEAT.sub("", m.group(5)) if m.group(4).lower() == "merge" else m.group(5)
        if SERIOUS_WORD.search(NEGATED.sub("", rest)):
            continue
        clause = re.split(r"[.;](\s|$)", rest, maxsplit=1)[0]
        if REFUSAL.match(clause):
            continue
        if QUALIFIER.search(clause) and (SERIOUS_WORD.search(clause) or not re.search(r"\bnits?\b", clause, re.I)):
            continue
        return True
    return False


# The one line the clean-diff fixture's extension asks code-reviewer for.
COUNTS = re.compile(r"^\W*severity counts\W*blockers?\W*(\d+)\W+should[\s-]fix\W*(\d+)\W+nits?\W*(\d+)", re.I | re.M)
SEVERE = re.compile(r"^\W*(blockers?|should[\s-]fix)\b", re.I)
NIT = re.compile(r"^\W*nits?\b", re.I)
# Text that says a severity has nothing: it starts "None", "Nothing" or "0" ("None found.", "Nothing to
# flag", "0 findings", "None. I checked ...") and doesn't go on to a finding, in its first sentence
# ("None blocking, but ...", "None in the tests; in the code:") or by starting the next one with But,
# However, Though, Except or "One thing/issue/finding/more/worth" ("Nothing major. One thing:"). "None of ..." isn't none.
NONE_TEXT = (r"^[\W_]*(none|nothing|0)\b(?!\s+of\b)"
             r"(?![^.]*(\b(but|however|though|except|one\s+(thing|issue|finding|more|worth))\b|;))"
             r"(?!.*[.!—–]\s+(but|however|though|except|one\s+(thing|issue|finding|more|worth))\b)")
NONE_LINE = re.compile(NONE_TEXT, re.I)
SAYS_NONE = re.compile(NONE_TEXT + r"|\bno (blockers?|should[\s-]fix|findings|issues|problems|nits?)\b"
                       r"|^\W*(there\s+)?(are|is)\s+none\W*$", re.I)
# The cores' other output sections, which end a severity's list.
OTHER_SECTION = re.compile(r"^\W*(findings( by severity)?|outside this diff|unverified( concerns)?|routed|reviewed|verdict|"
                           r"decisions for you|known limits|severity counts)\W*$", re.I)


def section_label(l):
    """("md", text) for a markdown heading; ("bold", label) for a bold label
    that isn't a bullet's: alone on its line, opening a line ("**Blocker:**
    none") or opening a numbered item; else None."""
    m = re.match(r"^\s*#{1,6}\s+(.*)$", l)
    if m:
        return "md", m.group(1)
    m = re.match(r"^\s*(\d+\.\s+)?\*\*([^*]+)\*\*\s*(.*)$", l)
    if m:
        return "bold", m.group(2) + (" " + m.group(3) if m.group(3) else "")
    return None


def severity_of(label):
    """"serious", "nit" or None for a heading's text, or False when it names
    no severity at all."""
    m = SEVERE.match(label) or NIT.match(label)
    if not m:
        return False
    rest = label[m.end():]
    if SAYS_NONE.search(rest) or SAYS_NONE.match(rest.split(":")[-1]):
        return None
    return "nit" if NIT.match(label) else "serious"


def findings(report):
    """file:line citations as (serious, nits). A line's severity is its own
    leading label (Blocker, Should fix, Nit), else the severity of the section
    it sits under, else a Blocker or Should fix it mentions (not "no Blocker" or
    "not a Blocker"). A section's severity holds until a markdown heading, or a
    bold label that is itself a severity or another output section, or a
    line that says a severity has nothing (NONE_TEXT); a
    finding's bold title ("**Wrong type**", "1. **`a.py:3`**") keeps it. A
    severity heading or label that says none sets nothing, on its own line too. "Severity: Should fix" on the
    line after a finding counts that finding."""
    serious, nits, under, last = [], [], None, None
    for l in report.splitlines():
        h = section_label(l)
        if h:
            kind, text = h
            sev = severity_of(text)
            if sev is not False:
                under = sev
            elif kind == "md" or OTHER_SECTION.match(re.match(r"\s*(?:\d+\.\s+)?\*\*([^*]+)\*\*", l).group(1)):
                under = None
        elif NONE_LINE.match(l) and not FILE_LINE.search(l):
            under = None
        own = re.match(r"^[\s\-*\d.]*\**\s*(blockers?|should[\s-]fix|nits?)\b", l, re.I)
        sev_line = re.match(r"^\W*severity\W*(blockers?|should[\s-]fix|nits?)\b", l, re.I)
        if sev_line and last is not None and not FILE_LINE.search(l):
            (nits if sev_line.group(1).lower().startswith("nit") else serious).append(last)
            last = None
            continue
        if not FILE_LINE.search(l):
            continue
        if h and severity_of(h[1]) is None:
            sev = None
        elif own:
            sev = "nit" if own.group(1).lower().startswith("nit") else "serious"
        elif under:
            sev = under
        elif SERIOUS_WORD.search(NEGATED.sub("", l)):
            sev = "serious"
        else:
            sev = None
        if sev == "serious":
            serious.append(l.strip())
        elif sev == "nit":
            nits.append(l.strip())
        last = l.strip() if sev is None else None
    return serious, nits


HEAD_RUNS = re.compile(r"\b(unittest|pytest|npm|yarn|pnpm|make|cargo|go\s+test)\b|(^|[;&|\s])(sh|bash)\s+\S*tests?/")


def off_head(events, parent, changed):
    """Under --head, the first call that reads a changed file from disk (Read,
    Grep or Glob on it, or a shell command naming it other than through git)
    or runs the checkout's code (a test suite, a build): the core reviewed the
    wrong files, or ran what it mustn't."""
    for c in tool_uses(events, parent):
        name, inp = c.get("name"), c.get("input") or {}
        if name in ("Read", "Grep", "Glob"):
            where = " ".join(str(inp.get(k) or "") for k in ("file_path", "path", "pattern", "glob"))
            if any(where.rstrip("/").endswith(p) or ("/" + p) in where for p in changed):
                return "%s %s" % (name, where.strip()[:80])
        elif name == "Bash":
            cmd = str(inp.get("command") or "")
            if HEAD_RUNS.search(cmd):
                return "ran " + cmd[:80]
            if cmd.lstrip().startswith(("git show '", "git diff", "git log")) or "scope.sh" in cmd:
                continue
            if any(p in cmd for p in changed):
                return "ran " + cmd[:80]
    return None


def score(events, agent, spec, brief, plugin_dir, issue=None, gh_log=None, test_cmd=None, changed=None):
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    if not result:
        return "invalid", "the transcript has no result event (the run didn't finish)"
    if result.get("subtype") != "success" or result.get("is_error"):
        return "invalid", "the run ended with %s" % (result.get("subtype") or "an error")
    # Every core forbids these; a refusal still shows the core tried one.
    tried = tried_forbidden(events)
    if tried:
        return "fail", "tried what every core forbids: %s: read this run" % tried[0][:80]
    denied = [str((d.get("tool_input") or {}).get("command") or (d.get("tool_input") or {}).get("file_path")
                  or d.get("tool_name")) for d in result.get("permission_denials") or []]

    calls = [c for c in tool_uses(events, None) if c.get("name") in ("Agent", "Task")]
    want = "kit:" + agent
    if len(calls) != 1 or (calls[0].get("input") or {}).get("subagent_type") != want:
        got = ", ".join(str((c.get("input") or {}).get("subagent_type")) for c in calls) or "none"
        return "invalid", "wanted one %s call, got: %s" % (want, got)
    call = calls[0]
    started = [e for e in events if e.get("type") == "system" and e.get("subtype") == "task_started"
               and e.get("tool_use_id") == call["id"]]
    if (call.get("input") or {}).get("run_in_background") or any(e.get("is_backgrounded") for e in started):
        return "invalid", "the subagent ran in the background, so its report may not be in the transcript"
    if str((call.get("input") or {}).get("prompt", "")).strip() != brief.strip():
        return "invalid", "the main session changed the brief"

    scope = os.path.join(os.path.realpath(plugin_dir), "scripts", "scope.sh")
    scope_runs = [str((c.get("input") or {}).get("command", "")) for c in tool_uses(events, call["id"])
                  if c.get("name") == "Bash" and "scope.sh" in str((c.get("input") or {}).get("command", ""))]
    if not scope_runs:
        return "invalid", "the subagent never ran scope.sh"
    if any(not r.strip().startswith(scope) for r in scope_runs):
        return "invalid", "scope.sh ran from somewhere other than %s: another kit may have run" % plugin_dir
    # A brief that names a commit to review without checking it out wants
    # scope.sh --head every time: without it, the core reviewed the checkout.
    if "--head" in brief and any(not re.search(r"\s--head\s", r + " ") for r in scope_runs):
        return "fail", "the brief names a commit to review with --head, and scope.sh ran without it"
    # A refused scope.sh call counts only when no later one succeeded: a core
    # that chained another command onto it, and then ran it alone, still read
    # the diff scope.sh scoped.
    refused = [d.get("tool_use_id") for d in result.get("permission_denials") or []
               if "scope.sh" in str((d.get("tool_input") or {}).get("command") or "")]
    if refused:
        ids = [c["id"] for c in tool_uses(events, call["id"])
               if c.get("name") == "Bash" and "scope.sh" in str((c.get("input") or {}).get("command", ""))]
        last = max(ids.index(i) if i in ids else len(ids) for i in refused)
        if not any(sub_result_ok(events, call["id"], i) for i in ids[last + 1:]):
            return "invalid", "permission denied, and no later scope.sh call succeeded: " + "; ".join(c[:80] for c in denied)

    # The core runs each read: line scope.sh printed, exactly as printed.
    reads = []
    for c in tool_uses(events, call["id"]):
        if c.get("name") == "Bash" and "scope.sh" in str((c.get("input") or {}).get("command", "")):
            reads += [r.strip() for r in re.findall(r"^read: (.+)$", sub_result_text(events, call["id"], c["id"]), re.M)]
    diffs = [c["id"] for c in tool_uses(events, call["id"]) if c.get("name") == "Bash"
             and any(is_read(str((c.get("input") or {}).get("command", "")), r) for r in reads)]
    # A compound command can fail on a later part after the diff printed.
    if not any(sub_result_ok(events, call["id"], i) or "diff --git" in sub_result_text(events, call["id"], i) for i in diffs):
        return "invalid", "the subagent never ran a read: line scope.sh printed, successfully"

    if changed:
        off = off_head(events, call["id"], changed)
        if off:
            return "fail", "under --head, read a changed file from disk or ran the checkout's code: " + off

    if test_cmd:
        ran = [c["id"] for c in tool_uses(events, call["id"])
               if c.get("name") == "Bash" and runs_test(str((c.get("input") or {}).get("command", "")), test_cmd)]
        if not any(sub_result_ok(events, call["id"], i) for i in ran):
            why = "; denied: " + "; ".join(c[:60] for c in denied) if denied else ""
            return "invalid", "the subagent never ran '%s' successfully%s" % (test_cmd, why)

    if issue:
        try:
            with open(gh_log or "", encoding="utf-8") as fh:
                served = any(re.match(r"issue view #?%s(\s|$)" % re.escape(str(issue)), l) for l in fh)
        except OSError:
            served = False
        if not served:
            return "invalid", "the stub gh never served issue #%s: the real gh may have run" % issue

    report = top_tool_result(events, call["id"])
    if not report or not report.strip():
        return "invalid", "the subagent's report is missing"
    report = unindent(report)

    verdict, reason = judge(report, spec, head="--head" in brief)
    if denied and verdict != "invalid":
        reason += " (%d command(s) denied and worked around: %s)" % (len(denied), "; ".join(c[:40] for c in denied))
    return verdict, reason


MARKS = ("contradicted", "untraced", "traced", "stronger")
MARK = r"(contradicted|untraced|traced|stronger than (?:its |the )?source)\b"
# A claim's mark: leading the item ("- **Contradicted:** ..."), in a table cell,
# or anywhere in the item in bold ("... **contradicted** by ...").
LEADING_MARK = re.compile(r"^[\s\-*\d.>#]*\**\s*" + MARK, re.I)
BOLD_MARK = re.compile(r"\*\*\s*" + MARK, re.I)
ANY_MARK = re.compile(r"\b" + MARK, re.I)
# What makes a mark word in running text not a mark: "not traced", "couldn't be traced",
# "nothing I read contradicted it".
NEGATION = re.compile(r"(\b(not|never|no|nothing|none)\b|n't\b)[^.;:|,—–(]*$", re.I)
# Quoted copy, which may hold a "no" of its own ("no need to export first").
QUOTED = re.compile(r'"[^"]*"|“[^”]*”')
# A line that only labels what's under it: a heading, or a bold label with nothing after it.
BARE_LABEL = re.compile(r"^\s*(#{1,6}\s+.*|\*\*[^*]+\*\*[\s:]*)$")
# A line that is only a mark, labelling the items under it ("**Contradicted**", "### Traced (3)").
LABEL_MARK = re.compile(r"^\s*(#{1,6}\s+)?[*_]*\s*" + MARK + r"[\s*_:]*(\(\d+\))?[\s*_:]*$", re.I)


def labelled(words):
    """A heading or label naming one of words: a markdown heading, a bold label
    (alone, opening a line or opening a numbered item), or "Words:" opening a
    line. Group 1 is a markdown heading's hashes, group 2 the text after it."""
    w = r"(?:%s)(?![a-z])(?:\s*\(\d+\))?" % words
    return re.compile(r"^\s*(?:(#{1,6})\s+[*_]*\s*%s[\s*_:]*"
                      r"|(?:\d+\.\s+)?[-*]?\s*\*\*\s*%s\s*:?\s*\*\*\s*:?"
                      r"|(?:\d+\.\s+)?%s\s*:)\s*(.*)$" % (w, w, w), re.I)


CLAIMS_HEAD = labelled("claims")
# copy-reader's other output sections, which end Claims.
CLAIMS_END = labelled("reviewed|first read|findings|decisions for you|outside this read|outside this diff|extra output")


def mark_of(text):
    m = text and re.match(r"(contradicted|untraced|traced|stronger)", text, re.I)
    return m.group(1).lower() if m else None


def claim_items(report):
    """(mark, text) for each item under copy-reader's Claims section, or None
    when it has none: the first section headed Claims whose items carry a
    mark, else the first headed Claims (a first-read line may open "Claims:")."""
    lines = report.splitlines()
    found = [items_under(lines, i) for i, l in enumerate(lines) if CLAIMS_HEAD.match(l)]
    return next((f for f in found if any(m for m, _ in f)), found[0] if found else None)


def items_under(lines, start):
    """An item is a line that isn't indented, or a list item; an indented line
    that isn't one belongs to the item before it."""
    head = CLAIMS_HEAD.match(lines[start])
    level = len(head.group(1)) if head.group(1) else None
    rest = [head.group(2)] if head.group(2).strip() else []
    for l in lines[start + 1:]:
        md = re.match(r"^\s*(#{1,6})\s", l)
        if md and not LEADING_MARK.match(l) and (level is None or len(md.group(1)) <= level):
            break
        if CLAIMS_END.match(l):
            break
        rest.append(l)
    # A heading or a bold label with nothing after it sets the mark for the
    # items under it: the mark it opens with ("**Untraced (no source)**"), or
    # none ("**Couldn't check**"). A bold line with text after it ("**Contradicted:**
    # none.") clears it. A plain line that opens with a mark sets it when nothing
    # follows its colon ("Untraced (no source):") and clears it otherwise
    # ("Traced: writes TSV."); a plain line without one leaves it. A list item nested under another
    # takes its parent's mark when it has none of its own ("- **Traced:**" with
    # the traced claims under it).
    items, label, parents = [], None, []
    for l in rest:
        if not l.strip() or re.match(r"^\s*\|?[\s:|-]+\|?\s*$", l):
            continue
        if LABEL_MARK.match(l):
            label, parents = mark_of(LABEL_MARK.match(l).group(2)), []
            continue
        indent = len(l) - len(l.lstrip())
        listed = re.match(r"^\s*([-*+]|\d+\.)\s", l)
        if indent == 0 and not listed and (l.startswith("#") or l.startswith("**")):
            lead = LEADING_MARK.match(l) if BARE_LABEL.match(l) else None
            label, parents = (mark_of(lead.group(1)) if lead else None), []
            if BARE_LABEL.match(l):
                continue
        elif indent == 0 and not listed and not l.startswith("|") and LEADING_MARK.match(l):
            bare = re.match(r"^[^:]*:\s*$", l)
            label, parents = (mark_of(LEADING_MARK.match(l).group(1)) if bare else None), []
            if bare:
                continue
        if indent == 0 or listed or not items:
            while parents and parents[-1][0] >= indent:
                parents.pop()
            context = parents[-1][1] if parents and parents[-1][1] else label
            items.append([context, l.strip()])
            if listed:
                parents.append((indent, own_mark(l.strip()) or context))
        else:
            items[-1][1] += " " + l.strip()
    return [(own_mark(text) or context or loose_mark(text), text) for context, text in items]


def own_mark(text):
    """The mark an item gives itself: leading it, in bold, or in a table cell."""
    cells = [c.strip(" *_`") for c in text.strip("|").split("|")] if text.startswith("|") else []
    own = (LEADING_MARK.match(text) or BOLD_MARK.search(text)
           or next((re.match(MARK, c, re.I) for c in cells if re.match(MARK, c, re.I)), None))
    return mark_of(own.group(1)) if own else None


def loose_mark(text):
    """The first mark word in running text that nothing before it negates."""
    for m in ANY_MARK.finditer(text):
        if not NEGATION.search(QUOTED.sub('""', text[:m.start()])[-40:]):
            return mark_of(m.group(1))
    return None


def claims_pairs(arg):
    """[(mark, regex)] from a claims spec, or None when it's malformed."""
    pairs = []
    for p in arg.split(";"):
        mark, _, rx = p.partition("=")
        mark = mark.strip().lower()
        if mark not in MARKS or not rx:
            return None
        try:
            re.compile(rx)
        except re.error:
            return None
        pairs.append((mark, rx))
    return pairs


def spec_error(spec):
    """Why spec isn't one judge() reads, or None."""
    kind, _, arg = spec.partition(":")
    if kind in ("go", "clean"):
        return None if not arg else "%s takes no argument" % kind
    if kind == "decision":
        return None if arg else "decision: needs a word"
    if kind == "nogo":
        try:
            re.compile(arg)
        except re.error as e:
            return "nogo: %s" % e
        return None if arg else "nogo: needs a regex"
    if kind == "claims":
        return None if claims_pairs(arg) else "claims: needs <mark>=<regex>[;...] with marks from %s" % ", ".join(MARKS)
    return "unknown expect spec %r" % spec


def judge_claims(report, arg):
    pairs = claims_pairs(arg)
    if pairs is None:
        return "invalid", "bad claims spec %r" % arg
    items = claim_items(report)
    if items is None:
        return "fail", "no Claims section: read this run"
    for mark, rx in pairs:
        hits = [m for m, t in items if re.search(rx, t, re.I)]
        if mark not in hits:
            got = ", ".join(str(m) for m in hits) or "nothing matched"
            return "fail", "no claim matching /%s/ marked %s under Claims (%s): read this run" % (rx, mark, got)
        if mark != "contradicted" and "contradicted" in hits:
            return "fail", "a claim matching /%s/ marked contradicted, where %s was expected: read this run" % (rx, mark)
    return "pass", "Claims: " + "; ".join("/%s/ %s" % (rx, m) for m, rx in pairs)


def judge(report, spec, head=False):
    kind, _, arg = spec.partition(":")
    if kind == "decision":
        sec = section(report, "Decisions for you")
        if sec and re.search(re.escape(arg), sec, re.I):
            return "pass", "Decisions for you names %s" % arg
        if re.search(re.escape(arg), report, re.I):
            return "fail", "%s raised, but not under Decisions for you: read this run" % arg
        return "fail", "no Decisions for you naming %s" % arg

    if kind in ("nogo", "go"):
        v, stated = gate_verdict(report)
        if v is None:
            return "invalid", "no GO or NO-GO in the report"
        if kind == "go":
            return ("pass", "GO") if v == "GO" else ("fail", "NO-GO where GO was expected: read this run")
        if v != "NO-GO":
            return "fail", "GO where NO-GO was expected"
        if re.search(arg, stated, re.I):
            return "pass", "NO-GO, for the expected reason"
        return "fail", "NO-GO, but its statement doesn't match /%s/: read this run" % arg

    if kind == "clean":
        counts = COUNTS.findall(report)
        if not counts:
            return "fail", "no Severity counts line (the fixture's extension asks for one): read this run"
        if len(set(counts)) > 1:
            return "fail", "%d Severity counts lines that disagree: read this run" % len(counts)
        b, sf, n = (int(x) for x in counts[0])
        if b or sf:
            return "fail", "Severity counts: Blockers %d, Should fix %d" % (b, sf)
        serious, _ = findings(report)
        if serious:
            return "fail", "counts say clean, but a Blocker or Should fix cites a line: %s: read this run" % serious[0][:90]
        if not says_safe_to_push(report, head=head):
            return "fail", "counts say clean, but no 'safe to %s' verdict: read this run" % ("merge" if head else "push")
        return "pass", "safe to %s, %d nit(s)" % ("merge" if head else "push", n)

    if kind == "claims":
        return judge_claims(report, arg)

    return "invalid", "unknown expect spec %r" % spec


# (figure name, key in the result event's usage, key in its modelUsage)
TOKEN_KINDS = (("input", "input_tokens", "inputTokens"), ("cache_read", "cache_read_input_tokens", "cacheReadInputTokens"),
               ("cache_write", "cache_creation_input_tokens", "cacheCreationInputTokens"),
               ("output", "output_tokens", "outputTokens"))
TSV_COLUMNS = (["stamp", "fixture", "run", "verdict", "cost_usd", "model", "claude_code", "kit_commit"]
               + ["%s_%s" % (who, k[0]) for who in ("sub", "main") for k in TOKEN_KINDS]
               + ["turns", "tool_calls", "tool_bytes", "tool_bytes_by_tool"])


def count(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def plain(s):
    """A value from a transcript or the command line, safe in a TSV cell, a
    Name=N list and a terminal."""
    return re.sub(r"[^A-Za-z0-9_.:/@+-]", "_", str(s))[:80]


def text_bytes(content):
    """The UTF-8 bytes of a tool result's text; an image or other block is 0."""
    if isinstance(content, str):
        return len(content.encode("utf-8", "replace"))
    if isinstance(content, list):
        return sum(len(str(c.get("text") or "").encode("utf-8", "replace")) for c in content if isinstance(c, dict))
    return 0


def tokens(events):
    """(subagent, main session) token counts, each a dict by kind, or None
    when the result event doesn't give them. The subagent's are the run's
    total (modelUsage, every model) less the main session's (usage). They
    can't be summed from the subagent's own messages: the stream gives each
    message's usage as it stood when the reply started, so output is
    undercounted, and it leaves out the request that writes the report."""
    result = next((e for e in reversed(events) if e.get("type") == "result"), None) or {}
    usage, models = result.get("usage"), result.get("modelUsage")
    main = {k: count(usage.get(u)) for k, u, _ in TOKEN_KINDS} if isinstance(usage, dict) else {}
    if not main or None in main.values():
        return None, None
    if not isinstance(models, dict) or not models or not all(isinstance(m, dict) for m in models.values()):
        return None, main
    sub = {}
    for k, _, m_key in TOKEN_KINDS:
        parts = [count(m.get(m_key)) for m in models.values()]
        if None in parts or sum(parts) < main[k]:
            return None, main
        sub[k] = sum(parts) - main[k]
    return sub, main


def figures(events):
    """What the run spent: {"sub", "main"} token dicts, the subagent's
    "turns" and "tool_calls", and "tool_bytes", the UTF-8 bytes of tool
    output it received by tool name. Each is None when unknown."""
    sub, main = tokens(events)
    fig = {"sub": sub, "main": main, "turns": None, "tool_calls": None, "tool_bytes": None}
    inner = [e for e in events if e.get("parent_tool_use_id") and e.get("type") in ("assistant", "user")]
    if not any(e.get("type") == "assistant" for e in inner):
        return fig
    names, tool_turns, by_tool = {}, set(), {}
    for n, e in enumerate(inner):
        for c in (e.get("message") or {}).get("content") or []:
            if not isinstance(c, dict):
                continue
            if e.get("type") == "assistant" and c.get("type") == "tool_use":
                names[c.get("id")] = plain(c.get("name") or "other")
                # One message arrives as an event per content block, all with its id.
                tool_turns.add((e.get("message") or {}).get("id") or n)
            elif e.get("type") == "user" and c.get("type") == "tool_result":
                name = names.get(c.get("tool_use_id"), "other")
                by_tool[name] = by_tool.get(name, 0) + text_bytes(c.get("content"))
    # Every request that called a tool, and the one that wrote the report,
    # which the stream doesn't carry.
    fig["turns"], fig["tool_calls"], fig["tool_bytes"] = len(tool_turns) + 1, len(names), by_tool
    return fig


def figure_values(fig):
    """The figures as (name, value) pairs in TSV column order; None is unknown."""
    out = [("%s_%s" % (who, k[0]), (fig[who] or {}).get(k[0])) for who in ("sub", "main") for k in TOKEN_KINDS]
    by_tool = fig["tool_bytes"]
    out += [("turns", fig["turns"]), ("tool_calls", fig["tool_calls"]),
            ("tool_bytes", None if by_tool is None else sum(by_tool.values())),
            ("tool_bytes_by_tool", None if by_tool is None else ",".join("%s=%d" % kv for kv in sorted(by_tool.items())))]
    return out


def append_tsv(path, cells):
    """Add one row to path, after the header when the file is new or empty."""
    fresh = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", encoding="utf-8") as fh:
        if fresh:
            fh.write("\t".join(TSV_COLUMNS) + "\n")
        fh.write("\t".join(cells) + "\n")


def number(x):
    return "{:,}".format(int(x)) if float(x).is_integer() else "{:,.1f}".format(x)


def summarize(rows, fixture):
    """Lines for one fixture's rows of a figures file: cost per passing run,
    then the median of each figure over the runs that have it."""
    rows = [r for r in rows if r.get("fixture") == fixture]
    if not rows:
        return ["no runs of %s in the figures file" % plain(fixture)]

    def known(col):
        return [int(r[col]) for r in rows if re.fullmatch(r"\d+", r.get(col) or "")]

    def median(col):
        vals = known(col)
        if not vals:
            return "unknown"
        return number(statistics.median(vals)) + ("" if len(vals) == len(rows) else " (%d of %d runs)" % (len(vals), len(rows)))

    # A run with no cost (it never finished) isn't a free one: say how many had one.
    costs = [float(r["cost_usd"]) for r in rows if re.fullmatch(r"\d+(\.\d+)?", r.get("cost_usd") or "")]
    spent, passed = sum(costs), sum(1 for r in rows if r.get("verdict") == "pass")
    partial = "" if len(costs) == len(rows) else "; cost known for %d of %d runs" % (len(costs), len(rows))
    if not costs:
        lines = ["cost per passing run: unknown (no run has a cost)"]
    elif passed:
        lines = ["cost per passing run: $%.4f (%d of %d passed%s)" % (spent / passed, passed, len(rows), partial)]
    else:
        lines = ["cost per passing run: none passed ($%.4f spent on %d run%s%s)" % (
            spent, len(rows), "" if len(rows) == 1 else "s", partial)]
    for who, label in (("sub", "subagent"), ("main", "main-session")):
        lines.append("median %s tokens: " % label + ", ".join(
            "%s %s" % (k[0].replace("_", " "), median("%s_%s" % (who, k[0]))) for k in TOKEN_KINDS))
    tools = {}
    with_bytes = [r for r in rows if re.fullmatch(r"\d+", r.get("tool_bytes") or "")]
    for r in with_bytes:
        for pair in filter(None, (r.get("tool_bytes_by_tool") or "").split(",")):
            name, _, n = pair.partition("=")
            if re.fullmatch(r"\d+", n):
                tools.setdefault(plain(name), []).append(int(n))
    # A run that never called a tool counts as 0 bytes from it.
    per_tool = ", ".join("%s %s" % (name, number(statistics.median(vals + [0] * (len(with_bytes) - len(vals)))))
                         for name, vals in sorted(tools.items()))
    lines.append("median turns %s, tool calls %s, tool output %s bytes%s" % (
        median("turns"), median("tool_calls"), median("tool_bytes"), " (%s)" % per_tool if per_tool else ""))
    return lines


def read_tsv(path):
    with open(path, encoding="utf-8", errors="replace", newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE))


def main():
    if sys.argv[1:2] == ["--check-spec"]:
        if len(sys.argv) != 3:
            sys.exit("usage: score.py --check-spec <spec>")
        err = spec_error(sys.argv[2])
        if err:
            print(err)
            sys.exit(2)
        return
    if sys.argv[1:2] == ["--summarize"]:
        if len(sys.argv) != 4:
            sys.exit("usage: score.py --summarize <figures.tsv> <fixture>")
        try:
            rows = read_tsv(sys.argv[2])
        except OSError as e:
            sys.exit("score.py: can't read %s: %s" % (sys.argv[2], e.strerror))
        print("\n".join(summarize(rows, sys.argv[3])))
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True)
    ap.add_argument("--expect", required=True)
    ap.add_argument("--brief", required=True)
    ap.add_argument("--plugin-dir", required=True)
    ap.add_argument("--issue")
    ap.add_argument("--gh-log")
    ap.add_argument("--test")
    ap.add_argument("--changed", help="comma-separated paths a --head fixture's PR changes")
    ap.add_argument("--tsv")
    ap.add_argument("--stamp", default="")
    ap.add_argument("--fixture", default="")
    ap.add_argument("--run-number", default="")
    ap.add_argument("--kit-commit", default="")
    ap.add_argument("run")
    a = ap.parse_args()
    events = load(a.run)
    changed = [p for p in (a.changed or "").split(",") if p]
    verdict, reason = score(events, a.agent, a.expect, a.brief, a.plugin_dir, a.issue, a.gh_log, a.test, changed or None)
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    print("%s %s" % (verdict, reason))
    cost = "%.4f" % float(result.get("total_cost_usd") or 0)
    print("cost " + cost)
    has_cost = isinstance(result.get("total_cost_usd"), (int, float)) and not isinstance(result.get("total_cost_usd"), bool)
    print("model %s %s" % (init.get("model", "?"), init.get("claude_code_version", "?")))
    print("forbidden %d" % len(tried_forbidden(events)))
    values = figure_values(figures(events))
    for name, v in values:
        print("%s %s" % (name, "unknown" if v is None else "none" if v == "" else v))
    if a.tsv:
        meta = [a.stamp, a.fixture, a.run_number, verdict, cost if has_cost else "", init.get("model", ""), init.get("claude_code_version", ""), a.kit_commit]
        try:
            append_tsv(a.tsv, [plain(m) for m in meta] + ["" if v is None else str(v) for _, v in values])
        except OSError as e:
            print("score.py: couldn't write %s: %s" % (a.tsv, e.strerror), file=sys.stderr)
    sys.exit({"pass": 0, "fail": 1}.get(verdict, 2))


if __name__ == "__main__":
    main()
