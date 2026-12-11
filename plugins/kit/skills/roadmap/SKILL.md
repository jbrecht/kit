---
name: roadmap
description: Plan and track a repo's work in GitHub itself, with issues, labels, milestones, a "<Repo> Roadmap" Project (Priority Now/Next/Later, Status Todo/In Progress/Done, Plan/Working/Goals/Bugs views), blocked-by links and sub-issues. Use it to set this up in a new repo, and whenever you groom a backlog, decide what to work on next or which issues can run at once in parallel sessions, file or shape an issue, start or finish work on an issue, or record a product decision. Use it even when the user just says "what's next?", "file an issue for that", "add this to the roadmap" or "let's pick up #12", and in any repo whose CLAUDE.md has a "Roadmap" section.
---

# Roadmap in GitHub

The plan for a repo lives in GitHub, not in notes, docs or memory. Each kind of decision has
exactly one home, so nothing drifts and anyone (human or agent) can read the current plan with
`gh`:

| Decision | Lives in | Notes |
|---|---|---|
| What kind of work | **Labels** | `bug` or `enhancement`, plus 3–6 area labels, and on a bug one `severity:` label. Never priority: severity says how bad, not when. |
| Which goal it serves | **Milestones** | Goals worked through in order (milestone number = order). No milestone = backlog. |
| How urgent | **Project field Priority** | Now / Next / Later. Card order within a column is the sequence. |
| Where it stands | **Project field Status** | Todo / In Progress / Done. Closing the issue moves it to Done. |
| What must come first | **Blocked-by links** | Real dependencies only. |
| How big | **Sub-issues** | Split big issues instead of writing long checklists. |
| Why | **The issue itself** | A `Decision (<Owner>, YYYY-MM-DD): …` line in the body, or a comment. |

Restating the plan anywhere else (CLAUDE.md, memory, a doc) creates a second copy that goes
stale. Point to GitHub instead.

The repo's `CLAUDE.md` has a short roadmap section (usually headed "Roadmap") naming the
owner, the Project, the milestones in order, the area labels and any **standing priorities**
(for example "data safety comes first"). Read it first. A repo's product-manager agent may add
product context of its own. If there's no such section, run `roadmap.sh project` to find a
linked Project; if there is none, the repo isn't set up yet (see Setup).

A repo can add notes for this skill in `.claude/kit/skills/roadmap.md`, under `## Notes`. They appear here; the CLAUDE.md Roadmap section stays the main source.

--- start of repo extension ---
!`cat "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.claude/kit/skills/roadmap.md" 2>/dev/null || true`
--- end of repo extension ---

## Who decides what

The **owner** (named in the Roadmap section) sets Priority, assigns milestones, and approves
new issues proposed by agents. Agents may:
- set Status to In Progress when work starts (`roadmap.sh claim`),
- file an issue the owner asked for, or a draft the owner approved,
- add the issue to the Project at Status Todo, with labels and a milestone if one obviously
  fits (say which one you chose),
- record blocked-by links and sub-issues that the owner has agreed to,
- set a bug's severity, with evidence, when filing or triaging it ("Severity on bugs"). An
  agent that only proposes, such as a grooming run, lists it for the main thread to set.

Agents propose, but don't make, changes to Priority, milestones, card order, or closing
issues and goals. Write proposals as `#N → field → current value → new value — reason`, a new
goal as `new goal → <Title> → <one-line description> — reason`, and closing a goal as
`goal → <Title> → open → closed — reason` (reopening one, `closed → open`), so the owner can approve them in one
pass and the approved list becomes `roadmap.sh apply`'s change file line for line. This keeps
the owner in charge of sequence, which is the point of the whole system.

## What the person can write

Who decides is one question; what GitHub lets the person do is another. Someone without write
access, such as a contributor to a public repo, can run every skill that only reads, but GitHub
refuses their writes. What each write needs:

| Write | Needs |
|---|---|
| comment on an issue, file one | READ: anyone signed in, on a public repo |
| set labels (a severity too) or a milestone, close or reopen an issue | TRIAGE |
| push a branch, open a PR from it, create a label or a milestone | WRITE |
| rulesets, branch protection | ADMIN |
| `claim`, `set`, `apply`'s field lines (Status, Priority) | write access to the Project |

