#!/usr/bin/env python3
"""Check a repo's kit setup (the install, the roadmap and the spec flow), writing nothing.

  setup-check.py [--repo DIR] [--fast]

Prints a header, then one line per check, `<ID> <status> <evidence>`, where the status is
done, missing, drifted, skipped, unchecked, or judge (the session judges it from the rest).
Everything after the status is data, quoted from the repo or GitHub with control characters
escaped. The checks are described in skills/roadmap/references/setup-check.md,
scripts/spec-flow-check.md and skills/setup/SKILL.md.

--fast reads only files (no GitHub, no network) and prints only what isn't done.

Without --fast, when rig's ~/.claude/rig/machine-state.py is installed, it also runs that script's
read-only `ready` check on the repo and prints each item that isn't ok on a `machine` line, with
its fix. Those lines are about this machine, not the repo: they change no status or exit code.

Exit status: 0 nothing missing, drifted or unchecked; 1 something is; 2 a usage error or a
repo it can't read. Run it with python3 -I -B. It needs Python 3.9 or later and nothing outside
the standard library.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import stat
import subprocess
import sys

MAX_READ = 1 << 20
ACTIONS_APP = 15368          # GitHub Actions' app id, the expected source of a required check
ADMIN_ROLE = 5               # the repository admin role's id in a ruleset's bypass list
KIT = ("jbrecht", "kit")
WRITE = ("WRITE", "MAINTAIN", "ADMIN")
OPTOUT_FILE = ".claude/kit/skills/setup.md"
CODEOWNERS_AT = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")
WORKFLOW = ".github/workflows/spec.yml"
SWITCH = ".claude/kit/skills/do-issue.md"
SEVERITIES = ("severity: breaks", "severity: wrong", "severity: minor")
MACHINE = os.path.join(".claude", "rig", "machine-state.py")   # under HOME: rig's machine check, when installed
MACHINE_TIMEOUT = 60

# Every check: its ID, its group, and whether --fast runs it (file-only).
CHECKS = [
    ("KIT-SETTINGS", "install", True),
    ("KIT-RELEASE", "install", True),
    ("RM-LABELS", "roadmap", False),
    ("RM-MILESTONES", "roadmap", False),
    ("RM-PROJECT", "roadmap", False),
    ("RM-FIELDS", "roadmap", False),
    ("RM-VIEWS", "roadmap", False),
    ("RM-WORKFLOWS", "roadmap", False),
    ("RM-ISSUES", "roadmap", False),
    ("RM-CLAUDE", "roadmap", True),
    ("RM-PROSE", "roadmap", False),
    ("SF-CONFIG", "spec", True),
    ("SF-SPEC", "spec", True),
    ("SF-SWITCH", "spec", True),
    ("SF-TARGETS", "spec", True),
    ("SF-EXT", "spec", False),
    ("SF-LABEL", "spec", False),
    ("SF-KEY", "spec", False),
    ("SF-SECRET", "spec", False),
    ("SF-WORKFLOW", "spec", True),
    ("SF-CODEOWNERS", "spec", True),
    ("SF-PROTECT-SPEC", "spec", False),
    ("SF-PROTECT-UPTODATE", "spec", False),
    ("SF-PROTECT-HISTORY", "spec", False),
    ("SF-PROTECT-BYPASS", "spec", False),
    ("SF-PROTECT-CODEOWNER", "spec", False),
    ("SF-PROTECT-FIT", "spec", False),
    ("SF-DEPENDABOT", "spec", False),
    ("SF-GENERATED", "spec", False),
    ("SF-PROSE", "spec", False),
]
IDS = [c[0] for c in CHECKS]
GROUP = {c[0]: c[1] for c in CHECKS}
FAST = {c[0] for c in CHECKS if c[2]}
# The checks that guard the opt-out file itself: an opt-out naming one is never honored (#220). SF-PROTECT-BYPASS
# reads skipped only through the CI opt-outs (apply_optouts), when nothing requires Spec.
GUARDS = {"SF-CODEOWNERS", "SF-PROTECT-CODEOWNER", "SF-PROTECT-BYPASS", "SF-PROTECT-HISTORY"}
GROUPS = ("roadmap", "spec")
# Rules that need the Spec workflow: skipped only with it (apply_optouts).
CI_RULES = ("SF-PROTECT-SPEC", "SF-PROTECT-UPTODATE")

QUERY_REPO = """query SetupRepo($owner: String!, $name: String!, $projectOwner: String!, $projectNumber: Int!, $named: Boolean!) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    viewerPermission
    hasVulnerabilityAlertsEnabled
    defaultBranchRef {
      name
      target { oid }
      branchProtectionRule {
        requiresStatusChecks
        requiresStrictStatusChecks
        requiredStatusChecks { context app { databaseId } }
        isAdminEnforced
        allowsForcePushes
        allowsDeletions
        requiresApprovingReviews
        requiredApprovingReviewCount
        requiresCodeOwnerReviews
        requireLastPushApproval
        dismissesStaleReviews
        bypassPullRequestAllowances(first: 1) { totalCount }
        bypassForcePushAllowances(first: 1) { totalCount }
      }
    }
    collaborators(first: 100) { totalCount edges { permission node { login } } }
    labels(first: 100) { totalCount nodes { name } }
    milestones(first: 100, states: [OPEN, CLOSED], orderBy: {field: NUMBER, direction: ASC}) { totalCount nodes { number title state } }
    rulesets(first: 50, includeParents: true) {
      nodes {
        name
        enforcement
        target
        conditions { refName { include exclude } }
        source { __typename ... on Organization { viewerCanAdminister } }
        bypassActors(first: 50) { totalCount nodes { bypassMode repositoryRoleDatabaseId organizationAdmin } }
        rules(first: 50) {
          nodes {
            type
            parameters {
              ... on PullRequestParameters { requireCodeOwnerReview requireLastPushApproval requiredApprovingReviewCount dismissStaleReviewsOnPush }
              ... on RequiredStatusChecksParameters { strictRequiredStatusChecksPolicy requiredStatusChecks { context integrationId } }
            }
          }
        }
      }
    }
    projectsV2(first: 10) { nodes { ...P } }
    issues(states: OPEN, first: 100) { totalCount nodes { number projectItems(first: 20) { nodes { project { url } } } } }
    setupMd: object(expression: "HEAD:.claude/kit/skills/setup.md") { ...B }
    owners1: object(expression: "HEAD:.github/CODEOWNERS") { ...B }
    owners2: object(expression: "HEAD:CODEOWNERS") { ...B }
    owners3: object(expression: "HEAD:docs/CODEOWNERS") { ...B }
    specJson: object(expression: "HEAD:.spec.json") { ...B }
    workflow: object(expression: "HEAD:.github/workflows/spec.yml") { ...B }
    doIssue: object(expression: "HEAD:.claude/kit/skills/do-issue.md") { ...B }
    claudeMd: object(expression: "HEAD:CLAUDE.md") { ...B }
  }
  named: repositoryOwner(login: $projectOwner) @include(if: $named) {
    ... on ProjectV2Owner { projectV2(number: $projectNumber) { ...P } }
  }
}

fragment B on Blob { byteSize isTruncated text }

fragment P on ProjectV2 {
  url
  title
  closed
  fields(first: 30) { nodes { ... on ProjectV2SingleSelectField { name options { name } } } }
  views(first: 20) {
    nodes {
      name
      layout
      filter
      groupByFields(first: 1) { nodes { ... on ProjectV2FieldCommon { name } } }
      verticalGroupByFields(first: 1) { nodes { ... on ProjectV2FieldCommon { name } } }
    }
  }
  workflows(first: 20) { nodes { name enabled } }
}
"""

QUERY_KIT = """query SetupKit {
  repository(owner: "jbrecht", name: "kit") {
    viewerPermission
    catalog: object(expression: "main:.claude-plugin/marketplace.json") { ... on Blob { byteSize text } }
    refs(refPrefix: "refs/tags/", first: 30, orderBy: {field: TAG_COMMIT_DATE, direction: DESC}) {
      nodes { name target { oid ... on Tag { target { oid } } } }
    }
    deployKeys(first: 100) { nodes { title readOnly } }
  }
}
"""

# ---------------------------------------------------------------- output

ESCAPE = re.compile("[\ud800-\udfff\x00-\x1f\x7f-\x9f\xad\u061c\u180e\u200b-\u200f\u2028\u2029\u202a-\u202e\u2060-\u2069\ufeff\ufff9-\ufffb\U000e0000-\U000e007f]")


def clean(s, cap=160):
    """One line of data: control, zero-width, bidirectional and other invisible characters escaped, length capped."""
    s = ESCAPE.sub(lambda m: "<U+%04X>" % ord(m.group()), str(s))
    return s if len(s) <= cap else s[:cap] + "…"


def q(s, cap=120):
    """A JSON string, as the machine lines' fields are, so a quote in the text can't end the field early."""
    return json.dumps(clean(s, cap), ensure_ascii=False)


# ---------------------------------------------------------------- processes

def child_env():
    keep = ("PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "SHELL", "SYSTEMROOT",
            "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
            "GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN", "SSL_CERT_FILE", "SSL_CERT_DIR",
            "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy",
            "GIT_CEILING_DIRECTORIES")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(LC_ALL="C", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0",
               GH_NO_UPDATE_NOTIFIER="1", GH_PROMPT_DISABLED="1", GH_SPINNER_DISABLED="1",
               NO_COLOR="1", GH_PAGER="cat", PAGER="cat")
    return env


ENV = child_env()


def run(argv, cwd, timeout=30):
    try:
        return subprocess.run(argv, cwd=cwd, env=ENV, stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(argv, 127, b"", str(e).encode())


class Git:
    def __init__(self, top):
        self.top = top

    def __call__(self, *args):
        return run(["git", "--no-pager", "--no-replace-objects", "-c", "safe.bareRepository=explicit",
                    "-c", "core.fsmonitor=false", "-C", self.top] + list(args), cwd=self.top)

    def out(self, *args):
        r = self(*args)
        return r.stdout.decode("utf-8", "replace").strip() if r.returncode == 0 else None


class GH:
    """Read-only gh calls: GraphQL queries with fixed text, REST with -X GET. One try each."""

    def __init__(self):
        self.calls = 0
        self.stopped = None

    def _run(self, argv):
        if self.stopped:
            return None, self.stopped
        r = run(["gh"] + argv, cwd="/", timeout=60)
        if r.returncode == 127 and not r.stdout:
            self.stopped = "can't run gh: " + clean(r.stderr.decode("utf-8", "replace"), 80)
            return None, self.stopped
        self.calls += 1
        err = r.stderr.decode("utf-8", "replace").strip()
        if re.search(r"rate limit|abuse detection", err, re.I):
            self.stopped = "GitHub refused a call (%s); no further calls" % clean(err.splitlines()[0], 100)
            return None, self.stopped
        try:
            data = json.loads(r.stdout.decode("utf-8")) if r.stdout.strip() else None
        except ValueError:
            data = None
        if r.returncode != 0 and data is None:
            return None, clean(err.splitlines()[0] if err else "gh failed", 100)
        return data, (clean(err.splitlines()[0], 100) if r.returncode != 0 and err else None)

    def graphql(self, query, **variables):
        argv = ["api", "graphql", "-f", "query=" + query]
        for k, v in variables.items():
            if isinstance(v, bool):
                argv += ["-F", "%s=%s" % (k, "true" if v else "false")]
            elif isinstance(v, int):
                argv += ["-F", "%s=%d" % (k, v)]
            else:
                argv += ["-f", "%s=%s" % (k, v)]
        return self._run(argv)

    def get(self, path):
        data, err = self._run(["api", "-X", "GET", path])
        if isinstance(data, dict) and "message" in data and "status" in data and not err:
            err = clean(data.get("message"), 80)
        return data, err


# ---------------------------------------------------------------- files

def safe_rel(rel):
    """A path from the repo's own text that may be read: relative, plain, no `..`."""
    if not isinstance(rel, str) or not rel or rel.startswith(("/", "-")) or "\\" in rel:
        return False
    if any(ord(c) < 32 for c in rel):
        return False
    return all(p not in ("", ".", "..") for p in rel.rstrip("/").split("/"))


