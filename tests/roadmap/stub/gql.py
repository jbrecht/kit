# A small GraphQL executor for the stub gh: parses the query, validates it against the part of
# GitHub's schema roadmap.sh facts uses, and resolves it against the stub's state. It refuses what
# GitHub refuses, in GitHub's words, rather than returning null where GitHub fails the query:
#   an unknown field, argument, type, enum value or input-object field; an argument of the wrong
#   type, given as a literal or a variable; a missing required argument; a variable that's declared
#   but unused, used but undeclared, missing when non-null, or of the wrong type; and an
#   issue(number:) that's a pull request or doesn't exist (null at that field, with an error, and
#   gh exits 1).
# Each field, argument and nullability was checked live against api.github.com (2026-11-17).
# Where it differs from GitHub, it's stricter, so a query it passes is one GitHub would run:
#   - every connection needs first or last (GitHub needs one only when nodes or edges are selected);
#   - a cursor it didn't issue is refused (GitHub ignores it);
#   - only the enum values listed in ENUMS exist.
# Not modelled: gh's --jq is gojq, which doesn't keep object key order and has RE2 regexes. A --jq
# filter that relies on key order or on a jq-only feature can pass here and differ live.
import re, json

class GQLError(Exception):
    def __init__(self, message, **extra):
        super().__init__(message); self.message = message; self.extra = extra

# --- parsing ------------------------------------------------------------------------------------

TOKEN = re.compile(r'(\s+|,|#[^\n]*)|(\.\.\.)|([A-Za-z_][A-Za-z0-9_]*)|(-?[0-9]+)|("(?:[^"\\]|\\.)*")|([{}()\[\]:$!=])')

def tokenize(text):
    out, i = [], 0
    while i < len(text):
        m = TOKEN.match(text, i)
        if not m:
            raise GQLError(f"Parse error on \"{text[i]}\" at [{text.count(chr(10), 0, i) + 1}]")
        i = m.end()
        if m.group(1) is not None: continue
        if m.group(2): out.append(("...", "..."))
        elif m.group(3): out.append(("name", m.group(3)))
        elif m.group(4): out.append(("int", int(m.group(4))))
        elif m.group(5): out.append(("str", json.loads(m.group(5))))
        else: out.append((m.group(6), m.group(6)))
    return out

class Lit:
    # A literal argument value as written: kind is int, str, bool, null, enum, list or object.
    def __init__(self, kind, v): self.kind, self.v = kind, v

class Var:
    def __init__(self, name): self.name = name

class Parser:
    def __init__(self, text):
        self.t = tokenize(text); self.i = 0; self.used = []
    def peek(self): return self.t[self.i] if self.i < len(self.t) else (None, None)
    def take(self, kind=None, val=None):
        tok = self.peek()
        if tok[0] is None or (kind and tok[0] != kind) or (val and tok[1] != val):
            raise GQLError(f"Parse error on {tok[1]!r}: expected {val or kind}")
        self.i += 1; return tok[1]
    def document(self):
        name, decls = None, {}
        if self.peek() == ("name", "query"):
            self.take()
            if self.peek()[0] == "name": name = self.take()
            if self.peek()[0] == "(":
                self.take("(")
                while self.peek()[0] != ")":
                    self.take("$"); v = self.take("name"); self.take(":")
                    decls[v] = self.typeref()
                    if self.peek()[0] == "=": self.take(); self.value()
                self.take(")")
        sel = self.selection_set()
        if self.peek()[0] is not None: raise GQLError(f"Parse error on {self.peek()[1]!r}")
        return name, decls, sel
    def typeref(self):
        if self.peek()[0] == "[":
            self.take("["); inner = self.typeref(); self.take("]"); t = "[" + inner + "]"
        else: t = self.take("name")
        if self.peek()[0] == "!": self.take(); t += "!"
        return t
    def selection_set(self):
        self.take("{"); items = []
        while self.peek()[0] != "}":
            if self.peek()[0] == "...":
                self.take(); self.take("name", "on"); typ = self.take("name")
                items.append(("frag", typ, self.selection_set()))
            else:
                a = self.take("name"); alias, name = a, a
                if self.peek()[0] == ":": self.take(); name = self.take("name")
                args = {}
                if self.peek()[0] == "(":
                    self.take("(")
                    while self.peek()[0] != ")":
                        k = self.take("name"); self.take(":"); args[k] = self.value()
                    self.take(")")
                sub = self.selection_set() if self.peek()[0] == "{" else None
                items.append(("field", alias, name, args, sub))
        self.take("}")
        return items
    def value(self):
        kind, v = self.peek()
        if kind == "$": self.take(); n = self.take("name"); self.used.append(n); return Var(n)
        if kind == "str": self.take(); return Lit("str", v)
        if kind == "int": self.take(); return Lit("int", v)
        if kind == "name":
            self.take()
            if v in ("true", "false"): return Lit("bool", v == "true")
            if v == "null": return Lit("null", None)
            return Lit("enum", v)
        if kind == "[":
            self.take(); out = []
            while self.peek()[0] != "]": out.append(self.value())
            self.take("]"); return Lit("list", out)
        if kind == "{":
            self.take(); out = {}
            while self.peek()[0] != "}":
                k = self.take("name"); self.take(":"); out[k] = self.value()
            self.take("}"); return Lit("object", out)
        raise GQLError(f"Parse error on {v!r}")

