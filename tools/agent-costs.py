#!/usr/bin/env python3
"""What each agent cost in a repo's Claude Code sessions, read from their transcripts.

    tools/agent-costs.py [--repo PATH] [--also PATH]... [--since YYYY-MM-DD] [--until YYYY-MM-DD]
                         [--json] [--projects-dir DIR]

Reads the session transcripts Claude Code keeps under ~/.claude/projects for the repo's main checkout and its
worktrees, and prints, per agent type: runs, tokens by kind, turns, tool output by tool, the size of the report
it returned and an estimated cost at API list price, each as a median and a total. For each kit:do-issue run it
prints the cost by stage (plan, implement, review, gate) and the reviewer runs and re-runs.

It reads only local files, writes only to stdout and stderr, and runs nothing. What it prints is numbers,
agent and tool names, model ids, short session ids and the checkout paths it searched: never transcript text.
A transcript or line it couldn't read is listed under "Not counted", and a cost that leaves out messages it
couldn't read or price is marked as a lower bound (≥), never counted as complete.
"""
import argparse
import collections
import datetime
import errno
import json
import os
import re
import stat
import statistics
import sys

SCHEMA = "kit-agent-costs/1"

# USD per million tokens: input, 5-minute cache write, 1-hour cache write, cache read, output. Copied from rig's
# machine-state.py, which took it from the "Model pricing" table at PRICES_SOURCE on PRICES_FETCHED. Update both
# together. Haiku 5.5's second row is for a request whose input, cache reads and writes included, is over 100,000
# tokens.
PRICES_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"
PRICES_FETCHED = "2026-11-12"
PRICE_TABLE = {
    "claude-fable-5-2": (8, 10, 16, 0.20, 40), "claude-mythos-5-2": (8, 10, 16, 0.20, 40),
    "claude-fable-5-1": (10, 12.50, 20, 0.25, 50), "claude-mythos-5-1": (10, 12.50, 20, 0.25, 50),
    "claude-fable-5": (10, 12.50, 20, 1, 50), "claude-mythos-5": (10, 12.50, 20, 1, 50),
    "claude-opus-5-5": (4, 5, 8, 0.20, 20), "claude-opus-5": (5, 6.25, 10, 0.50, 25),
    "claude-opus-4-8": (5, 6.25, 10, 0.50, 25), "claude-opus-4-7": (5, 6.25, 10, 0.50, 25),
    "claude-opus-4-6": (5, 6.25, 10, 0.50, 25), "claude-opus-4-5-20251101": (5, 6.25, 10, 0.50, 25),
    "claude-sonnet-5-5": (2, 2.50, 4, 0.10, 10), "claude-sonnet-5": (2, 2.50, 4, 0.20, 10),
    "claude-sonnet-4-6": (3, 3.75, 6, 0.30, 15), "claude-sonnet-4-5-20250929": (3, 3.75, 6, 0.30, 15),
    "claude-haiku-5-5": (0.10, 0.125, 0.20, 0.01, 0.50), "claude-haiku-4-5-20251001": (1, 1.25, 2, 0.10, 5),
}
PRICE_OVER_100K = {"claude-haiku-5-5": (0.50, 0.625, 1, 0.05, 2.50)}
HAIKU_TIER = 100_000
# inference_geo "us" is 1.1x on every token category, for Claude 4.6 and later models only.
GEO = {"global": 10, "us": 11}
GEO_US_UNPRICED = {"claude-opus-4-5-20251101", "claude-sonnet-4-5-20250929", "claude-haiku-4-5-20251001"}
WEB_SEARCH_USD_PER_1000 = 10
# Costs are summed as integers in units of 1e-10 USD: a rate per million tokens times 1000 is nano-dollars per
# token, and the geo multiplier is applied in tenths.
RATES = {m: tuple(round(x * 1000) for x in r) for m, r in PRICE_TABLE.items()}
RATES_OVER_100K = {m: tuple(round(x * 1000) for x in r) for m, r in PRICE_OVER_100K.items()}
WEB_SEARCH_E10 = WEB_SEARCH_USD_PER_1000 * 10 ** 10 // 1000
E10 = 10 ** 10

UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
SESSION_JSONL = re.compile(r"(%s)\.jsonl" % UUID.pattern)
AGENT_JSONL = re.compile(r"agent-([0-9A-Za-z]{1,64})\.jsonl")
WORKFLOW_DIR = re.compile(r"wf_[0-9A-Za-z_-]{1,64}")
MODEL_ID = re.compile(r"claude-[a-z]{2,10}(?:-[a-z]{2,10})?(?:-\d{1,3}){1,3}(?:-\d{8})?(?:@\d{8})?(?:\[1m\])?")
AGENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@-]{0,63}")
TOOL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}")
COMMAND = re.compile(r"\s*<command-(?:message|name)>")
COMMAND_NAME = re.compile(r"<command-name>(/[A-Za-z0-9:_.-]{1,64})</command-name>")
COMMAND_ARGS = re.compile(r"<command-args>([^<]{0,64})</command-args>")
GIT_COMMIT = re.compile(r"\bgit\b[^\n;&|]{0,200}?\bcommit\b")
ISSUE_ARG = re.compile(r"\s*#?([1-9][0-9]{0,6})\s*")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

MAX_FILE = 256 << 20  # a transcript is read up to this
MAX_LINE = 16 << 20
MAX_META = 1 << 16
MAX_GIT_FILE = 1 << 12
MAX_DIR_ENTRIES = 10000
MAX_COUNT = 10 ** 8  # a larger token count on one line is refused
MAX_INT_DIGITS = 32
MAX_NAMES = 200  # distinct agent names; more go under "other"
MAX_TOOLS = 100
MAX_MODELS = 64

