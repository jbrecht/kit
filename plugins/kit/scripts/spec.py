#!/usr/bin/env python3
"""Lint, cite-check, merge and gate a living spec written in spec-format.md's format.

  spec.py [--config FILE] lint                 the spec and every change in flight
  spec.py [--config FILE] refs [--pending] [--pr-body FILE] [PATH...]
                                               citations of rule IDs that don't exist
  spec.py [--config FILE] stamp CHANGE         write spec-base on Modified and Removed rules
  spec.py [--config FILE] diff CHANGE          each rule the change touches, now and after
  spec.py [--config FILE] merge [--check] [--date YYYY-MM-DD] CHANGE
                                               apply a change to the spec and archive it
  spec.py [--config FILE] gate (--base REF | --files FILE) [--labels CSV] [--pr-body FILE]
                                               a PR that changes behavior touches the spec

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
SECTIONS = ("New files", "Added", "Modified", "Removed")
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

    def __init__(self, cfg, files=None):
        self.cfg = cfg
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
        self.archived = load_archive(cfg, self.problems)
        for rid, (f, r) in self.rules.items():
            how = self.archived.get(rid)
            if how and how[0] == "Removed":
                self.problems.append((f.rel, r.start + 1, "%s was removed by %s; IDs are never reused" % (rid, how[1])))
        self.prefixes = set(self.by_prefix) | {i.split("-")[0] for i in self.archived}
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


def load_archive(cfg, problems):
    """Each ID an archived change added, modified or removed: id -> (section, archive file)."""
    out = {}
    for p in md_files(cfg.archive, cfg, problems):
        try:
            ch = Change(cfg, p, read_text(p))
        except (OSError, UnicodeDecodeError) as e:
            problems.append((cfg.rel(p), 0, "can't read: %s" % e))
            continue
        for e in ch.entries:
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


class Change:
    def __init__(self, cfg, path, text):
        self.path, self.rel = path, cfg.rel(path)
        self.lines = split_lines(text)
        self.title = self.issue = None
        self.new_files = []   # (name, title, prefix, line index)
        self.entries = []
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
        if not self.entries:
            self.err(t, "a change has at least one rule under `## Added`, `## Modified` or `## Removed`")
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
            if name.lower() in names:
                self.err(i, "%s is listed twice (names are compared without case)" % name)
            names.add(name.lower())
            if prefix == OQ:
                self.err(i, "%s: OQ is the open questions file's prefix" % name)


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
        print("%s:%d: %s" % (rel, ln, msg) if ln else "%s: %s" % (rel, msg))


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
                print("%s: can't read: not a regular file" % label)
                bad += 1
            continue
        try:
            with open(path, "rb") as f:
                data = f.read(MAX_READ)
        except OSError as e:
            print("%s: can't read: %s" % (label, e))
            bad += 1
            continue
        if b"\0" in data[:8192]:
            continue
        files += 1
        shown = label if label == "PR body" else os.path.relpath(path)
        for n, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            for pre, num, _ in cites(line):
                if pre not in prefixes:
                    continue
                total += 1
                rid = "%s-%s" % (pre, num)
                if rid not in known:
                    bad += 1
                    print("%s:%d: %s, %s" % (shown, n, rid, spec.why_missing(rid)))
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
                print("+" + ln)
        elif not r:
            print("??? %s (%s): %s" % (e.id, e.section, spec.why_missing(e.id).replace("which ", "")))
            rc = 1
        else:
            now = r.content(f.lines)
            if e.base and rule_hash(now) != e.base:
                print("!!! %s changed after this change was stamped (base %s, now %s)" % (e.id, e.base, rule_hash(now)))
            after = e.content if e.section == "Modified" else []
            for ln in difflib.unified_diff(now, after, "%s:%d %s now" % (f.rel, r.start + 1, e.id),
                                           "%s %s (%s)" % (ch.rel, e.id, e.section), lineterm="", n=99):
                print(ln)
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


def write_temp(path, text):
    """Writes text to a new temp file beside path and returns its name. Refuses when path is a link."""
    if os.path.islink(path):
        raise OSError("%s is a symlink; spec.py doesn't write through links" % path)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".spec-", suffix=".tmp")
    try:
        if os.path.exists(path):
            mode = stat.S_IMODE(os.stat(path).st_mode)
        else:
            umask = os.umask(0)
            os.umask(umask)
            mode = 0o666 & ~umask
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    except BaseException:
        os.unlink(tmp)
        raise
    return tmp


def write(path, lines_or_text):
    text = lines_or_text if isinstance(lines_or_text, str) else "\n".join(lines_or_text) + "\n"
    os.replace(write_temp(path, text), path)


def cmd_merge(cfg, args):
    ch = load_change(cfg, args.change)
    spec = Spec(cfg)
    fails = []
    if spec.problems:
        fails += ["the spec doesn't lint clean before the merge:"]
        fails += ["  %s:%d: %s" % (rel, ln, msg) if ln else "  %s: %s" % (rel, msg) for rel, ln, msg in spec.problems]
    fails += ["line %d: %s" % (ln, msg) for ln, msg, _ in ch.errors]
    date = args.date or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    try:
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            raise ValueError
        datetime.date(int(date[:4]), int(date[5:7]), int(date[8:]))
    except ValueError:
        die("--date is a real date, YYYY-MM-DD")
    dest = os.path.join(cfg.archive, "%s-%s" % (date, os.path.basename(ch.path)))
    if os.path.exists(dest):
        fails.append("%s already exists" % cfg.rel(dest))
    if ch.errors or spec.problems:
        return refuse(ch, fails)

    # Plan every edit on copies of the files, checking as we go.
    chunks = {f.path: chunks_of(f) for f in spec.files}
    file_of = {p: f.path for p, f in spec.by_prefix.items()}
    created = []
    new_names = [n[0] for n in ch.new_files]
    for name, title, prefix, _ in ch.new_files:
        target = os.path.realpath(os.path.join(cfg.spec, name))
        if not under(target, cfg.spec):
            fails.append("%s: leads outside %s" % (name, cfg.rel(cfg.spec)))
        elif os.path.lexists(os.path.join(cfg.spec, name)):
            fails.append("%s (New files): %s already exists" % (name, cfg.rel(os.path.join(cfg.spec, name))))
        elif prefix in file_of or prefix in spec.prefixes:
            fails.append("%s (New files): prefix %s is taken" % (name, prefix))
        elif blocked_path(cfg.spec, name, new_names):
            fails.append("%s (New files): %s is a file, not a folder" % (
                name, blocked_path(cfg.spec, name, new_names)))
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

    if fails:
        return refuse(ch, fails)

    # Lint the result as a whole before writing any of it.
    result = {p: render(cs) for p, cs in chunks.items()}
    after = Spec(cfg, files=result)
    if after.problems:
        return refuse(ch, ["the merged spec doesn't lint clean:"] +
                      ["  %s:%d: %s" % (rel, ln, msg) for rel, ln, msg in after.problems])
    changed = sorted(touched)
    if args.check:
        print("%s: would merge (%s); nothing written" % (ch.rel, summary(ch)))
        for p in changed:
            print("  would write %s" % cfg.rel(p))
        print("  would move it to %s" % cfg.rel(dest))
        return 0
    temps = []
    try:
        for p in changed:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            temps.append((write_temp(p, result[p]), p))
        os.makedirs(cfg.archive, exist_ok=True)
    except OSError as e:
        for tmp, _ in temps:
            os.unlink(tmp)
        return refuse(ch, ["can't write: %s" % e])
    for tmp, p in temps:
        os.replace(tmp, p)
    os.replace(ch.path, dest)
    print("%s: merged (%s)" % (ch.rel, summary(ch)))
    for p in changed:
        print("  wrote %s" % cfg.rel(p))
    print("  moved it to %s" % cfg.rel(dest))
    return 0


def blocked_path(spec_dir, name, new_names):
    """The first folder on name's path that is a file on disk or another new file, or None."""
    parts = name.split("/")[:-1]
    for i in range(1, len(parts) + 1):
        sub = "/".join(parts[:i])
        p = os.path.join(spec_dir, sub)
        if sub.lower() in [n.lower() for n in new_names] or (os.path.lexists(p) and not os.path.isdir(p)) or os.path.islink(p):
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
    return "; ".join(parts)