# --- schema ---------------------------------------------------------------------------------------
# TYPES[type][field] = (return type, {argument: type}, resolver(obj, args, ctx)). A return type
# "Conn:X" is a connection of X (first/last required, at most 100); "[X]" a list.

SCALARS = {"Int", "String", "Boolean", "ID", "DateTime", "URI", "HTML"}
ENUMS = {"IssueState": {"OPEN", "CLOSED"},
         "IssueOrderField": {"CREATED_AT", "UPDATED_AT", "COMMENTS"},
         "OrderDirection": {"ASC", "DESC"},
         "RepositoryPermission": {"ADMIN", "MAINTAIN", "WRITE", "TRIAGE", "READ"},
         "ProjectV2ItemFieldOrderField": {"POSITION"},
         "ProjectV2ItemOrderField": {"POSITION"},
         "IssueTimelineItemsItemType": {"CROSS_REFERENCED_EVENT", "LABELED_EVENT", "CLOSED_EVENT", "REFERENCED_EVENT"},
         "CommentAuthorAssociation": {"OWNER", "MEMBER", "COLLABORATOR", "CONTRIBUTOR", "FIRST_TIMER", "FIRST_TIME_CONTRIBUTOR", "MANNEQUIN", "NONE"}}
INPUTS = {"IssueOrder": {"field": "IssueOrderField!", "direction": "OrderDirection!"},
          "ProjectV2ItemOrder": {"field": "ProjectV2ItemOrderField!", "direction": "OrderDirection!"}}
ABSTRACT = {"ProjectV2ItemContent": {"Issue", "PullRequest", "DraftIssue"},
            "ProjectV2FieldConfiguration": {"ProjectV2Field", "ProjectV2SingleSelectField", "ProjectV2IterationField"},
            "ProjectV2ItemFieldValue": {"ProjectV2ItemFieldSingleSelectValue", "ProjectV2ItemFieldTextValue"},
            "ReferencedSubject": {"Issue", "PullRequest"},
            "IssueTimelineItems": {"CrossReferencedEvent", "LabeledEvent", "ClosedEvent"},
            "Actor": {"User", "Bot"},
            "RepositoryOwner": {"User", "Organization"},
            "Node": {"ProjectV2", "Issue", "PullRequest"}}

def typename(obj, declared):
    return obj.get("__typename", declared) if isinstance(obj, dict) else declared

def possible(t): return ABSTRACT.get(t, {t})

def field(ret, args=None, fn=None): return (ret, dict(args or {}), fn)

def g(key): return lambda o, a, c: o.get(key)

CONN = {"first": "Int", "last": "Int", "after": "String", "before": "String"}
def conn(**extra): return dict(CONN, **extra)

