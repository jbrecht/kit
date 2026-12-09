#!/usr/bin/env python3
"""Lint, cite-check, merge and gate a living spec written in spec-format.md's format.

  spec.py [--config FILE] lint                 the spec and every change in flight
  spec.py [--config FILE] refs [--pending] [--pr-body FILE] [PATH...]
                                               citations of rule IDs that don't exist
  spec.py [--config FILE] stamp CHANGE         write spec-base on Modified and Removed rules
  spec.py [--config FILE] diff CHANGE          each rule the change touches, now and after
  spec.py [--config FILE] merge [--check] [--date YYYY-MM-DD] CHANGE
                                               apply a change to the spec and archive it
  spec.py [--config FILE] gate (--base REF [--new-config] | --files FILE) [--labels CSV] [--pr-body FILE]
                                               a PR that changes behavior merges a change into the spec,
                                               and with --base, the spec changes only through merges

Exit status: 0 pass, 1 a check failed or a merge was refused, 2 a usage or config error.
Run it with python3 -I. It needs Python 3.9 or later and nothing outside the standard library.
"""
from __future__ import annotations

import argparse
import datetime
import difflib
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata

PREFIX = r"[A-Z][A-Z0-9]{1,5}"
TITLE_RE = re.compile(r"^# (\S.*?) \((" + PREFIX + r")\)$")
HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(\S(?:.*\S)?))?[ \t]*$")
RULE_HEAD_RE = re.compile(r"^((" + PREFIX + r")-([1-9][0-9]*)): (\S.*)$")
BARE_ID_RE = re.compile(r"^((" + PREFIX + r")-([1-9][0-9]*))$")
LOOKS_LIKE_ID = re.compile(r"^" + PREFIX + r"-[0-9]+\b")
CITE_RE = re.compile(r"(?<![A-Za-z0-9_-])(" + PREFIX + r")-([0-9]+)(?![A-Za-z0-9_])")
GEN_OPEN_RE = re.compile(r"^<!-- spec-generated: (\S.*?) -->$")
GEN_CLOSE = "<!-- /spec-generated -->"
META_RE = re.compile(r"^<!-- spec-(after|base): (\S+) -->$")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
ISSUE_RE = re.compile(r"^Issue: (#[1-9][0-9]*|https://github\.com/[\w.-]+/[\w.-]+/issues/[1-9][0-9]*)$")
NEW_FILE_RE = re.compile(r"^- ([A-Za-z0-9_][A-Za-z0-9_./-]*\.md): (\S.*?) \((" + PREFIX + r")\)$")
REASON_RE = re.compile(r"^Reason: \S")
HEX8_RE = re.compile(r"^[0-9a-f]{8}$")
NO_IMPACT_RE = re.compile(r"^[ \t]*No spec impact:[ \t]*(\S.*)$", re.IGNORECASE | re.MULTILINE)
MAX_READ = 5 * 1024 * 1024
MAX_ADDED = 100      # archived changes one PR may add
MAX_ORDERS = 5       # up to this many, the gate tries every order
ARCHIVE_NAME_RE = re.compile(r"^([0-9]{4}-[0-9]{2}-[0-9]{2})-([1-9][0-9]{0,9})-")
SECTIONS = ("New files", "Added", "Modified", "Removed", "Restructure")
_NAME = r"`([^`]+)`"
_FILE = r"([A-Za-z0-9_][A-Za-z0-9_./-]*\.md)"
_RID = r"(" + PREFIX + r"-[1-9][0-9]*)"
RETITLE_RE = re.compile(r"^- " + _FILE + r": retitle " + _NAME + r" to " + _NAME + r"$")
RENAME_RE = re.compile(r"^- " + _FILE + r": rename section " + _NAME + r" to " + _NAME + r"$")
ADD_SECTION_RE = re.compile(r"^- " + _FILE + r": add section " + _NAME +
                            r" (?:at the (start|end)|after " + _RID + r"|after section " + _NAME + r")$")
MOVE_RE = re.compile(r"^- " + _RID + r": move (?:after " + _RID + r"|to the (start|end) of section " + _NAME + r")$")
MOVE_FILE_RE = re.compile(r"^- " + _FILE + r": move to " + _FILE + r"$")
DELETE_RE = re.compile(r"^- " + _FILE + r": delete$")
TITLE_NAME_RE = re.compile(r"^(\S.*?) \((" + PREFIX + r")\)$")
RESTRUCTURE_FORMS = ("a restructure line is `- <file>: retitle …`, `- <file>: add section …`, "
                     "`- <file>: rename section …`, `- <ID>: move …`, `- <file>: move to <path>` or "
                     "`- <file>: delete`, as spec-format.md › Change files gives them")
MAX_NAME = 60   # a heading is a label: behavior goes in a rule
NAME_CATEGORIES = ("Cc", "Cf", "Cs", "Zl", "Zp", "Co")
# Unicode's default-ignorable code points outside those categories, which render as nothing: letters, marks and
# unassigned ones (listed, not refused as a category, since what's unassigned depends on the Python's Unicode).
IGNORABLE = ((0x034F, 0x034F), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F), (0x2065, 0x2065),
             (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0xE0000, 0xE0FFF))
CLOSING_HASHES_RE = re.compile(r"(?:^|\s)#+$")
BANNED = ["previously", "formerly", "used to", "no longer", "for now", "for the time being",
          "at the moment", "TBD", "TODO", "we decided"]
OQ = "OQ"


class ConfigError(Exception):
    pass


def die(msg):
    print("spec.py: " + msg, file=sys.stderr)
    sys.exit(2)


# ---------------------------------------------------------------- config

class Config:
    def __init__(self, path, text=None, resolve=True):
        """resolve=False keeps folders as plain paths, never followed through links on disk:
        the gate judges a PR whose links it mustn't trust."""
        self.resolve = resolve
        try:
            if text is None:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            raw = json.loads(text)
        except FileNotFoundError:
            raise ConfigError("no config at %s: pass --config, or add .spec.json at the repo's top" % path)
        except (OSError, ValueError) as e:
            raise ConfigError("can't read %s: %s" % (path, e))
        if not isinstance(raw, dict):
            raise ConfigError("%s: expected a JSON object" % path)
        known = {"spec", "changes", "archive", "open_questions", "banned", "label", "not_behavior", "cite"}
        extra = sorted(set(raw) - known)
        if extra:
            raise ConfigError("%s: unknown key %s" % (path, ", ".join(extra)))
        self.base = os.path.realpath(os.path.dirname(os.path.abspath(path)))

        def s(key, default=None):
            v = raw.get(key, default)
            if not isinstance(v, str) or not v:
                raise ConfigError("%s: %r must be a non-empty string" % (path, key))
            return v

        def lst(key, default):
            v = raw.get(key, default)
            if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
                raise ConfigError("%s: %r must be a list of strings" % (path, key))
            return v

        if "spec" not in raw or "changes" not in raw:
            raise ConfigError("%s: needs \"spec\" and \"changes\"" % path)
        self.spec = self.inside(s("spec"), "spec")
        self.changes = self.inside(s("changes"), "changes")
        self.archive = self.inside(s("archive", os.path.join(s("changes"), "archive")), "archive")
        if self.spec == self.changes or under(self.changes, self.spec) or under(self.spec, self.changes):
            raise ConfigError("%s: spec and changes must be separate folders" % path)
        for key, d in (("spec", self.spec), ("changes", self.changes), ("archive", self.archive)):
            if d == self.base:
                raise ConfigError("%s: %r can't be the repo's top" % (path, key))
        if under(self.spec, self.archive) or under(self.changes, self.archive) or under(self.archive, self.spec):
            raise ConfigError("%s: archive must be a folder of its own, outside spec" % path)
        self.path = (os.path.realpath(os.path.abspath(path)) if resolve
                     else os.path.join(self.base, os.path.basename(path)))
        self.open_questions = s("open_questions", "open-questions.md")
        self.banned = BANNED + lst("banned", [])
        self.label = s("label", "no-spec-impact")
        self.not_behavior = [Glob(g) for g in lst("not_behavior", ["**/*.md", "docs/**"])]
        self.cite = [Glob(g) for g in lst("cite", [])]
        self.banned_re = [(p, re.compile(r"(?<!\w)" + re.escape(p).replace(r"\ ", r"\s+") + r"(?!\w)", re.I))
                          for p in self.banned]

    def inside(self, rel, key):
        if os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
            raise ConfigError("%r must be a path inside the repo, relative to the config: %s" % (key, rel))
        p = os.path.join(self.base, rel)
        p = os.path.realpath(p) if self.resolve else os.path.normpath(p)
        if not under(p, self.base):
            raise ConfigError("%r leads outside the repo: %s" % (key, rel))
        return p

    def rel(self, p):
        return os.path.relpath(p, self.base)


def under(p, d):
    return p == d or p.startswith(d.rstrip(os.sep) + os.sep)


class Glob:
    """A path glob: `*` and `?` stay within a folder, `**` crosses folders, `**/` is any run of folders.
    Matching walks the pattern once over the path, so its time is their lengths multiplied."""

    def __init__(self, pat):
        self.pat, self.tokens, i = pat, [], 0
        while i < len(pat):
            for t in ("**/", "**", "*", "?"):
                if pat.startswith(t, i):
                    break
            else:
                t = pat[i]
                self.tokens.append(("lit", t))
                i += 1
                continue
            if t == "**" and self.tokens and self.tokens[-1][0] == "**":
                i += 2
                continue
            self.tokens.append((t, None))
            i += len(t)

    def match(self, s):
        n = len(s)
        reach = [False] * (n + 1)
        reach[0] = True
        for kind, c in self.tokens:
            nxt = [False] * (n + 1)
            if kind == "lit":
                for j in range(n):
                    if reach[j] and s[j] == c:
                        nxt[j + 1] = True
            elif kind == "?":
                for j in range(n):
                    if reach[j] and s[j] != "/":
                        nxt[j + 1] = True
            elif kind == "*":
                for j in range(n + 1):
                    nxt[j] = reach[j] or (j > 0 and nxt[j - 1] and s[j - 1] != "/")
            elif kind == "**":
                for j in range(n + 1):
                    nxt[j] = reach[j] or (j > 0 and nxt[j - 1])
            else:   # "**/": nothing, or anything that ends in a slash
                seen = False
                for j in range(n + 1):
                    nxt[j] = reach[j] or (seen and s[j - 1] == "/")
                    seen = seen or reach[j]
            reach = nxt
            if not any(reach):
                return False
        return reach[n]


def read_text(path):
    with open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    return text.replace("\r\n", "\n").replace("\r", "\n")


def split_lines(text):
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def md_files(d, cfg, problems):
    """Markdown files under d, sorted; a symlink anywhere is a problem, never followed."""
    found = []
    if not os.path.isdir(d):
        return found
    for root, dirs, files in os.walk(d):
        for name in list(dirs):
            if os.path.islink(os.path.join(root, name)):
                problems.append((cfg.rel(os.path.join(root, name)), 0, "a symlink; spec.py doesn't follow links"))
                dirs.remove(name)
        dirs.sort()
        for name in sorted(files):
            p = os.path.join(root, name)
            if os.path.islink(p):
                problems.append((cfg.rel(p), 0, "a symlink; spec.py doesn't follow links"))
                continue
            if name.endswith(".md"):
                found.append(p)
    return found


