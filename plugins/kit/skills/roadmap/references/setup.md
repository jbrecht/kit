# Setting up a roadmap in a repo

Goal: the repo ends up with labels, ordered milestones, a linked "<Repo> Roadmap" Project with
the standard fields and views, its open issues on the board, and a Roadmap section in
`CLAUDE.md`. Everything here is visible to the owner and changes their GitHub account, so
confirm the plan with them before step 3, and report what you created at the end.

`/kit:setup` checks each step below and, once the owner approves, does them in this order, a
stage at a time: run it to set a repo up, and again to check one. What follows is what it
follows.

## 1. Preconditions

- `gh auth status` shows the `project` scope. If not, ask the owner to run
  `gh auth refresh -s project` (it opens a browser, so they have to do it themselves).
- The repo is on GitHub: `gh repo view --json nameWithOwner,owner`.
- `roadmap.sh project` finds no Project yet. If one exists, this is an adoption, not a
  setup: compare it with the standard below and propose only the missing pieces, which is
  what `kit:setup`'s check does.

## 2. Interview the owner

Read the README, `CLAUDE.md`, recent commits and the open issues first, so you can propose
answers rather than ask open questions. Then confirm:

1. **Owner's name** as it should appear in `Decision (<Owner>, date)` lines, and any
   **standing priorities** (what wins when goals compete).
2. **Goals, in order** (usually 3–5 milestones). Each needs a short name and a one-line
   description of what "done" means. Example: "Data safety: no way to lose or get locked out
   of a graph." Goals are outcomes, not themes. The last one is often a launch or 1.0.
3. **Area labels** (3–6), each a part of the product a person would say "that's a ___ issue"
   about. Propose them from the code's top-level structure. They're for filtering, so avoid
   overlap.