TYPES = {
    "Query": {
        "repository": field("Repository", {"owner": "String!", "name": "String!", "followRenames": "Boolean"}, lambda o, a, c: c.repository(a)),
        "node": field("Node", {"id": "ID!"}, lambda o, a, c: c.node(a["id"])),
        "rateLimit": field("RateLimit", {"dryRun": "Boolean"}, lambda o, a, c: {"cost": 1, "remaining": 4999, "limit": 5000}),
        "viewer": field("User", {}, lambda o, a, c: {"login": c.S.get("viewer", "o")}),
    },
    "RateLimit": {"cost": field("Int", {}, g("cost")), "remaining": field("Int", {}, g("remaining")), "limit": field("Int", {}, g("limit"))},
    "User": {"login": field("String", {}, g("login"))},
    "Bot": {"login": field("String", {}, g("login"))},
    "Organization": {"login": field("String", {}, g("login"))},
    "Actor": {"login": field("String", {}, g("login"))},
    "RepositoryOwner": {"login": field("String", {}, g("login"))},
    "Repository": {
        "nameWithOwner": field("String", {}, g("nameWithOwner")),
        "owner": field("RepositoryOwner", {}, lambda o, a, c: {"__typename": "User", "login": o["nameWithOwner"].split("/")[0]}),
        "defaultBranchRef": field("Ref", {}, lambda o, a, c: c.S.get("default_branch", {"name": "main"})),
        "issues": field("Conn:Issue", conn(states="[IssueState!]", orderBy="IssueOrder", labels="[String!]"), lambda o, a, c: c.repo_issues(a)),
        "issue": field("Issue", {"number": "Int!"}, lambda o, a, c: c.issue_by_number(a["number"])),
        "viewerPermission": field("RepositoryPermission", {}, lambda o, a, c: c.S.get("permission", "ADMIN")),
    },
    "Ref": {"name": field("String", {}, g("name"))},
    "PageInfo": {k: field(t, {}, g(k)) for k, t in
                 [("hasNextPage", "Boolean"), ("endCursor", "String"), ("hasPreviousPage", "Boolean"), ("startCursor", "String")]},
    "Milestone": {"title": field("String", {}, g("title"))},
    "Issue": {
        "number": field("Int", {}, g("number")), "title": field("String", {}, g("title")),
        "state": field("IssueState", {}, g("state")), "updatedAt": field("DateTime", {}, g("updatedAt")),
        "body": field("String", {}, g("body")), "url": field("URI", {}, g("url")),
        "author": field("Actor", {}, lambda o, a, c: c.actor((o.get("raw") or {}).get("author", "o"))),
        "authorAssociation": field("CommentAuthorAssociation", {}, lambda o, a, c: (o.get("raw") or {}).get("assoc", "OWNER")),
        "editor": field("Actor", {}, lambda o, a, c: c.actor((o.get("raw") or {}).get("editor"))),
        "milestone": field("Milestone", {}, g("milestone")),
        "repository": field("Repository", {}, lambda o, a, c: {"nameWithOwner": o["repo"]}),
        "parent": field("Issue", {}, lambda o, a, c: c.issue_ref(o["raw"].get("parent")) if o.get("raw") else None),
        "subIssuesSummary": field("SubIssuesSummary", {}, lambda o, a, c: c.subs(o)),
        "blockedBy": field("Conn:Issue", conn(), lambda o, a, c: [c.issue_ref(r) for r in (o.get("raw") or {}).get("blockedBy", [])]),
        "linkedBranches": field("Conn:LinkedBranch", conn(), lambda o, a, c: [{"ref": {"name": b}} for b in (o.get("raw") or {}).get("branches", [])]),
        "closedByPullRequestsReferences": field("Conn:PullRequest", conn(includeClosedPrs="Boolean", userLinkedOnly="Boolean"),
                                                lambda o, a, c: c.closing_prs(o, a)),
        "timelineItems": field("Conn:IssueTimelineItems", conn(itemTypes="[IssueTimelineItemsItemType!]", since="DateTime", skip="Int"),
                               lambda o, a, c: c.timeline(o, a)),
        "comments": field("Conn:IssueComment", conn(), lambda o, a, c: c.comments(o)),
        "labels": field("Conn:Label", conn(), lambda o, a, c: [{"name": l} for l in (o.get("raw") or {}).get("labels", [])]),
    },
    "Label": {"name": field("String", {}, g("name"))},
    "SubIssuesSummary": {"total": field("Int", {}, g("total")), "completed": field("Int", {}, g("completed")),
                         "percentCompleted": field("Int", {}, g("percentCompleted"))},
    "LinkedBranch": {"ref": field("Ref", {}, g("ref"))},
    "PullRequest": {"number": field("Int", {}, g("number")), "state": field("String", {}, g("state")),
                    "merged": field("Boolean", {}, lambda o, a, c: o["state"] == "MERGED"),
                    "title": field("String", {}, g("title")),
                    "author": field("Actor", {}, lambda o, a, c: c.actor(o.get("author"))),
                    "authorAssociation": field("CommentAuthorAssociation", {}, g("assoc")),
                    "repository": field("Repository", {}, lambda o, a, c: {"nameWithOwner": o["repo"]})},
    "DraftIssue": {"title": field("String", {}, g("title"))},
    "CrossReferencedEvent": {"willCloseTarget": field("Boolean", {}, g("willCloseTarget")),
                             "source": field("ReferencedSubject", {}, g("source")),
                             "createdAt": field("DateTime", {}, g("createdAt"))},
    "IssueComment": {"author": field("Actor", {}, lambda o, a, c: c.actor(o.get("author"))),
                     "authorAssociation": field("CommentAuthorAssociation", {}, lambda o, a, c: o.get("assoc", "NONE")),
                     "createdAt": field("DateTime", {}, g("at")), "body": field("String", {}, g("body"))},
    "ProjectV2": {"fields": field("Conn:ProjectV2FieldConfiguration", conn(), lambda o, a, c: c.project_fields()),
                  "items": field("Conn:ProjectV2Item", conn(orderBy="ProjectV2ItemOrder", query="String"), lambda o, a, c: c.project_items(a)),
                  "title": field("String", {}, g("title")), "id": field("ID", {}, g("id")),
                  "viewerCanUpdate": field("Boolean", {}, lambda o, a, c: c.S.get("project_write", True))},
    "ProjectV2Field": {"name": field("String", {}, g("name"))},
    "ProjectV2IterationField": {"name": field("String", {}, g("name"))},
    "ProjectV2SingleSelectField": {"name": field("String", {}, g("name")),
                                   "options": field("[ProjectV2SingleSelectFieldOption]", {"names": "[String!]"}, g("options"))},
    "ProjectV2SingleSelectFieldOption": {"name": field("String", {}, g("name"))},
    "ProjectV2Item": {"type": field("String", {}, g("type")), "content": field("ProjectV2ItemContent", {}, g("content")),
                      "fieldValueByName": field("ProjectV2ItemFieldValue", {"name": "String!"}, lambda o, a, c: c.field_value(o, a["name"]))},
    "ProjectV2ItemFieldSingleSelectValue": {"name": field("String", {}, g("name"))},
    "ProjectV2ItemFieldTextValue": {"text": field("String", {}, g("text"))},
}
for t in ABSTRACT: TYPES.setdefault(t, {})