def lkind(top, rel):
    """What's at rel, never following a link: file, dir, link, other or None (nothing)."""
    p = top
    parts = rel.rstrip("/").split("/")
    for i, part in enumerate(parts):
        p = os.path.join(p, part)
        try:
            st = os.lstat(p)
        except OSError:
            return None
        if stat.S_ISLNK(st.st_mode):
            return "link"
        if i < len(parts) - 1 and not stat.S_ISDIR(st.st_mode):
            return None
    if stat.S_ISREG(st.st_mode):
        return "file"
    return "dir" if stat.S_ISDIR(st.st_mode) else "other"


def read_bytes(top, rel):
    """(bytes, None) for a regular file of at most 1 MB reached without links, or (None, reason)."""
    if not safe_rel(rel):
        return None, "not a plain path inside the repo"
    k = lkind(top, rel)
    if k is None:
        return None, "absent"
    if k == "link":
        return None, "a symbolic link (not followed)"
    if k != "file":
        return None, "not a regular file"
    p = os.path.join(top, rel)
    try:
        fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError as e:
        return None, "can't open (%s)" % e.strerror
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None, "not a regular file"
        chunks, n = [], 0
        while n <= MAX_READ:
            b = os.read(fd, 65536)
            if not b:
                break
            chunks.append(b)
            n += len(b)
    finally:
        os.close(fd)
    if n > MAX_READ:
        return None, "over 1 MB"
    return b"".join(chunks), None


def read_text(top, rel):
    data, why = read_bytes(top, rel)
    if data is None:
        return None, why
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "not UTF-8"


def lines_of(text):
    """Lines as git and GitHub break them: on \\n only, a trailing \\r dropped (splitlines also breaks
    on \\v, \\f, \\x1c-\\x1e, \\x85 and U+2028/9, which would make headings GitHub doesn't show)."""
    return [ln[:-1] if ln.endswith("\r") else ln for ln in text.split("\n")]


def section(text, heading):
    """The lines under `## <heading>`, up to the next `## ` heading, or None."""
    lines, out, on = lines_of(text), [], False
    for ln in lines:
        if re.match(r"^##\s", ln):
            if on:
                break
            on = ln[2:].strip() == heading
            continue
        if on:
            out.append(ln)
    return out if on or out else None


def bullet(lines, label):
    """The text of the `- **<label>...` bullet, its wrapped lines joined."""
    out, on = [], False
    for ln in lines:
        if re.match(r"^\s*-\s", ln):
            if on:
                break
            on = re.match(r"^\s*-\s+\*\*" + re.escape(label), ln) is not None
        elif not ln.strip() and on:
            break
        if on:
            out.append(ln.strip())
    return " ".join(out)[:BULLET_CAP] if out else None


FAST_TAG = "; unverified, local base"
BULLET_CAP = 4000   # a bullet's text is matched by regexes; a longer one is cut, not scanned


# ---------------------------------------------------------------- CODEOWNERS

def owners_rules(text):
    """GitHub's CODEOWNERS lines as (matcher, what it matches, owners); invalid lines are skipped, as GitHub
    does. A pattern ending in a wildcard matches files only (GitHub's `docs/*` owns docs' own files,
    not its subfolders'); one ending in `/` matches folders; any other matches either."""
    rules = []
    for raw in lines_of(text):
        ln = raw.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = re.split(r"(?<!\\)\s+", ln)
        pat, owners = parts[0], []
        for o in parts[1:]:
            if o.startswith("#"):
                break
            owners.append(o)
        if pat.startswith("!") or "[" in pat or pat == "/":
            continue
        rx = owners_glob(pat)
        if rx:
            last = pat.rstrip("/").rsplit("/", 1)[-1]
            files_only = not pat.endswith("/") and last != "**" and any(c in last for c in "*?")
            rules.append((rx, "dir" if pat.endswith("/") else "file" if files_only else "any", owners))
    return rules


def owners_glob(pat):
    """A matcher for one CODEOWNERS pattern (GitHub's gitignore-like rules), or None."""
    dir_only = pat.endswith("/")
    core = pat.rstrip("/") if dir_only else pat
    anchored = "/" in core
    core = core.lstrip("/")
    if not core:
        return None
    toks, i = ([] if anchored else ["ANYDIR"]), 0
    while i < len(core):
        if core.startswith("**/", i):
            toks.append("ANYDIR")
            i += 3
        elif core.startswith("/**", i) and i + 3 == len(core):
            toks += [("L", "/"), "ANY"]
            i += 3
        elif core.startswith("**", i):
            toks.append("ANY")
            i += 2
        elif core[i] == "*":
            toks.append("STAR")
            i += 1
        elif core[i] == "?":
            toks.append("ONE")
            i += 1
        elif core[i] == "\\" and i + 1 < len(core):
            toks.append(("L", core[i + 1]))
            i += 2
        else:
            toks.append(("L", core[i]))
            i += 1
    return Glob(toks)


class Glob:
    """Glob tokens matched by dynamic programming, in time linear in pattern x path: a regex with many
    wildcards backtracks exponentially, and a CODEOWNERS line comes from the repo.
    ANY is .*, STAR [^/]*, ONE [^/], ANYDIR (?:.*/)?, ("L", c) the character c."""

    def __init__(self, toks):
        self.toks = toks

    def match(self, s):
        n = len(s)
        nxt = [False] * n + [True]          # the empty pattern matches only at the end
        for t in reversed(self.toks):
            cur = [False] * (n + 1)
            if t == "ANY" or t == "STAR":
                for j in range(n, -1, -1):
                    cur[j] = nxt[j] or (j < n and (t == "ANY" or s[j] != "/") and cur[j + 1])
            elif t == "ANYDIR":
                later = False                   # some '/' at or after j ends a prefix that nxt accepts
                for j in range(n, -1, -1):
                    if j < n and s[j] == "/" and nxt[j + 1]:
                        later = True
                    cur[j] = nxt[j] or later
            elif t == "ONE":
                for j in range(n):
                    cur[j] = s[j] != "/" and nxt[j + 1]
            else:
                for j in range(n):
                    cur[j] = s[j] == t[1] and nxt[j + 1]
            nxt = cur
        return nxt[0]


def owners_of(rules, path):
    """The owners GitHub gives a file: the last matching line wins. None when no line matches."""
    parents = []
    parts = path.split("/")
    for i in range(1, len(parts)):
        parents.append("/".join(parts[:i]))
    found = None
    for rx, kind, owners in rules:
        cands = parents if kind == "dir" else [path] if kind == "file" else [path] + parents
        if any(rx.match(c) for c in cands):
            found = owners
    return found


def probes(path):
    """Files that stand for a CODEOWNERS path from spec-flow's list."""
    p = path.lstrip("/")
    if p.endswith("/"):
        return [p + "kit-setup-probe.yml", p + "a/kit-setup-probe.yml"]
    return [p]


# ---------------------------------------------------------------- the workflow

def fenced_block(text, first_line):
    lines, block, on = lines_of(text), [], False
    for ln in lines:
        if not on:
            if re.match(r"^```", ln):
                on = True
                block = []
            continue
        if re.match(r"^```\s*$", ln):
            if block and block[0].strip() == first_line:
                return block
            on = False
            continue
        block.append(ln)
    return None


def norm_workflow(lines, default_branch, cite):
    out = []
    for ln in lines:
        s = re.sub(r"(^|\s)#.*$", "", ln).rstrip()
        if not s.strip():
            continue
        s = re.sub(r"^(\s*)- name: .*$", r"\1- name: <step>", s)
        s = re.sub(r"actions/checkout@[0-9a-f]{40}$", "actions/checkout@<pinned>", s)
        out.append(s)
    return out


def expected_workflow(block, default_branch, cite):
    lines = norm_workflow(block, default_branch, cite)
    lines = [re.sub(r"^(\s*branches: )\[main\]$", r"\1[%s]" % default_branch, ln) for ln in lines]
    if not cite:
        lines = [ln for ln in lines if '"$spec" refs ' not in ln]
    return lines


# ---------------------------------------------------------------- the check