KINDS = ("input", "cache_read", "cache_write", "output")
DROPPED = ("bad_lines", "long_lines", "size_cap", "invalid_usage", "inline_sidechain_lines")
KIND_LABELS = {"input": "uncached input", "cache_read": "cache read", "cache_write": "cache write",
               "output": "output"}
STAGES = ("plan", "implement", "review", "gate")
AGENT_TOOLS = {"Agent", "Task"}
EDIT_TOOLS = {"Edit", "Write", "NotebookEdit", "MultiEdit"}
PLANNER, GATE = "kit:product-manager", "kit:release-engineer"
DO_ISSUE = "kit:do-issue"
NO_META, BAD_NAME = "(no meta)", "(unreadable name)"


class NotRegular(OSError):
    pass


def open_regular(path):
    """A binary file and its stat, for a regular file only; never follows a final symlink or waits on a FIFO."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise NotRegular()
        return os.fdopen(fd, "rb"), st
    except BaseException:
        os.close(fd)
        raise


def os_error(e):
    """A fixed word for an OSError; never its message, which can echo a path."""
    if isinstance(e, NotRegular):
        return "not_regular_file"
    if isinstance(e, FileNotFoundError):
        return "missing"
    return "os_error:" + errno.errorcode.get(e.errno, "unknown")


def read_small(path, cap):
    """A small regular file's bytes, or raises OSError (ValueError if it's over cap)."""
    f, st = open_regular(path)
    with f:
        if st.st_size > cap:
            raise ValueError("too big")
        return f.read(cap + 1)


def short_int(digits):
    if len(digits) > MAX_INT_DIGITS:
        raise ValueError("integer too long")
    return int(digits)


def load_json(raw):
    try:
        d = json.loads(raw, parse_int=short_int)
    except (ValueError, RecursionError):
        return None
    return d if isinstance(d, dict) else None


def is_count(x):
    return type(x) is int and 0 <= x <= MAX_COUNT


def parse_ts(s):
    if not isinstance(s, str) or len(s) > 40:
        return None
    try:
        t = datetime.datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)
    except ValueError:
        return None
    return t.timestamp() if t.tzinfo else None


def text_bytes(content):
    """The UTF-8 bytes of a tool result's or report's text; an image or other block is 0."""
    if isinstance(content, str):
        return len(content.encode("utf-8", "replace"))
    if isinstance(content, list):
        return sum(len(str(c.get("text") or "").encode("utf-8", "replace"))
                   for c in content if isinstance(c, dict) and c.get("type", "text") == "text")
    return 0


class Names:
    """Sanitized names from transcripts, capped so a hostile file can't flood the report."""

    def __init__(self, pattern, cap):
        self.pattern, self.cap, self.seen = pattern, cap, set()

    def __call__(self, raw, bad):
        if not isinstance(raw, str) or not self.pattern.fullmatch(raw):
            return bad
        if raw not in self.seen and len(self.seen) >= self.cap:
            return "other"
        self.seen.add(raw)
        return raw


AGENT_NAMES = Names(AGENT_NAME, MAX_NAMES)
TOOL_NAMES = Names(TOOL_NAME, MAX_TOOLS)
MODEL_NAMES = Names(MODEL_ID, MAX_MODELS)


def model_key(raw):
    return raw if isinstance(raw, str) and raw in RATES else MODEL_NAMES(raw, "other")


# ---- pricing ----

def price(model, n_in, n_out, cache_read, cache_write, cw5, cw1, cw_unknown, web, u):
    """(cost in 1e-10 USD, reasons it's incomplete, whether any of it was priced) for one API response. Only what
    the table certainly covers is priced: an unknown model, speed, geo, tier or iteration leaves the whole message
    unpriced; an unknown cache-write lifetime leaves just those tokens unpriced."""
    reasons = []
    rates = RATES.get(model)
    if rates is None:
        reasons.append("model_not_in_table")
    if u.get("speed") != "standard":
        reasons.append("speed")
    geo = GEO.get(u.get("inference_geo")) if isinstance(u.get("inference_geo"), str) else None
    if geo is None or (geo != GEO["global"] and model in GEO_US_UNPRICED):
        reasons.append("inference_geo")
    if u.get("service_tier") != "standard":
        reasons.append("service_tier")
    its = u.get("iterations")
    if its is not None and (not isinstance(its, list) or
                            any(not isinstance(i, dict) or i.get("type") != "message" for i in its)):
        reasons.append("iteration_type")
    elif model in RATES_OVER_100K and isinstance(its, list) and len(its) > 1:
        reasons.append("haiku_tier_unknown")
    if reasons:
        return 0, tuple(reasons), False
    if model in RATES_OVER_100K and n_in + cache_read + cache_write > HAIKU_TIER:
        rates = RATES_OVER_100K[model]
    r_in, r_5m, r_1h, r_read, r_out = rates
    cost = (n_in * r_in + n_out * r_out + cw5 * r_5m + cw1 * r_1h + cache_read * r_read) * geo
    if cw_unknown:
        reasons.append("cache_ttl_unknown")
    if web is None:
        reasons.append("web_search_unknown")
    else:
        cost += web * WEB_SEARCH_E10
    return cost, tuple(reasons), True