def conn_type(name):
    return {"nodes": field("[" + name + "]"), "pageInfo": field("PageInfo"), "totalCount": field("Int")}

def lookup(typ, name):
    if typ.startswith("Conn:"): return conn_type(typ[5:]).get(name)
    return TYPES.get(typ, {}).get(name)

def leaf(ret): return ret.strip("[]") in SCALARS or ret.strip("[]") in ENUMS

def show(v):
    # A literal as GitHub quotes it in an error.
    if isinstance(v, Var): return "$" + v.name
    if v.kind == "str": return json.dumps(v.v)
    if v.kind == "list": return "[" + ", ".join(show(x) for x in v.v) + "]"
    if v.kind == "object": return "{" + ", ".join(f"{k}: {show(x)}" for k, x in v.v.items()) + "}"
    if v.kind == "null": return "null"
    if v.kind == "bool": return "true" if v.v else "false"
    return str(v.v)

# --- validation -----------------------------------------------------------------------------------

def literal_ok(v, t):
    # Does literal v fit input type t? Lists accept a single value, as GraphQL coerces it.
    if t.endswith("!"):
        return v.kind != "null" and literal_ok(v, t[:-1])
    if v.kind == "null": return True
    if t.startswith("["):
        inner = t[1:-1]
        return all(literal_ok(x, inner) for x in v.v) if v.kind == "list" else literal_ok(v, inner)
    if t == "Int": return v.kind == "int"
    if t in ("String", "DateTime", "URI", "HTML"): return v.kind == "str"
    if t == "ID": return v.kind in ("str", "int")
    if t == "Boolean": return v.kind == "bool"
    if t in ENUMS: return v.kind == "enum" and v.v in ENUMS[t]
    if t in INPUTS:
        if v.kind != "object" or set(v.v) - set(INPUTS[t]): return False
        return all(literal_ok(v.v.get(k, Lit("null", None)), ft) for k, ft in INPUTS[t].items())
    return False