# ---------------------------------------------------------------- lines

def classify(lines):
    """One (kind, level, text) per line. Kinds: blank, text, heading, code, genopen, gen,
    strayclose. Also returns the line of a code block or generated block left open."""
    out, fence, fence_at, gen_at = [], None, None, None
    for i, ln in enumerate(lines):
        if gen_at is not None:
            out.append(("gen", 0, ln))
            if ln.strip() == GEN_CLOSE:
                gen_at = None
            continue
        if fence:
            out.append(("code", 0, ln))
            m = FENCE_RE.match(ln)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not m.group(2).strip():
                fence = None
            continue
        m = FENCE_RE.match(ln)
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence, fence_at = m.group(1), i
            out.append(("code", 0, ln))
            continue
        if GEN_OPEN_RE.match(ln.strip()):
            gen_at = i
            out.append(("genopen", 0, ln))
            continue
        if ln.strip() == GEN_CLOSE:
            out.append(("strayclose", 0, ln))
            continue
        m = HEADING_RE.match(ln)
        if m:
            out.append(("heading", len(m.group(1)), m.group(2) or ""))
            continue
        out.append(("blank" if not ln.strip() else "text", 0, ln))
    return out, (fence_at if fence else None), gen_at


def banned_in(cfg, text):
    return [p for p, rx in cfg.banned_re if rx.search(text)]


def rule_hash(content):
    text = "\n".join(ln.rstrip() for ln in content)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def cites(text):
    for m in CITE_RE.finditer(text):
        yield m.group(1), m.group(2), m.start()


# ---------------------------------------------------------------- spec files

class Rule:
    def __init__(self, rid, prefix, num, statement, start):
        self.id, self.prefix, self.num, self.statement, self.start = rid, prefix, int(num), statement, start
        self.end = start + 1        # past the last non-blank line
        self.boundary = start + 1   # where the next heading, generated block or the end starts

    def content(self, lines):
        return lines[self.start:self.end]


class SpecFile:
    def __init__(self, cfg, path, text, is_oq):
        self.path, self.rel, self.is_oq = path, cfg.rel(path), is_oq
        self.lines = split_lines(text)
        self.title = self.prefix = None
        self.rules = []
        self.errors = []   # (line number from 1, message)
        self.parse(cfg)

    def err(self, i, msg):
        self.errors.append((i + 1, msg))

    def parse(self, cfg):
        kinds, open_fence, open_gen = classify(self.lines)
        first = next((i for i, k in enumerate(kinds) if k[0] != "blank"), None)
        if first is None:
            self.err(0, "empty file: a spec file starts with its title, `# <Title> (<PREFIX>)`")
            return
        k = kinds[first]
        m = TITLE_RE.match(self.lines[first]) if k[0] == "heading" and k[1] == 1 else None
        if not m:
            self.err(first, "the first line must be the title, `# <Title> (<PREFIX>)`")
        else:
            self.title, self.prefix = m.group(1), m.group(2)
            if self.is_oq and self.prefix != OQ:
                self.err(first, "the open questions file's prefix is OQ, not %s" % self.prefix)
            if not self.is_oq and self.prefix == OQ:
                self.err(first, "only the open questions file (%s) uses the prefix OQ" % cfg.open_questions)
        cur, reported = None, False   # reported: this run of text outside a rule has its error

        def close(at):
            if cur:
                cur.boundary = at

        def outside(i):
            if not reported:
                self.err(i, "text outside a rule: every sentence belongs to a rule with an ID")
            return True

        for i, (kind, lvl, txt) in enumerate(kinds):
            if (kind == "heading" and lvl <= 3) or kind == "genopen":
                close(i)
                cur, reported = None, False
            if kind == "heading" and lvl == 1:
                if i != first:
                    self.err(i, "a second title: a spec file has one `#` heading")
            elif kind == "heading" and lvl == 2:
                if LOOKS_LIKE_ID.match(txt):
                    self.err(i, "a rule at level 2: rules are `###` headings")
            elif kind == "heading" and lvl == 3:
                m = RULE_HEAD_RE.match(txt)
                if not m:
                    self.err(i, "a `###` heading must be a rule: `### <PREFIX>-<N>: <statement>`")
                    continue
                cur = Rule(m.group(1), m.group(2), m.group(3), m.group(4), i)
                self.rules.append(cur)
                if self.prefix and m.group(2) != self.prefix:
                    self.err(i, "%s's prefix isn't this file's (%s)" % (m.group(1), self.prefix))
            elif kind == "heading" and LOOKS_LIKE_ID.match(txt):
                self.err(i, "a rule at level %d: rules are `###` headings" % lvl)
            elif kind in ("heading", "text", "code"):
                if cur is None:
                    reported = outside(i)
                else:
                    cur.end = i + 1
            elif kind == "strayclose":
                self.err(i, "`%s` with no opening marker" % GEN_CLOSE)
        close(len(self.lines))
        if open_fence is not None:
            self.err(open_fence, "a code block that never closes")
        if open_gen is not None:
            self.err(open_gen, "a generated block with no `%s`" % GEN_CLOSE)
        if not self.is_oq:
            for i, (kind, _, _) in enumerate(kinds):
                if kind in ("gen", "genopen"):
                    continue
                for p in banned_in(cfg, self.lines[i]):
                    self.err(i, "\"%s\": the spec says only what is true now" % p)


class Spec:
    """Every spec file, every archived change, and the IDs they hold."""

    def __init__(self, cfg, files=None, archive=None, extra_prefixes=()):
        """files: {path: text} instead of the spec folder on disk; archive: {path: Change} instead of the
        archive on disk. The gate passes both, so it never reads the PR's checkout. extra_prefixes: prefixes
        that count as taken though no file or archived change holds them (a file the merge deletes)."""
        self.cfg = cfg
        self.archive = archive
        self.problems = []   # (rel, line, message)
        if files is None:
            files = {}
            for p in md_files(cfg.spec, cfg, self.problems):
                try:
                    files[p] = read_text(p)
                except (OSError, UnicodeDecodeError) as e:
                    self.problems.append((cfg.rel(p), 0, "can't read: %s" % e))
        oq = os.path.join(cfg.spec, cfg.open_questions)
        self.files = [SpecFile(cfg, p, t, p == oq) for p, t in sorted(files.items())]
        self.by_prefix, self.rules = {}, {}
        for f in self.files:
            for ln, msg in f.errors:
                self.problems.append((f.rel, ln, msg))
            if f.prefix:
                if f.prefix in self.by_prefix:
                    self.problems.append((f.rel, 1, "prefix %s is also %s's" % (f.prefix, self.by_prefix[f.prefix].rel)))
                else:
                    self.by_prefix[f.prefix] = f
            for r in f.rules:
                if r.id in self.rules:
                    g, r0 = self.rules[r.id]
                    self.problems.append((f.rel, r.start + 1, "%s is also at %s:%d" % (r.id, g.rel, r0.start + 1)))
                else:
                    self.rules[r.id] = (f, r)
        self.archived = load_archive(cfg, self.problems, archive)
        for rid, (f, r) in self.rules.items():
            how = self.archived.get(rid)
            if how and how[0] == "Removed":
                self.problems.append((f.rel, r.start + 1, "%s was removed by %s; IDs are never reused" % (rid, how[1])))
        self.prefixes = set(self.by_prefix) | {i.split("-")[0] for i in self.archived} | set(extra_prefixes)
        # A rule that cites a rule that doesn't exist.
        for f in self.files:
            for r in f.rules:
                for i in range(r.start, r.end):
                    for pre, num, _ in cites(f.lines[i] if i != r.start else f.lines[i].split(":", 1)[1]):
                        cid = "%s-%s" % (pre, num)
                        if pre in self.prefixes and cid not in self.rules:
                            self.problems.append((f.rel, i + 1, "%s cites %s, %s" % (r.id, cid, self.why_missing(cid))))

    def why_missing(self, rid):
        how = self.archived.get(rid)
        if how and how[0] == "Removed":
            return "which was removed by %s" % how[1]
        if rid.split("-")[1].startswith("0"):
            return "which isn't an ID: no leading zeros"
        return "which isn't a rule in %s" % self.cfg.rel(self.cfg.spec)

    def taken(self, prefix):
        nums = [r.num for (f, r) in self.rules.values() if r.prefix == prefix]
        nums += [int(i.split("-")[1]) for i in self.archived if i.split("-")[0] == prefix]
        return nums


def load_archive(cfg, problems, archive=None):
    """Each ID an archived change added, modified or removed: id -> (section, archive file).
    archive: {path: Change}, already parsed; without it, the archive on disk."""
    if archive is None:
        archive = {}
        for p in md_files(cfg.archive, cfg, problems):
            try:
                archive[p] = Change(cfg, p, read_text(p))
            except (OSError, UnicodeDecodeError) as e:
                problems.append((cfg.rel(p), 0, "can't read: %s" % e))
    out = {}
    for p in archive:
        for e in archive[p].entries:
            if out.get(e.id, ("",))[0] != "Removed":
                out[e.id] = (e.section, cfg.rel(p))
    return out


# ---------------------------------------------------------------- change files

class Entry:
    def __init__(self, section, rid, statement, at):
        self.section, self.id, self.statement, self.at = section, rid, statement, at
        self.prefix = rid.split("-")[0]
        self.after = self.base = self.reason = None
        self.meta_lines = []   # indexes of spec-* comment lines
        self.content = []      # Added and Modified: the rule as it will read, heading first


class Op:
    """One `## Restructure` line. kind: retitle, rename, add, move (a rule), move file or delete. target: a
    file's name in the spec folder, or for a move a rule ID. names: retitle and rename (old, new); add (new,);
    move file (new path,). place, for add and move: ("start",), ("end",), ("after", ID), ("section start",
    name) or ("section end", name)."""

    def __init__(self, kind, at, target, names=(), place=None):
        self.kind, self.at, self.target, self.names, self.place = kind, at, target, names, place

    def label(self):
        return "%s (Restructure)" % self.target


def name_problem(name):
    """Why a name in a restructure line can't be one, or None."""
    if name != name.strip():
        return "has a space at its start or end"
    if any(unicodedata.category(c) in NAME_CATEGORIES or any(a <= ord(c) <= b for a, b in IGNORABLE) for c in name):
        return "holds a control, format, private-use or invisible character"
    if CLOSING_HASHES_RE.search(name):
        return "ends in `#`s, which Markdown drops from a heading"
    if "<" in name or ">" in name or "&" in name:
        return "holds `<`, `>` or `&`, which Markdown can read as markup or a character reference"
    if unicodedata.normalize("NFC", name) != name:
        return "isn't in Unicode's composed form (NFC)"
    return None