4. **Existing open issues:** propose a milestone and labels for each, and a severity for each
   bug (`kit:roadmap`'s "Severity on bugs"), with the evidence. The owner sets Priority.

## 3. Create labels and milestones

Steps 3–5 write to GitHub, and every session on the owner's account shares one rate limit
(`kit:roadmap`'s "GitHub rate limits"). Run each write below (each label, milestone, issue
edit, `gh project` command and `roadmap.sh` call) in a Bash call of its own, sent in a
message of its own once the previous call has returned and at least a second after it, never
as parallel tool calls in one message and never chained or looped into one call of your own.
A `roadmap.sh` call that names several issues paces its own writes and counts as one.

```bash
gh label create bug --color d73a4a --description "Something isn't working" --force
gh label create enhancement --color a2eeef --description "New feature or request" --force
gh label create <area> --color <hex> --description "<what it covers>" --force   # per area
gh label create "severity: breaks" --color b60205 --description "Bug: loses data, or a core flow can't complete with no workaround" --force
gh label create "severity: wrong" --color d93f0b --description "Bug: wrong or misleading output, or a flow fails with a workaround" --force
gh label create "severity: minor" --color fbca04 --description "Bug: cosmetic, an annoyance, or an unhelpful message" --force
```
`--force` updates a label that already exists instead of failing. Leave GitHub's other default
labels alone unless the owner wants them gone.

Create milestones **in the order they'll be worked through**. Milestones have no position
field, so their number is the order, and the Goals view lists them in that order:
```bash
gh api repos/{owner}/{repo}/milestones -f title="<Goal>" -f description="<what done means>"
```
Don't set due dates unless the owner has real ones. Invented dates go stale and make the plan look late.

## 4. Create the Project by copying the template

The template (an empty Project owned by jbrecht) carries the Priority and Status fields, the
four views and the built-in workflows. GitHub's API can create views but can't set a board's
column field or a view's grouping, so copying is the only way to get the views exactly right.

```bash
gh project copy 2 --source-owner jbrecht --target-owner <repo owner> --title "<Repo> Roadmap" --format json
gh project link <new number> --owner <repo owner> --repo <owner>/<repo>
```

Check that the copy carried over:
```bash
gh api graphql -f query='query{user(login:"<owner>"){projectV2(number:<n>){
  fields(first:30){nodes{... on ProjectV2SingleSelectField{name options{name}}}}
  views(first:10){nodes{name layout filter verticalGroupByFields(first:1){nodes{... on ProjectV2FieldCommon{name}}}
    groupByFields(first:1){nodes{... on ProjectV2FieldCommon{name}}}}}
  workflows(first:20){nodes{name enabled}}}}}'
```
(Use `organization(login:…)` instead of `user` for an org.) Expect:

| View | Layout | Shows |
|---|---|---|
| Plan | Board, columns by Priority, filter `-status:Done` | What's next. The owner orders cards within a column. |
| Working | Board, columns by Status | What's in flight. |
| Goals | Table, grouped by Milestone | Progress per goal. |
| Bugs | Table, filter `label:bug -status:Done` | Open bugs. |

Fields: Priority (Now / Next / Later), Status (Todo / In Progress / Done). Workflows:
"Auto-archive items" enabled.

**If the template is gone or can't be copied** (a different GitHub account without access),
build the Project from scratch:
```bash
gh project create --owner <owner> --title "<Repo> Roadmap" --format json        # has Status already
gh project field-create <n> --owner <owner> --name Priority --data-type SINGLE_SELECT --single-select-options "Now,Next,Later"
```
Then ask the owner to make the four views in the web UI as in the table above. It takes about
a minute, and the API can't set the board columns.

**Things the owner has to do in the web UI** (the API can't), so list them in your report:
- **Workflows → "Auto-add to project":** turn it on with filter `is:issue,pr is:open` for this
  repo, so new issues land on the board without a script. Copies don't carry this workflow.
- **Workflows → "Auto-archive items"**, for a Project built from scratch: turn it on with
  GitHub's default filter `is:issue is:closed updated:<@today-2w`, so finished issues leave
  the boards and Working's Done column keeps two weeks of history. Copies keep it on, as the
  check above shows.

## 5. Put existing issues on the board

For each open issue: apply the agreed labels and milestone, then
`roadmap.sh set N Status Todo` (in-flight ones get "In Progress"). Leave Priority
for the owner, unless they gave you one in the interview. Record blocked-by links the owner
agreed to with `roadmap.sh block N M`. (`roadmap.sh` is the script path `kit:roadmap` gives; run it from the repo.)

## 6. Write the Roadmap section into CLAUDE.md

Add this to the repo's `CLAUDE.md` (create the file if needed), filled in. Keep it to the
scheme and pointers, not the current plan: the plan lives in GitHub.

```markdown
## Roadmap

The roadmap is GitHub issues, managed with the `kit:roadmap` skill. Each kind of decision lives in
exactly one place:
- **Labels** say what kind of work: `bug`/`enhancement` plus areas <`a`, `b`, `c`>, and a bug's
  severity (`severity: breaks`/`wrong`/`minor`): how bad, never when. Never priority.
- **Milestones** are goals worked through in order: <Goal 1> → <Goal 2> → <Goal 3>. No milestone means backlog.
- **Owner:** <Owner>, who sets Priority and milestones and approves new issues.
- **Standing priorities:** <e.g. "data safety comes first; launch work moves up as it settles">, or omit.
- **The "<Repo> Roadmap" Project** (<project URL>) holds **Priority** (Now/Next/Later) and
  **Status** (Todo/In Progress/Done). Card order within a column is the sequence.
- **Shared board:** the Project also holds <owner/repo>'s plan; check it with `roadmap.sh plan <owner/repo>`. Or omit.
- **Blocked-by links** record real dependencies. Big issues split into sub-issues.
- **Why** a decision was made goes in the issue, as a "Decision (<Owner>, date)" line or a comment.

New work becomes an issue first (labels, milestone, Status Todo); <Owner> sets Priority.
Starting work on an issue: claim it (`roadmap.sh claim N` sets Status to In Progress), and
put `Fixes #N` in the PR (`Part of #N` while a criterion is deferred or can only be checked
after merge; `kit:do-issue` step 7 has the rule).
Change Priority or milestones only with <Owner>'s approval.
```

## 7. Report

Tell the owner what was created (labels, milestones, the Project URL), which issues still need
a Priority, and the UI steps from step 4. Offer to give `kit:product-manager` a repo extension
from `references/product-manager-agent.md`.