def var_fits(decl, t):
    # A variable of type decl may stand for an argument of type t: the same type, or non-null for nullable.
    return decl == t or decl == t + "!" or (decl.endswith("!") and decl[:-1] == t)

def value_ok(x, t):
    # Does a variable's value (from gh -f / -F) fit its declared type?
    if t.endswith("!"): return x is not None and value_ok(x, t[:-1])
    if x is None: return True
    if t.startswith("["): return all(value_ok(y, t[1:-1]) for y in (x if isinstance(x, list) else [x]))
    if t == "Int": return isinstance(x, int) and not isinstance(x, bool)
    if t in ("String", "ID", "DateTime", "URI"): return isinstance(x, str)
    if t == "Boolean": return isinstance(x, bool)
    if t in ENUMS: return x in ENUMS[t]
    return False

def validate(typ, sel, path, decls):
    for item in sel:
        if item[0] == "frag":
            _, ft, sub = item
            if ft not in TYPES:
                raise GQLError(f"No such type {ft}, so it can't be a fragment condition", code="undefinedType")
            if not (possible(ft) & possible(typ)):
                raise GQLError(f"Fragment on {ft} can't be spread inside {typ}", code="cannotSpreadFragment")
            validate(ft, sub, path, decls)
            continue
        _, alias, name, args, sub = item
        if name == "__typename": continue
        spec = lookup(typ, name)
        shown = typ[5:] + "Connection" if typ.startswith("Conn:") else typ
        if spec is None:
            raise GQLError(f"Field '{name}' doesn't exist on type '{shown}'", code="undefinedField", path=path + [alias])
        ret, argtypes, _ = spec
        for a, v in args.items():
            if a not in argtypes:
                raise GQLError(f"Field '{name}' doesn't accept argument '{a}'", code="argumentNotAccepted", path=path + [alias, a])
            t = argtypes[a]
            if isinstance(v, Var):
                if v.name in decls and not var_fits(decls[v.name], t):
                    raise GQLError(f"Type mismatch on variable ${v.name} and argument {a} ({decls[v.name]} / {t})",
                                   code="variableMismatch", path=path + [alias, a])
            elif not literal_ok(v, t):
                raise GQLError(f"Argument '{a}' on Field '{name}' has an invalid value ({show(v)}). Expected type '{t}'.",
                               code="argumentLiteralsIncompatible", path=path + [alias, a])
        missing = [a for a, t in argtypes.items() if t.endswith("!") and a not in args]
        if missing:
            raise GQLError(f"Field '{name}' is missing required arguments: {', '.join(missing)}",
                           code="missingRequiredArguments", path=path + [alias])
        if ret.startswith("Conn:"):
            # totalCount alone needs no bounds; nodes, edges or pageInfo do.
            asks = [s for s in sub or [] if s[0] == "frag" or s[2] not in ("totalCount", "__typename")]
            if "first" not in args and "last" not in args and asks:
                raise GQLError(f"You must provide a `first` or `last` value to properly paginate the `{name}` connection.",
                               type="MISSING_PAGINATION_BOUNDARIES", path=path + [alias])
        if not leaf(ret) and sub is None:
            raise GQLError(f"Field must have selections (field '{name}' returns {ret.strip('[]')} but has no selections.)",
                           code="selectionMismatch", path=path + [alias])
        if leaf(ret) and sub is not None:
            raise GQLError(f"Selections can't be made on scalars (field '{name}' returns {ret} but has selections [...])",
                           code="selectionMismatch", path=path + [alias])
        if sub is not None: validate(ret.strip("[]"), sub, path + [alias], decls)

def resolve_arg(v, vars_):
    if isinstance(v, Var): return vars_.get(v.name)
    if v.kind == "list": return [resolve_arg(x, vars_) for x in v.v]
    if v.kind == "object": return {k: resolve_arg(x, vars_) for k, x in v.v.items()}
    return v.v

# --- execution ------------------------------------------------------------------------------------