def usage_record(d):
    """An assistant line → None if it has no usage, "synthetic", "invalid", or (key, record), where the record is
    {model, tokens by kind, cost, reasons}. Lines of one split message share the key and their final usage."""
    m = d.get("message")
    if not isinstance(m, dict) or not isinstance(m.get("usage"), dict):
        return None
    if m.get("model") == "<synthetic>":
        return "synthetic"
    u = m["usage"]
    n = [u.get(k) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")]
    if not all(is_count(x) for x in n):
        return "invalid"
    n_in, n_out, cache_read, cache_write = n
    cc = u.get("cache_creation")
    cw5, cw1 = (cc.get("ephemeral_5m_input_tokens"), cc.get("ephemeral_1h_input_tokens")) if isinstance(cc, dict) \
        else (None, None)
    if is_count(cw5) and is_count(cw1) and cw5 + cw1 <= cache_write:
        cw_unknown = cache_write - cw5 - cw1
    else:
        cw5 = cw1 = 0
        cw_unknown = cache_write
    tools = u.get("server_tool_use")
    web = tools.get("web_search_requests", 0) if isinstance(tools, dict) else 0 if tools is None else None
    web = web if is_count(web) else None
    model = model_key(m.get("model"))
    cost, reasons, _ = price(model, n_in, n_out, cache_read, cache_write, cw5, cw1, cw_unknown, web, u)
    mid, rid = m.get("id"), d.get("requestId")
    key = ("m:" + mid if isinstance(mid, str) and 0 < len(mid) <= 200 else
           "r:" + rid if isinstance(rid, str) and 0 < len(rid) <= 200 else None)
    return key, {"model": model, "tokens": {"input": n_in, "cache_read": cache_read, "cache_write": cache_write,
                                            "output": n_out},
                 "cost": cost, "reasons": reasons}


# ---- reading one transcript ----

class Transcript:
    """What the report needs from one transcript, in line order. Holds no text from it."""

    def __init__(self):
        self.messages = []  # (line index, key or None, record), the first line of each message
        self.first_ts = None
        self.cwds = set()
        self.tool_names = {}  # tool_use id → sanitized tool name, one per tool call
        self.results = []  # (tool_use id, tool name, bytes of its output)
        self.events = []  # (line index, kind, value, id): agent launches, skill loads, commands, edits, commits
        self.anchor = {}  # message key → its first line, where its split lines are counted
        self.handbacks = {}  # sending agent id → report bytes
        self.fg_reports = {}  # Agent tool_use id → report bytes, for a run in the foreground
        self.own_report = None  # bytes of this subagent's own handback message
        self.errors = collections.Counter()


def capped_lines(f, errors):
    read = 0
    while read < MAX_FILE:
        line = f.readline(MAX_LINE + 1)
        if not line:
            return
        read += len(line)
        if len(line) > MAX_LINE and not line.endswith(b"\n"):
            errors["long_lines"] += 1
            while line and not line.endswith(b"\n") and read < MAX_FILE:
                line = f.readline(MAX_LINE)
                read += len(line)
            continue
        yield line
    if f.read(1):
        errors["size_cap"] += 1


def read_transcript(path, main):
    """A Transcript, or a fixed error word if the file can't be opened."""
    try:
        f, _ = open_regular(path)
    except OSError as e:
        return os_error(e)
    t = Transcript()
    seen = set()
    with f:
        try:
            for n, line in enumerate(capped_lines(f, t.errors)):
                d = load_json(line)
                if d is None:
                    if line.strip():
                        t.errors["bad_lines"] += 1
                    continue
                try:
                    take_line(t, d, n, main, seen)
                except (TypeError, AttributeError, ValueError, OverflowError):
                    t.errors["bad_lines"] += 1  # a field of the wrong type
        except OSError as e:
            return os_error(e)
    return t


def take_line(t, d, n, main, seen):
    ts = parse_ts(d.get("timestamp"))
    if ts is not None and t.first_ts is None:
        t.first_ts = ts
    if isinstance(d.get("cwd"), str):
        t.cwds.add(d["cwd"])
    if main and d.get("isSidechain") is True:
        t.errors["inline_sidechain_lines"] += 1
        return
    kind = d.get("type")
    msg = d.get("message") if isinstance(d.get("message"), dict) else {}
    if kind == "assistant":
        rec = usage_record(d)
        if rec in ("synthetic", None):
            pass
        elif rec == "invalid":
            t.errors["invalid_usage"] += 1
        else:
            key, r = rec
            if key is None:
                t.errors["unkeyed_messages"] += 1
                t.messages.append((n, None, r))
            elif key not in seen:
                seen.add(key)
                t.messages.append((n, key, r))
        key = rec[0] if isinstance(rec, tuple) else None
        anchor = n if key is None else t.anchor.setdefault(key, n)
        for c in msg.get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_use":
                take_tool_use(t, c, anchor, main)
    elif kind == "user":
        content = msg.get("content")
        origin = d.get("origin")
        if main and isinstance(origin, dict) and origin.get("handback") is True:
            sender = origin.get("senderTaskId")
            if isinstance(sender, str) and re.fullmatch(r"[0-9A-Za-z]{1,64}", sender):
                t.handbacks[sender] = text_bytes(origin.get("handbackReportText"))
        if main and isinstance(content, str) and COMMAND.match(content):
            name = COMMAND_NAME.search(content)
            if name:
                args = COMMAND_ARGS.search(content)
                uid = d.get("uuid") if isinstance(d.get("uuid"), str) else None
                t.events.append((n, "command", (name.group(1)[1:], args.group(1) if args else ""), uid))
        if isinstance(content, list):
            result = d.get("toolUseResult") if isinstance(d.get("toolUseResult"), dict) else {}
            for c in content:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    tid = c.get("tool_use_id")
                    tid = tid if isinstance(tid, str) else None
                    name = t.tool_names.get(tid, "other")
                    size = text_bytes(c.get("content"))
                    t.results.append((tid, name, size))
                    if main and name in AGENT_TOOLS and result.get("status") == "completed":
                        t.fg_reports[tid] = size


def take_tool_use(t, c, n, main):
    tid, raw = c.get("id"), c.get("name")
    name = TOOL_NAMES(raw, "other")
    inp = c.get("input") if isinstance(c.get("input"), dict) else {}
    if not isinstance(tid, str) or tid in t.tool_names:
        return
    t.tool_names[tid] = name
    if raw in AGENT_TOOLS:
        t.events.append((n, "agent", tid, tid))
    elif raw == "SubagentHandback" and not main:
        t.own_report = text_bytes(inp.get("message"))
    elif main and raw == "Skill" and isinstance(inp.get("skill"), str):
        args = inp.get("args") if isinstance(inp.get("args"), str) else ""
        t.events.append((n, "command", (inp["skill"], args), tid))
    elif main and raw in EDIT_TOOLS:
        path = inp.get("file_path", inp.get("notebook_path"))
        t.events.append((n, "edit", path if isinstance(path, str) else None, tid))
    elif main and raw == "Bash" and isinstance(inp.get("command"), str) and \
            GIT_COMMIT.search(inp["command"][:100000]):
        t.events.append((n, "commit", None, tid))


def read_meta(path):
    """(agent name, built in, spawn depth, launching tool_use id) or a fixed error word."""
    try:
        raw = read_small(path, MAX_META)
    except FileNotFoundError:
        return "no_meta"
    except OSError as e:
        return "meta_" + os_error(e)
    except ValueError:
        return "meta_too_big"
    d = load_json(raw)
    if d is None:
        return "bad_meta"
    depth = d.get("spawnDepth") if is_count(d.get("spawnDepth")) else 1
    tid = d.get("toolUseId") if isinstance(d.get("toolUseId"), str) else None
    return AGENT_NAMES(d.get("agentType"), BAD_NAME), d.get("isBuiltIn") is True, depth, tid


# ---- finding the sessions ----

def real_dir(path):
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except FileNotFoundError:
        return None
    except OSError:
        return False


def dir_entries(path):
    """(up to MAX_DIR_ENTRIES entries, whether that's all of them). Missing is a known none."""
    try:
        with os.scandir(path) as it:
            items = []
            for e in it:
                items.append(e)
                if len(items) > MAX_DIR_ENTRIES:
                    break
    except FileNotFoundError:
        return [], True
    except OSError:
        return [], False
    return sorted(items[:MAX_DIR_ENTRIES], key=lambda e: e.name), len(items) <= MAX_DIR_ENTRIES


def git_pointer(path):
    """The directory a `gitdir: X` or commondir file points to, relative to the file's directory, or None."""
    try:
        text = read_small(path, MAX_GIT_FILE).decode("utf-8", "replace").strip()
    except (OSError, ValueError):
        return None
    if text.startswith("gitdir:"):
        text = text[len("gitdir:"):].strip()
    if not text or "\n" in text:
        return None
    return os.path.normpath(os.path.join(os.path.dirname(path), text))


def find_top(start):
    """The nearest directory at or above `start` that has a .git, or None."""
    d = os.path.abspath(start)
    while True:
        if os.path.lexists(os.path.join(d, ".git")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def repo_paths(top):
    """The checkout `top`, its main checkout and every worktree git lists, read from git's own files."""
    paths = [top]
    dotgit = os.path.join(top, ".git")
    common = None
    if real_dir(dotgit):
        common = dotgit
    else:
        gitdir = git_pointer(dotgit)
        if gitdir:
            common = git_pointer(os.path.join(gitdir, "commondir")) or gitdir
    if common:
        if os.path.basename(common) == ".git":
            paths.append(os.path.dirname(common))
        entries, _ = dir_entries(os.path.join(common, "worktrees"))
        for e in entries:
            if e.is_dir(follow_symlinks=False):
                wt = git_pointer(os.path.join(e.path, "gitdir"))
                if wt and os.path.basename(wt) == ".git":
                    paths.append(os.path.dirname(wt))
    out = []
    for p in paths:
        for q in (os.path.abspath(p), os.path.realpath(p)):
            if q not in out:
                out.append(q)
    return out


def project_dir_name(path):
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def scratch_dirs():
    """Directories whose files are scratch work (plans, notes, temp files), not the repo's code."""
    dirs = ["/tmp", "/private/tmp", "/var/folders", "/private/var/folders", os.path.expanduser("~/.claude")]
    if os.environ.get("TMPDIR"):
        dirs.append(os.path.abspath(os.environ["TMPDIR"]))
    return dirs


def in_paths(cwd, paths):
    return any(cwd == p or cwd.startswith(p.rstrip("/") + "/") for p in paths)


def agent_files(sdir, problems):
    """A session's subagent transcripts as (agent id, path, meta path), workflow ones included. A symlink is never
    followed; it's listed as a problem."""
    out = []
    found = real_dir(sdir)
    if found is None:
        return out
    if not found:
        problems.append(("subagents_dir", ["not_regular_dir"]))
        return out

    def scan(d, where):
        entries, complete = dir_entries(d)
        if not complete:
            problems.append((where, ["too_many_entries"]))
        for e in entries:
            m = AGENT_JSONL.fullmatch(e.name)
            if m:
                if e.is_file(follow_symlinks=False):
                    out.append((m.group(1), e.path, e.path[:-len(".jsonl")] + ".meta.json"))
                else:
                    problems.append(("agent-" + m.group(1), ["not_regular_file"]))
            elif e.name == "workflows" and where == "subagents":
                if not e.is_dir(follow_symlinks=False):
                    problems.append(("workflows", ["not_regular_dir"]))
                    continue
                for w in dir_entries(e.path)[0]:
                    if WORKFLOW_DIR.fullmatch(w.name):
                        if w.is_dir(follow_symlinks=False):
                            scan(w.path, "workflow")
                        else:
                            problems.append(("workflow", ["not_regular_dir"]))

    scan(sdir, "subagents")
    return out


def local_day_start(date):
    return datetime.datetime.strptime(date, "%Y-%m-%d").timestamp()


# ---- figures ----

def new_fig():
    return {"tokens": dict.fromkeys(KINDS, 0), "cost": 0, "partial": False, "reasons": collections.Counter(),
            "turns": 0, "tool_calls": 0, "tool_bytes": collections.Counter(), "models": collections.Counter()}


def add_message(fig, r):
    for k in KINDS:
        fig["tokens"][k] += r["tokens"][k]
    fig["cost"] += r["cost"]
    if r["reasons"]:
        fig["partial"] = True
        fig["reasons"].update(r["reasons"])
    fig["turns"] += 1
    fig["models"][r["model"]] += 1


class Report:
    def __init__(self):
        self.runs = collections.defaultdict(list)  # agent name → [fig, ...]
        self.built_in = {}
        self.main = []  # one fig per session's main thread
        self.do_issue = []
        self.problems = []  # (session short id, what, [reasons])
        self.left_out = collections.Counter()
        self.sessions = 0
        self.seen = set()  # message keys counted in any session, so a fork or resume isn't counted twice
        self.duplicates = 0
        self.seen_ids = {"tools": set(), "events": set()}  # ids counted in any session, for the same reason

    def new_id(self, which, i):
        if i is None:
            return True
        if i in self.seen_ids[which]:
            return False
        self.seen_ids[which].add(i)
        return True

    def counted(self, key):
        if key is None:
            return True
        if key in self.seen:
            self.duplicates += 1
            return False
        self.seen.add(key)
        return True


def read_session(report, path, sid):
    """Adds one counted session's figures. Its main transcript was already read."""
    main = path["transcript"]
    short = sid[:8]
    problems = []
    if main.errors:
        problems.append(("main", ["%s:%d" % kv for kv in sorted(main.errors.items())]))
    fig = new_fig()
    staged = []  # (line index, record) for the main thread
    for n, key, r in main.messages:
        if report.counted(key):
            add_message(fig, r)
            staged.append((n, r))
    take_tools(report, main, fig)
    report.main.append(fig)
    # A fork or resume repeats the lines it copied; count each tool call, launch and command once.
    events = [(n, kind, v) for n, kind, v, i in main.events if report.new_id("events", i)]
    launches = {tid: n for n, kind, tid in events if kind == "agent"}
    agents = []  # (name, built in, depth, launching tool_use id, Transcript, agent id)
    sub_launch = {}  # tool_use id a subagent made → that subagent's agent id
    for aid, apath, mpath in agent_files(path["subagents"], problems):
        meta = read_meta(mpath)
        if isinstance(meta, str):
            problems.append(("agent-" + aid, [meta]))
            meta = (NO_META, False, 1, None)
        t = read_transcript(apath, main=False)
        if isinstance(t, str):
            problems.append(("agent-" + aid, [t]))
            continue
        if t.errors:
            problems.append(("agent-" + aid, ["%s:%d" % kv for kv in sorted(t.errors.items())]))
        for _, kind, tid, _ in t.events:
            if kind == "agent":
                sub_launch[tid] = aid
        agents.append(meta + (t, aid))

    by_id = {a[5]: a for a in agents}

    def launch_line(tid, depth=0):
        """The main-thread line that started this tool_use, following launches made by subagents."""
        if tid in launches:
            return launches[tid]
        parent = by_id.get(sub_launch.get(tid))
        if parent is None or depth > 8:
            return None
        return launch_line(parent[3], depth + 1)

    subfigs = []
    for name, built_in, depth, tid, t, aid in agents:
        f = new_fig()
        for _, key, r in t.messages:
            if report.counted(key):
                add_message(f, r)
        take_tools(report, t, f)
        f["report_bytes"] = (main.handbacks.get(aid) if aid in main.handbacks else
                             main.fg_reports.get(tid) if tid in main.fg_reports else t.own_report)
        report.runs[name].append(f)
        report.built_in[name] = report.built_in.get(name, True) and built_in
        subfigs.append((name, built_in, depth, launch_line(tid) if tid else None, f, tid))

    report.problems.extend((short, what, reasons) for what, reasons in problems)
    report.do_issue.extend(stage_runs(short, events, staged, subfigs, report.paths, scratch_dirs(),
                                      any(main.errors[k] for k in DROPPED)))


def take_tools(report, t, fig):
    """A transcript's tool calls and tool output into fig, skipping calls another session already counted, and
    marking the cost a lower bound when lines that may hold messages couldn't be read."""
    new = {tid for tid in t.tool_names if report.new_id("tools", tid)}
    fig["tool_calls"] = len(new)
    fig["tool_bytes"] = collections.Counter()
    for tid, name, size in t.results:
        if tid is None or tid in new or tid not in t.tool_names:
            fig["tool_bytes"][name] += size
    dropped = sum(t.errors[k] for k in DROPPED)
    if dropped:
        fig["partial"] = True
        fig["reasons"]["lines_not_read"] += dropped


def stage_runs(short, events, staged, subfigs, paths, scratch, main_partial):
    """Each kit:do-issue run in one session: its cost by stage and its agent runs and re-runs."""
    starts = [(n, v[1]) for n, kind, v in events if kind == "command" and v[0] == DO_ISSUE]
    if not starts:
        return []
    out = []
    unplaced = sum(1 for s in subfigs if s[3] is None)
    # The agents the main thread launched, by the launching tool_use's id.
    direct = {tid: name for name, built_in, depth, n, _, tid in subfigs
              if tid is not None and n is not None and depth == 1 and not built_in}
    for i, (start, args) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else float("inf")
        window = [e for e in events if start <= e[0] < end]
        flags = []

        def first(pred, after):
            return next((n for n, kind, v in window if n > after and pred(kind, v, n)), None)

        # An edit to a scratch file (a plan, notes) isn't implementation. An edit in the repo is, and so is one
        # anywhere else, since it may be in a worktree that has since been removed.
        edit = first(lambda k, v, n: k == "edit" and (not v or in_paths(v, paths) or not in_paths(v, scratch)),
                     start)
        commit = first(lambda k, v, n: k == "commit", start)
        impl = min((x for x in (edit, commit) if x is not None), default=None)
        if impl is None:
            flags.append("no edit or commit seen")
        elif impl != edit:
            flags.append("implement from first commit")

        review = None if impl is None else first(
            lambda k, v, n: k == "agent" and direct.get(v, PLANNER) not in (PLANNER, GATE), impl)
        gate = first(lambda k, v, n: k == "agent" and direct.get(v) == GATE, start)
        if gate is None:
            flags.append("no gate seen")
        if unplaced:
            flags.append("%s in this session not placed in a stage" % plural(unplaced, "agent run"))
        bounds = [(b, i, s) for i, (s, b) in enumerate((("implement", impl), ("review", review), ("gate", gate)))
                  if b is not None]

        def stage_of(n):
            """The stage whose start is the latest at or before line n; on one line, the later stage."""
            return max(((b, i, s) for b, i, s in bounds if b <= n), default=(0, 0, "plan"))[2]

        stages = {s: {"cost": 0, "partial": main_partial} for s in STAGES}
        for n, r in staged:
            if start <= n < end:
                s = stages[stage_of(n)]
                s["cost"] += r["cost"]
                s["partial"] = s["partial"] or bool(r["reasons"])
        counts = {s: collections.Counter() for s in STAGES}
        for name, built_in, depth, n, f, _ in subfigs:
            if n is None or not start <= n < end:
                continue
            if name == PLANNER:
                s = "plan"
            elif name == GATE:
                s = "gate"
            elif not built_in and depth == 1:
                s = "plan" if impl is None or n < impl else "review"
            else:
                s = stage_of(n)
            stages[s]["cost"] += f["cost"]
            stages[s]["partial"] = stages[s]["partial"] or f["partial"]
            if depth == 1 and not built_in and name != PLANNER:
                counts[s][name] += 1
        m = ISSUE_ARG.fullmatch(args or "")
        out.append({"session": short, "issue": int(m.group(1)) if m else None, "stages": stages,
                    "runs": {s: {a: {"runs": 1, "reruns": c - 1} for a, c in sorted(counts[s].items())}
                             for s in STAGES if counts[s]},
                    "flags": flags})
    return out


def collect(args):
    report = Report()
    paths = []
    for p in args.repo_paths:
        for q in (os.path.abspath(p), os.path.realpath(p)):
            if q not in paths:
                paths.append(q)
    since = local_day_start(args.since)
    until = local_day_start((datetime.date.fromisoformat(args.until) + datetime.timedelta(days=1)).isoformat())
    prefixes = sorted({project_dir_name(p) for p in paths})
    entries, complete = dir_entries(args.projects_dir)
    if not complete:
        report.problems.append(("-", "projects_dir", ["too_many_entries"]))
    sessions = []
    for e in entries:
        if not any(e.name == x or e.name.startswith(x + "-") for x in prefixes):
            continue
        if not e.is_dir(follow_symlinks=False):
            report.problems.append(("-", "project_dir", ["not_regular_dir"]))
            continue
        files, ok = dir_entries(e.path)
        if not ok:
            report.problems.append(("-", "project_dir", ["too_many_entries"]))
        for f in files:
            m = SESSION_JSONL.fullmatch(f.name)
            if not m:
                continue
            try:
                if os.lstat(f.path).st_mtime < since:
                    report.left_out["out_of_range"] += 1
                    continue
            except OSError:
                pass
            t = read_transcript(f.path, main=True)
            if isinstance(t, str):
                report.problems.append((m.group(1)[:8], "main", [t, "session_not_counted"]))
                continue
            if not any(in_paths(c, paths) for c in t.cwds):
                report.left_out["cwd_elsewhere"] += 1
                continue
            if t.first_ts is None:
                report.problems.append((m.group(1)[:8], "main", ["no_timestamp", "session_not_counted"]))
                continue
            if not since <= t.first_ts < until:
                report.left_out["out_of_range"] += 1
                continue
            sessions.append((t.first_ts, m.group(1), {"transcript": t, "subagents":
                                                      os.path.join(e.path, m.group(1), "subagents")}))
    report.paths = paths
    for _, sid, path in sorted(sessions, key=lambda s: (s[0], s[1])):
        report.sessions += 1
        read_session(report, path, sid)
    return report


# ---- summarizing ----

def stat_of(values):
    values = [v for v in values if v is not None]
    if not values:
        return {"median": None, "total": None, "known": 0}
    return {"median": statistics.median(values), "total": sum(values), "known": len(values)}


def usd(e10):
    return None if e10 is None else round(e10 / E10, 6)


def summarize_runs(figs):
    tools = sorted({k for f in figs for k in f["tool_bytes"]})
    priced = [f["cost"] for f in figs if not f["partial"]]
    reasons = collections.Counter()
    models = collections.Counter()
    for f in figs:
        reasons.update(f["reasons"])
        models.update(f["models"])
    out = {
        "runs": len(figs),
        "cost_usd": {"median": usd(statistics.median(priced)) if priced else None,
                     "total": usd(sum(f["cost"] for f in figs)),
                     "total_is_lower_bound": any(f["partial"] for f in figs),
                     "fully_priced_runs": len(priced),
                     "unpriced_reasons": dict(sorted(reasons.items()))},
        "tokens": {k: stat_of([f["tokens"][k] for f in figs]) for k in KINDS},
        "turns": stat_of([f["turns"] for f in figs]),
        "tool_calls": stat_of([f["tool_calls"] for f in figs]),
        "tool_bytes": stat_of([sum(f["tool_bytes"].values()) for f in figs]),
        "tool_bytes_by_tool": {t: stat_of([f["tool_bytes"].get(t, 0) for f in figs]) for t in tools},
        "models": dict(sorted(models.items())),
    }
    for f in figs:
        f["tokens_total"] = sum(f["tokens"].values())
    out["tokens_total"] = stat_of([f["tokens_total"] for f in figs])
    if figs and "report_bytes" in figs[0]:
        out["report_bytes"] = stat_of([f["report_bytes"] for f in figs])
    return out


def agent_order(name, built_in):
    return (0 if name.startswith("kit:") else 2 if built_in else 1 if name not in (NO_META, BAD_NAME, "other")
            else 3, name)


def to_json(report, args):
    agents = []
    for name in sorted(report.runs, key=lambda n: agent_order(n, report.built_in[n])):
        row = {"agent": name, "built_in": report.built_in[name]}
        row.update(summarize_runs(report.runs[name]))
        agents.append(row)
    runs = []
    for r in report.do_issue:
        stages = {s: {"cost_usd": usd(v["cost"]), "lower_bound": v["partial"]} for s, v in r["stages"].items()}
        runs.append({"session": r["session"], "issue": r["issue"], "stages": stages,
                     "total_usd": usd(sum(v["cost"] for v in r["stages"].values())),
                     "total_is_lower_bound": any(v["partial"] for v in r["stages"].values()),
                     "agent_runs": r["runs"], "flags": r["flags"]})
    return {
        "schema": SCHEMA,
        "repo_paths": report.paths,
        "range": {"since": args.since, "until": args.until},
        "prices": {"source": PRICES_SOURCE, "fetched": PRICES_FETCHED, "estimate_at_list_price": True},
        "sessions": report.sessions,
        "agents": agents,
        "main_session": summarize_runs(report.main),
        "do_issue_runs": runs,
        "not_counted": [{"session": s, "file": w, "reasons": r} for s, w, r in report.problems],
        "left_out": dict(sorted(report.left_out.items())),
        "duplicate_messages_skipped": report.duplicates,
    }


# ---- human output ----

def money(x, lower=False):
    return "-" if x is None else ("≥" if lower else "") + "$%.2f" % x


def count(x):
    if x is None:
        return "-"
    for unit, size in (("M", 1e6), ("k", 1e3)):
        if x >= size:
            return "%.1f%s" % (x / size, unit)
    return "%g" % x


def size(x):
    if x is None:
        return "-"
    for unit, s in (("MB", 1 << 20), ("kB", 1 << 10)):
        if x >= s:
            return "%.1f %s" % (x / s, unit)
    return "%d B" % x


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def pair(st, fmt):
    return "%s / %s" % (fmt(st["median"]), fmt(st["total"]))


def table(header, rows):
    widths = [max(len(str(r[i])) for r in [header] + rows) for i in range(len(header))]
    line = lambda r: "  ".join(str(c).ljust(w) if i == 0 else str(c).rjust(w)
                               for i, (c, w) in enumerate(zip(r, widths))).rstrip()
    return [line(header)] + [line(r) for r in rows]


def printable(s):
    """A path from git's files with every non-printable character escaped, so it can't drive the terminal."""
    return "".join(c if c.isprintable() else "\\x%02x" % ord(c) if ord(c) < 256 else "\\u%04x" % ord(c)
                   for c in s)


def report_cell(a):
    if "report_bytes" not in a:
        return "-"
    st = a["report_bytes"]
    return pair(st, size) + ("" if st["known"] == a["runs"] else " (%d of %d)" % (st["known"], a["runs"]))


def human(data):
    out = []
    w = out.append
    w("Agent costs for %s" % ", ".join(printable(p) for p in data["repo_paths"]))
    w("%s to %s (local dates, by each session's start): %d sessions counted." % (
        data["range"]["since"], data["range"]["until"], data["sessions"]))
    w("Costs are estimates at API list price (prices fetched %s from %s), which a subscription isn't billed at." % (
        data["prices"]["fetched"], data["prices"]["source"]))
    w("Requests a transcript doesn't record (titles, classifiers) aren't counted. Each cell is median / total.")
    rows = [(a["agent"] + (" (built-in)" if a["built_in"] else ""), a) for a in data["agents"]]
    rows.append(("main session", data["main_session"]))
    if not data["agents"] and not data["sessions"]:
        w("")
        w("No sessions found.")
    else:
        w("")
        w("Per agent")
        out.extend(table(
            ["agent", "runs", "cost", "tokens", "turns", "tool output", "report"],
            [[n, a["runs"], "%s / %s" % (money(a["cost_usd"]["median"]),
                                          money(a["cost_usd"]["total"], a["cost_usd"]["total_is_lower_bound"])),
              pair(a["tokens_total"], count), pair(a["turns"], count), pair(a["tool_bytes"], size),
              report_cell(a)] for n, a in rows]))
        w("")
        w("Tokens by kind")
        out.extend(table(["agent"] + [KIND_LABELS[k] for k in KINDS],
                         [[n] + [pair(a["tokens"][k], count) for k in KINDS] for n, a in rows]))
        w("")
        w("Tool output by tool")
        for n, a in rows:
            tools = sorted(a["tool_bytes_by_tool"].items(), key=lambda kv: -(kv[1]["total"] or 0))
            w("  %s: %s" % (n, ", ".join("%s %s" % (t, pair(s, size)) for t, s in tools) or "none"))
        w("")
        w("Models (messages)")
        for n, a in rows:
            w("  %s: %s" % (n, ", ".join("%s %d" % kv for kv in a["models"].items()) or "none"))
        partial = [(n, a["cost_usd"]) for n, a in rows if a["cost_usd"]["total_is_lower_bound"]]
        if partial:
            w("")
            w("Costs marked ≥ leave out messages that couldn't be read or priced; medians use complete runs only.")
            for n, c in partial:
                w("  %s: %d of %d fully priced; reasons: %s" % (
                    n, c["fully_priced_runs"], dict(rows)[n]["runs"],
                    ", ".join("%s %d" % kv for kv in c["unpriced_reasons"].items())))
    if data["do_issue_runs"]:
        w("")
        w("kit:do-issue runs (cost by stage)")
        trows = []
        for r in data["do_issue_runs"]:
            st = r["stages"]
            trows.append([r["session"], "#%d" % r["issue"] if r["issue"] else "-"]
                         + [money(st[s]["cost_usd"], st[s]["lower_bound"]) for s in STAGES]
                         + [money(r["total_usd"], r["total_is_lower_bound"])])
        out.extend(table(["session", "issue"] + list(STAGES) + ["total"], trows))
        for r in data["do_issue_runs"]:
            runs = "; ".join("%s: %s" % (s, ", ".join("%s %d+%d" % (a, c["runs"], c["reruns"])
                                                       for a, c in agents.items()))
                             for s, agents in r["agent_runs"].items())
            w("  %s%s: %s%s" % (r["session"], " #%d" % r["issue"] if r["issue"] else "",
                                runs or "no agent runs", " (%s)" % ", ".join(r["flags"]) if r["flags"] else ""))
        w("Agent runs are first runs + re-runs of that agent in the stage.")
        w("Stages follow the main transcript's order: plan from the do-issue start; implement from the first")
        w("Edit or Write outside a scratch directory (/tmp, ~/.claude), or the first git commit if that comes")
        w("sooner (edits made through Bash leave no other mark); review from the first reviewer launched after")
        w("that; gate from the first kit:release-engineer launch. Fixes for review findings count as review,")
        w("fixes after a NO-GO as gate. A fork or resume that repeats a do-issue start isn't staged again: its")
        w("new messages count only in the per-agent and main-session totals.")
    if data["not_counted"] or data["left_out"] or data["duplicate_messages_skipped"]:
        w("")
        w("Not counted")
        for p in data["not_counted"]:
            w("  %s %s: %s" % (p["session"], p["file"], ", ".join(p["reasons"])))
        lo = data["left_out"]
        if lo.get("cwd_elsewhere"):
            w("  %s in matching project directories ran outside these paths (a removed worktree?"
              " add it with --also PATH)" % plural(lo["cwd_elsewhere"], "transcript"))
        if lo.get("out_of_range"):
            w("  %s started outside the date range" % plural(lo["out_of_range"], "session"))
        if data["duplicate_messages_skipped"]:
            w("  %s already counted in another session (a fork or resume)"
              % plural(data["duplicate_messages_skipped"], "message"))
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", help="a checkout of the repo (default: the one holding the working directory)")
    ap.add_argument("--also", action="append", default=[], metavar="PATH",
                    help="another directory whose sessions count, such as a removed worktree")
    ap.add_argument("--since", help="first local date, YYYY-MM-DD (default: 6 days before --until)")
    ap.add_argument("--until", help="last local date, YYYY-MM-DD (default: today)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of tables")
    ap.add_argument("--projects-dir", default=os.path.expanduser("~/.claude/projects"), help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    for d in ("since", "until"):
        v = getattr(args, d)
        if v is not None:
            try:
                if not DATE.fullmatch(v):
                    raise ValueError
                local_day_start(v)
                datetime.date.fromisoformat(v) + datetime.timedelta(days=1)
            except (ValueError, OverflowError):
                ap.error("--%s needs a date as YYYY-MM-DD" % d)
    today = datetime.date.today()
    args.until = args.until or today.isoformat()
    args.since = args.since or (datetime.date.fromisoformat(args.until) - datetime.timedelta(days=6)).isoformat()
    if args.since > args.until:
        ap.error("--since is after --until")
    top = find_top(args.repo or os.getcwd())
    if top is None:
        ap.error("no git checkout at or above %s; pass --repo" % ("the given path" if args.repo else "here"))
    args.repo_paths = repo_paths(top) + [os.path.abspath(p) for p in args.also]
    data = to_json(collect(args), args)
    sys.stdout.write(json.dumps(data, indent=1) + "\n" if args.json else human(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