class Change:
    def __init__(self, cfg, path, text):
        self.path, self.rel = path, cfg.rel(path)
        self.lines = split_lines(text)
        self.title = self.issue = None
        self.new_files = []   # (name, title, prefix, line index)
        self.entries = []
        self.restructure = []   # Op, in the change's order
        self.errors = []
        self.base_errors = 0   # how many of errors are about spec-base alone, which stamp fixes
        self.parse(cfg)

    def err(self, i, msg, base=False):
        self.errors.append((i + 1, msg, base))

    def parse(self, cfg):
        kinds, open_fence, open_gen = classify(self.lines)
        n = len(self.lines)
        nonblank = [i for i, k in enumerate(kinds) if k[0] != "blank"]
        if not nonblank:
            self.err(0, "empty change")
            return
        t = nonblank[0]
        if kinds[t][0] == "heading" and kinds[t][1] == 1 and kinds[t][2]:
            self.title = kinds[t][2]
        else:
            self.err(t, "a change starts with its title, `# <title>`")
        nxt = nonblank[1] if len(nonblank) > 1 else None
        if nxt is not None and ISSUE_RE.match(self.lines[nxt].strip()):
            self.issue = ISSUE_RE.match(self.lines[nxt].strip()).group(1)
        else:
            self.err(nxt if nxt is not None else t, "`Issue: #N` (or the issue's URL) goes on its own line after the title")
        section, seen, entry, stray = None, set(), None, False
        for i, (kind, lvl, txt) in enumerate(kinds):
            if i == t or i == nxt:
                continue
            if kind == "heading" and lvl == 1:
                self.err(i, "a second title")
                continue
            if kind == "heading" and lvl == 2:
                entry, stray = None, False
                if txt not in SECTIONS:
                    self.err(i, "unknown section `## %s`: sections are %s" % (txt, ", ".join(SECTIONS)))
                    section = "?"
                elif txt in seen:
                    self.err(i, "a second `## %s` section" % txt)
                    section = "?"
                else:
                    section = txt
                    seen.add(txt)
                continue
            if section is None:
                if kind == "heading" and lvl == 3:
                    self.err(i, "a rule before any section: put it under `## Added`, `## Modified` or `## Removed`")
                elif kind in ("genopen", "gen"):
                    self.err(i, "a change can't hold a generated block")
                continue   # the summary
            if section == "?":
                continue
            if kind in ("genopen", "gen", "strayclose"):
                self.err(i, "a change can't hold a generated block")
                continue
            if section == "New files":
                if kind == "blank":
                    continue
                m = NEW_FILE_RE.match(self.lines[i])
                if not m:
                    self.err(i, "a new file is `- <name>.md: <Title> (<PREFIX>)`")
                else:
                    self.new_files.append((m.group(1), m.group(2), m.group(3), i))
                continue
            if section == "Restructure":
                if kind == "blank":
                    continue
                op = parse_op(self.lines[i], i) if kind == "text" else None
                if op is None:
                    self.err(i, RESTRUCTURE_FORMS)
                else:
                    self.restructure.append(op)
                continue
            if kind == "heading" and lvl == 3:
                stray = False
                rx = BARE_ID_RE if section == "Removed" else RULE_HEAD_RE
                m = rx.match(txt)
                if not m:
                    self.err(i, "a %s rule's heading is `### %s`" % (
                        section, "<ID>" if section == "Removed" else "<PREFIX>-<N>: <statement>"))
                    entry = None
                    stray = True
                    continue
                entry = Entry(section, m.group(1), m.group(4) if section != "Removed" else None, i)
                entry.content = [self.lines[i]] if section != "Removed" else []
                self.entries.append(entry)
                j = i + 1
                while j < n and kinds[j][0] == "text" and META_RE.match(self.lines[j].strip()):
                    mm = META_RE.match(self.lines[j].strip())
                    entry.meta_lines.append(j)
                    if getattr(entry, mm.group(1)) is not None:
                        self.err(j, "a second spec-%s" % mm.group(1))
                    setattr(entry, mm.group(1), mm.group(2))
                    j += 1
                continue
            if entry is None:
                if kind != "blank" and not stray:
                    self.err(i, "text in `## %s` outside a rule" % section)
                    stray = True
                continue
            if i in entry.meta_lines:
                continue
            if kind == "text" and META_RE.match(self.lines[i].strip()):
                self.err(i, "a spec-* comment goes straight after the rule's heading")
                continue
            if section == "Removed":
                if kind == "blank":
                    continue
                if REASON_RE.match(self.lines[i]) and entry.reason is None:
                    entry.reason = self.lines[i][len("Reason:"):].strip()
                else:
                    self.err(i, "a Removed rule has only its spec-base and one `Reason:` line")
                continue
            entry.content.append(self.lines[i])
        if open_fence is not None:
            self.err(open_fence, "a code block that never closes")
        if open_gen is not None:
            self.err(open_gen, "a change can't hold a generated block")
        if not self.entries and not self.restructure:
            self.err(t, "a change has at least one rule under `## Added`, `## Modified` or `## Removed`, "
                        "or a line under `## Restructure`")
        ids = {}
        for e in self.entries:
            while e.content and not e.content[-1].strip():
                e.content.pop()
            if e.id in ids:
                self.err(e.at, "%s is also under `## %s`: a rule appears once in a change" % (e.id, ids[e.id]))
            ids.setdefault(e.id, e.section)
            if e.id.split("-")[1].startswith("0"):
                self.err(e.at, "%s: an ID has no leading zeros" % e.id)
            if e.section == "Added":
                if e.base is not None:
                    self.err(e.at, "%s: an Added rule has no spec-base" % e.id)
                if e.after is not None and not BARE_ID_RE.match(e.after):
                    self.err(e.at, "%s: spec-after names a rule ID, not %r" % (e.id, e.after))
            else:
                if e.after is not None:
                    self.err(e.at, "%s: only an Added rule has spec-after" % e.id)
                if e.base is None:
                    self.err(e.at, "%s: no spec-base; run spec.py stamp" % e.id, base=True)
                elif not HEX8_RE.match(e.base):
                    self.err(e.at, "%s: spec-base is 8 hex digits, not %r" % (e.id, e.base), base=True)
            if e.section == "Removed" and e.reason is None:
                self.err(e.at, "%s: a Removed rule needs a `Reason:` line" % e.id)
            if e.section != "Removed" and e.prefix != OQ:
                for line in e.content:
                    for p in banned_in(cfg, line):
                        self.err(e.at, "%s: \"%s\": the spec says only what is true now" % (e.id, p))
        names = set()
        for name, _, prefix, i in self.new_files:
            if ".." in name.split("/") or name.startswith("/"):
                self.err(i, "%s: a new file's name stays inside the spec folder" % name)
            elif "." in name.split("/") or "" in name.split("/"):
                self.err(i, "%s: a new file's name has no empty or `.` folder" % name)
            if name.lower() in names:
                self.err(i, "%s is listed twice (names are compared without case)" % name)
            names.add(name.lower())
            if prefix == OQ:
                self.err(i, "%s: OQ is the open questions file's prefix" % name)
        self.check_restructure(cfg)

    def check_restructure(self, cfg):
        """The checks a restructure line passes on its own, before merge holds it against the spec."""
        removed = {e.id for e in self.entries if e.section == "Removed"}
        moved = {}
        fate = {}       # a file a line moved or deleted -> (line, what became of it)
        landed = {}     # fold of a move's new path -> line
        new_files = {fold(n[0]): n[0] for n in self.new_files}
        oq = fold(cfg.open_questions)
        for op in self.restructure:
            i, who = op.at, op.label()
            paths = [op.target] + list(op.names) if op.kind == "move file" else [op.target]
            if op.kind != "move":
                for path in paths:
                    parts = path.split("/")
                    if ".." in parts or "." in parts or "" in parts:
                        self.err(i, "%s: a file's name stays inside the spec folder, with no empty, `.` or `..` "
                                    "folder" % who)
                if op.target in fate:
                    ln, what = fate[op.target]
                    self.err(i, "%s: %s %s on line %d%s" % (
                        who, op.target, what, ln + 1,
                        ": a file moves or is deleted once in a change" if op.kind in ("move file", "delete")
                        else "; name it by its new path" if what.startswith("moves") else ""))
            if op.kind in ("move file", "delete"):
                self.check_file_op(cfg, op, fate, landed, new_files, oq)
            new = op.names[-1:] if op.kind in ("retitle", "rename", "add") else ()
            named = (list(op.names) if op.kind != "move file" else []) + (
                [op.place[1]] if op.place and op.place[0].startswith("section") else [])
            for name in named:
                why = name_problem(name)
                if why:
                    self.err(i, "%s: `%s` %s" % (who, name, why))
            for name in new:
                label = TITLE_NAME_RE.match(name).group(1) if op.kind == "retitle" and TITLE_NAME_RE.match(name) else name
                if len(label) > MAX_NAME:
                    self.err(i, "%s: a name is at most %d characters: a heading is a label, and behavior goes in a "
                                "rule" % (who, MAX_NAME))
                if label.endswith((".", "!", "?", ";")):
                    self.err(i, "%s: `%s` ends like a sentence: a heading is a label, and behavior goes in a rule" % (
                        who, name))
                if op.target != cfg.open_questions:
                    for p in banned_in(cfg, name):
                        self.err(i, "%s: \"%s\": the spec says only what is true now" % (who, p))
            if op.kind == "retitle":
                old, newt = (TITLE_NAME_RE.match(n) for n in op.names)
                if not old or not newt:
                    self.err(i, "%s: a title is `<Title> (<PREFIX>)`" % who)
                elif old.group(2) != newt.group(2):
                    self.err(i, "%s: a title keeps its prefix (%s, not %s): a rule moves to another prefix only "
                                "as a removal plus an addition with a new ID" % (who, old.group(2), newt.group(2)))
                elif op.names[0] == op.names[1]:
                    self.err(i, "%s: the new title is the old one" % who)
            elif op.kind in ("rename", "add"):
                if LOOKS_LIKE_ID.match(op.names[-1]):
                    self.err(i, "%s: `%s` looks like a rule; a section's name doesn't start with an ID" % (
                        who, op.names[-1]))
                if op.kind == "rename" and op.names[0] == op.names[1]:
                    self.err(i, "%s: the new name is the old one" % who)
            if op.kind == "move":
                if op.target in moved:
                    self.err(i, "%s: %s is also moved on line %d: a rule moves once in a change" % (
                        who, op.target, moved[op.target] + 1))
                moved.setdefault(op.target, i)
                if op.target in removed:
                    self.err(i, "%s: %s is under `## Removed`" % (who, op.target))
            if op.place and op.place[0] == "after":
                if op.place[1] == op.target:
                    self.err(i, "%s: a rule can't go after itself" % who)
                elif op.kind == "move" and op.place[1].split("-")[0] != op.target.split("-")[0]:
                    self.err(i, "%s: %s is in another file: a rule moves only within its file; to another, "
                                "remove it and add it with a new ID" % (who, op.place[1]))

    def check_file_op(self, cfg, op, fate, landed, new_files, oq):
        """A `move to` or `delete` line's own checks, against the lines above it and the change's New files."""
        i, who, f = op.at, op.label(), op.target
        if fold(f) in landed:
            self.err(i, "%s: %s is where line %d moves a file: a file moves or is deleted once in a change; "
                        "do the rest in another change" % (who, f, landed[fold(f)] + 1))
        if fold(f) == oq:
            self.err(i, "%s: the open questions file stays where the config names it" % who)
        if fold(f) in new_files:
            self.err(i, "%s: %s is a new file in this change: give it the name you want under `## New files`"
                        % (who, f))
        if op.kind == "delete":
            fate.setdefault(f, (i, "is deleted"))
            return
        new = op.names[0]
        fate.setdefault(f, (i, "moves to %s" % new))
        if new == f:
            self.err(i, "%s: the new path is the old one" % who)
        elif fold(new) == fold(f):
            self.err(i, "%s: %s differs from %s only in case or Unicode form, which a Mac's disk can't tell "
                        "apart: move it to another name in this change and back in another" % (who, new, f))
        if fold(new) == oq:
            self.err(i, "%s: %s is the open questions file's name" % (who, new))
        if fold(new) in new_files:
            self.err(i, "%s: %s is also a new file under `## New files`" % (who, new_files[fold(new)]))
        if fold(new) in landed:
            self.err(i, "%s: line %d moves a file to %s too" % (who, landed[fold(new)] + 1, new))
        landed.setdefault(fold(new), i)