def next_free(spec, prefix, ch):
    nums = set(spec.taken(prefix)) | {int(e.id.split("-")[1]) for e in ch.entries if e.prefix == prefix}
    return "%s-%d" % (prefix, max(nums or {0}) + 1)


def refuse(ch, fails):
    print("%s: nothing merged" % ch.rel)
    for f in fails:
        print("  " + f.rstrip())
    return 1


def cmd_gate(cfg, args):
    links = set()
    if args.base:
        if args.base.startswith("-"):
            die("--base takes a ref, not %r" % args.base)

        def git(*a):
            return subprocess.run(["git", "-C", cfg.base] + list(a), capture_output=True)

        if git("rev-parse", "--verify", "--quiet", args.base + "^{commit}").returncode != 0:
            die("%s isn't a commit here" % args.base)
        out = git("diff", "--raw", "-z", "--no-renames", "--no-abbrev", "--ignore-submodules=none", "--no-relative",
                  "%s...HEAD" % args.base, "--")
        if out.returncode != 0:
            die("git diff against %s failed: %s" % (args.base, out.stderr.decode(errors="replace").strip()))
        top = os.path.realpath(git("rev-parse", "--show-toplevel").stdout.decode().strip())
        if top != cfg.base:
            die("gate --base needs the config at the repo's top (%s), not in %s" % (top, cfg.base))
        fields = out.stdout.decode("utf-8", "replace").split("\0")
        files = []
        for meta, path in zip(fields[0::2], fields[1::2]):
            p = top + "/" + path   # as git names it: never normalized, so `..` can't fold into the spec
            files.append(p)
            modes = meta.lstrip(":").split()[:2]
            if any(m not in ("100644", "100755", "000000") for m in modes) or \
                    any(part in ("", ".", "..") for part in path.split("/")):
                links.add(p)   # a link, a submodule or an odd path: behavior, whatever its name
        # The rules come from the base: a PR can't loosen the gate that judges it, with an edit or a link.
        config = os.path.join(cfg.base, os.path.basename(args.config))
        if os.path.islink(os.path.abspath(args.config)):
            die("%s is a symlink: the gate reads its config from %s, and a link could point it elsewhere"
                % (args.config, args.base))
        rel = os.path.relpath(config, top).replace(os.sep, "/")
        if git("cat-file", "-e", "%s:%s" % (args.base, rel)).returncode == 0:
            shown = git("cat-file", "blob", "%s:%s" % (args.base, rel))
            try:
                if shown.returncode != 0:
                    raise ConfigError(shown.stderr.decode(errors="replace").strip())
                cfg = Config(config, text=shown.stdout.decode("utf-8"), resolve=False)
            except (ConfigError, UnicodeDecodeError) as e:
                die("%s's %s: %s" % (args.base, rel, e))
        elif args.new_config:
            print("gate: %s has no %s; using this branch's (--new-config)" % (args.base, rel))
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
        if under(a, cfg.changes) or under(a, cfg.archive):
            continue
        if any(rx.match(rel) for rx in cfg.not_behavior):
            continue
        behavior.append(rel)
    if not behavior:
        print("gate: pass, no behavior files changed")
        return 0
    if spec_touched:
        print("gate: pass, %d behavior files changed and the spec changed with them" % len(behavior))
        return 0
    m = NO_IMPACT_RE.search(body)
    if cfg.label in labels and m:
        print("gate: pass, labeled %s: %s" % (cfg.label, m.group(1).strip()))
        return 0
    print("gate: fail, %d behavior files changed and %s didn't:" % (len(behavior), cfg.rel(cfg.spec)))
    for rel in behavior[:20]:
        print("  " + rel)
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