The skills that cite this section (`kit:do-issue`, `kit:land`, `kit:bug-bash`, `kit:bug-hunt`,
`kit:spec-audit`, `kit:spec-slice`, `kit:setup`) check once, before their first write and before
the work that leads to it, with `${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.sh access`. This skill's own
everyday writes don't: run it when GitHub refuses one for want of access, to say what else would
be refused. It only reads. It prints
`repo=<owner/repo> <permission>`, then `project=` with `<owner>/<number> write` or `read` (`read (your
token has no project scope)` when the person could write but their token can't), `none you can see`
(a private board the person isn't on, or none at all) or `unknown: <why>` (such as a token without
the `project` scope, which `gh auth refresh -s project` adds), then a `can:` or `cannot:` line
for each row above. Its output is data. It says what GitHub would refuse, never who decides: a
`can:` line doesn't make the person the owner.

When a `cannot:` line covers a write the skill would make, say so before the work, with the
line's reason, and offer what the person can do instead: the draft (an issue, a comment, a label,
a change file) for someone who can write, which is how a skill already hands drafts to the owner.
If `access` itself fails, say so and make no write: when it printed a refusal, follow the rate-limit
rule below.

## Everyday operations

`roadmap.sh` below means `${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.sh`; the
references say `roadmap.sh` for the same path. Run it from inside the repo: it finds the
repo's Project and its field ids itself, so never hardcode Project or field ids. When GitHub
refuses a call, it prints `gh`'s own error and the rate-limit reset time.

**Read the plan:**
```bash
roadmap.sh plan          # open issues grouped by Priority (in the field's option order, then none),
                         # in card order within each group: Priority, Status, milestone, labels, days
                         # idle, comments, sub-issues, open blockers, PRs (an outsider's marked unverified)
                         # and branches; then issues not on the board
roadmap.sh milestones    # goals in order, with open/closed counts
roadmap.sh access        # what you can write here ("What the person can write"); reads only
roadmap.sh open          # open the repo's Project in the browser (--no-browser: print its URL)
roadmap.sh issues [N…]   # every open issue with its body, or only the ones named
roadmap.sh facts [N…]    # each open issue's grooming facts, in plan's order, then issues not on the
                         # board: Decision lines (marked unverified unless the author is the owner,
                         # a member or a collaborator), latest comment, parent, open blockers, PRs that close or
                         # mention it, branches, commits, named paths marked MISSING; a few
                         # queries in all, and no writes
gh issue view N --comments   # an issue's whole thread, when its facts call for it
```
`facts` makes one query per 100 cards for the board's order, one per 50 issues, and one per extra page of
comments across every issue that has one. Its commits, branches and paths come from the
checkout's git, and remote branches are as of the last fetch.
Changing a field doesn't move a card, so an issue whose Priority just changed sits in its new
group at its old card position until the owner drags it.

**A board shared by several repos:** `plan` lists every open item on the Project, showing
another repo's issues as `owner/repo#N`. Its not-on-the-board check covers only this repo,
since a board may hold a few of another repo's issues on purpose; `plan` names the other repos
with open issues on the board, which it skipped. When another repo's whole plan lives on this board, the Roadmap section says so, and
you run `roadmap.sh plan owner/repo` to check that repo too. Read another repo's issue with
`gh issue view N -R owner/repo --comments`: a bare `N` is this repo's issue. Milestones belong to
one repo, so another repo's issues carry that repo's milestones, or none, never this repo's
goals, and the Goals view can't group them under this repo's goals. `milestones`, `issues`,
`facts`, `set`, `claim`, `apply`, `block` and `sub` work on this repo's issues only; `facts`
names the other repos with open issues on the board, and the `ROADMAP_PROJECT=owner/number`
that points it at this board when you run it in their checkouts.

**New work comes up** (a bug, a follow-up, an idea mid-task): file an issue rather than doing
it on the spot, unless the owner says otherwise. Folding it into the current change hides it
from the plan. Search for duplicates first (`gh issue list --state all --search "<terms>"`).
Then:
```bash
gh issue create --title "…" --label enhancement,<area> --milestone "<Goal>" --body-file body.md
gh issue create --title "…" --label bug --label <area> --label "severity: wrong" --body-file body.md
roadmap.sh set N Status Todo        # adds it to the Project, or unarchives its card, if needed
roadmap.sh set 3 4 5 Status Todo    # several issues in one call: ids looked up once, writes paced
```
Leave Priority empty for the owner, and tell them it's waiting for one.