def parse_op(line, i):
    m = RETITLE_RE.match(line)
    if m:
        return Op("retitle", i, m.group(1), (m.group(2), m.group(3)))
    m = RENAME_RE.match(line)
    if m:
        return Op("rename", i, m.group(1), (m.group(2), m.group(3)))
    m = ADD_SECTION_RE.match(line)
    if m:
        place = ((m.group(3),) if m.group(3) else ("after", m.group(4)) if m.group(4)
                 else ("section end", m.group(5)))
        return Op("add", i, m.group(1), (m.group(2),), place)
    m = MOVE_RE.match(line)
    if m:
        place = ("after", m.group(2)) if m.group(2) else ("section %s" % m.group(3), m.group(4))
        return Op("move", i, m.group(1), (), place)
    m = MOVE_FILE_RE.match(line)
    if m:
        return Op("move file", i, m.group(1), (m.group(2),))
    m = DELETE_RE.match(line)
    if m:
        return Op("delete", i, m.group(1))
    return None


def in_flight(cfg):
    problems = []
    out = []
    if os.path.isdir(cfg.changes):
        for name in sorted(os.listdir(cfg.changes)):
            p = os.path.join(cfg.changes, name)
            if os.path.islink(p):
                problems.append((cfg.rel(p), 0, "a symlink; spec.py doesn't follow links"))
            elif name.endswith(".md") and os.path.isfile(p):
                out.append(p)
    return out, problems


def load_change(cfg, arg):
    p = os.path.realpath(arg)
    if os.path.islink(os.path.abspath(arg)):
        die("%s is a symlink" % arg)
    if os.path.dirname(p) != cfg.changes or not p.endswith(".md"):
        die("%s isn't a change: a change is a .md file directly in %s" % (arg, cfg.rel(cfg.changes)))
    try:
        return Change(cfg, p, read_text(p))
    except (OSError, UnicodeDecodeError) as e:
        die("can't read %s: %s" % (arg, e))


def report(problems):
    for rel, ln, msg in problems:
        print(shown("%s:%d: %s" % (rel, ln, msg) if ln else "%s: %s" % (rel, msg)))


# ---------------------------------------------------------------- commands

def cmd_lint(cfg, args):
    spec = Spec(cfg)
    problems = list(spec.problems)
    if not spec.files:
        problems.append((cfg.rel(cfg.spec), 0, "no spec files"))
    paths, p2 = in_flight(cfg)
    problems += p2
    for p in paths:
        try:
            ch = Change(cfg, p, read_text(p))
        except (OSError, UnicodeDecodeError) as e:
            problems.append((cfg.rel(p), 0, "can't read: %s" % e))
            continue
        problems += [(ch.rel, ln, msg) for ln, msg, _ in ch.errors]
    report(problems)
    nrules = sum(len(f.rules) for f in spec.files)
    print("lint: %d spec files, %d rules, %d changes in flight: %s" % (
        len(spec.files), nrules, len(paths), "%d problems" % len(problems) if problems else "clean"))
    return 1 if problems else 0


def scan_targets(cfg, paths):
    if paths:
        out = []
        for a in paths:
            if os.path.isdir(a):
                for root, dirs, files in os.walk(a):
                    dirs[:] = sorted(d for d in dirs if d not in (".git", "node_modules"))
                    out += [os.path.join(root, f) for f in sorted(files)]
            else:
                out.append(a)
        return out
    if not cfg.cite:
        die("nothing to scan: name files or folders, or set \"cite\" in the config")
    out = []
    for root, dirs, files in os.walk(cfg.base):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "node_modules"))
        for f in sorted(files):
            p = os.path.join(root, f)
            rel = os.path.relpath(p, cfg.base).replace(os.sep, "/")
            if any(rx.match(rel) for rx in cfg.cite) and not under(os.path.realpath(p), cfg.spec):
                out.append(p)
    return out


def cmd_refs(cfg, args):
    spec = Spec(cfg)
    known = set(spec.rules)
    prefixes = set(spec.prefixes)
    if args.pending:
        paths, _ = in_flight(cfg)
        for p in paths:
            try:
                ch = Change(cfg, p, read_text(p))
            except (OSError, UnicodeDecodeError):
                continue
            known |= {e.id for e in ch.entries if e.section == "Added"}
            prefixes |= {e.prefix for e in ch.entries} | {nf[2] for nf in ch.new_files}
    named = set(a for a in args.paths if not os.path.isdir(a))
    targets = [(t, t) for t in scan_targets(cfg, args.paths)]
    if args.pr_body:
        targets.append((args.pr_body, "PR body"))
        named.add(args.pr_body)
    bad, total, files = 0, 0, 0
    for path, label in targets:
        if os.path.islink(path) or not os.path.isfile(path):
            if path in named:
                print(shown("%s: can't read: not a regular file" % label))
                bad += 1
            continue
        try:
            with open(path, "rb") as f:
                data = f.read(MAX_READ)
        except OSError as e:
            print(shown("%s: can't read: %s" % (label, e)))
            bad += 1
            continue
        if b"\0" in data[:8192]:
            continue
        files += 1
        where = label if label == "PR body" else os.path.relpath(path)
        for n, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            for pre, num, _ in cites(line):
                if pre not in prefixes:
                    continue
                total += 1
                rid = "%s-%s" % (pre, num)
                if rid not in known:
                    bad += 1
                    print(shown("%s:%d: %s, %s" % (where, n, rid, spec.why_missing(rid))))
    print("refs: %d citations in %d files: %s" % (total, files, "%d unknown" % bad if bad else "all exist"))
    return 1 if bad else 0


def find_rule(spec, rid):
    return spec.rules.get(rid, (None, None))


def cmd_stamp(cfg, args):
    ch = load_change(cfg, args.change)
    spec = Spec(cfg)
    other = [(ch.rel, ln, msg) for ln, msg, base in ch.errors if not base]
    if other:
        report(other)
        print("stamp: nothing written; fix the change first")
        return 1
    lines = list(ch.lines)
    edits, missing = [], []
    for e in ch.entries:
        if e.section == "Added":
            continue
        f, r = find_rule(spec, e.id)
        if not r:
            missing.append("%s (%s): %s" % (e.id, e.section, spec.why_missing(e.id).replace("which ", "")))
            continue
        h = rule_hash(r.content(f.lines))
        edits.append((e, h))
    if missing:
        for m in missing:
            print("%s: %s" % (ch.rel, m))
        print("stamp: nothing written")
        return 1
    for e, h in sorted(edits, key=lambda x: -x[0].at):
        for j in sorted((j for j in e.meta_lines if "spec-base" in lines[j]), reverse=True):
            del lines[j]
        lines.insert(e.at + 1, "<!-- spec-base: %s -->" % h)
        print("%s: %s" % (e.id, h if e.base != h else "%s (unchanged)" % h))
    write(ch.path, lines)
    return 0


def cmd_diff(cfg, args):
    ch = load_change(cfg, args.change)
    spec = Spec(cfg)
    rc = 0
    for e in ch.entries:
        f, r = find_rule(spec, e.id)
        if e.section == "Added":
            print("+++ %s (Added, to the %s file)" % (e.id, e.prefix))
            for ln in e.content:
                print(shown("+" + ln))
        elif not r:
            print(shown("??? %s (%s): %s" % (e.id, e.section, spec.why_missing(e.id).replace("which ", ""))))
            rc = 1
        else:
            now = r.content(f.lines)
            if e.base and rule_hash(now) != e.base:
                print("!!! %s changed after this change was stamped (base %s, now %s)" % (e.id, e.base, rule_hash(now)))
            after = e.content if e.section == "Modified" else []
            for ln in difflib.unified_diff(now, after, "%s:%d %s now" % (f.rel, r.start + 1, e.id),
                                           "%s %s (%s)" % (ch.rel, e.id, e.section), lineterm="", n=99):
                print(shown(ln))
        print()
    if ch.restructure:
        fails, result = plan_merge(cfg, spec, ch, DiskView(cfg.spec))
        if fails:
            print(shown("??? %s: the merge would refuse it:" % ch.rel))
            for f in fails:
                print("  " + shown(f.rstrip()))
            return 1
        moves = file_moves(cfg, ch)
        final, back = dict(moves), {new: old for old, new in moves if new}
        for old, new in moves:
            print(shown("%s %s (Restructure)" % (cfg.rel(old), "moves to %s" % cfg.rel(new) if new else "is deleted")))
        if moves:
            print()
        paths = []
        for op in ch.restructure:
            if op.kind == "move":
                f = spec.by_prefix.get(op.target.split("-")[0])
                p = f.path if f else next((os.path.join(cfg.spec, n[0]) for n in ch.new_files
                                           if n[2] == op.target.split("-")[0]), None)
            else:
                p = os.path.join(cfg.spec, op.target)
                p = back.get(p, p)
            if p and p not in paths:
                paths.append(p)
        old = {f.path: f.lines for f in spec.files}
        for p in paths:
            before, q = old.get(p, []), final.get(p, p)
            after = [] if q is None else split_lines(result[q]) if q in result else before
            out = list(difflib.unified_diff(Outline(before).marks(before), Outline(after).marks(after),
                                            "%s outline now" % cfg.rel(p),
                                            "%s outline after %s" % (cfg.rel(q), ch.rel) if q else
                                            "%s deleted by %s" % (cfg.rel(p), ch.rel), lineterm="", n=99))
            for ln in out:
                print(shown(ln))
            if out:
                print()
    return rc


class Chunk:
    def __init__(self, lines, rule_id=None, trailing=0):
        self.lines, self.rule_id, self.trailing = lines, rule_id, trailing


def chunks_of(f):
    out, pos = [], 0
    for r in f.rules:
        if r.start > pos:
            out.append(Chunk(f.lines[pos:r.start]))
        out.append(Chunk(f.lines[r.start:r.end], r.id, r.boundary - r.end))
        pos = r.boundary
    if pos < len(f.lines):
        out.append(Chunk(f.lines[pos:]))
    return out


def render(chunks):
    lines = []
    for c in chunks:
        lines += c.lines + [""] * c.trailing
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines) + "\n"