class Check:
    def __init__(self, top, fast, script_dir):
        self.top, self.fast, self.script_dir = top, fast, script_dir
        self.git = Git(top)
        self.gh = GH()
        self.res = {}          # ID -> (status, evidence)
        self.notes = []
        self.warnings = []
        self.differs = []
        self.repo = self.kit = None
        self.repo_err = self.kit_err = None
        self.named = None
        self.secrets = None
        self.labels_partial = False
        self.installed = None
        self.personal = False

    def set(self, cid, status, evidence=""):
        self.res[cid] = (status, evidence)

    # --- repo basics

    def basics(self):
        url = self.git.out("config", "--get", "remote.origin.url") or ""
        m = re.match(r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                     r"([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9_.-]{1,100}?)(?:\.git)?/?$", url)
        self.owner = self.name = None
        if m and m.group(2) not in (".", ".."):
            self.owner, self.name = m.group(1), m.group(2)
        self.origin_why = None if self.owner else (
            "origin isn't a github.com remote" if url else "no origin remote")
        self.fmt = self.git.out("rev-parse", "--show-object-format") or "sha1"
        if self.fmt not in ("sha1", "sha256"):
            self.fmt = "sha1"
        head = self.git.out("symbolic-ref", "--short", "refs/remotes/origin/HEAD") or ""
        name = head[len("origin/"):] if head.startswith("origin/") else ""
        if not self.branch_ok(name):
            name = "main" if self.git.out("rev-parse", "--verify", "--quiet", "refs/remotes/origin/main") else ""
        self.base_name = name or None
        self.base_oid = self.git.out("rev-parse", "--verify", "--quiet",
                                     "refs/remotes/origin/%s^{commit}" % name) if name else None
        self.head = self.git.out("rev-parse", "--verify", "--quiet", "HEAD^{commit}")

    @staticmethod
    def branch_ok(name):
        return bool(name) and re.match(r"^[A-Za-z0-9._/@+-]+$", name) is not None and \
            not name.startswith(("-", "+")) and ".." not in name

    def base_blob(self, rel, ref=None):
        """(text, None) from the local base's tree, or (None, reason)."""
        oid = ref or self.base_oid
        if not oid:
            return None, "no local base"
        r = self.git("ls-tree", "-z", "--full-tree", oid, "--", rel)
        entry = r.stdout.decode("utf-8", "replace").split("\0")[0] if r.returncode == 0 else ""
        m = re.match(r"^(\d+) (\w+) ([0-9a-f]+)\t", entry)
        if not m:
            return None, "absent"
        if m.group(2) != "blob" or m.group(1) not in ("100644", "100755"):
            return None, "not a regular file"
        size = self.git.out("cat-file", "-s", m.group(3))
        if not size or not size.isdigit() or int(size) > MAX_READ:
            return None, "over 1 MB"
        b = self.git("cat-file", "blob", m.group(3))
        if b.returncode != 0:
            return None, "can't read"
        try:
            return b.stdout.decode("utf-8"), None
        except UnicodeDecodeError:
            return None, "not UTF-8"

    def wt(self, rel):
        """A file in the checkout, noting when it differs from the local base."""
        data, why = read_bytes(self.top, rel)
        if self.base_oid:
            r = self.git("ls-tree", "-z", "--full-tree", self.base_oid, "--", rel)
            entry = r.stdout.decode("utf-8", "replace").split("\0")[0] if r.returncode == 0 else ""
            m = re.match(r"^\d+ \w+ ([0-9a-f]+)\t", entry)
            if data is not None:
                h = hashlib.new(self.fmt, b"blob %d\0" % len(data) + data).hexdigest()
                if not m or m.group(1) != h:
                    self.differs.append(rel)
            elif m:
                self.differs.append(rel)
        if data is None:
            return None, why
        try:
            return data.decode("utf-8"), None
        except UnicodeDecodeError:
            return None, "not UTF-8"

    # --- GitHub

    def fetch(self):
        if self.fast or not self.owner:
            return
        claude, _ = read_text(self.top, "CLAUDE.md")
        if claude:
            sec = section(claude, "Roadmap") or []
            m = re.search(r"https://github\.com/(?:orgs|users)/([A-Za-z0-9-]{1,39})/projects/(\d{1,9})(?![\w/])",
                          "\n".join(sec))
            if m:
                self.named = (m.group(1), int(m.group(2)), m.group(0))
        self.repo, self.repo_err = self.gh.graphql(
            QUERY_REPO, owner=self.owner, name=self.name,
            projectOwner=self.named[0] if self.named else "x",
            projectNumber=self.named[1] if self.named else 0, named=bool(self.named))
        self.kit, self.kit_err = self.gh.graphql(QUERY_KIT)

    def align_base(self):
        """The full check reads the base GitHub names, not a stale origin/HEAD."""
        gh = self.rq("repository", "defaultBranchRef", "name")
        if self.fast or not isinstance(gh, str) or not self.branch_ok(gh) or gh == self.base_name:
            return
        oid = self.git.out("rev-parse", "--verify", "--quiet", "refs/remotes/origin/%s^{commit}" % gh)
        if oid:
            if self.base_name:
                self.warnings.append("origin/HEAD names %s, but GitHub's default branch is %s, which this check "
                                     "reads; run git remote set-head origin --auto" % (q(self.base_name, 40), q(gh, 40)))
            self.base_name, self.base_oid = gh, oid
        else:
            self.warnings.append("GitHub's default branch %s isn't fetched here; file checks read %s" % (
                q(gh, 40), "origin/" + q(self.base_name, 40) if self.base_name else "no local base"))

    def rq(self, *path):
        """A value from the SetupRepo response, or None."""
        d = (self.repo or {}).get("data") or {}
        for p in path:
            if not isinstance(d, dict):
                return None
            d = d.get(p)
        return d

    def gql_error(self, resp, err, *path):
        """Why a field is missing from a response: its own error, the call's, or None."""
        for e in (resp or {}).get("errors") or []:
            ep = e.get("path") or []
            if list(ep[:len(path)]) == list(path):
                return clean(e.get("type") or e.get("message") or "error", 60)
        if resp is None or not (resp or {}).get("data"):
            return err or "no response"
        return None

    def field_error(self, *path):
        """The error GitHub returned for this field itself (not for an entry inside it), if any."""
        for e in (self.repo or {}).get("errors") or []:
            if list(e.get("path") or []) == list(path):
                return clean(e.get("type") or e.get("message") or "error", 60)
        return None

    def nested_errors(self, *path):
        """Error paths inside this field (longer than it): an entry GitHub couldn't return."""
        return [list(e.get("path") or []) for e in (self.repo or {}).get("errors") or []
                if len(e.get("path") or []) > len(path) and list(e["path"][:len(path)]) == list(path)]

    def repo_why(self, *path):
        return self.gql_error(self.repo, self.repo_err, "repository", *path) or "not returned"

    # --- install

    def check_install(self):
        self.personal = False
        text, why = self.wt(".claude/settings.json")
        s = self.settings(text)
        local, _ = read_text(self.top, ".claude/settings.local.json")
        ls = self.settings(local)
        lsrc = self.source(ls) if isinstance(ls, dict) else None
        if not (isinstance(s, dict) and self.enabled(s)) and isinstance(ls, dict) and self.enabled(ls):
            # README › Just for you: the repo doesn't use kit; one person runs it from an ignored local file.
            ignored = self.git("check-ignore", "-q", "--", ".claude/settings.local.json").returncode == 0
            tracked = self.git.out("ls-files", "--", ".claude/settings.local.json")
            self.personal = not tracked and ignored
            if tracked or not ignored:
                self.set("KIT-SETTINGS", "drifted", ".claude/settings.local.json enables kit but %s: it's meant to "
                         "stay yours" % ("is tracked" if tracked else "isn't ignored by git"))
            else:
                self.set_source(lsrc, None, "kit@jbrecht enabled just for you, in the ignored "
                                ".claude/settings.local.json; the repo doesn't use kit")
            return self.check_entry()
        if text is None:
            self.set("KIT-SETTINGS", "missing", ".claude/settings.json: " + why)
        elif not isinstance(s, dict):
            self.set("KIT-SETTINGS", "drifted", ".claude/settings.json isn't a JSON object")
        elif not self.enabled(s):
            self.set("KIT-SETTINGS", "missing", 'enabledPlugins has no "kit@jbrecht": true')
        elif not self.git.out("ls-files", "--", ".claude/settings.json"):
            self.set("KIT-SETTINGS", "missing", ".claude/settings.json isn't tracked by git")
        else:
            self.set_source(self.source(s), lsrc, "kit@jbrecht enabled; marketplace github jbrecht/kit")
        return self.check_entry()

    @staticmethod
    def settings(text):
        try:
            return json.loads(text) if text else None
        except ValueError:
            return None

    @staticmethod
    def enabled(s):
        return isinstance(s.get("enabledPlugins"), dict) and s["enabledPlugins"].get("kit@jbrecht") is True

    @staticmethod
    def source(s):
        m = s.get("extraKnownMarketplaces")
        j = m.get("jbrecht") if isinstance(m, dict) else None
        return j.get("source") if isinstance(j, dict) else None

    def set_source(self, src, other, done):
        if not isinstance(src, dict):
            self.set("KIT-SETTINGS", "missing", "no jbrecht marketplace in extraKnownMarketplaces")
        elif src.get("source") != "github" or src.get("repo") != "jbrecht/kit":
            self.set("KIT-SETTINGS", "drifted", "the jbrecht marketplace's source isn't github jbrecht/kit")
        elif "ref" in src or (isinstance(other, dict) and "ref" in other):
            self.set("KIT-SETTINGS", "drifted", "a ref pins the jbrecht marketplace (README › Which kit you run)")
        else:
            self.set("KIT-SETTINGS", "done", done)

    def running_installed(self):
        here = os.path.realpath(os.path.dirname(self.script_dir))
        inst = (self.installed or {}).get("installPath")
        return isinstance(inst, str) and bool(inst) and here == os.path.realpath(inst)

    def check_entry(self):
        cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
        path = os.path.join(cfg, "plugins", "installed_plugins.json")
        entry = None
        try:
            with open(path, "rb") as f:
                data = json.loads(f.read(MAX_READ + 1).decode("utf-8"))
            common = self.git.out("rev-parse", "--path-format=absolute", "--git-common-dir") or ""
            main = os.path.dirname(common) if os.path.basename(common) == ".git" else self.top
            wanted = {os.path.realpath(self.top), os.path.realpath(main)}
            for e in (data.get("plugins") or {}).get("kit@jbrecht") or []:
                if isinstance(e, dict) and e.get("scope") in ("project", "local") and \
                        os.path.realpath(str(e.get("projectPath") or "")) in wanted:
                    if entry is None or os.path.realpath(e.get("projectPath")) == os.path.realpath(self.top):
                        entry = e
        except (OSError, ValueError, AttributeError):
            entry = None
        self.installed = entry
        sha = str((entry or {}).get("gitCommitSha") or "")
        if not re.match(r"^[0-9a-f]{40,64}$", sha):
            self.set("KIT-RELEASE", "missing", "no project- or local-scope kit install for this repo in installed_plugins.json")
            return
        if self.fast:
            self.set("KIT-RELEASE", "done", "installed %s (release not compared in --fast)" % sha[:7])
            return
        tag, tag_oid, why = self.catalog()
        if not tag:
            self.set("KIT-RELEASE", "unchecked", "installed %s; catalog: %s" % (sha[:7], why))
        elif not tag_oid:
            self.set("KIT-RELEASE", "unchecked", "installed %s; catalog names %s, %s" % (sha[:7], tag, why))
        elif tag_oid == sha:
            self.set("KIT-RELEASE", "done", "installed %s = %s, the release the catalog names" % (sha[:7], tag))
        else:
            self.set("KIT-RELEASE", "drifted", "installed %s; the catalog names %s (%s)" % (sha[:7], tag, tag_oid[:7]))

    def catalog(self):
        if self.kit_err and not self.kit:
            return None, None, self.kit_err
        repo = ((self.kit or {}).get("data") or {}).get("repository")
        if not repo:
            return None, None, "jbrecht/kit not readable"
        cat = (repo.get("catalog") or {}).get("text")
        try:
            plugins = [p for p in json.loads(cat).get("plugins", []) if p.get("name") == "kit"]
            tag = plugins[0]["source"]["ref"] if len(plugins) == 1 else None
        except (TypeError, ValueError, KeyError, AttributeError, IndexError):
            tag = None
        if not isinstance(tag, str) or not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
            return None, None, "the catalog's kit ref isn't a release tag"
        for n in ((repo.get("refs") or {}).get("nodes") or []):
            if n.get("name") == tag:
                t = n.get("target") or {}
                oid = (t.get("target") or {}).get("oid") or t.get("oid")
                return tag, oid, None
        return tag, None, "not among kit's newest tags"

    # --- roadmap

    def check_roadmap(self):
        claude, why = self.wt("CLAUDE.md")
        sec = section(claude, "Roadmap") if claude else None
        self.roadmap_section = sec
        if sec is None:
            self.set("RM-CLAUDE", "missing", "CLAUDE.md has no ## Roadmap section" if claude else "CLAUDE.md: " + why)
        if self.fast:
            if sec is not None:
                self.set("RM-CLAUDE", "done", "CLAUDE.md has a ## Roadmap section")
            return
        if not self.owner:
            for cid in IDS:
                if GROUP[cid] == "roadmap" and cid not in self.res and cid != "RM-PROSE":
                    self.set(cid, "unchecked", self.origin_why)
            self.set("RM-PROSE", "judge", "read CLAUDE.md's Roadmap section against what exists")
            return
        repo = self.rq("repository")
        if not repo:
            why = self.repo_why()
            for cid in IDS:
                if GROUP[cid] == "roadmap" and cid not in self.res and cid != "RM-PROSE":
                    self.set(cid, "unchecked", why)
            self.set("RM-PROSE", "judge", "read CLAUDE.md's Roadmap section against what exists")
            return
        labels = self.labels()
        if labels is None:
            self.set("RM-LABELS", "unchecked", self.repo_why("labels"))
        else:
            want = ["bug", "enhancement"] + list(SEVERITIES)
            gone = [x for x in want if x not in labels]
            if not gone:
                self.set("RM-LABELS", "done", "bug, enhancement and the three severity labels exist")
            elif self.labels_partial:
                self.set("RM-LABELS", "unchecked", "over 100 labels; not found in the first 100: " + ", ".join(gone))
            else:
                self.set("RM-LABELS", "missing", "absent: " + ", ".join(q(x) for x in gone))
        ms = (repo.get("milestones") or {}).get("nodes")
        if ms is None:
            self.set("RM-MILESTONES", "unchecked", self.repo_why("milestones"))
        elif ms:
            self.set("RM-MILESTONES", "done", "%d milestones" % len(ms))
        else:
            self.set("RM-MILESTONES", "missing", "no milestones")
        proj = self.project()
        self.check_claude(sec, proj, labels, ms)
        if proj is None:
            unread = self.res.get("RM-PROJECT", ("",))[0] == "unchecked"
            for cid in ("RM-FIELDS", "RM-VIEWS", "RM-WORKFLOWS", "RM-ISSUES"):
                self.set(cid, *(("unchecked", self.res["RM-PROJECT"][1]) if unread else ("missing", "no Project")))
        else:
            self.check_project(proj, repo)
        self.set("RM-PROSE", "judge", "read CLAUDE.md's Roadmap section against the statuses above")

    def labels(self):
        node = self.rq("repository", "labels")
        if not isinstance(node, dict):
            return None
        names = {n.get("name") for n in node.get("nodes") or []}
        self.labels_partial = (node.get("totalCount") or 0) > len(names)
        return names

    def project(self):
        """The roadmap's Project: the one CLAUDE.md names, else a linked one titled '… Roadmap'."""
        node = self.rq("repository", "projectsV2")
        if node is None or self.field_error("repository", "projectsV2"):
            self.set("RM-PROJECT", "unchecked", "can't list the repo's Projects (%s)" % self.repo_why("projectsV2"))
            return None
        linked = [p for p in node.get("nodes") or [] if p]
        found = self._project(linked)
        partial = self.nested_errors("repository", "projectsV2") or any(p is None for p in node.get("nodes") or [])
        if partial and self.res.get("RM-PROJECT", ("",))[0] == "missing":
            self.set("RM-PROJECT", "unchecked", "GitHub returned an error for some of the repo's Projects, so the "
                     "roadmap's may be among them")
            return None
        if found is not None and found.get("closed") and self.res.get("RM-PROJECT", ("",))[0] == "done":
            self.set("RM-PROJECT", "drifted", "%s is closed: reopen it" % q(found.get("url")))
        return found

    def _project(self, linked):
        if self.named:
            url = self.named[2]
            for p in linked:
                if p.get("url") == url:
                    self.set("RM-PROJECT", "done", "%s, linked to the repo" % q(url))
                    return p
            p = ((self.rq("named") or {}).get("projectV2"))
            if p:
                self.set("RM-PROJECT", "drifted", "%s isn't linked to the repo" % q(url))
                return p
            self.set("RM-PROJECT", "missing", "CLAUDE.md names %s, which can't be read" % q(url))
            return None
        roadmaps = [p for p in linked if str(p.get("title") or "").endswith("Roadmap")]
        if roadmaps:
            self.set("RM-PROJECT", "done", "linked: %s" % q(roadmaps[0].get("url")))
            return roadmaps[0]
        self.set("RM-PROJECT", "missing", "no linked Project titled \"… Roadmap\"")
        return None

    def check_project(self, proj, repo):
        fields = {f.get("name"): [o.get("name") for o in f.get("options") or []]
                  for f in (proj.get("fields") or {}).get("nodes") or [] if f and f.get("name")}
        want = {"Priority": ["Now", "Next", "Later"], "Status": ["Todo", "In Progress", "Done"]}
        gone = [k for k in want if k not in fields]
        off = [k for k in want if k in fields and fields[k] != want[k]]
        if gone:
            self.set("RM-FIELDS", "missing", "no single-select field " + ", ".join(gone))
        elif off:
            self.set("RM-FIELDS", "drifted", "; ".join("%s options are %s" % (k, ", ".join(q(o, 30) for o in fields[k]))
                                                       for k in off))
        else:
            self.set("RM-FIELDS", "done", "Priority Now/Next/Later, Status Todo/In Progress/Done")
        views = {v.get("name"): v for v in (proj.get("views") or {}).get("nodes") or [] if v}

        def group(v, key):
            nodes = ((v.get(key) or {}).get("nodes") or [])
            return (nodes[0] or {}).get("name") if nodes else None

        def filt(v):
            return set((v.get("filter") or "").split())

        spec = {
            "Plan": lambda v: v.get("layout") == "BOARD_LAYOUT" and group(v, "verticalGroupByFields") == "Priority"
            and "-status:Done" in filt(v),
            "Working": lambda v: v.get("layout") == "BOARD_LAYOUT" and group(v, "verticalGroupByFields") == "Status",
            "Goals": lambda v: v.get("layout") == "TABLE_LAYOUT" and group(v, "groupByFields") == "Milestone",
            "Bugs": lambda v: v.get("layout") == "TABLE_LAYOUT" and {"label:bug", "-status:Done"} <= filt(v),
        }
        gone = [n for n in spec if n not in views]
        off = [n for n in spec if n in views and not spec[n](views[n])]
        if gone:
            self.set("RM-VIEWS", "missing", "no view " + ", ".join(gone))
        elif off:
            self.set("RM-VIEWS", "drifted", "; ".join("%s is %s, grouped by %s, filter %s" % (
                n, q(views[n].get("layout") or "", 20),
                q(group(views[n], "verticalGroupByFields") or group(views[n], "groupByFields") or "nothing", 40),
                q(views[n].get("filter") or "", 60)) for n in off))
        else:
            self.set("RM-VIEWS", "done", "Plan, Working, Goals and Bugs as setup.md's table says")
        flows = {w.get("name"): w.get("enabled") for w in (proj.get("workflows") or {}).get("nodes") or [] if w}
        off = [n for n in ("Auto-archive items", "Auto-add to project") if flows.get(n) is not True]
        if off:
            self.set("RM-WORKFLOWS", "missing", "not on: " + ", ".join(off))
        else:
            self.set("RM-WORKFLOWS", "done", "Auto-archive items and Auto-add to project on (Auto-add's filter "
                     "can't be read through the API)")
        issues = repo.get("issues") or {}
        off = []
        for n in issues.get("nodes") or []:
            urls = {((i or {}).get("project") or {}).get("url") for i in ((n.get("projectItems") or {}).get("nodes") or [])}
            if proj.get("url") not in urls:
                off.append("#%d" % n.get("number"))
        more = (issues.get("totalCount") or 0) > len(issues.get("nodes") or [])
        if off:
            self.set("RM-ISSUES", "drifted", "%d open issues not on the board: %s%s" % (
                len(off), ", ".join(off[:20]), " …" if len(off) > 20 else ""))
        else:
            self.set("RM-ISSUES", "done", "every open issue is on the board%s" % (" (first 100 checked)" if more else ""))

    def check_claude(self, sec, proj, labels, ms):
        if sec is None:
            return
        text = "\n".join(sec)
        problems = []
        if self.named is None:
            problems.append("names no Project URL")
        elif proj is not None and proj.get("url") != self.named[2]:
            problems.append("names %s, not the linked %s" % (q(self.named[2]), q(proj.get("url"))))
        chain = bullet(sec, "Milestones")
        chain = chain.replace("**", "") if chain else chain
        if not chain:
            problems.append("no **Milestones** line")
        elif ms is not None:
            m = re.search(r":\s*(.*?)(?:\.\s|\.$)", chain)
            names = [x.strip() for x in (m.group(1) if m else "").split("→") if x.strip()]
            titles = [x.get("title") for x in ms]
            open_titles = [x.get("title") for x in ms if x.get("state") == "OPEN"]
            pos = [titles.index(n) if n in titles else -1 for n in names]
            unknown = [n for n, p in zip(names, pos) if p < 0]
            if unknown:
                problems.append("milestones that don't exist: " + ", ".join(q(n, 40) for n in unknown))
            elif pos != sorted(pos):
                problems.append("milestones out of order: " + " → ".join(q(n, 40) for n in names))
            unlisted = [t for t in open_titles if t not in names]
            if unlisted:
                problems.append("open milestones not listed: " + ", ".join(q(t, 40) for t in unlisted))
        lab = bullet(sec, "Labels")
        if lab and labels is not None:
            lab = re.sub(r"\(`severity:[^)]*\)", "", lab)
            named = [x for x in re.findall(r"`([^`]+)`", lab)]
            gone = [x for x in named if x not in labels and not x.startswith("<")]
            if gone and not self.labels_partial:
                problems.append("labels that don't exist: " + ", ".join(q(x, 30) for x in gone))
        if not re.search(r"\*\*Owner:\*\*", text):
            problems.append("no **Owner:** line")
        if problems:
            self.set("RM-CLAUDE", "drifted", "CLAUDE.md's Roadmap section: " + "; ".join(problems))
        else:
            self.set("RM-CLAUDE", "done", "names the Project, the milestones in order, labels that exist and the owner")

    # --- spec flow

    def check_spec(self):
        spec_json, sj_why = self.wt(".spec.json")
        switch_text, sw_why = self.wt(SWITCH)
        workflow_text, wf_why = self.wt(WORKFLOW)
        sw = section(switch_text, "Spec") if switch_text else None
        if workflow_text is not None and not is_spec_workflow(workflow_text):
            workflow_text, wf_why = None, "another workflow (its name isn't Spec)"
        self.flow_local = {".spec.json": spec_json is not None or sj_why != "absent",
                           WORKFLOW: workflow_text is not None or wf_why not in ("absent", "another workflow (its name isn't Spec)"),
                           "## Spec": sw is not None}
        # SF-SWITCH
        lines = {}
        if sw is not None:
            for ln in sw:
                m = re.match(r"^\s*-\s+(Config|Target|Background only|Guideline):\s*(.*?)\s*$", ln)
                if m:
                    lines[m.group(1)] = m.group(2)
            gone = [k for k in ("Target", "Background only", "Guideline") if not lines.get(k)]
            if gone:
                self.set("SF-SWITCH", "drifted", "## Spec lacks " + ", ".join(k + ":" for k in gone))
            else:
                self.set("SF-SWITCH", "done", "## Spec in %s with Target, Background only and Guideline" % SWITCH)
        else:
            self.set("SF-SWITCH", "missing", "no ## Spec heading in %s" % SWITCH if switch_text
                     else "%s: %s" % (SWITCH, sw_why))
        self.check_targets(sw, lines)
        # SF-CONFIG and SF-SPEC
        cfg = None
        config_line = lines.get("Config")
        if spec_json is None:
            self.set("SF-CONFIG", "missing", ".spec.json: " + sj_why)
        else:
            try:
                cfg = json.loads(spec_json)
            except ValueError as e:
                cfg = None
                self.set("SF-CONFIG", "drifted", ".spec.json isn't JSON (%s)" % clean(e, 60))
            if cfg is not None and not isinstance(cfg, dict):
                cfg = None
                self.set("SF-CONFIG", "drifted", ".spec.json isn't a JSON object")
        if config_line and config_line.strip("`") != ".spec.json":
            self.set("SF-CONFIG", "drifted", "Config: names %s; CI needs .spec.json at the repo's top" % q(config_line, 60))
        self.cfg = cfg
        if cfg is not None:
            self.lint(cfg)
        elif "SF-SPEC" not in self.res:
            self.set("SF-SPEC", "missing", "no config")
        # SF-EXT
        if not self.fast:
            ext, _ = read_text(self.top, ".claude/kit/skills/spec-audit.md")
            if ext and section(ext, "Code map") is not None:
                self.set("SF-EXT", "done", "spec-audit.md has ## Code map")
            else:
                self.set("SF-EXT", "skipped", "optional (spec-flow step 4): no ## Code map in .claude/kit/skills/spec-audit.md")
        # SF-WORKFLOW
        self.check_workflow(workflow_text, wf_why, cfg)
        # SF-CODEOWNERS
        self.check_codeowners()
        if self.fast:
            return
        self.check_github_spec(cfg, workflow_text)
        self.set("SF-PROSE", "judge", "read what CLAUDE.md says about the spec flow against the statuses above")

    def check_targets(self, sw, lines):
        if sw is None:
            self.set("SF-TARGETS", "missing", "no ## Spec heading")
            return
        problems = []
        target = lines.get("Target") or ""
        m = re.search(r"`([^`]+)`", target)
        t = m.group(1) if m else target.strip()
        k = lkind(self.top, t) if safe_rel(t) else "bad"
        if k == "bad":
            problems.append("Target %s isn't a plain path inside the repo" % q(t, 60))
        elif k is None:
            problems.append("Target %s doesn't exist" % q(t, 60))
        elif k in ("link", "other"):
            problems.append("Target %s is a link or not a file or folder" % q(t, 60))
        g = lines.get("Guideline") or ""
        m = re.match(r"^(\S+)\s+in\s+`([^`]+)`,?\s*[\"“](.+?)[\"”]", g)
        if not m:
            problems.append("Guideline isn't `<ID> in `<file>`, \"<title>\"`: %s" % q(g, 80))
        else:
            gid, gfile, title = m.groups()
            text, why = read_text(self.top, gfile)
            if text is None:
                problems.append("Guideline file %s: %s" % (q(gfile, 60), why))
            else:
                rx = re.compile(r"(?<![\w-])" + re.escape(gid) + r"(?![\w-])")
                if not any(rx.search(ln) and title in ln for ln in lines_of(text)):
                    problems.append("no line in %s has %s and %s" % (q(gfile, 60), q(gid, 20), q(title, 60)))
        if problems:
            self.set("SF-TARGETS", "drifted", "; ".join(problems))
        else:
            self.set("SF-TARGETS", "done", "Target %s exists; %s has %s" % (q(t, 60), q(m.group(2), 60), q(m.group(1), 20)))

    def lint(self, cfg):
        spec_dir = cfg.get("spec")
        if not (isinstance(spec_dir, str) and safe_rel(spec_dir)):
            self.set("SF-SPEC", "drifted", "the config's spec folder isn't a plain path inside the repo")
            return
        r = run([sys.executable, "-I", "-B", os.path.join(self.script_dir, "spec.py"), "--config", ".spec.json", "lint"],
                cwd=self.top, timeout=60)
        out = r.stdout.decode("utf-8", "replace").splitlines()
        err = r.stderr.decode("utf-8", "replace").strip()
        if r.returncode == 2 or r.returncode == 127:
            msg = err.splitlines()[0] if err else "config error"
            self.set("SF-CONFIG", "drifted", q(msg if msg.startswith("spec.py") else "spec.py: " + msg, 120))
            self.set("SF-SPEC", "unchecked", "the config doesn't load")
            return
        if "SF-CONFIG" not in self.res:
            self.set("SF-CONFIG", "done", ".spec.json loads")
        oq = cfg.get("open_questions", "open-questions.md")
        k = lkind(self.top, spec_dir)
        if k != "dir":
            self.set("SF-SPEC", "missing", "spec folder %s: %s" % (q(spec_dir, 60), "absent" if k is None else "not a folder"))
            return
        if not (isinstance(oq, str) and safe_rel(oq) and lkind(self.top, spec_dir.rstrip("/") + "/" + oq) == "file"):
            self.set("SF-SPEC", "missing", "no open-questions file in %s" % q(spec_dir, 60))
            return
        summary = out[-1] if out else ""
        if r.returncode == 0:
            self.set("SF-SPEC", "done", "spec.py lint: " + clean(summary.replace("lint: ", ""), 100))
        else:
            first = "; ".join(q(x, 80) for x in out[:-1][:3])
            self.set("SF-SPEC", "drifted", "spec.py lint: %s%s" % (q(summary.replace("lint: ", ""), 80),
                                                                   (": " + first) if first else ""))

    def check_workflow(self, text, why, cfg):
        if text is None:
            self.set("SF-WORKFLOW", "missing", "%s: %s" % (WORKFLOW, why))
            return
        flow, _ = read_text(self.script_dir, "spec-flow.md")
        block = fenced_block(flow or "", "name: Spec")
        if block is None:
            self.set("SF-WORKFLOW", "unchecked", "no workflow found in this kit's spec-flow.md")
            return
        default = self.base_name or "main"
        cite = isinstance(cfg, dict) and bool(cfg.get("cite"))
        which = "" if self.running_installed() else "; compared with the running kit's copy, not the installed kit's"
        want = expected_workflow(block, default, cite)
        got = norm_workflow(lines_of(text), default, cite)
        if want == got:
            self.set("SF-WORKFLOW", "done", "matches spec-flow.md (step names aside)%s%s" % (
                "" if cite else "; no refs step, as .spec.json has no cite", which))
            return
        diffs = []
        unpinned = [ln for ln in got if re.search(r"actions/checkout@(?![0-9a-f]{40}$)", ln) and "<pinned>" not in ln]
        if unpinned:
            diffs.append("actions/checkout not pinned to a commit: " + q(unpinned[0].strip(), 80))
        refs = any('"$spec" refs ' in ln for ln in got)
        if refs != cite:
            diffs.append("the refs step is %s, but .spec.json %s cite" % ("there" if refs else "missing",
                                                                         "has no" if refs else "has"))
        if not diffs:
            for ln in difflib.unified_diff(want, got, lineterm="", n=0):
                if ln.startswith(("+", "-")) and not ln.startswith(("+++", "---")):
                    diffs.append(q(ln, 90))
                if len(diffs) >= 4:
                    break
        self.set("SF-WORKFLOW", "drifted", "differs from spec-flow.md: %s%s" % ("; ".join(diffs), which))

    def owners_file(self):
        for rel in CODEOWNERS_AT:
            text, why = self.wt(rel)
            if text is not None or why != "absent":
                return rel, text, why
        return None, None, "absent"

    def required_paths(self):
        flow, _ = read_text(self.script_dir, "spec-flow.md")
        block = fenced_block(flow or "", "# .github/CODEOWNERS")
        if not block:
            return None
        return [ln.split()[0] for ln in block[1:] if ln.strip() and not ln.strip().startswith("#")]

    def check_codeowners(self):
        req = self.required_paths()
        if req is None:
            self.set("SF-CODEOWNERS", "unchecked", "no CODEOWNERS list found in this kit's spec-flow.md")
            return
        rel, text, why = self.owners_file()
        if text is None:
            self.set("SF-CODEOWNERS", "missing", "no CODEOWNERS" if why == "absent" else "%s: %s" % (rel, why))
            return
        rules = owners_rules(text)
        writers = self.writers()
        gone, bad = [], []
        for path in req:
            for probe in probes(path):
                owners = owners_of(rules, probe)
                if not owners:
                    gone.append(path)
                    break
                users = [o[1:].lower() for o in owners if re.match(r"^@[A-Za-z0-9-]+$", o)]
                if writers is not None and users and not any(u in writers for u in users) and \
                        not any("/" in o for o in owners):
                    bad.append(path)
                    break
        if gone:
            self.set("SF-CODEOWNERS", "drifted", "%s leaves unowned: %s" % (rel, ", ".join(gone)))
        elif bad:
            self.set("SF-CODEOWNERS", "drifted", "%s: no owner with write access for %s" % (rel, ", ".join(bad)))
        else:
            self.set("SF-CODEOWNERS", "done", "%s owns spec-flow's %d paths" % (rel, len(req)))

    def writers(self):
        """Logins (lowercase) with write access, or None when unknown (--fast, no access, or a partial list)."""
        node = self.rq("repository", "collaborators") or {}
        edges = node.get("edges")
        if self.fast or edges is None or (node.get("totalCount") or 0) > len(edges):
            return None
        return {(e.get("node") or {}).get("login", "").lower() for e in edges if e.get("permission") in WRITE}

    def collaborators_why(self):
        """Why writers() is None: more collaborators than one page, or what GitHub said."""
        node = self.rq("repository", "collaborators") or {}
        edges = node.get("edges")
        if isinstance(edges, list) and (node.get("totalCount") or 0) > len(edges):
            return "more than %d collaborators, and only the first %d are read" % (len(edges), len(edges))
        return self.repo_why("collaborators")

    # --- spec flow on GitHub

    def check_github_spec(self, cfg, workflow_text):
        repo = self.rq("repository")
        gh_ids = ("SF-LABEL", "SF-KEY", "SF-SECRET", "SF-PROTECT-SPEC", "SF-PROTECT-UPTODATE", "SF-PROTECT-HISTORY",
                  "SF-PROTECT-BYPASS", "SF-PROTECT-CODEOWNER", "SF-PROTECT-FIT", "SF-DEPENDABOT", "SF-GENERATED")
        if not self.owner or not repo:
            why = self.origin_why or self.repo_why()
            for cid in gh_ids:
                self.set(cid, "unchecked", why)
            self.secrets = None
            return
        # SF-LABEL
        label = (cfg or {}).get("label", "no-spec-impact") if isinstance(cfg, dict) else "no-spec-impact"
        labels = self.labels()
        if labels is None:
            self.set("SF-LABEL", "unchecked", self.repo_why("labels"))
        elif not isinstance(label, str):
            self.set("SF-LABEL", "drifted", ".spec.json's label isn't a string")
        elif label in labels:
            self.set("SF-LABEL", "done", "label %s exists" % q(label, 40))
        else:
            self.set("SF-LABEL", "unchecked" if self.labels_partial else "missing", "no label %s" % q(label, 40))
        # SF-SECRET, and the latest Spec run as evidence for the key
        data, err = self.gh.get("repos/%s/%s/actions/secrets?per_page=100" % (self.owner, self.name))
        self.secrets = None
        if isinstance(data, dict) and isinstance(data.get("secrets"), list) and not err:
            self.secrets = {s.get("name") for s in data["secrets"] if isinstance(s, dict)}
            if "KIT_DEPLOY_KEY" not in self.secrets and (data.get("total_count") or 0) > len(data["secrets"]):
                self.secrets, err = None, "over 100 secrets; only the first 100 read"
        run_note = ""
        if workflow_text is not None:
            runs, rerr = self.gh.get("repos/%s/%s/actions/workflows/spec.yml/runs?per_page=1&event=pull_request"
                                     % (self.owner, self.name))
            wr = (runs or {}).get("workflow_runs") if isinstance(runs, dict) else None
            if wr:
                r0 = wr[0]
                run_note = "latest Spec run on a PR: %s (%s)" % (clean(r0.get("conclusion") or r0.get("status"), 20),
                                                                clean(str(r0.get("created_at"))[:10], 10))
            elif not rerr:
                run_note = "no Spec run on a PR yet"
        if self.secrets is None:
            self.set("SF-SECRET", "unchecked", "can't list Actions secrets (%s)%s" % (
                err or "no access", "; " + run_note if run_note else ""))
        elif "KIT_DEPLOY_KEY" in self.secrets:
            self.set("SF-SECRET", "done", "Actions secret KIT_DEPLOY_KEY is set (name only)%s" % (
                "; " + run_note if run_note else ""))
        else:
            self.set("SF-SECRET", "missing", "no Actions secret KIT_DEPLOY_KEY")
        # SF-KEY
        title = "kit read: %s/%s" % (self.owner, self.name)
        krepo = ((self.kit or {}).get("data") or {}).get("repository")
        keys = (krepo or {}).get("deployKeys")
        perm = (krepo or {}).get("viewerPermission")
        if not krepo or keys is None or perm != "ADMIN":
            why = (self.gql_error(self.kit, self.kit_err, "repository", "deployKeys") or "not returned") \
                if not krepo or keys is None else "you have %s" % clean(perm or "no access", 20)
            self.set("SF-KEY", "unchecked", "can't list jbrecht/kit's deploy keys (%s): needs admin on kit; ask "
                     "kit's owner%s" % (why, "; " + run_note if run_note else ""))
        else:
            mine = [k for k in keys.get("nodes") or [] if k and k.get("title") == title]
            if not mine:
                self.set("SF-KEY", "missing", "no deploy key titled %s on jbrecht/kit" % q(title))
            elif len(mine) > 1:
                self.set("SF-KEY", "drifted", "%d deploy keys titled %s on jbrecht/kit: revoke the old ones" % (len(mine), q(title)))
            elif not mine[0].get("readOnly"):
                self.set("SF-KEY", "drifted", "the deploy key %s has write access" % q(title))
            else:
                self.set("SF-KEY", "done", "read-only deploy key %s on jbrecht/kit" % q(title))
        self.check_protection()
        self.check_dependabot()
        self.check_generated(cfg)

    def rules_for_default(self):
        """(source name, kind, data) for every enforcing rule source on the default branch."""
        name = self.rq("repository", "defaultBranchRef", "name")
        out = []
        for rs in (self.rq("repository", "rulesets") or {}).get("nodes") or []:
            if not rs or rs.get("enforcement") != "ACTIVE" or rs.get("target") not in (None, "BRANCH"):
                continue
            cond = ((rs.get("conditions") or {}).get("refName") or {})
            if ref_matches(cond.get("include") or [], name) and not ref_matches(cond.get("exclude") or [], name):
                out.append(("ruleset " + q(rs.get("name"), 40), "ruleset", rs))
        classic = self.rq("repository", "defaultBranchRef", "branchProtectionRule")
        if classic:
            out.append(("classic protection", "classic", classic))
        return out

    def check_protection(self):
        ids = ("SF-PROTECT-SPEC", "SF-PROTECT-UPTODATE", "SF-PROTECT-HISTORY", "SF-PROTECT-BYPASS",
               "SF-PROTECT-CODEOWNER", "SF-PROTECT-FIT")
        for f in ("rulesets", "defaultBranchRef"):
            if self.rq("repository", f) is None or self.field_error("repository", f):
                for cid in ids:
                    self.set(cid, "unchecked", "can't read the default branch's protection (%s)" % self.repo_why(f))
                return
        admin = self.rq("repository", "viewerPermission") == "ADMIN"
        self.admin = admin
        # An error inside the rulesets or classic protection (other than a hidden bypass list, which
        # ruleset_held handles) means a source may be missing from what was read.
        partial = [p for p in self.nested_errors("repository", "rulesets") if "bypassActors" not in p] + \
            self.nested_errors("repository", "defaultBranchRef", "branchProtectionRule")
        partial = partial or any(rs is None for rs in (self.rq("repository", "rulesets") or {}).get("nodes") or [])
        self.protection_hidden = not admin or bool(partial)
        sources = self.rules_for_default()
        spec_req, any_src, strict, ff, dele, codeowner, prs = [], [], [], [], [], [], []
        for label, kind, d in sources:
            if kind == "ruleset":
                for rule in (d.get("rules") or {}).get("nodes") or []:
                    t, p = rule.get("type"), rule.get("parameters") or {}
                    if t == "REQUIRED_STATUS_CHECKS":
                        for c in p.get("requiredStatusChecks") or []:
                            if c.get("context") == "Spec":
                                if c.get("integrationId") == ACTIONS_APP:
                                    spec_req.append((label, kind, d))
                                    if p.get("strictRequiredStatusChecksPolicy"):
                                        strict.append(label)
                                else:
                                    any_src.append(label)
                    elif t == "NON_FAST_FORWARD":
                        ff.append((label, self.ruleset_held(d)))
                    elif t == "DELETION":
                        dele.append((label, self.ruleset_held(d)))
                    elif t == "PULL_REQUEST":
                        prs.append((label, p.get("requiredApprovingReviewCount") or 0,
                                    bool(p.get("requireLastPushApproval"))))
                        if p.get("requireCodeOwnerReview"):
                            codeowner.append((label, kind, self.codeowner_held(d),
                                              p.get("dismissStaleReviewsOnPush") is True))
            else:
                if d.get("requiresStatusChecks"):
                    for c in d.get("requiredStatusChecks") or []:
                        if c.get("context") == "Spec":
                            if ((c.get("app") or {}).get("databaseId")) == ACTIONS_APP:
                                spec_req.append((label, kind, d))
                                if d.get("requiresStrictStatusChecks"):
                                    strict.append(label)
                            else:
                                any_src.append(label)
                if d.get("allowsForcePushes") is False:
                    ff.append((label, self.classic_held(d, "bypassForcePushAllowances")))
                if d.get("allowsDeletions") is False:
                    dele.append((label, self.classic_held(d, None)))
                if d.get("requiresApprovingReviews") or d.get("requiresCodeOwnerReviews"):
                    prs.append((label, d.get("requiredApprovingReviewCount") or 0 if d.get("requiresApprovingReviews") else 0,
                                bool(d.get("requireLastPushApproval"))))
                if d.get("requiresCodeOwnerReviews"):
                    codeowner.append((label, kind, self.classic_held(d, "bypassPullRequestAllowances"),
                                      d.get("dismissesStaleReviews") is True))
        where = lambda xs: ", ".join(sorted({x if isinstance(x, str) else x[0] for x in xs}))
        self.spec_named = bool(spec_req or any_src)
        # SPEC
        if spec_req:
            self.set("SF-PROTECT-SPEC", "done", "Spec required from GitHub Actions by " + where(spec_req))
        elif any_src:
            self.set("SF-PROTECT-SPEC", "drifted", "Spec required from any source by %s: require GitHub Actions" % where(any_src))
        else:
            self.set("SF-PROTECT-SPEC", "missing", "nothing requires the Spec check on %s" % (
                q(name, 40) if (name := self.rq("repository", "defaultBranchRef", "name")) else "the default branch"))
        # UPTODATE
        if strict:
            self.set("SF-PROTECT-UPTODATE", "done", "branches must be up to date (%s)" % where(strict))
        elif spec_req:
            self.set("SF-PROTECT-UPTODATE", "drifted", "Spec is required but branches needn't be up to date")
        else:
            self.set("SF-PROTECT-UPTODATE", "missing", "no rule requires Spec on an up-to-date branch")
        # HISTORY: held only by a source nobody can bypass outside a PR (force-push and deletion aren't PRs).
        def state(xs):
            return "blocked" if any(g for _, g in xs) else "unknown" if any(g is None for _, g in xs) else \
                "bypassable" if xs else "not blocked"
        fs, ds = state(ff), state(dele)
        if fs == ds == "blocked":
            self.set("SF-PROTECT-HISTORY", "done", "force-push and deletion blocked (%s)" % where(
                [x for x in ff + dele if x[1]]))
        elif "unknown" in (fs, ds) and "not blocked" not in (fs, ds) and "bypassable" not in (fs, ds):
            self.set("SF-PROTECT-HISTORY", "unchecked", "force-push %s, deletion %s: who may bypass them can't be "
                     "read (needs admin)" % (fs, ds))
        elif ff or dele:
            self.set("SF-PROTECT-HISTORY", "drifted", "force-push %s, deletion %s" % (fs, ds))
        else:
            self.set("SF-PROTECT-HISTORY", "missing", "force-push and deletion aren't blocked")
        # BYPASS: the effect is that some source requiring Spec from Actions can't be bypassed.
        if not spec_req:
            self.set("SF-PROTECT-BYPASS", "missing", "nothing requires Spec")
        else:
            unknown, open_, closed = [], [], []
            # Spec can't be bypassed at all: a ruleset with no bypass actor, or classic protection for admins too.
            for label, kind, d in spec_req:
                if kind == "classic":
                    g = d.get("isAdminEnforced") is True if self.admin else None
                elif not self.ruleset_readable(d):
                    g = None
                else:
                    g = (d["bypassActors"].get("totalCount") or 0) == 0
                (closed if g else unknown if g is None else open_).append(label)
            if closed:
                self.set("SF-PROTECT-BYPASS", "done", "nobody can bypass Spec (%s)" % ", ".join(closed))
            elif unknown:
                self.set("SF-PROTECT-BYPASS", "unchecked", "who may bypass it can't be read (%s): needs admin on the "
                         "repo, or on the organization for its ruleset" % ", ".join(unknown))
            else:
                self.set("SF-PROTECT-BYPASS", "drifted", "Spec can be bypassed (%s): spec-flow's Spec gate allows no "
                         "bypass" % ", ".join(open_))
        # CODEOWNER
        if not codeowner:
            self.set("SF-PROTECT-CODEOWNER", "missing", "code-owner review isn't required")
        else:
            # Bypassed outside a PR (a ruleset actor in ALWAYS or EXEMPT mode, or classic protection that
            # leaves admins out or lets named actors skip the PR), or through a PR by someone other than an admin.
            held, outside, unknown, fresh = [], [], [], []
            for label, kind, g, stale_off in codeowner:
                if isinstance(g, str):
                    outside.append("%s, %s: allow only the admin role, through a PR" % (label, g))
                elif g is False:
                    outside.append("%s, outside a PR: include administrators and let nobody bypass pull requests"
                                   % label)
                else:
                    (held if g else unknown).append(label)
                    if g and stale_off:
                        fresh.append(label)
            # With more than one maintainer an approval is what merges a code-owned PR, so it must not
            # survive a push that changes the PR after it. With one maintainer, the rule passes their own PRs with no
            # review, and an approval goes only to someone else's PR, which that maintainer still merges.
            if held and not fresh and self.writers() is None:
                self.set("SF-PROTECT-CODEOWNER", "unchecked", "code-owner review required (%s), but an approval survives "
                         "later pushes, and the maintainers can't be counted (%s) to tell whether that matters"
                         % (", ".join(held), self.collaborators_why()))
            elif held and not fresh and len(self.writers()) > 1:
                self.set("SF-PROTECT-CODEOWNER", "drifted", "code-owner review required (%s), but an approval survives "
                         "later pushes: dismiss stale approvals when new commits are pushed" % ", ".join(held))
            elif held:
                self.set("SF-PROTECT-CODEOWNER", "done", "code-owner review required (%s)%s" % (", ".join(held), (
                    "; with one maintainer, it asks nothing of PRs opened under their account, their agents' included, "
                    "since GitHub doesn't ask an author to review their own PR: release-engineer's flag is the check "
                    "on those") if len(self.writers() or ()) == 1 else ""))
            elif unknown:
                self.set("SF-PROTECT-CODEOWNER", "unchecked", "code-owner review required (%s), but who may bypass it "
                         "can't be read: needs admin on the repo, or on the organization for its ruleset" % ", ".join(unknown))
            else:
                self.set("SF-PROTECT-CODEOWNER", "drifted", "code-owner review can be bypassed (%s)" % "; ".join(outside))
        # FIT
        writers = self.writers()
        if writers is None:
            why = self.collaborators_why()
            self.set("SF-PROTECT-FIT", "unchecked", "can't count maintainers (%s)%s" % (
                why, "" if why.startswith("more than") else ": listing collaborators needs push access"))
        else:
            m = len(writers)
            approvals = max([p[1] for p in prs] or [0])
            last = [p[0] for p in prs if p[2]]
            if m <= 1 and (approvals > 0 or last):
                why = []
                if last:
                    why.append("last-push approval is on (%s)" % ", ".join(last))
                if approvals:
                    why.append("%d approval%s required" % (approvals, "" if approvals == 1 else "s"))
                self.set("SF-PROTECT-FIT", "drifted", "one maintainer, but %s: every PR would need a bypass" % " and ".join(why))
            elif m > 1 and approvals > m - 1:
                self.set("SF-PROTECT-FIT", "drifted", "%d approvals required, but only %d maintainers" % (approvals, m))
            else:
                self.set("SF-PROTECT-FIT", "done", "%d maintainer%s; %d approvals required%s" % (
                    m, "" if m == 1 else "s", approvals, ", last-push approval off" if not last else ""))
        if self.protection_hidden:
            # GitHub hides classic protection and ruleset bypass actors from non-admins, without an error. What
            # it hides can only add protection, so only a status that protection would improve is in doubt; a
            # FIT that's drifted by visible rules stays drifted, and one that's done may not be.
            for cid in ids:
                st, ev = self.res.get(cid, ("", ""))
                if st in ("missing", "drifted") and not (cid == "SF-PROTECT-FIT" and st == "drifted") or \
                        (cid == "SF-PROTECT-FIT" and st == "done"):
                    self.set(cid, "unchecked", ev + ("; classic protection and bypass lists are hidden from you (%s), "
                             "so this may be wrong" % clean(self.rq("repository", "viewerPermission") or "no access", 20)
                             if not admin else "; GitHub returned an error for part of the protection (%s), so this "
                             "may be wrong" % clean("/".join(str(x) for x in partial[0]) if isinstance(partial, list)
                                                     else "a null ruleset", 80)))

    def ruleset_readable(self, rs):
        """Whether this viewer can trust a ruleset's bypass list: only admins see bypass actors, and a
        repo admin may not see those of an organization's or enterprise's ruleset."""
        src = rs.get("source") if isinstance(rs.get("source"), dict) else {}
        own = src.get("__typename") == "Repository" or \
            (src.get("__typename") == "Organization" and src.get("viewerCanAdminister") is True)
        return bool(getattr(self, "admin", False)) and own and not bypass_unknown(rs.get("bypassActors"))

    def ruleset_held(self, rs):
        """Whether a ruleset holds outside a PR: True, False, or None when its bypass list can't be trusted."""
        if not self.ruleset_readable(rs):
            return None
        return not any((n or {}).get("bypassMode") in ("ALWAYS", "EXEMPT") for n in rs["bypassActors"].get("nodes") or [])

    def codeowner_held(self, rs):
        """Whether a ruleset's code-owner review holds: True, None when its bypass list can't be trusted, or
        why not. Only the admin role may bypass it, and only through a PR."""
        if not self.ruleset_readable(rs):
            return None
        nodes = [n or {} for n in rs["bypassActors"].get("nodes") or []]
        if any(n.get("bypassMode") != "PULL_REQUEST" for n in nodes):
            return "outside a PR"
        if any(n.get("repositoryRoleDatabaseId") != ADMIN_ROLE and n.get("organizationAdmin") is not True
               for n in nodes):
            return "by someone other than an admin (another role, a team, an app or a deploy key)"
        return True

    def classic_held(self, d, allowances):
        """Whether classic protection holds outside a PR: admins included and nobody allowed past it.
        None when that can't be read: for a non-admin, or an allowance list that isn't there."""
        if not getattr(self, "admin", False):
            return None
        if not d.get("isAdminEnforced"):
            return False
        if allowances is None:
            return True
        a = d.get(allowances)
        if not isinstance(a, dict) or not isinstance(a.get("totalCount"), int):
            return None
        return a["totalCount"] == 0

    def check_dependabot(self):
        files = [r for r in (".github/dependabot.yml", ".github/dependabot.yaml") if lkind(self.top, r) is not None]
        alerts = self.rq("repository", "hasVulnerabilityAlertsEnabled")
        on, why = bool(files), files[0] if files else None
        admin = self.rq("repository", "viewerPermission") == "ADMIN"
        if not on and not admin:
            self.set("SF-DEPENDABOT", "unchecked", "no dependabot.yml; whether Dependabot alerts and security updates "
                     "are on needs admin to read")
            return
        if not on and alerts is None:
            self.set("SF-DEPENDABOT", "unchecked", "can't read whether Dependabot alerts are on (%s)"
                     % self.repo_why("hasVulnerabilityAlertsEnabled"))
            return
        if not on and alerts:
            data, err = self.gh.get("repos/%s/%s/automated-security-fixes" % (self.owner, self.name))
            if err and "404" in err:
                data, err = {"enabled": False}, None        # GitHub's docs: Not Found when updates are off
            if err or not isinstance(data, dict) or not isinstance(data.get("enabled"), bool):
                self.set("SF-DEPENDABOT", "unchecked", "Dependabot alerts are on; can't read whether its security "
                         "updates are (%s): needs admin" % (err or "no answer"))
                return
            if data["enabled"]:
                on, why = True, "Dependabot security updates"
        if not on:
            self.set("SF-DEPENDABOT", "done", "Dependabot updates are off")
            return
        data, err = self.gh.get("repos/%s/%s/dependabot/secrets?per_page=100" % (self.owner, self.name))
        names = {s.get("name") for s in (data or {}).get("secrets") or [] if isinstance(s, dict)} \
            if isinstance(data, dict) and not err else None
        if names is not None and "KIT_DEPLOY_KEY" not in names and \
                (data.get("total_count") or 0) > len(data.get("secrets") or []):
            names, err = None, "over 100 secrets; only the first 100 read"
        if names is None:
            self.set("SF-DEPENDABOT", "unchecked", "Dependabot is on (%s); can't list its secrets (%s)" % (
                why, err or "no access"))
        elif "KIT_DEPLOY_KEY" in names:
            self.set("SF-DEPENDABOT", "done", "Dependabot is on (%s) and has KIT_DEPLOY_KEY" % why)
        else:
            self.set("SF-DEPENDABOT", "missing", "Dependabot is on (%s) but has no KIT_DEPLOY_KEY secret: its PRs fail Spec"
                     % why)

    def check_generated(self, cfg):
        spec_dir = (cfg or {}).get("spec") if isinstance(cfg, dict) else None
        if not (isinstance(spec_dir, str) and safe_rel(spec_dir)) or lkind(self.top, spec_dir) != "dir":
            self.set("SF-GENERATED", "unchecked", "no spec folder to read")
            return
        marked, n = [], 0
        root = os.path.join(self.top, spec_dir)
        for d, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = sorted(x for x in dirs if not os.path.islink(os.path.join(d, x)))
            for f in sorted(files):
                if not f.endswith(".md") or n > 500:
                    continue
                n += 1
                rel = os.path.relpath(os.path.join(d, f), self.top).replace(os.sep, "/")
                text, _ = read_text(self.top, rel)
                if text and "<!-- spec-generated:" in text:
                    marked.append(rel)
        if not marked:
            self.set("SF-GENERATED", "done", "no generated blocks in the spec")
            return
        other = set()
        for label, kind, d in self.rules_for_default():
            if kind == "ruleset":
                for rule in (d.get("rules") or {}).get("nodes") or []:
                    for c in ((rule.get("parameters") or {}).get("requiredStatusChecks") or []):
                        if c.get("context") != "Spec" and c.get("integrationId") == ACTIONS_APP:
                            other.add(c.get("context"))
            elif d.get("requiresStatusChecks"):
                for c in d.get("requiredStatusChecks") or []:
                    if c.get("context") != "Spec" and ((c.get("app") or {}).get("databaseId")) == ACTIONS_APP:
                        other.add(c.get("context"))
        if other:
            self.set("SF-GENERATED", "done", "generated blocks in %d files; also required: %s (which job regenerates "
                     "them isn't verified)" % (len(marked), ", ".join(q(x, 40) for x in sorted(other))))
        elif self.rq("repository", "viewerPermission") != "ADMIN":
            self.set("SF-GENERATED", "unchecked", "generated blocks in %s; no visible rule requires the job that "
                     "regenerates them, and classic protection is hidden from you" % ", ".join(q(x, 80) for x in marked[:3]))
        else:
            self.set("SF-GENERATED", "missing", "generated blocks in %s, but only Spec is required: require the job "
                     "that regenerates them" % ", ".join(q(x, 80) for x in marked[:3]))

    # --- opt-outs

    def optouts(self):
        """Stated opt-outs: {ID or group: reason}, from GitHub's default branch (full) or the local base (fast)."""
        if self.fast:
            text, why = self.base_blob(OPTOUT_FILE)
        else:
            node = self.rq("repository", "setupMd")
            text = node.get("text") if isinstance(node, dict) and not node.get("isTruncated") else None
        self.optout_wt, _ = read_text(self.top, OPTOUT_FILE)
        stated = self.parse_optouts(text, warn=True)
        wt = self.parse_optouts(self.optout_wt)
        for k in sorted(set(wt) - set(stated)):
            self.warnings.append("opt-out %s is only in this checkout's %s, not on the default branch: not honored"
                                 % (q(k, 40), OPTOUT_FILE))
        return stated

    @staticmethod
    def section_end(text, heading):
        """The index just past the section's last line, so a check can cover everything above it too."""
        lines, on = lines_of(text), False
        for i, ln in enumerate(lines):
            if re.match(r"^##\s", ln):
                if on:
                    return i
                on = ln[2:].strip() == heading
        return len(lines)

    def parse_optouts(self, text, warn=False):
        """`- <ID>: <reason>` lines under ## Not used; backticks or bold around the ID are fine."""
        out = {}
        sec = (section(text, "Not used") or []) if text else []
        upto = lines_of(text)[:self.section_end(text, "Not used")] if sec else []
        if any(re.match(r"^\s*(```|~~~)", ln) or "<!--" in ln or "-->" in ln for ln in upto):
            # GitHub's rendered view hides a comment, and a fence isn't a list: honor nothing from such a section.
            if warn:
                self.warnings.append("%s has a code fence or HTML comment at or above ## Not used: none of its "
                                     "opt-outs are honored" % OPTOUT_FILE)
            return {}
        for ln in sec:
            if not re.match(r"^\s*[-*+]\s", ln):
                continue
            m = re.match(r"^\s*[-*+]\s+[*`]*([A-Za-z][A-Za-z0-9-]*)[*`]*\s*:[*`]*\s*(\S.*?)\s*$", ln)
            if m:
                out[m.group(1)] = m.group(2)
            elif warn:
                self.warnings.append("a line under ## Not used in %s isn't \"- <ID>: <reason>\": %s"
                                     % (OPTOUT_FILE, q(ln.strip(), 60)))
        return out

    def owned_optout_file(self):
        """Whether the default branch's CODEOWNERS gives the opt-out file an owner who can write. (ok, why)"""
        if self.fast:
            for rel in CODEOWNERS_AT:
                text, why = self.base_blob(rel)
                if text is None and why == "absent":
                    continue
                if text is None:
                    return False, "local base's %s can't be read (%s)" % (rel, why)
                owners = owners_of(owners_rules(text), OPTOUT_FILE)
                return (bool(owners), "local base's %s %s" % (rel, "owns it" if owners else "leaves it unowned"))
            return False, "the local base has no CODEOWNERS"
        # GitHub uses the first CODEOWNERS that exists, in this order, even one it can't parse.
        for key, rel in zip(("owners1", "owners2", "owners3"), CODEOWNERS_AT):
            node = self.rq("repository", key)
            if node is None:
                continue
            if not isinstance(node, dict) or node.get("text") is None or node.get("isTruncated"):
                return False, "%s can't be read whole" % rel
            owners = owners_of(owners_rules(node["text"]), OPTOUT_FILE) or []
            users = [o[1:].lower() for o in owners if re.match(r"^@[A-Za-z0-9-]+$", o)]
            writers = self.writers()
            if writers is None:
                return False, "can't list collaborators to check %s's owner" % rel
            if any(u in writers for u in users):
                return True, "%s gives it an owner with write access" % rel
            teams = " (team and email owners aren't checked)" if len(users) < len(owners) else ""
            return False, "%s gives it no user owner with write access%s" % (rel, teams)
        return False, "the default branch has no CODEOWNERS"

    def flow_absent(self, group):
        """None of a group exists: in the checkout, the local base and, in the full check, on GitHub.
        True, False, or None when GitHub's side can't be read."""
        if group == "spec":
            if any(self.flow_local.values()):
                return False
            if self.base_blob(".spec.json")[1] != "absent":
                return False
            wf, why = self.base_blob(WORKFLOW)
            if (wf is not None and is_spec_workflow(wf)) or (wf is None and why != "absent"):
                return False
            sw, _ = self.base_blob(SWITCH)
            if sw and section(sw, "Spec") is not None:
                return False
            if self.fast:
                return True
            if self.rq("repository") is None:
                return None
            if self.rq("repository", "specJson"):
                return False
            wf = self.rq("repository", "workflow")
            if isinstance(wf, dict) and is_spec_workflow(wf.get("text") or ""):
                return False
            d = self.rq("repository", "doIssue")
            if isinstance(d, dict) and section(d.get("text") or "", "Spec") is not None:
                return False
            protect = self.res.get("SF-PROTECT-SPEC", ("missing",))[0]
            if getattr(self, "spec_named", False) or protect in ("done", "drifted") or \
                    (self.secrets and "KIT_DEPLOY_KEY" in self.secrets):
                return False
            if protect == "unchecked" or self.secrets is None:
                return None
            return True
        claude, _ = read_text(self.top, "CLAUDE.md")
        if claude and section(claude, "Roadmap") is not None:
            return False
        base, _ = self.base_blob("CLAUDE.md")
        if base and section(base, "Roadmap") is not None:
            return False
        if self.fast:
            return True
        if self.rq("repository") is None:
            return None
        c = self.rq("repository", "claudeMd")
        if isinstance(c, dict) and section(c.get("text") or "", "Roadmap") is not None:
            return False
        project = self.res.get("RM-PROJECT", ("missing",))[0]
        return True if project == "missing" else None if project == "unchecked" else False

    def apply_optouts(self):
        stated = self.optouts()
        self.group_status = {}
        tag = FAST_TAG if self.fast else ""
        for k in stated:
            if k not in IDS and k not in GROUPS:
                self.warnings.append("opt-out %s names no check" % q(k, 40))
            elif k in GUARDS or GROUP.get(k) == "install":
                self.warnings.append("opt-out %s isn't honored: that check can't be skipped" % q(k, 40))
        # Whole groups: honored only when none of the group exists, so declaring it hides nothing.
        for g in GROUPS:
            absent = self.flow_absent(g)
            if absent is None and self.personal:
                self.group_status[g] = ("skipped", "kit is installed just for you, and none of it is in this "
                                        "checkout or the local base")
            elif absent is None:
                why = ("GitHub couldn't be read (%s)" % (self.origin_why or self.repo_why()) if self.rq("repository") is None
                       else "its rulesets, branch protection or secrets can't be read (needs admin)" if g == "spec"
                       else "the repo's Projects can't be read (gh needs the project scope)")
                self.group_status[g] = ("unchecked", "none of it is in this checkout or the local base, but %s%s" % (
                    why, "; the stated opt-out can't be honored until it can" if g in stated else ""))
            elif absent and g in stated:
                self.group_status[g] = ("skipped", "stated: %s%s" % (q(stated[g]), tag))
            elif absent and self.personal:
                self.group_status[g] = ("skipped", "kit is installed just for you, so the repo doesn't use it")
            elif absent:
                self.group_status[g] = ("missing", "none of it is set up; if the repo doesn't use it, state "
                                        "\"%s: not used, because …\" under ## Not used in %s" % (g, OPTOUT_FILE))
            elif g in stated:
                self.warnings.append("opt-out %s isn't honored: some of it is set up" % q(g, 40))
        singles = [k for k in stated if k in IDS and k not in GUARDS and GROUP[k] != "install"]
        if not singles:
            return
        if not self.fast:
            guard = [c for c in ("SF-PROTECT-CODEOWNER", "SF-PROTECT-HISTORY") if self.res.get(c, ("",))[0] != "done"]
        else:
            guard = []
        owned, why = self.owned_optout_file()
        # Requiring Spec can be left out only with the workflow itself: never while a Spec workflow is there,
        # in the checkout, on the local base or on GitHub's default branch.
        on_base = self.spec_workflow_on_base()
        no_ci = "SF-WORKFLOW" in singles and self.res.get("SF-WORKFLOW", ("",))[0] == "missing" and \
            not guard and owned and not on_base
        for k in singles:
            status = self.res.get(k, ("",))[0]
            if status in ("done", ""):
                if status == "done":
                    self.warnings.append("opt-out %s is stated, but that step is done" % q(k, 40))
                continue
            if k == "SF-WORKFLOW" and on_base:
                self.set(k, status, self.res[k][1] + "; opt-out stated but not honored: %s" % on_base)
            elif k == "SF-WORKFLOW" and guard and owned and status == "missing":
                # Branch history is what makes SF-PROTECT-HISTORY done in a repo without the CI, so say that only
                # the protection stands between this opt-out and counting (kit:setup creates it on this line).
                waiting = "no Spec workflow on the default branch: honored once %s done" % ", ".join(guard)
                self.set(k, status, self.res[k][1] + "; opt-out stated, code-owned, " + waiting)
            elif guard:
                self.set(k, status, self.res[k][1] + "; opt-out stated but not honored: %s not done" % ", ".join(guard))
            elif not owned:
                self.set(k, status, self.res[k][1] + "; opt-out stated but not code-owned (%s)" % why)
            elif k in CI_RULES and not no_ci:
                self.set(k, status, self.res[k][1] + "; opt-out stated but not honored: only with SF-WORKFLOW's, "
                         "while there's no Spec workflow")
            elif k in CI_RULES and status != "missing":
                self.set(k, status, self.res[k][1] + "; opt-out stated but not honored: %s" % (
                    "a rule names Spec" if status == "drifted" else "the protection can't be read"))
            else:
                self.set(k, "skipped", "stated: %s%s" % (q(stated[k]), tag))
        # SF-PROTECT-BYPASS guards Spec once it's required; with the CI opted out there's nothing to bypass.
        if all(self.res.get(k, ("",))[0] == "skipped" for k in CI_RULES) and \
                self.res.get("SF-PROTECT-BYPASS", ("",))[0] == "missing":
            self.set("SF-PROTECT-BYPASS", "skipped", "nothing requires Spec, and SF-WORKFLOW, SF-PROTECT-SPEC and "
                     "SF-PROTECT-UPTODATE are opted out%s" % tag)
            self.warnings = [w for w in self.warnings if not w.startswith("opt-out %s isn't honored" % q(
                "SF-PROTECT-BYPASS", 40))]

    def spec_workflow_on_base(self):
        """Why a Spec workflow may be on the default branch (the local base, or GitHub's), or "" when it isn't."""
        wf, why = self.base_blob(WORKFLOW)
        if wf is not None and is_spec_workflow(wf):
            return "the local base has a Spec workflow at %s" % WORKFLOW
        if wf is None and why != "absent":
            return "the local base's %s can't be read (%s)" % (WORKFLOW, why)
        if not self.fast:
            node = self.rq("repository", "workflow")
            if isinstance(node, dict) and (node.get("isTruncated") or is_spec_workflow(node.get("text") or "")):
                return "GitHub's default branch has a Spec workflow at %s" % WORKFLOW
        return ""

    # --- run and report

    def run(self):
        self.basics()
        self.fetch()
        self.align_base()
        self.check_install()
        self.check_roadmap()
        self.check_spec()
        self.apply_optouts()
        self.check_machine()
        return self.report()

    def check_machine(self):
        """rig's `machine-state.py ready`, when it's installed: this Mac's side (gh's login and scopes, git's
        credential helper, folder trust, rig's checkout and ports.md row). Not a check of the repo, so its items
        change no status, count or exit code. It calls gh and git ls-remote, so --fast never runs it."""
        self.machine = None
        home = os.environ.get("HOME") or ""
        path = os.path.join(home, MACHINE) if os.path.isabs(home) else ""
        if self.fast or not path or not os.path.isfile(path):
            return
        if self.gh.stopped and self.gh.stopped.startswith("GitHub refused"):
            self.machine = ["machine unchecked not run: GitHub refused a call earlier, so no further calls"]
            return
        try:
            r = subprocess.run([sys.executable, "-I", "-B", path, "ready", self.top, "--json"], cwd="/",
                               env=ENV, stdin=subprocess.DEVNULL, capture_output=True, timeout=MACHINE_TIMEOUT)
        except subprocess.TimeoutExpired:
            self.machine = ["machine unchecked rig's machine-state.py ready failed: timed out after %ds"
                            % MACHINE_TIMEOUT]
            return
        except OSError as e:
            self.machine = ["machine unchecked rig's machine-state.py ready failed: can't run it: " + clean(e, 100)]
            return
        err = r.stderr.decode("utf-8", "replace").strip().splitlines()
        data, why = None, None
        try:
            data = json.loads(r.stdout.decode("utf-8"))
        except (ValueError, RecursionError):
            why = "its output isn't JSON"
        if not why:
            res = data.get("ready") if isinstance(data, dict) else None
            items = res.get("items") if isinstance(res, dict) else None
            if not isinstance(data, dict) or data.get("schema") != 1 or data.get("exit") != r.returncode or \
                    r.returncode not in (0, 1, 2):
                why = "its output isn't schema 1, or its exit code differs from its own"
            elif res is None and r.returncode == 2:
                why = "it says the repo isn't a git checkout"
            elif not isinstance(items, list) or not all(
                    isinstance(i, dict) and isinstance(i.get("item"), str) and re.fullmatch(r"[a-z][a-z_]{0,39}", i["item"])
                    and i.get("status") in ("ok", "missing", "unknown", "none") and isinstance(i.get("detail"), str)
                    and (i.get("fix") is None or isinstance(i.get("fix"), str)) for i in items):
                why = "its items aren't in the expected form"
        if why:
            why = "exit %d, %s" % (r.returncode, why) + (": " + json.dumps(clean(err[-1], 100), ensure_ascii=False)
                                                         if err else "")
            self.machine = ["machine unchecked rig's machine-state.py ready failed: " + clean(why, 200)]
            return
        bad = [i for i in items if i["status"] != "ok"]
        none = sum(i["status"] == "none" for i in items)
        self.machine = ["machine: rig's machine-state.py ready, %d ok, %d none (counts as ready), %d not ready"
                        % (len(items) - len(bad), none, len(bad) - none)]
        for i in bad:
            # JSON-quoted, so a " in rig's text (a folder's name, say) can't close the field and forge a fix.
            line = "machine %s %s %s" % (i["status"], i["item"], json.dumps(clean(i["detail"], 200), ensure_ascii=False))
            if i.get("fix"):
                line += "; fix: " + json.dumps(clean(i["fix"], 200), ensure_ascii=False)
            self.machine.append(line)

    def report(self):
        out = []
        p = out.append
        mode = "fast" if self.fast else "full"
        who = "%s/%s" % (self.owner, self.name) if self.owner else self.origin_why
        p("kit setup check (%s): %s" % (mode, clean(who, 80)))
        base = "origin/%s %s" % (self.base_name, (self.base_oid or "")[:7]) if self.base_name else \
            ("no local base (origin/HEAD is unset or names no usable branch: run git remote set-head origin --auto)"
             if self.owner else "no local base")
        gh_oid = self.rq("repository", "defaultBranchRef", "target", "oid")
        gh_name = self.rq("repository", "defaultBranchRef", "name")
        gh_name = clean(gh_name, 40) if isinstance(gh_name, str) and self.branch_ok(gh_name) else q(gh_name, 40)
        line = "base: " + clean(base, 140)
        if gh_oid and gh_oid != self.base_oid:
            line += "; GitHub's %s is %s: fetch, or check what rewrote the local ref" % (gh_name, gh_oid[:7])
            if self.git("cat-file", "-e", gh_oid + "^{commit}").returncode != 0:
                line += " (that commit isn't here: does origin point elsewhere?)"
        elif gh_oid:
            line += "; GitHub's %s is the same commit" % gh_name
        p(line)
        p("HEAD: %s%s" % ((self.head or "none")[:7], ", the base" if self.head and self.head == self.base_oid
                          else ": file checks read this checkout"))
        here = os.path.realpath(os.path.dirname(self.script_dir))
        p("kit: running %s%s" % (clean(here, 100), "" if self.running_installed() else " (not the installed kit)"))
        if self.differs:
            p("this checkout differs from the base in: " + ", ".join(clean(x, 60) for x in self.differs))
        p("")
        statuses = {}
        shown = 0
        for cid in IDS:
            if self.fast and cid not in FAST:
                continue
            g = GROUP[cid]
            if g in getattr(self, "group_status", {}):
                continue
            st, ev = self.res.get(cid, ("unchecked", "not run"))
            statuses[cid] = st
            if self.fast and (st == "done" or st == "skipped" and not ev.endswith(FAST_TAG)):
                continue
            p("%s %s %s" % (cid, st, ev))
            shown += 1
        for g, (st, ev) in getattr(self, "group_status", {}).items():
            statuses[g] = st
            if self.fast and st == "skipped" and not ev.endswith(FAST_TAG):
                continue
            p("%s %s %s" % (g, st, ev))
            shown += 1
        for w in self.warnings:
            p("warning: " + w)
        for ln in self.machine or []:
            p(ln)
        counts = {}
        for st in statuses.values():
            counts[st] = counts.get(st, 0) + 1
        order = ("done", "skipped", "missing", "drifted", "unchecked", "judge")
        summary = ", ".join("%d %s" % (counts[s], s) for s in order if counts.get(s))
        if not self.fast:
            summary += "; %d GitHub calls, all reads" % self.gh.calls
        p("summary: " + summary)
        print("\n".join(out))
        bad = any(s in ("missing", "drifted", "unchecked") for s in statuses.values())
        return 1 if bad else 0