def paginate(items, args, name, path):
    # A connection's page, with cursors "c<index>".
    n = args.get("first", args.get("last"))
    if n is not None and n > 100:
        raise GQLError(f"Requesting {n} records on the `{name}` connection exceeds the `{'first' if 'first' in args else 'last'}` limit of 100 records.",
                       type="EXCESSIVE_PAGINATION", path=path)
    idx = list(range(len(items)))
    if args.get("after") is not None:
        m = re.fullmatch(r"c([0-9]+)", str(args["after"]))
        if not m or int(m.group(1)) >= len(items):
            raise GQLError(f"`{args['after']}` does not appear to be a valid cursor.", type="INVALID_CURSOR_ARGUMENTS", path=path)
        idx = [i for i in idx if i > int(m.group(1))]
    if args.get("first") is not None:
        page = idx[:args["first"]]; more = len(idx) > len(page)
    elif "last" not in args:
        page = []; more = False   # totalCount alone, which needs no bounds
    else:
        page = idx[-args["last"]:] if args["last"] else []; more = False
    return {"nodes": [items[i] for i in page], "totalCount": len(items),
            "pageInfo": {"hasNextPage": more, "endCursor": f"c{page[-1]}" if page else None,
                         "hasPreviousPage": bool(page) and page[0] > 0, "startCursor": f"c{page[0]}" if page else None}}

def execute(typ, obj, sel, path, vars_, ctx, errors):
    out = {}
    concrete = typename(obj, typ)
    for item in sel:
        if item[0] == "frag":
            _, ft, sub = item
            if concrete in possible(ft):
                for k, v in execute(concrete, obj, sub, path, vars_, ctx, errors).items():
                    out[k] = v if k not in out or not isinstance(v, dict) else {**out[k], **v}
            continue
        _, alias, name, args, sub = item
        if name == "__typename": out[alias] = concrete; continue
        ret, _, fn = lookup(typ if typ.startswith("Conn:") else concrete, name) or lookup(typ, name)
        a = {k: resolve_arg(v, vars_) for k, v in args.items()}
        try:
            val = obj[name] if typ.startswith("Conn:") else fn(obj, a, ctx)
            if ret.startswith("Conn:"): val = paginate(val, a, name, path + [alias])
        except GQLError as e:
            errors.append({"type": e.extra.get("type", "NOT_FOUND"), "path": path + [alias], "message": e.message})
            out[alias] = None; continue
        inner = ret.strip("[]")
        if val is None or sub is None: out[alias] = val
        elif ret.startswith("["): out[alias] = [execute(inner, v, sub, path + [alias], vars_, ctx, errors) for v in val]
        else: out[alias] = execute(inner, val, sub, path + [alias], vars_, ctx, errors)
    return out

def parse(text):
    p = Parser(text); name, decls, sel = p.document()
    return p, name, decls, sel

def run(text, variables, ctx):
    """The response as GitHub sends it: {"data": …} or {"errors": […]} or both."""
    try:
        p, name, decls, sel = parse(text)
        op = name or "anonymous query"
        for v in p.used:
            if v not in decls:
                raise GQLError(f"Variable ${v} is used by {op} but not declared", code="variableNotDefined")
        for v, t in decls.items():
            if v not in p.used:
                raise GQLError(f"Variable ${v} is declared by {op} but not used", code="variableNotUsed")
        validate("Query", sel, ["query"], decls)
        for v, t in decls.items():
            if not value_ok(variables.get(v), t):
                raise GQLError(f"Variable ${v} of type {t} was provided invalid value", code="variableMismatch")
    except GQLError as e:
        err = {"message": e.message}
        if "code" in e.extra: err["extensions"] = {"code": e.extra["code"]}
        if "path" in e.extra: err["path"] = e.extra["path"]
        if "type" in e.extra: return {"data": None, "errors": [dict(err, type=e.extra["type"])]}
        return {"errors": [err]}
    errors = []
    data = execute("Query", {}, sel, [], variables, ctx, errors)
    return {"data": data, "errors": errors} if errors else {"data": data}

def first_page_info(doc):
    # The first pageInfo in the response, in field order, as gh --paginate finds it.
    if isinstance(doc, dict):
        for k, v in doc.items():
            if k == "pageInfo" and isinstance(v, dict) and "hasNextPage" in v and "endCursor" in v: return v
            r = first_page_info(v)
            if r: return r
    elif isinstance(doc, list):
        for v in doc:
            r = first_page_info(v)
            if r: return r
    return None