class Outline:
    """Where a spec file's title, `##` sections and rules are, by classify()'s kinds, so a heading inside a
    code block or a generated block never counts. rules: id -> (start, end past its last non-blank line,
    boundary where the next heading, generated block or the end starts)."""

    def __init__(self, lines):
        kinds, _, _ = classify(lines)
        self.n = len(lines)
        self.title, self.sections, self.rules, cur = None, [], {}, None
        for i, (kind, lvl, txt) in enumerate(kinds):
            if (kind == "heading" and lvl <= 3) or kind == "genopen":
                if cur:
                    self.rules[cur[0]] = (cur[1], cur[2], i)
                cur = None
            if kind == "heading" and lvl == 1 and self.title is None:
                self.title = (i, txt)
            elif kind == "heading" and lvl == 2:
                self.sections.append((i, txt))
            elif kind == "heading" and lvl == 3:
                m = RULE_HEAD_RE.match(txt)
                if m:
                    cur = [m.group(1), i, i + 1]
            elif kind in ("heading", "text", "code") and cur:
                cur[2] = i + 1
        if cur:
            self.rules[cur[0]] = (cur[1], cur[2], self.n)

    def named(self, name):
        """(the line of the one section named exactly name or None, how many sections it names but for case
        or Unicode form)."""
        exact = [i for i, n in self.sections if n == name]
        return (exact[0] if len(exact) == 1 else None), sum(1 for _, n in self.sections if fold(n) == fold(name))

    def section_end(self, at):
        """Where the section whose heading is at line `at` ends: the next `##` heading, or the end of the file."""
        return next((i for i, _ in self.sections if i > at), self.n)

    def marks(self, lines):
        """The title, `##` and rule headings, as `diff` shows a file's outline."""
        out = [(self.title[0], lines[self.title[0]].strip())] if self.title else []
        out += [(i, "## " + n) for i, n in self.sections]
        out += [(s, "### " + rid) for rid, (s, _, _) in self.rules.items()]
        return [t for _, t in sorted(out)]


def put(lines, at, block):
    """lines with block put in at line `at`, or with nothing when block is empty, and the blank lines around
    that spot made one (none at the end of the file)."""
    a = at
    while a > 0 and not lines[a - 1].strip():
        a -= 1
    b = at
    while b < len(lines) and not lines[b].strip():
        b += 1
    mid = ([""] if a > 0 and block else []) + block + ([""] if b < len(lines) else [])
    return lines[:a] + mid + lines[b:]


def restructure(cfg, spec, ch, chunks, file_of, removed, touched, gone, view, made):
    """Applies ch's `## Restructure` lines in order to chunks, after every other edit, and adds to gone each
    path a line moves or deletes a file from. made: the names, in the spec folder, of the files New files and
    moves create. Returns the refusals."""
    fails, cur = [], {}
    moved = {op.target for op in ch.restructure if op.kind == "move"}

    def lines_of(p):
        if p not in cur:
            cur[p] = split_lines(render(chunks[p]))
        return cur[p]

    def section(o, rel, name, who):
        at, count = o.named(name)
        if count > 1:
            fails.append("%s: `%s` names %d sections in %s; a change can't tell them apart" % (who, name, count, rel))
        elif at is None:
            fails.append("%s: no section `%s` in %s" % (who, name, rel))
        else:
            return at
        return None

    def place(o, rel, op, who):
        kind = op.place[0]
        if kind == "start":
            return o.title[0] + 1
        if kind == "end":
            return o.n
        if kind == "after":
            rid = op.place[1]
            if rid in o.rules:
                return o.rules[rid][2]
            fails.append("%s: after %s, %s" % (who, rid, "which this change removes" if rid in removed else
                                               "which isn't a rule in %s" % rel))
            return None
        at = section(o, rel, op.place[1], who)
        if at is None:
            return None
        return at + 1 if kind == "section start" else o.section_end(at)

    for op in ch.restructure:
        who = op.label()
        if op.kind == "move":
            p = file_of.get(op.target.split("-")[0])
            if p is None or op.target not in Outline(lines_of(p)).rules:
                fails.append("%s: %s, %s" % (who, op.target, "which this change removes" if op.target in removed
                                              else spec.why_missing(op.target)))
                continue
        else:
            p = os.path.join(cfg.spec, op.target)
            if p not in chunks:
                fails.append("%s: no spec file %s" % (who, cfg.rel(p)))
                continue
        rel, lines = cfg.rel(p), lines_of(p)
        o = Outline(lines)
        if op.kind in ("move file", "delete"):
            if any(GEN_OPEN_RE.match(ln.strip()) or ln.strip() == GEN_CLOSE for ln in lines):
                fails.append("%s: %s holds a generated block (a `spec-generated` marker), which spec.py doesn't "
                             "move or delete" % (who, rel))
                continue
            prefix = next((x for x, q in file_of.items() if q == p), None)
            if op.kind == "delete":
                kinds = classify(lines)[0]
                if o.rules:
                    fails.append("%s: %s still holds %s: remove %s under `## Removed`" % (
                        who, rel, ", ".join(sorted(o.rules, key=lambda r: o.rules[r][0])),
                        "it" if len(o.rules) == 1 else "them"))
                    continue
                if any(k != "blank" and not (k == "heading" and lvl in (1, 2)) for k, lvl, _ in kinds):
                    fails.append("%s: %s holds more than its title and `##` headings" % (who, rel))
                    continue
                file_of.pop(prefix, None)
            else:
                new = os.path.join(cfg.spec, op.names[0])
                there = view.respelled(new, cfg.spec)
                blocked = blocked_path(cfg.spec, op.names[0], made, view)
                if not under(view.resolve(new), cfg.spec):
                    fails.append("%s: %s leads outside %s" % (who, op.names[0], cfg.rel(cfg.spec)))
                    continue
                if view.lexists(new) or new in chunks:
                    fails.append("%s: %s already exists (names are compared as a Mac's disk compares them: "
                                 "case and Unicode form ignored)" % (who, cfg.rel(new)))
                    continue
                if there:
                    fails.append("%s: the folder %s is %s on disk; spell it the same" % (
                        who, cfg.rel(there[0]), cfg.rel(there[1])))
                    continue
                if blocked:
                    fails.append("%s: %s is a file, not a folder" % (who, blocked))
                    continue
                chunks[new], cur[new] = chunks[p], lines
                touched.add(new)
                if prefix:
                    file_of[prefix] = new
            del chunks[p]
            cur.pop(p)
            touched.discard(p)
            gone.add(p)
        elif op.kind == "retitle":
            if o.title is None or o.title[1] != op.names[0]:
                fails.append("%s: %s's title is `%s`, not `%s`" % (who, rel, o.title[1] if o.title else "", op.names[0]))
                continue
            lines[o.title[0]] = "# " + op.names[1]
        elif op.kind == "rename":
            at = section(o, rel, op.names[0], who)
            if at is None:
                continue
            if any(fold(n) == fold(op.names[1]) for i, n in o.sections if i != at):
                fails.append("%s: %s already has a section `%s`" % (who, rel, op.names[1]))
                continue
            lines[at] = "## " + op.names[1]
        elif op.kind == "add":
            if o.named(op.names[0])[1]:
                fails.append("%s: %s already has a section `%s`" % (who, rel, op.names[0]))
                continue
            at = place(o, rel, op, who)
            if at is None:
                continue
            cur[p] = put(lines, at, ["## " + op.names[0]])
        else:
            start, end, boundary = o.rules[op.target]
            body = lines[start:end]
            rest = put(lines[:start] + lines[boundary:], start, [])
            at = place(Outline(rest), rel, op, who)
            if at is None:
                continue
            cur[p] = put(rest, at, body)
    for e in ch.entries:
        if e.section == "Added" and e.after in moved and e.id not in moved:
            fails.append("%s (Restructure): %s is %s's spec-after; move %s too, or point its spec-after at a rule "
                         "that stays" % (e.after, e.after, e.id, e.id))
    for p, lines in cur.items():
        if lines != split_lines(render(chunks[p])):
            chunks[p] = [Chunk(lines)]
            touched.add(p)
    return fails


def file_mode(path):
    """path's permission bits, or a new file's under the umask when path is None or doesn't exist."""
    if path and os.path.exists(path):
        return stat.S_IMODE(os.stat(path).st_mode)
    umask = os.umask(0)
    os.umask(umask)
    return 0o666 & ~umask


def write_temp(path, text):
    """Writes text to a new temp file beside path and returns its name. Refuses when path is a link."""
    if os.path.islink(path):
        raise OSError("%s is a symlink; spec.py doesn't write through links" % path)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".spec-", suffix=".tmp")
    try:
        os.fchmod(fd, file_mode(path))
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    except BaseException:
        os.unlink(tmp)
        raise
    return tmp


def create(path, text, mode):
    """Writes text to path, which mustn't exist: never overwrites a file and never follows a link. Returns
    the new file's (device, inode), so undoing it removes only that file."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        os.fchmod(fd, mode)
        st = os.fstat(fd)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            fd = None
            f.write(text)
    except BaseException:
        if fd is not None:
            os.close(fd)
        os.unlink(path)
        raise
    return st.st_dev, st.st_ino


def unmake(path, ident):
    """Removes a file create() made, unless something else now stands at path."""
    try:
        st = os.lstat(path)
        if (st.st_dev, st.st_ino) == ident:
            os.unlink(path)
    except OSError:
        pass


def write(path, lines_or_text):
    text = lines_or_text if isinstance(lines_or_text, str) else "\n".join(lines_or_text) + "\n"
    os.replace(write_temp(path, text), path)


def fold(p):
    """A path as a Mac's disk compares it: case and Unicode form ignored."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", p).casefold())


class View:
    """The files and folders a merge plans against, compared as a Mac compares paths (case and Unicode form
    ignored), so merge refuses the same names on any disk, and the gate's replay what merge refuses."""

    def add(self, p, folder):
        (self.dirs if folder else self.files).setdefault(fold(p), set()).add(p)

    def lexists(self, p):
        return fold(p) in self.files or fold(p) in self.dirs

    def not_a_folder(self, p):
        return fold(p) in self.files

    def respelled(self, p, top):
        """The first folder on p's path below top that exists only under another spelling, as (wanted, there),
        or None."""
        rel = os.path.relpath(os.path.dirname(p), top)
        d = top
        for part in ([] if rel == "." else rel.split(os.sep)):
            d = os.path.join(d, part)
            there = self.dirs.get(fold(d))
            if there and d not in there:
                return d, sorted(there)[0]
        return None


class DiskView(View):
    """merge's view of the spec folder: the disk, links resolved."""
    archive_needed = False

    def __init__(self, top):
        self.files, self.dirs = {}, {}
        for root, dirs, files in os.walk(top):
            for name in dirs:
                self.add(os.path.join(root, name), not os.path.islink(os.path.join(root, name)))
            for name in files:
                self.add(os.path.join(root, name), False)

    def resolve(self, p):
        return os.path.realpath(p)

    def lexists(self, p):
        return os.path.lexists(p) or View.lexists(self, p)

    def not_a_folder(self, p):
        return (os.path.lexists(p) and not os.path.isdir(p)) or os.path.islink(p) or View.not_a_folder(self, p)


class TreeView(View):
    """The gate's view of the spec folder: the paths of a git tree, never the disk."""
    archive_needed = True

    def __init__(self, paths):
        self.files, self.dirs = {}, {}
        for p in paths:
            self.add(p, False)
            d = os.path.dirname(p)
            while d and d != os.path.dirname(d):
                self.add(d, True)
                d = os.path.dirname(d)

    def resolve(self, p):
        return os.path.normpath(p)