def bypass_unknown(b):
    """A ruleset's bypass list that can't be read: null, with null entries, or shorter than its count."""
    return not isinstance(b, dict) or any(n is None for n in b.get("nodes") or []) or \
        len(b.get("nodes") or []) < (b.get("totalCount") or 0)


def is_spec_workflow(text):
    """spec-flow's workflow is the one named Spec; another workflow may have the same file name."""
    m = re.search(r"^name:\s*(.*?)\s*$", text, re.M)
    return bool(m) and m.group(1).strip("'\"") == "Spec"


def ref_matches(patterns, name):
    if not name:
        return False
    for pat in patterns:
        if pat in ("~DEFAULT_BRANCH", "~ALL"):
            return True
        p = pat[len("refs/heads/"):] if pat.startswith("refs/heads/") else pat
        toks, i = [], 0
        while i < len(p):
            if p.startswith("**", i):
                toks.append("ANY")
                i += 2
            elif p[i] == "*":
                toks.append("STAR")
                i += 1
            elif p[i] == "?":
                toks.append("ONE")
                i += 1
            else:
                toks.append(("L", p[i]))
                i += 1
        if Glob(toks).match(name):
            return True
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(prog="setup-check.py", description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=".", help="a folder in the repo to check (default: here)")
    ap.add_argument("--fast", action="store_true", help="files only: no GitHub, no network")
    args = ap.parse_args(argv)
    if not os.path.isdir(args.repo):
        print("setup-check.py: %s isn't a folder" % clean(args.repo), file=sys.stderr)
        return 2
    r = run(["git", "--no-pager", "-c", "safe.bareRepository=explicit", "-c", "core.fsmonitor=false",
             "-C", os.path.abspath(args.repo), "rev-parse", "--show-toplevel"], cwd=os.path.abspath(args.repo))
    top = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode != 0 or not top:
        print("setup-check.py: can't read the repo: %s" % clean(r.stderr.decode("utf-8", "replace").strip()
                                                               .splitlines()[0] if r.stderr.strip() else "not a git repo"),
              file=sys.stderr)
        return 2
    script_dir = os.path.dirname(os.path.realpath(os.path.abspath(__file__)))
    return Check(os.path.realpath(top), args.fast, script_dir).run()


if __name__ == "__main__":
    sys.exit(main())
