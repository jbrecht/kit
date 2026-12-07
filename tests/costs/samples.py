"""Sample session transcripts for tools/agent-costs.py, in the shapes Claude Code writes (checked against real
transcripts, 2026-12-07). Every free-text field holds SENTINEL, so a test can show none of it is printed.

Every priced message has the same usage, costing COST (or COST_1H with a one-hour cache write) on claude-opus-5-5.
"""
import json
import os
import re

SENTINEL = "SENTINEL-TEXT-7f3a"
OPUS = "claude-opus-5-5"
COST = 1.74  # 10k input x $4 + 100k 5m cache write x $5 + 1M cache read x $0.20 + 50k output x $20, per million
COST_1H = 2.04  # the same with a 1h cache write at $8

DAY = "2026-12-03"


def usage(ttl="5m", **over):
    u = {"input_tokens": 10000, "cache_creation_input_tokens": 100000, "cache_read_input_tokens": 1000000,
         "output_tokens": 50000,
         "cache_creation": {"ephemeral_5m_input_tokens": 100000 if ttl == "5m" else 0,
                            "ephemeral_1h_input_tokens": 100000 if ttl == "1h" else 0},
         "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0}, "service_tier": "standard",
         "inference_geo": "global", "speed": "standard", "iterations": [{"type": "message"}]}
    u.update(over)
    return u