def plan_merge(cfg, spec, ch, view, extra=()):
    """What merging ch into spec writes: (refusals, {path: text} for each file it touches, None for each file
    it moves or deletes a file from). Writes nothing. extra: refusals the caller found, listed after the
    change's own."""
    if view.archive_needed and spec.archive is None:
        raise RuntimeError("plan_merge on a tree needs the spec's archive in memory")
    fails = []
    if spec.problems:
        fails += ["the spec doesn't lint clean before the merge:"]
        fails += ["  %s:%d: %s" % (rel, ln, msg) if ln else "  %s: %s" % (rel, msg) for rel, ln, msg in spec.problems]
    fails += ["line %d: %s" % (ln, msg) for ln, msg, _ in ch.errors]
    fails += list(extra)
    if ch.errors or spec.problems:
        return fails, {}

    # Plan every edit on copies of the files, checking as we go.
    chunks = {f.path: chunks_of(f) for f in spec.files}
    file_of = {p: f.path for p, f in spec.by_prefix.items()}
    created = []
    made = [(n[0], "%s (New files)" % n[0]) for n in ch.new_files] + [
        (op.names[0], op.label()) for op in ch.restructure if op.kind == "move file"]
    new_names = [name for name, _ in made]
    spelled = {}
    for name, who in made:
        parts = name.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            sub = "/".join(parts[:i])
            first = spelled.setdefault(fold(sub), sub)
            if first != sub:
                why = "%s: the folder %s%s, but another of this change's new paths spells it %s; spell it the " \
                      "same" % (who, sub, "" if who.startswith(name + " ") else " in " + name, first)
                if why not in fails:
                    fails.append(why)
    for name, title, prefix, _ in ch.new_files:
        target = view.resolve(os.path.join(cfg.spec, name))
        there = view.respelled(os.path.join(cfg.spec, name), cfg.spec)
        if not under(target, cfg.spec):
            fails.append("%s: leads outside %s" % (name, cfg.rel(cfg.spec)))
        elif view.lexists(os.path.join(cfg.spec, name)):
            fails.append("%s (New files): %s already exists (names are compared as a Mac's disk compares them: "
                         "case and Unicode form ignored)" % (name, cfg.rel(os.path.join(cfg.spec, name))))
        elif there:
            fails.append("%s (New files): the folder %s is %s on disk; spell it the same" % (
                name, cfg.rel(there[0]), cfg.rel(there[1])))
        elif prefix in file_of or prefix in spec.prefixes:
            fails.append("%s (New files): prefix %s is taken" % (name, prefix))
        elif blocked_path(cfg.spec, name, new_names, view):
            fails.append("%s (New files): %s is a file, not a folder" % (
                name, blocked_path(cfg.spec, name, new_names, view)))
        else:
            p = os.path.join(cfg.spec, name)
            chunks[p] = [Chunk(["# %s (%s)" % (title, prefix), ""])]
            file_of[prefix] = p
            created.append(p)

    def locate(rid):
        for p, cs in chunks.items():
            for k, c in enumerate(cs):
                if c is not None and c.rule_id == rid:
                    return p, k
        return None, None

    removed, touched = set(), set(created)
    for e in [x for x in ch.entries if x.section == "Removed"] + [x for x in ch.entries if x.section == "Modified"]:
        f, r = find_rule(spec, e.id)
        if not r:
            fails.append("%s (%s): %s, %s." % (e.id, e.section, e.id, spec.why_missing(e.id)))
            continue
        now = rule_hash(r.content(f.lines))
        if e.base and now != e.base:
            fails.append("%s (%s): %s changed after this change was stamped (base %s, now %s). "
                         "Reconcile, then run spec.py stamp." % (e.id, e.section, e.id, e.base, now))
            continue
        if e.section == "Modified" and rule_hash(e.content) == now:
            fails.append("%s (Modified): the new text is the rule as it stands; take it out of the change" % e.id)
            continue
        p, k = locate(e.id)
        if e.section == "Removed":
            chunks[p][k] = None
            removed.add(e.id)
        else:
            chunks[p][k].lines = list(e.content)
        touched.add(p)
    for p in chunks:
        chunks[p] = [c for c in chunks[p] if c is not None]

    added_ids = [x.id for x in ch.entries if x.section == "Added"]
    last_child = {}   # rule -> the rule this change last put straight after it

    def end_of(rid):
        while rid in last_child:
            rid = last_child[rid]
        return rid
    for e in [x for x in ch.entries if x.section == "Added"]:
        p = file_of.get(e.prefix)
        if not p:
            fails.append("%s (Added): no spec file has the prefix %s; add one under `## New files`" % (e.id, e.prefix))
            continue
        if e.id in spec.rules:
            g, r = spec.rules[e.id]
            fails.append("%s (Added): %s is in use (%s:%d). The next free ID is %s." % (
                e.id, e.id, g.rel, r.start + 1, next_free(spec, e.prefix, ch)))
            continue
        if e.id in spec.archived:
            fails.append("%s (Added): %s was used by %s; IDs are never reused. The next free ID is %s." % (
                e.id, e.id, spec.archived[e.id][1], next_free(spec, e.prefix, ch)))
            continue
        new = Chunk(list(e.content), e.id, 0)
        cs = chunks[p]
        if e.after:
            ap, k = locate(end_of(e.after))
            if e.after in added_ids and added_ids.index(e.after) > added_ids.index(e.id):
                fails.append("%s (Added): spec-after %s, which comes later in this change; "
                             "name a rule in the spec or one added above it" % (e.id, e.after))
                continue
            if e.after in removed:
                fails.append("%s (Added): spec-after %s, which this change removes" % (e.id, e.after))
                continue
            if ap is None:
                fails.append("%s (Added): spec-after %s, which isn't a rule" % (e.id, e.after))
                continue
            if ap != p:
                fails.append("%s (Added): spec-after %s, which is in another file" % (e.id, e.after))
                continue
            new.trailing = cs[k].trailing
            cs[k].trailing = 1
            cs.insert(k + 1, new)
            last_child[e.after] = e.id
        else:
            last = cs[-1]
            if last.rule_id:
                last.trailing = 1
            else:
                while last.lines and not last.lines[-1].strip():
                    last.lines.pop()
                last.lines.append("")
            cs.append(new)
        touched.add(p)

    gone = set()
    if ch.restructure:
        fails += restructure(cfg, spec, ch, chunks, file_of, removed, touched, gone, view, new_names)
    if fails:
        return fails, {}
    if not touched and not gone:
        return ["the change leaves the spec as it is: there's nothing to merge"], {}

    # Lint the result as a whole before writing any of it. A deleted file's prefix stays known, so a citation
    # of one of its rules still fails.
    result = {p: render(cs) for p, cs in chunks.items()}
    after = Spec(cfg, files=result, archive=spec.archive,
                 extra_prefixes=[f.prefix for f in spec.files if f.path in gone and f.prefix])
    if after.problems:
        return (["the merged spec doesn't lint clean:"] +
                ["  %s:%d: %s" % (rel, ln, msg) if ln else "  %s: %s" % (rel, msg)
                 for rel, ln, msg in after.problems]), {}
    out = {p: result[p] for p in sorted(touched)}
    out.update((p, None) for p in sorted(gone))
    return [], out


def cmd_merge(cfg, args):
    ch = load_change(cfg, args.change)
    spec = Spec(cfg)
    date = args.date or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    try:
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            raise ValueError
        datetime.date(int(date[:4]), int(date[5:7]), int(date[8:]))
    except ValueError:
        die("--date is a real date, YYYY-MM-DD")
    dest = os.path.join(cfg.archive, "%s-%s" % (date, os.path.basename(ch.path)))
    extra = ["%s already exists" % cfg.rel(dest)] if os.path.exists(dest) else []
    fails, result = plan_merge(cfg, spec, ch, DiskView(cfg.spec), extra)
    if fails:
        return refuse(ch, fails)
    moves = file_moves(cfg, ch)
    moved_to = {new: old for old, new in moves if new}
    existing = {f.path for f in spec.files}
    edits = [p for p in sorted(result) if result[p] is not None and p in existing]
    fresh = [p for p in sorted(result) if result[p] is not None and p not in existing]
    lines = ["%s %s" % ("move" if new else "delete", cfg.rel(old)) + (" to %s" % cfg.rel(new) if new else "")
             for old, new in moves]
    lines += ["write %s" % cfg.rel(p) for p in sorted(edits + fresh) if p not in moved_to]
    if args.check:
        print("%s: would merge (%s); nothing written" % (ch.rel, summary(ch)))
        for ln in lines:
            print(shown("  would " + ln))
        print("  would move it to %s" % cfg.rel(dest))
        return 0
    why = recheck(cfg, fresh, [p for p in result if result[p] is None])
    if why:
        return refuse(ch, why)
    folders, temps, made = [], [], []
    try:
        if fresh and not os.path.isdir(cfg.spec):
            os.makedirs(cfg.spec)
            folders.append(cfg.spec)
        for p in fresh:
            folders += make_folders(cfg.spec, os.path.dirname(p))
        for p in edits:
            temps.append((write_temp(p, result[p]), p))
        os.makedirs(cfg.archive, exist_ok=True)
        for p in fresh:
            made.append((p, create(p, result[p], file_mode(moved_to.get(p)))))
    except OSError as e:
        for p, ident in made:
            unmake(p, ident)
        for tmp, _ in temps:
            os.unlink(tmp)
        for d in reversed(folders):
            try:
                os.rmdir(d)
            except OSError:
                pass
        return refuse(ch, ["can't write: %s" % e])
    # Every new file is in place: from here a failure leaves the old files beside them, never neither.
    done = ["write %s" % cfg.rel(p) for p in fresh]
    try:
        while temps:
            tmp, p = temps[0]
            os.replace(tmp, p)
            temps.pop(0)
            done.append("write %s" % cfg.rel(p))
        for p in sorted(p for p in result if result[p] is None):
            os.unlink(p)
            done.append("delete %s" % cfg.rel(p))
            d = os.path.dirname(p)
            while under(d, cfg.spec) and d != cfg.spec:
                try:
                    os.rmdir(d)
                except OSError:
                    break
                d = os.path.dirname(d)
        os.replace(ch.path, dest)
    except OSError as e:
        for tmp, _ in temps:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        print(shown("%s: merged only in part: %s" % (ch.rel, e)))
        for ln in done:
            print(shown("  did: " + ln))
        print(shown("  left: everything else, and the change is still at %s; put the spec folder back as git "
                    "shows it, removing the files it made, then merge again" % ch.rel))
        return 1
    print("%s: merged (%s)" % (ch.rel, summary(ch)))
    for ln in lines:
        print(shown("  " + {"move": "moved", "delete": "deleted", "write": "wrote"}[ln.split()[0]] + ln[ln.index(" "):]))
    print("  moved it to %s" % cfg.rel(dest))
    return 0


def file_moves(cfg, ch):
    """(old path, new path or None) for each file ch's restructure lines move or delete, in order."""
    return [(os.path.join(cfg.spec, op.target), os.path.join(cfg.spec, op.names[0]) if op.names else None)
            for op in ch.restructure if op.kind in ("move file", "delete")]