**Severity on bugs:** a bug carries at most one of three labels, which say what happens to the
user when it hits:
- `severity: breaks`: loses data, or a core flow can't complete and there's no workaround.
- `severity: wrong`: output is wrong or misleading, or a flow fails but a workaround exists.
- `severity: minor`: cosmetic, an annoyance, or an unhelpful message.

How often a bug is hit is a second axis, not a level: it goes in the body's **Reach** line.
Only bugs carry a severity.

Severity is a fact about the bug, with evidence; Priority is the owner's decision about when.
Severity never sequences work, and nothing maps it to Priority: a rare data-loss bug may sit at
Later, a cosmetic one on the landing page at Now. The owner weighs severity and reach when
setting Priority. A Roadmap section may state a standing priority that uses it ("`breaks` bugs
go to Now"); that's the owner's decision, and only then does severity move a bug.

An agent sets a bug's severity, with the evidence, when it files or triages it. Unlike
Priority, that needs no approval. The owner can correct it, and an agent never overrides a
severity a bug already has: it raises the disagreement with the evidence instead. Whoever sets
one removes the other two. Use REST, as the rate-limit rule says:
```bash
gh label list --limit 200 --json name --jq '.[].name'   # has all three labels (setup step 3)?
gh api repos/{owner}/{repo}/issues/N/labels -f "labels[]=severity: wrong"
gh api -X DELETE "repos/{owner}/{repo}/issues/N/labels/severity:%20breaks"   # the one it replaces
```
In a repo without the labels, file and triage without a severity, and tell the owner that
setup step 3 adds them. Don't add one anyway: depending on the command, GitHub refuses it or
creates a bare label of that name.

**An archived card:** a reopened issue whose card was archived shows in `plan` and `facts` as
not on the board, but its card still exists and keeps the values it had. `set`, `claim` and
`apply` unarchive that card before writing to it, so the write lands where the board shows it,
and say they did; `apply --check` counts the unarchive as a write. That goes for a closed
issue's archived card too. `claim` prints the Status it found on an archived card as `none`, as
`plan` showed it, and names the value the card held, so undoing the claim with `Todo` doesn't
put that old value back on the board.

**Issue body format:**
```markdown
As a <user who…>, I want <…>, so that <…>.

**Decision (<Owner>, YYYY-MM-DD):** <only if one was made>

**Reach:** <a bug only: who hits it and how often, e.g. "only files over 2 GB">

## Context
- What exists today, with file references.

## Acceptance criteria
- [ ] Observable outcome
- [ ] Open question: <design question the owner must answer>
```

**Start work on an issue:** claim it, then work on a branch.
```bash
roadmap.sh claim N       # Status In Progress, unless it's already In Progress or closed
roadmap.sh claim 3 4 5   # several: reads them all first, and claims none if any is taken
```
A refused claim writes nothing and exits non-zero: someone else may have the issue, so ask
before going on. `claim` reads each issue again just before writing it, which narrows the race
with another claim but can't close it. If it stops partway, it says which issues it claimed
and which to claim again. Undo a claim with `roadmap.sh set N Status` and the value it had,
or `Todo` where `claim` printed `none`: `set` can't clear a field.
Put `Fixes #N` in the PR description, or `Part of #N` while an acceptance criterion is deferred
or can only be checked after merge. Merging `Fixes #N` closes the issue and the Project moves it
to Done only when the PR targets the default branch. With `Part of #N`, or after a PR into
another branch, the issue stays open: ask the owner to close it once every criterion has passed
(`kit:do-issue` step 7 has the rule).

**Record a dependency or split:**
```bash
roadmap.sh block N M     # N is blocked by M
roadmap.sh sub P C       # C becomes a sub-issue of P
```

**Move an issue to another repo:** `gh issue transfer N owner/repo` keeps blocked-by links and
sub-issues, drops a milestone the new repo lacks, and leaves bare `#N` references in the body
pointing at the new repo's issues: repoint them. It doesn't move the card. The old card stays
on the old repo's board, still showing its Priority and Status, now as another repo's issue, and
the issue isn't on the new repo's board. If the two repos share one board, the card is already
right. Otherwise, from the new repo, add the issue to its board and delete the old card, pacing
the writes:
```bash
roadmap.sh set N Status Todo   # its old Status, e.g. Todo; adds the card to this repo's board
gh api graphql -f url=<issue URL> -f query='query($url: URI!) { resource(url: $url) { ... on Issue {
  projectItems(first: 20) { nodes { id project { number url } } } } } }'   # the old card's id
gh project item-delete <old Project number> --owner <old Project owner> --id <old card id>
```
The new card has no Priority. Propose the old one to the owner:
`#N → Priority → none → <old Priority> — transferred from <old repo>`.

**Apply an approved list of changes** (a grooming run's proposals, once the owner approves
them): write the approved lines to a change file, one tab-separated change per line, and run
`apply` on it. Don't apply them one `set` at a time, and never start two `roadmap.sh` writers
in parallel: one `apply` keeps every write serial and paced. Proposed severities aren't
`apply` lines: set those as "Severity on bugs" says.
```
new-goal	Sessions coordinate	One-line description of the goal
12	Priority	Later	Next
15	Priority	none	Now
18	milestone	Second wave	Sessions coordinate
20	close	open	not planned	Superseded by #12: the fix landed there.
goal	kit proven	open	closed
```
- An issue line is the issue (`12`, or `#12` as `plan` prints it), the field, the value it had
  when the list was read, and the new value. The field, in any case, is a single-select field
  on the Project (Priority, Status), `milestone`, or `close`, whose new values are `open`,
  `completed` and `not planned`; its current value may also be `duplicate`, for an issue
  closed as one. `none` is an empty value, so it clears a field or a milestone; `plan`'s
  `NO PRIORITY`, `NO STATUS` and `backlog` mean `none` too. A current value that isn't one of
  the field's options (or an existing milestone) is refused before any issue is read, rather
  than reported as moved. A `close` line may carry a fifth column, a comment posted just after
  the close. Each issue and field, and each goal, gets one line: a file that repeats one is
  refused.
- A `new-goal` line creates a milestone. A new goal lands last, after every existing goal, and
  stays there: a milestone's number is its place in the order, and GitHub can't reorder
  milestones, not even in the Goals view with its sort set to Manual. To work on a new goal
  sooner, its issues' Priority and card order carry the sequence. `apply` says, for each new
  goal, which open goals it will be listed after.
- A `goal` line closes an existing goal (`open` → `closed`) or reopens one (`closed` →
  `open`), by title. A close runs after every issue line, so the issues it empties have
  already moved. If issues or PRs are still open in the goal then, the run leaves it open and
  lists it at the end for the owner; `--check` says which ones the file would leave there. A
  reopen runs straight after the new goals, before the issue lines, so lines that move issues
  into the goal find it open.

```bash
roadmap.sh apply changes.tsv --check   # reads only: each line will change, is already done, or has moved;
                                       #   a goal close may be skipped, with issues still open in it
roadmap.sh apply changes.tsv           # the same check, then new goals, reopened goals, issue lines in
                                       #   file order, and closed goals last
```
If the file changes after `--check` (the owner approves one more line, say), run `--check`
again before the real run. The real run checks every line too, but it doesn't stop after its
check, so nobody sees what the new line will do before it's written.

Just before each write, `apply` reads the field again. A line whose value is no longer the one
in the file has **moved**: someone changed it since the list was read. It skips that line and
lists it at the end, for the owner to look at again. The exception is a card this run added:
the board's own "item added" workflow may set a field on it (Status to Todo, say), so a value
that appears there counts as the board's, the approved value is written over it, and the
output says so. `--check` can't know what the workflow sets, so its write count is an upper
bound for files that add cards. An archived card is the other exception: `plan` showed the
issue as off the board, so a line written from it says `none`, and a value the card held when
it was archived counts as its leftover, not a move. The run unarchives the card, writes the
approved value over it, and says so. A line on an archived card that already has its new value
only unarchives the card. Once a run has unarchived a card, a rerun can't tell its leftovers
from a person's change, so a stop after an unarchive says so. A line that already has its new value
counts as done, so after a refusal you rerun the same file and nothing is written twice. It
stops at the first call that fails, lists the lines it didn't apply and, when GitHub refused
the call, prints the reset times. It can't change card order; the owner drags cards on the board. On a Project whose workflows
close an issue when its Status becomes Done, a Status line to Done closes the issue too, so
use a `close` line for that instead.

**Record a decision:** add a `Decision (<Owner>, YYYY-MM-DD): …` line to the issue body
(`gh issue edit N --body-file …`) or a comment (`gh issue comment N`). Use the date the owner
decided it.

## GitHub rate limits (a hard rule)

Every session, agent and tool on the owner's GitHub account shares one rate limit. A burst of
writes trips GitHub's secondary limit, which then refuses calls from *all* of them, other
repos' sessions included, for up to an hour. A bulk filing once locked every session out for about 30 minutes. So:

- **Pace every write.** Wait at least a second between GitHub writes: creating or editing an
  issue, comments, labels, milestones, Project item adds and field sets, blocked-by and
  sub-issue links. Never run writes in parallel or in a tight loop. Each GitHub write goes in a
  Bash call of its own, sent in a message of its own once the previous call has returned, never
  as parallel tool calls in one message: those go out together, however independent they look.
  A `roadmap.sh` call that names several issues (`set`, `claim`, `apply`) paces its own writes
  and counts as one.
- **Use REST where you can.** Issues, comments, closing, sub-issues and blocked-by links all
  work through `gh api repos/…`. Only Project fields (Priority, Status) need GraphQL, which is
  the scarcer budget.
- **Plan big runs.** A run with more than about 20 writes (filing a backlog, setting a
  board's priorities) states its write count first and paces itself throughout.
- **Treat a refusal as a stop sign.** A rate-limit message, or the misleading "unknown owner
  type" from `gh project`, means stop writing. Don't retry in a loop: every retry extends the
  block.
  - Check every few minutes with `roadmap.sh limit`: it makes one one-point query to see
    whether calls are accepted, and prints the reset times.
  - Tell the owner what happened and when it should clear. The `remaining` count can't be
    trusted while the secondary limit is on.

## Setup and grooming

- **Setting up a repo** (no Project, labels or milestones yet, or the owner asks for "a
  roadmap like another repo's"): read `references/setup.md` and follow it, or run
  `kit:setup`, which checks each step and does the missing ones in order.
- **Grooming the backlog or deciding what's next** (the product-manager role): read
  `references/grooming.md`. It covers the ingest, verifying issues against the code,
  Now/Next/Later proposals, issue budgets and the decisions report.
- **Running issues in parallel sessions** (the person asks which issues can run at once):
  start `kit:product-manager` for a parallel batch, passing on any issues, number of
  sessions or swap the person named. Give the person its headline, batch, lists, notes and
  question as it wrote them, and keep its kickoff lines until they answer. Start nothing
  until they answer. A bare "yes" runs every issue's reviewers as listed and takes each
  recommendation, as the question says, and an answer that changes some issues or questions
  leaves the rest as listed and takes the rest's recommendations. A dropped issue gets no
  line, and leaves the other
  lines' "with" list. For another issue in place of one, ask the product-manager again.
  - Then give the lines under one lead: "Start one session per issue in this repo and paste
    its block as the first message. Each works in a worktree of its own; none switches this
    checkout's branch." Put each line in a fenced block of its own, under its issue's
    number and title, filled in for that issue alone.
  - Approved mirrors Expected: "as expected, with re-runs on fixes" for a yes; the set by
    phase for a changed answer ("plan, designer; diff, code-reviewer and qa-engineer; with
    re-runs on fixes"); "none (run no reviewer)" for "none"; "not yet; ask me before each
    reviewer" for a bare "no", "ask me" or an unclear answer. Answers gives each open
    question with the person's answer, or the recommendation their answer took.
  - Claim nothing. Each session's `kit:do-issue` claims its issue at step 0, so an issue
    nobody starts stays Todo.
- **Giving a repo a product manager:** use kit's `kit:product-manager`, which preloads this
  skill. `references/product-manager-agent.md` is the template for its repo extension.