class Lines:
    """One transcript being written, with a clock that advances a minute a line."""

    def __init__(self, sid, cwd, minute=0, sidechain=False):
        self.sid, self.cwd, self.minute, self.sidechain, self.out = sid, cwd, minute, sidechain, []

    def ts(self):
        self.minute += 1
        return "%sT10:%02d:%02d.000Z" % (DAY, self.minute // 60, self.minute % 60)

    def base(self, kind):
        return {"parentUuid": None, "isSidechain": self.sidechain, "type": kind, "uuid": "%s-u%d" % (self.sid, len(self.out)),
                "timestamp": self.ts(), "cwd": self.cwd, "sessionId": self.sid, "gitBranch": SENTINEL,
                "version": "2.9.0", "userType": "external"}

    def user(self, content, **extra):
        d = self.base("user")
        d["message"] = {"role": "user", "content": content}
        d.update(extra)
        self.out.append(d)

    def assistant(self, mid, blocks, model=OPUS, split=False, **u):
        """One API response; split writes a line per content block, as Claude Code does, each with the usage."""
        use = usage(**u)
        parts = [[b] for b in blocks] if split else [blocks]
        for p in parts:
            d = self.base("assistant")
            d["message"] = {"model": model, "id": mid, "type": "message", "role": "assistant", "content": p,
                            "stop_reason": "tool_use", "usage": use}
            d["requestId"] = "req_" + mid
            self.out.append(d)

    def result(self, tid, content, **extra):
        self.user([{"tool_use_id": tid, "type": "tool_result", "content": content}], **extra)

    def raw(self, text):
        self.out.append(text)

    def write(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            for d in self.out:
                f.write((d if isinstance(d, str) else json.dumps(d)) + "\n")


def text(n=0):
    return {"type": "text", "text": SENTINEL + "x" * n}


def tool(tid, name, **inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp or {"description": SENTINEL}}


def report_text(n):
    return SENTINEL + "r" * n


def sub(path, aid, meta, report=None, tools=(("Read", 300),), mid=None, extra=None):
    """A subagent: a prompt, one message per tool in `tools` (whose result is that many bytes), then its
    handback. Two or more priced messages; returns the number."""
    mid = mid or aid
    t = Lines("s", "/sub", sidechain=True)
    t.user(SENTINEL)
    for i, (name, size) in enumerate(tools):
        t.assistant("%s-m%d" % (mid, i), [{"type": "thinking", "thinking": SENTINEL},
                                         tool("%s-t%d" % (aid, i), name, file_path=SENTINEL)], split=True)
        t.result("%s-t%d" % (aid, i), (SENTINEL + "y" * size)[:size])
    if extra:
        extra(t)
    t.assistant(mid + "-hb", [tool(aid + "-hb", "SubagentHandback", message=report_text(report or 0))])
    t.result(aid + "-hb", SENTINEL)
    t.write(os.path.join(path, "agent-%s.jsonl" % aid))
    if meta is not None:
        with open(os.path.join(path, "agent-%s.meta.json" % aid), "w") as f:
            json.dump(meta, f)
    return len(tools) + 1


def meta(agent, tid, depth=1, built_in=False):
    return {"agentType": agent, "isBuiltIn": built_in, "toolUseId": tid, "spawnDepth": depth,
            "description": SENTINEL, "model": OPUS, "finished": True}


def project_dir(projects, cwd):
    return os.path.join(projects, re.sub(r"[^A-Za-z0-9]", "-", cwd))


S1, S2, S3, S4, S5, S6 = ("11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222",
                          "33333333-3333-4333-8333-333333333333", "44444444-4444-4444-8444-444444444444",
                          "55555555-5555-4555-8555-555555555555", "66666666-6666-4666-8666-666666666666")


def build(projects, main, worktree):
    """Writes the samples under `projects` for a repo checked out at `main` with a worktree at `worktree`."""
    # S1: kit:do-issue #42 through the Skill tool, in the main checkout, agents in the background.
    pdir = project_dir(projects, main)
    sdir = os.path.join(pdir, S1, "subagents")
    os.makedirs(sdir)
    t = Lines(S1, main)
    t.user(SENTINEL + " do issue 42")
    t.assistant("m1", [tool("tu-skill", "Skill", skill="kit:do-issue", args="42")])  # plan
    t.result("tu-skill", SENTINEL)
    t.assistant("m2", [text(), tool("tu-pm", "Agent", subagent_type="kit:product-manager", prompt=SENTINEL,
                                    description=SENTINEL)], split=True)  # plan
    t.result("tu-pm", [{"type": "text", "text": SENTINEL}], toolUseResult={"status": "async_launched"})
    t.user(SENTINEL, origin={"kind": "peer", "from": "pm1", "senderTaskId": "pm1", "handback": True,
                             "handbackReportText": report_text(500), "body": SENTINEL})
    t.assistant("m3", [tool("tu-sr0", "Agent", subagent_type="kit:security-reviewer", prompt=SENTINEL)])  # plan
    t.result("tu-sr0", SENTINEL, toolUseResult={"status": "async_launched"})
    t.user(SENTINEL, origin={"kind": "peer", "senderTaskId": "sr0", "handback": True,
                             "handbackReportText": report_text(200)})
    t.assistant("m4", [tool("tu-edit", "Edit", file_path=main + "/" + SENTINEL, old_string=SENTINEL)])  # implement
    t.result("tu-edit", SENTINEL)
    t.assistant("m5", [tool("tu-commit", "Bash", command="git commit -m '%s'" % SENTINEL)])  # implement
    t.result("tu-commit", SENTINEL)
    t.assistant("m5b", [tool("tu-ex0", "Agent", subagent_type="Explore")])  # implement: built in, not a reviewer
    t.assistant("m6", [tool("tu-cr1", "Agent", subagent_type="kit:code-reviewer")], ttl="1h")  # review
    t.assistant("m7", [tool("tu-sr1", "Agent", subagent_type="kit:security-reviewer")])  # review
    t.user(SENTINEL, origin={"kind": "peer", "senderTaskId": "cr1", "handback": True,
                             "handbackReportText": report_text(1000)})
    t.assistant("m8", [tool("tu-cr2", "Agent", subagent_type="kit:code-reviewer")])  # review
    t.assistant("m9", [tool("tu-re1", "Agent", subagent_type="kit:release-engineer")])  # gate
    t.assistant("m10", [tool("tu-re2", "Agent", subagent_type="kit:release-engineer")])  # gate
    t.assistant("m11", [tool("tu-ex", "Agent", subagent_type="Explore")])  # gate
    t.write(os.path.join(pdir, S1 + ".jsonl"))
    sub(sdir, "pm1", meta("kit:product-manager", "tu-pm"), 500, tools=(("Bash", 2000), ("Read", 1000)))
    sub(sdir, "sr0", meta("kit:security-reviewer", "tu-sr0"), 200)
    sub(sdir, "cr1", meta("kit:code-reviewer", "tu-cr1"), 1000,
        extra=lambda s: s.assistant("cr1-spawn", [tool("tu-nested", "Agent", subagent_type="Explore")]))
    sub(sdir, "nested", meta("Explore", "tu-nested", depth=2, built_in=True), 10)
    sub(sdir, "sr1", meta("kit:security-reviewer", "tu-sr1"), 400)
    sub(sdir, "cr2", meta("kit:code-reviewer", "tu-cr2"), 2000)
    sub(sdir, "re1", meta("kit:release-engineer", "tu-re1"), 300, tools=(("Bash", 5000),))
    sub(sdir, "re2", meta("kit:release-engineer", "tu-re2"), 100, tools=(("Bash", 3000),))
    sub(sdir, "ex0", meta("Explore", "tu-ex0", built_in=True), 50)
    sub(sdir, "ex1", meta("Explore", "tu-ex", built_in=True), 50)
    wf = os.path.join(sdir, "workflows", "wf_abc")
    os.makedirs(wf)
    sub(wf, "wf1", meta("kit:code-reviewer", "tu-wf"), 3000)  # started by a workflow: no launch line

    # S2: typed /kit:do-issue with an argument that isn't an issue number, in the worktree; a reviewer in the
    # foreground; one message from a model not in the table and one at fast speed.
    pdir = project_dir(projects, worktree)
    sdir = os.path.join(pdir, S2, "subagents")
    os.makedirs(sdir)
    t = Lines(S2, worktree, minute=100)
    t.user("<command-message>kit:do-issue</command-message>\n<command-name>/kit:do-issue</command-name>\n"
           "<command-args>%s</command-args>" % SENTINEL[:20])
    t.assistant("n1", [text()], model="claude-zzzz-9-9")  # plan, unpriced
    # implement: an edit in a sibling worktree that has since been removed still counts
    t.assistant("n2", [tool("tu-w", "Write", file_path="/srv/dev/removed-worktree/" + SENTINEL, content=SENTINEL)],
                speed="fast")  # implement, unpriced
    t.result("tu-w", SENTINEL)
    t.assistant("n3", [tool("tu-fg", "Agent", subagent_type="kit:code-reviewer", prompt=SENTINEL)])  # review
    t.result("tu-fg", [{"type": "text", "text": report_text(700)}],
             toolUseResult={"status": "completed", "content": SENTINEL})
    t.write(os.path.join(pdir, S2 + ".jsonl"))
    sub(sdir, "fg", meta("kit:code-reviewer", "tu-fg"), 9999)

    # S3: a plain session in a subdirectory of the checkout, with hostile and broken input.
    pdir = project_dir(projects, main + "/sub/dir")
    sdir = os.path.join(pdir, S3, "subagents")
    os.makedirs(sdir)
    t = Lines(S3, main + "/sub/dir", minute=200)
    t.user(SENTINEL)
    t.assistant("o1", [text()])
    t.raw('{"type": "assistant", "message": ' + SENTINEL)  # a broken line
    t.assistant("o2", [text()], cache_creation=None)  # no TTL split: priced, less its cache writes
    t.sidechain = True
    t.assistant("o3", [text()])  # an old-style subagent line in the main transcript
    t.sidechain = False
    t.assistant("o4", [tool("tu-h", "Agent", subagent_type=SENTINEL)])
    # Fields of the wrong type, which Claude Code never writes: a list as a tool name and an int as content are
    # bad lines; a dict as a tool_use_id is read as no id. None of them crashes the run.
    t.raw(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "x", "name": [SENTINEL]}]}}))
    t.raw(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": {"a": SENTINEL}}]}}))
    t.raw(json.dumps({"type": "assistant", "message": {"content": 5}}))
    t.write(os.path.join(pdir, S3 + ".jsonl"))
    evil = "\x1b[31m" + SENTINEL + "\n<script>"
    sub(sdir, "evil", meta(evil, "tu-h"), 5, tools=(("\x1b]0;" + SENTINEL, 100),))
    sub(sdir, "nometa", None, 5)
    sub(sdir, "real", None, 5)
    os.rename(os.path.join(sdir, "agent-real.jsonl"), os.path.join(sdir, "real.target"))
    os.symlink("real.target", os.path.join(sdir, "agent-sym.jsonl"))

    # S4: a project directory whose name starts with the repo's, from a session that ran elsewhere.
    t = Lines(S4, "/elsewhere/" + SENTINEL, minute=300)
    t.assistant("p1", [text()])
    t.write(os.path.join(project_dir(projects, main) + "-other", S4 + ".jsonl"))

    # S5: a session outside the range.
    t = Lines(S5, main, minute=400)
    t.assistant("q1", [text()])
    for d in t.out:
        d["timestamp"] = "2020-01-01T00:00:00.000Z"
    t.write(os.path.join(project_dir(projects, main), S5 + ".jsonl"))

    # S6: a fork of S1 that repeats its first two messages, the do-issue start and its Edit, then adds one.
    t = Lines(S6, main, minute=500)
    t.assistant("m1", [tool("tu-skill", "Skill", skill="kit:do-issue", args="42")])
    t.result("tu-skill", SENTINEL)
    t.assistant("m2", [text()])
    t.assistant("m4", [tool("tu-edit", "Edit", file_path=main + "/" + SENTINEL, old_string=SENTINEL)])
    t.result("tu-edit", SENTINEL)
    t.assistant("r1", [text()])
    t.write(os.path.join(project_dir(projects, main), S6 + ".jsonl"))

    # Files carry the sample day as their mtime, so the script's mtime shortcut sees them as in range.
    when = 1796299200  # 2026-12-03T12:00:00Z
    for root, _, files in os.walk(projects):
        for f in files:
            path = os.path.join(root, f)
            if not os.path.islink(path):
                os.utime(path, (when, when))


S7 = "77777777-7777-4777-8777-777777777777"


def build_commit_first(projects, main):
    """One kit:do-issue run whose edits go through Bash, so its first commit starts implement; a Write outside
    the repo before it; the planner and the gate launched before the first reviewer."""
    pdir = project_dir(projects, main)
    sdir = os.path.join(pdir, S7, "subagents")
    os.makedirs(sdir)
    t = Lines(S7, main, minute=600)
    t.assistant("x1", [tool("tu-s7", "Skill", skill="kit:do-issue", args="#7")])  # plan
    t.assistant("x2", [tool("tu-plan", "Write", file_path="/private/tmp/scratchpad/" + SENTINEL)])  # plan: scratch
    t.assistant("x3", [text(), tool("tu-c7", "Bash", command="git -C %s commit -qm %s" % (main, SENTINEL))],
                split=True)  # implement, from its first line
    t.assistant("x4", [tool("tu-pm7", "Agent", subagent_type="kit:product-manager")])  # implement
    t.assistant("x5", [tool("tu-re7", "Agent", subagent_type="kit:release-engineer")])  # gate
    t.assistant("x6", [tool("tu-cr7", "Agent", subagent_type="kit:code-reviewer")])  # review
    t.assistant("x7", [text()])  # review
    t.write(os.path.join(pdir, S7 + ".jsonl"))
    sub(sdir, "pm7", meta("kit:product-manager", "tu-pm7"), 10)
    sub(sdir, "re7", meta("kit:release-engineer", "tu-re7"), 10)
    sub(sdir, "cr7", meta("kit:code-reviewer", "tu-cr7"), 10)