def recheck(cfg, fresh, gone):
    """What changed on disk since the merge was planned that would make writing unsafe: a file now at a
    path merge creates, a link or file where a folder goes, or a file to move or delete that isn't a plain
    file any more."""
    out = []
    for p in fresh:
        d = cfg.spec
        for part in os.path.relpath(os.path.dirname(p), cfg.spec).split(os.sep):
            d = os.path.normpath(os.path.join(d, part))
            if os.path.lexists(d) and not stat.S_ISDIR(os.lstat(d).st_mode):
                out.append("%s is a link or a file now, not a folder" % cfg.rel(d))
                break
        if os.path.lexists(p):
            out.append("%s exists now" % cfg.rel(p))
    for p in gone:
        if not os.path.lexists(p) or not stat.S_ISREG(os.lstat(p).st_mode):
            out.append("%s isn't a plain file now" % cfg.rel(p))
    return out


def make_folders(top, d):
    """Makes d and each folder above it up to top that's missing, one at a time, never through a link.
    Returns the folders it made, outermost first."""
    made = []
    try:
        cur = top
        for part in ([] if os.path.relpath(d, top) == "." else os.path.relpath(d, top).split(os.sep)):
            cur = os.path.join(cur, part)
            if os.path.lexists(cur):
                if not stat.S_ISDIR(os.lstat(cur).st_mode):
                    raise OSError("%s is a link or a file, not a folder" % cur)
                continue
            os.mkdir(cur)
            made.append(cur)
            if os.path.realpath(cur) != os.path.join(os.path.realpath(top), os.path.relpath(cur, top)):
                raise OSError("%s isn't where it was made" % cur)
    except OSError:
        for m in reversed(made):
            try:
                os.rmdir(m)
            except OSError:
                pass
        raise
    return made


def blocked_path(spec_dir, name, new_names, view):
    """The first folder on name's path that is a file in view or another file the change makes, or None."""
    parts = name.split("/")[:-1]
    made = {fold(n) for n in new_names}
    for i in range(1, len(parts) + 1):
        sub = "/".join(parts[:i])
        if fold(sub) in made or view.not_a_folder(os.path.join(spec_dir, sub)):
            return sub
    return None


def summary(ch):
    parts = []
    for s in ("Added", "Modified", "Removed"):
        ids = [e.id for e in ch.entries if e.section == s]
        if ids:
            parts.append("%s %s" % (s.lower(), ", ".join(ids)))
    if ch.new_files:
        parts.append("new files %s" % ", ".join(n[0] for n in ch.new_files))
    files = sorted({op.target for op in ch.restructure if op.kind not in ("move", "move file", "delete")})
    if files:
        parts.append("restructured %s" % ", ".join(files))
    moved = [op.target for op in ch.restructure if op.kind == "move"]
    if moved:
        parts.append("moved %s" % ", ".join(moved))
    for op in ch.restructure:
        if op.kind == "move file":
            parts.append("moved file %s to %s" % (op.target, op.names[0]))
        elif op.kind == "delete":
            parts.append("deleted file %s" % op.target)
    return "; ".join(parts)


def next_free(spec, prefix, ch):
    nums = set(spec.taken(prefix)) | {int(e.id.split("-")[1]) for e in ch.entries if e.prefix == prefix}
    return "%s-%d" % (prefix, max(nums or {0}) + 1)


def refuse(ch, fails):
    print(shown("%s: nothing merged" % ch.rel))
    for f in fails:
        print("  " + shown(f.rstrip()))
    return 1


def shown(s):
    """s with each control, format or undecodable character escaped, and a leading `::` and any `##[` too:
    paths and lines come from the PR, and a CI log reads those as commands."""
    s = "".join(c if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Zl", "Zp") else
                "\\x%02x" % ord(c) if ord(c) < 256 else "\\u%04x" % ord(c) for c in s)
    s = s.replace("##[", "#\\x23[")
    lead = len(s) - len(s.lstrip())
    return s[:lead] + "\\x3a" + s[lead + 1:] if s[lead:].startswith("::") else s


def under_rel(p, d):
    return p == d or p.startswith(d + "/")


def shape(text):
    """A spec file as the gate compares it: (line number, kind, text) per line, except that what lies between
    a generated block's markers counts as one placeholder. A block that never closes isn't one."""
    lines = split_lines(text)
    kinds, _, open_gen = classify(lines)
    out, masking = [], False
    for i, (kind, _, _) in enumerate(kinds):
        if masking:
            if lines[i].strip() == GEN_CLOSE:
                masking = False
                out.append((i + 1, "line", lines[i]))
            continue
        out.append((i + 1, "line", lines[i]))
        if kind == "genopen" and i != open_gen:
            out.append((i + 1, "generated", ""))
            masking = True
    return out


def generated(text):
    """What lies between the markers of each generated block that closes, the part shape() leaves out."""
    lines = split_lines(text)
    kinds, _, open_gen = classify(lines)
    return [ln for i, (ln, (kind, _, _)) in enumerate(zip(lines, kinds))
            if kind == "gen" and ln.strip() != GEN_CLOSE and (open_gen is None or i < open_gen)]


def first_difference(want, got):
    """None when two shapes match, else the line of got (from 1) where they first part."""
    a, b = [x[1:] for x in want], [x[1:] for x in got]
    if a == b:
        return None
    for i in range(min(len(a), len(b))):
        if a[i] != b[i]:
            return got[i][0]
    return got[len(a)][0] if len(b) > len(a) else (got[-1][0] + 1 if got else 1)


def archive_order(path):
    m = ARCHIVE_NAME_RE.match(os.path.basename(path))
    return (0, m.group(1), int(m.group(2)), path) if m else (1, "", 0, path)


def git_tree(git, commit):
    """(path, mode, object, size) for each file of a commit's tree, read from git, never the checkout."""
    r = git("ls-tree", "-r", "-l", "-z", "--full-tree", commit)
    if r.returncode != 0:
        die("git ls-tree %s failed: %s" % (commit, r.stderr.decode(errors="replace").strip()))
    out = []
    for rec in r.stdout.decode("utf-8", "surrogateescape").split("\0"):
        if rec:
            meta, path = rec.split("\t", 1)
            mode, _, obj, size = meta.split()
            out.append((path, mode, obj, int(size) if size.isdigit() else -1))
    return out


def git_blobs(git, objs):
    """{object: bytes}, read with one `git cat-file --batch`, which runs no filters."""
    objs = sorted(set(objs))
    if not objs:
        return {}
    r = git("cat-file", "--batch", stdin=("\n".join(objs) + "\n").encode())
    if r.returncode != 0:
        die("git cat-file failed: %s" % r.stderr.decode(errors="replace").strip())
    data, pos, out = r.stdout, 0, {}
    for o in objs:
        nl = data.index(b"\n", pos)
        head = data[pos:nl].decode(errors="replace").split()
        if len(head) != 3 or head[1] != "blob":
            die("git cat-file: %s isn't a blob" % o)
        n = int(head[2])
        out[o] = data[nl + 1:nl + 1 + n]
        pos = nl + 2 + n
    return out


def check_history(cfg, git, mb, head, raw):
    """Problems with how the PR changed the spec and the archive, how many archived changes it adds, the order
    they matched in when not name order, the spec files whose generated blocks' contents changed, and how many
    of the changes hold a rule (one that only restructures describes no behavior).
    The spec must be the merge base's with those changes merged in some order (name order first), and the
    archive must only gain .md files. raw: (status, path) for each file the diff of mb and head lists."""
    top = cfg.base
    spec_rel = os.path.relpath(cfg.spec, top).replace(os.sep, "/")
    arch_rel = os.path.relpath(cfg.archive, top).replace(os.sep, "/")
    problems, added, touched = [], [], False
    for status, path in raw:
        f = fold(path)
        if any(d.startswith(path + "/") or path == d for d in (spec_rel, arch_rel)):
            problems.append("%s: a file where a folder of the spec goes" % path)
        elif under_rel(path, arch_rel):
            touched = True
            if not path.endswith(".md"):
                pass   # spec.py reads only .md files, here and on disk
            elif status != "A":
                problems.append("%s: an archived change was %s; the archive only gains files" % (
                    path, {"M": "edited", "D": "deleted", "T": "replaced"}.get(status, "changed")))
            else:
                added.append(path)
        elif under_rel(path, spec_rel):
            touched = True
            if not path.endswith(".md") and status != "D":
                problems.append("%s: spec.py merge writes only .md files to the spec" % path)
        elif any(under_rel(f, fold(d)) or fold(d).startswith(f + "/") for d in (spec_rel, arch_rel)):
            problems.append("%s: named like a folder of the spec but for case or Unicode form, which a Mac's "
                            "disk ignores" % path)
    if not touched or problems:
        return problems, 0, None, [], 0
    if len(added) > MAX_ADDED:
        return ["%d archived changes in one PR; the gate replays at most %d" % (len(added), MAX_ADDED)], 0, None, [], 0

    mb_tree, head_tree = git_tree(git, mb), git_tree(git, head)
    mb_spec = [e for e in mb_tree if under_rel(e[0], spec_rel)]
    mb_arch = [e for e in mb_tree if under_rel(e[0], arch_rel) and e[0].endswith(".md")]
    head_spec = [e for e in head_tree if under_rel(e[0], spec_rel)]
    new = set(added)
    head_arch = [e for e in head_tree if e[0] in new]
    md = lambda entries: [e for e in entries if e[0].endswith(".md")]
    changed, seen = {path for _, path in raw}, {}
    for path, mode, obj, size in head_spec + [e for e in head_tree if under_rel(e[0], arch_rel)]:
        if fold(path) in seen and (path in changed or seen[fold(path)] in changed):
            problems.append("%s and %s: names that differ only in case or Unicode form" % (seen[fold(path)], path))
        seen[fold(path)] = path
    for path, mode, obj, size in md(mb_spec) + mb_arch + md(head_spec) + head_arch:
        if mode not in ("100644", "100755") or any(p in ("", ".", "..") for p in path.split("/")):
            problems.append("%s: not a regular file at a plain path" % path)
        elif size > MAX_READ:
            problems.append("%s: larger than %d bytes" % (path, MAX_READ))
        elif any("\udc80" <= c <= "\udcff" for c in path):
            problems.append("%s: a name that isn't UTF-8" % path)
    if problems:
        return sorted(set(problems)), 0, None, [], 0

    blobs = git_blobs(git, [e[2] for e in md(mb_spec) + mb_arch + md(head_spec) + head_arch])

    def texts(entries):
        out = {}
        for path, _, obj, _ in entries:
            try:
                out[top + "/" + path] = blobs[obj].decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            except UnicodeDecodeError:
                problems.append("%s: not UTF-8" % path)
        return out
    base_files, head_files = texts(md(mb_spec)), texts(md(head_spec))
    base_archive = {p: Change(cfg, p, t) for p, t in texts(mb_arch).items()}
    changes = sorted(((p, Change(cfg, p, t)) for p, t in texts(head_arch).items()), key=lambda x: archive_order(x[0]))
    if problems:
        return problems, 0, None, [], 0

    def differences(want, got):
        out = []
        for p in sorted(set(want) | set(got)):
            if p not in want and p in base_files:
                out.append("%s: still there, but an archived change the PR adds moves or deletes it" % cfg.rel(p))
            elif p not in want:
                out.append("%s: added, but no archived change makes it" % cfg.rel(p))
            elif p not in got:
                out.append("%s: deleted, but no archived change the PR adds moves or deletes it" % cfg.rel(p))
            else:
                ln = first_difference(shape(want[p]), shape(got[p]))
                if ln:
                    out.append("%s:%d: differs from the merge base's spec with the archived changes merged in"
                               % (cfg.rel(p), ln))
        return out

    def step(state, item):
        files, archive, paths = state
        path, ch = item
        fails, out = plan_merge(cfg, Spec(cfg, files=files, archive=archive), ch, TreeView(paths))
        if fails:
            return None, fails
        files, archive = dict(files), dict(archive)
        files.update((p, t) for p, t in out.items() if t is not None)
        gone = {p for p, t in out.items() if t is None}
        for p in gone:
            files.pop(p, None)
        archive[path] = ch
        return (files, archive, (paths - gone) | frozenset(p for p in out if p not in gone)), None

    start = (base_files, base_archive, frozenset(top + "/" + e[0] for e in mb_spec))
    state, refused = start, None
    for item in changes:
        state, fails = step(state, item)
        if fails:
            refused = ["%s: spec.py merge refuses it here:" % cfg.rel(item[0])] + ["  " + f for f in fails]
            break
    found, order = (state, None) if not refused and not differences(state[0], head_files) else (None, None)

    def search(state, rest):
        if not rest:
            return (state, []) if not differences(state[0], head_files) else None
        for i, item in enumerate(rest):
            nxt, fails = step(state, item)
            if not fails:
                r = search(nxt, rest[:i] + rest[i + 1:])
                if r:
                    return r[0], [item[0]] + r[1]
        return None
    if not found and 2 <= len(changes) <= MAX_ORDERS:
        r = search(start, changes)
        if r:
            found, order = r[0], r[1]
    if not found:
        problems += refused or differences(state[0], head_files)
        if len(changes) > 1:
            problems.append("(replayed in name order%s)" % (
                "; no other order matches either" if len(changes) <= MAX_ORDERS else
                ", the only order the gate tries past %d changes" % MAX_ORDERS))
        return problems, 0, None, [], 0
    if changes and not differences(base_files, found[0]):
        return ["the archived changes this PR adds change nothing in the spec"], 0, None, [], 0
    after = Spec(cfg, files=head_files, archive=found[1])
    if after.problems:
        return ["the PR's spec doesn't lint clean:"] + [
            "  %s:%d: %s" % (rel, ln, msg) if ln else "  %s: %s" % (rel, msg) for rel, ln, msg in after.problems], 0, None, [], 0
    regenerated = [cfg.rel(p) for p in sorted(head_files) if generated(head_files[p]) != generated(found[0][p])]
    return [], len(changes), order and [cfg.rel(p) for p in order], regenerated, sum(1 for _, c in changes if c.entries)


def cmd_gate(cfg, args):
    links, raw = set(), []
    history, merged, order, regenerated, replayed, ruled = [], 0, None, [], False, 0
    if args.base:
        if args.base.startswith("-"):
            die("--base takes a ref, not %r" % args.base)

        def git(*a, stdin=None):
            return subprocess.run(["git", "--no-replace-objects", "-C", cfg.base] + list(a), input=stdin,
                                  capture_output=True)

        def commit(rev):
            r = git("rev-parse", "--verify", "--quiet", rev + "^{commit}")
            return r.stdout.decode().strip() if r.returncode == 0 else None

        base, head = commit(args.base), commit("HEAD")
        if not base:
            die("%s isn't a commit here" % args.base)
        if not head:
            die("HEAD isn't a commit")
        mbs = git("merge-base", "--all", base, head).stdout.decode().split()
        if len(mbs) != 1:
            die("this branch and %s have %s: merge %s in first" % (
                args.base, "more than one merge base" if mbs else "no commit in common", args.base))
        mb = mbs[0]
        out = git("diff", "--raw", "-z", "--no-renames", "--no-abbrev", "--ignore-submodules=none", "--no-relative",
                  mb, head, "--")
        if out.returncode != 0:
            die("git diff against %s failed: %s" % (args.base, out.stderr.decode(errors="replace").strip()))
        top = os.path.realpath(git("rev-parse", "--show-toplevel").stdout.decode().strip())
        if top != cfg.base:
            die("gate --base needs the config at the repo's top (%s), not in %s" % (top, cfg.base))
        fields = out.stdout.decode("utf-8", "surrogateescape").split("\0")
        files = []
        for meta, path in zip(fields[0::2], fields[1::2]):
            p = top + "/" + path   # as git names it: never normalized, so `..` can't fold into the spec
            files.append(p)
            parts = meta.lstrip(":").split()
            raw.append((parts[-1] if parts else "", path))
            if any(m not in ("100644", "100755", "000000") for m in parts[:2]) or \
                    any(part in ("", ".", "..") for part in path.split("/")):
                links.add(p)   # a link, a submodule or an odd path: behavior, whatever its name
        # The rules come from the base: a PR can't loosen the gate that judges it, with an edit or a link.
        config = os.path.join(cfg.base, os.path.basename(args.config))
        if os.path.islink(os.path.abspath(args.config)):
            die("%s is a symlink: the gate reads its config from %s, and a link could point it elsewhere"
                % (args.config, args.base))
        rel = os.path.relpath(config, top).replace(os.sep, "/")

        def config_at(c):
            blob = git("cat-file", "blob", "%s:%s" % (c, rel))
            if blob.returncode != 0:
                return None
            try:
                return Config(config, text=blob.stdout.decode("utf-8"), resolve=False)
            except (ConfigError, UnicodeDecodeError) as e:
                die("%s's %s: %s" % (args.base if c == base else "the merge base", rel, e))
        if git("cat-file", "-e", "%s:%s" % (base, rel)).returncode == 0:
            cfg = config_at(base)
            if cfg is None:
                die("can't read %s's %s" % (args.base, rel))
            then = config_at(mb)
            if then is None or (then.spec, then.archive) != (cfg.spec, cfg.archive):
                die("%s has moved the spec's folders since this branch left it: merge %s in first"
                    % (args.base, args.base))
            replayed = True
            history, merged, order, regenerated, ruled = check_history(cfg, git, mb, head, raw)
        elif args.new_config:
            print("gate: %s has no %s; using this branch's (--new-config). How the spec changes is checked "
                  "from the next PR on." % (args.base, rel))
            try:
                cfg = Config(config, resolve=False)
            except ConfigError as e:
                die(str(e))
        else:
            die("%s has no %s, so there are no rules to judge this PR by. If this PR adds the spec, "
                "pass --new-config to use its own." % (args.base, rel))
    else:
        try:
            with open(args.files, encoding="utf-8") as f:
                files = [os.path.join(cfg.base, ln.strip()) for ln in f if ln.strip()]
        except OSError as e:
            die("can't read %s: %s" % (args.files, e))
    labels = [x.strip() for x in (args.labels or "").split(",") if x.strip()]
    body = ""
    if args.pr_body:
        try:
            with open(args.pr_body, encoding="utf-8", errors="replace") as f:
                body = f.read()
        except OSError as e:
            die("can't read %s: %s" % (args.pr_body, e))
    behavior, spec_touched = [], False
    for p in files:
        a = p if args.base else os.path.normpath(os.path.abspath(p))
        rel = a[len(cfg.base) + 1:] if a.startswith(cfg.base + "/") else os.path.relpath(a, cfg.base).replace(os.sep, "/")
        if a == cfg.path or p in links:
            behavior.append(rel)
            continue
        if under(a, cfg.spec):
            if a.endswith(".md"):
                spec_touched = True
            continue
        if (under(a, cfg.changes) or under(a, cfg.archive)) and a.endswith(".md"):
            continue
        if any(rx.match(rel) for rx in cfg.not_behavior):
            continue
        behavior.append(rel)
    if history:
        print("gate: fail, the spec changed other than through spec.py merge:")
        for h in history[:40]:
            print("  " + shown(h))
        if len(history) > 40:
            print("  …and %d more" % (len(history) - 40))
        print("The spec changes only when spec.py merge merges an issue's change, and an archived change is never "
              "edited or deleted. spec-flow.md › CI says what to do when merge can't make the edit.")
    elif merged:
        print("gate: the spec is the merge base's with %d archived changes merged in%s" % (
            merged, " (in the order %s)" % ", ".join(shown(o) for o in order) if order else ""))
    for rel in regenerated:
        print("gate: %s: a generated block's contents changed, which only the job that regenerates them checks"
              % shown(rel))
    if not args.base and spec_touched:
        print("gate: --files can't check how the spec changed; CI runs gate --base")
    rc = 1 if history else 0
    spec_ok = ruled > 0 if replayed else spec_touched
    if not behavior:
        if not rc:
            print("gate: pass, no behavior files changed")
        return rc
    if spec_ok:
        print("gate: pass, %d behavior files changed and the spec changed with them" % len(behavior))
        return rc
    m = NO_IMPACT_RE.search(body)
    if cfg.label in labels and m:
        if not rc:
            print("gate: pass, labeled %s: %s" % (cfg.label, shown(m.group(1).strip())))
        return rc
    print("gate: fail, %d behavior files changed and %s:" % (
        len(behavior), "the changes it merged only restructure the spec" if replayed and merged
        else "%s holds no merged change the gate could confirm" % cfg.rel(cfg.spec) if replayed
        else "%s didn't" % cfg.rel(cfg.spec)))
    for rel in behavior[:20]:
        print("  " + shown(rel))
    if len(behavior) > 20:
        print("  …and %d more" % (len(behavior) - 20))
    if cfg.label in labels:
        print("The PR is labeled %s but its description has no `No spec impact: <reason>` line." % cfg.label)
    else:
        print("Merge the issue's change into the spec in this PR (spec.py merge), or label the PR %s "
              "and add a `No spec impact: <reason>` line to its description." % cfg.label)
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="spec.py", description=__doc__.split("\n")[0])
    ap.add_argument("--config", default=".spec.json", help="the repo's spec config (default .spec.json)")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("lint")
    r = sub.add_parser("refs")
    r.add_argument("--pending", action="store_true", help="also accept IDs that changes in flight add")
    r.add_argument("--pr-body", help="a file holding the PR's description")
    r.add_argument("paths", nargs="*")
    for name in ("stamp", "diff"):
        sub.add_parser(name).add_argument("change")
    m = sub.add_parser("merge")
    m.add_argument("--check", action="store_true", help="check only; write nothing")
    m.add_argument("--date", help="the archive date, YYYY-MM-DD (default today, UTC)")
    m.add_argument("change")
    g = sub.add_parser("gate")
    src = g.add_mutually_exclusive_group(required=True)
    src.add_argument("--base", help="the ref the PR targets; files are those changed since")
    src.add_argument("--files", help="a file listing the changed paths, one per line")
    g.add_argument("--labels", help="the PR's labels, comma-separated")
    g.add_argument("--pr-body", help="a file holding the PR's description")
    g.add_argument("--new-config", action="store_true",
                   help="with --base: when the base has no config, use this branch's (the PR that adds the spec)")
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2
    try:
        cfg = Config(args.config)
    except ConfigError as e:
        die(str(e))
    return {"lint": cmd_lint, "refs": cmd_refs, "stamp": cmd_stamp, "diff": cmd_diff,
            "merge": cmd_merge, "gate": cmd_gate}[args.cmd](cfg, args)


if __name__ == "__main__":
    sys.exit(main())
