# Changelog

Each release says what changed and which extension headings a repo may need to add, rename or move. Every repo runs the release that kit's catalog names, so when it moves, read every entry between the old tag and the new one.

## v1.6.0

- `kit:do-issue` asks about reviewers once, when the plan is ready (#94). One question names the reviewers for the plan (step 2), those `kit:review` expects on the diff (step 4) and any it would skip, and asks whether to run them, and their re-runs on fixes for their findings, without asking. Nothing starts before the answer, as #36 settled; only the moment moves. Step 2 runs on that answer. Step 4 does too when `kit:review` classifies the finished diff as the question expected, compared with what was expected, not what the person chose, so a smaller set or "none" isn't asked about again. It asks again when the diff classifies differently or the answer approved nothing in advance: a bare "no", "ask me" or an unclear answer, which also means asking which plan reviewers to run before step 2 starts any. A depth that skips planning asks in the main thread, straight after step 0's claim. A NO-GO fix's re-runs still ask, and a reviewer's decision for the person always waits for their answer (#68). `kit:review` step 2 and do-issue step 6 now word a standing approval the same way: it holds only for the work the person gave it for, this change or issue, or the batch they named. `kit:review` step 4's re-run goes ahead without asking under one that covers re-runs, as do-issue's question does; naming the reviewers alone doesn't. Before, step 4 stopped after the code was written, so parallel sessions each blocked at a different, unpredictable time; step 2 ran plan reviewers without asking and didn't say whether to wait for an overrule.
- Reviewers that run together no longer read a tree that's changing under them (#93). `kit:review` step 3 now says to make no edits while reviewers run. When qa-engineer runs beside other reviewers, its brief tells it not to mutate code: it lists each test it doubts, with the mutation that would show whether the test can fail, and reports those as doubted, not covered. Once every reviewer has returned, the main thread runs those mutations one at a time (mutate, run the test, `git restore`), and a test that stays green is qa-engineer's finding. Alone, on a committed change, qa-engineer mutates as before. On a change the person kept uncommitted, nobody mutates: the person gets the list. After each round, any of the change's files left changed is stashed, and other files that changed during the round are reported, not touched. Before, nothing stopped qa-engineer mutating while the others read: it could break the code a test covers while code-reviewer ran tests on it or security-reviewer read it, and either could report a bug that wasn't there or miss one.
- One filing rule (#93). `kit:review` step 6 says filing means proposing: findings sorted into "file" go to the person ranked, only the ones they choose are filed, and a security or privacy gap is described by what it exposes and where, never how to exploit it, with the exploit path given to the person directly. `kit:do-issue` step 4 and `kit:roadmap`'s grooming reference point to it. The always-file first row now names privacy gaps too, trust-safety-reviewer's Critical and High included, which before could sort as "anything else" and be dropped. Before, step 6 said to file a security gap "through the repo's issue process", which read as filing it straight away, exploit and all.
- trust-safety-reviewer has its own severity scale, in terms of the harm one user can do to another (#93). The labels are still Critical, High, Medium and Low. Before, it used security-reviewer's lines word for word (Critical meant account takeover or code execution) plus a paragraph remapping High and Medium. One ranking moves: a directory, search, export or notification that exposes hidden relationships or minors' connections across a whole community is now Critical, where it was High. Exposing one user to a particular other user stays High.
- code-reviewer, designer, qa-engineer, security-reviewer and trust-safety-reviewer treat the repo's `CLAUDE.md` as already in their context, as it is for every subagent, except when they review another checkout or a worktree, or the diff changes `CLAUDE.md`: then they read that checkout's copy, since the one in context comes from the folder the session started in (#93). Before, each told the agent to read it again.
- One routing table picks the reviewers for a plan and for a diff (#104). `kit:review` now has a default table, used by a repo with no `## Routing table`: designer for what users see; security-reviewer for authentication, access control, payments, untrusted input, secrets, or what a destructive operation may target; trust-safety-reviewer for one user acting on, asserting about or exposing another. A repo's `## Routing table` replaces it, as before. `kit:do-issue` step 2 loads `kit:review` for the same table, matches the plan against it and runs only the matching reviewers that read plans, judged by the description of the copy that would run; the others are named as skipped until the diff. security-reviewer's description now says it reviews plans. A `## Pre-code review` that names reviewers still replaces the table for plans; one that says it adds to the routing table runs beside it. `kit:bug-bash` counts a fix as quick only when it isn't Risky by `kit:review`'s step 1, applied to the fix it would make, so in a repo with no table a user-visible fix is no longer quick. Before, do-issue step 2 kept its own list of plan reviewers, which could drift from a repo's routing table, and a repo with no table got code-reviewer alone on every diff, even one touching auth. Now such a repo gets the specialists on a matching diff, and that diff is Risky.

Extension headings: none must change. A repo with a `## Routing table` and no `## Pre-code review` now gets, on plans, only its table's reviewers that read plans. tapestry's plans get security-reviewer when a plan matches its row, and no longer designer or trust-safety-reviewer; tutorial-forge's get designer, and no longer security-reviewer or trust-safety-reviewer. To keep the old plan reviewers, add a `## Pre-code review` to `.claude/kit/skills/do-issue.md` that names them, or that says it adds them to the routing table.

## v1.5.0

- `kit:roadmap`'s `roadmap.sh apply` no longer reports a value the board itself set as moved (#84). Adding a card fires the board's "item added" workflow, which sets Status to Todo on the template board. Before, a file with two Project-field lines for an issue not yet on the board, say `Priority none → Now` and `Status none → In Progress`, added the card on the first line, re-read Todo on the second, reported it as "moved: it's now Todo", skipped it, and asked the owner about a change nobody made; the approved Status was never set. Now a value that appears on a card this run added counts as the board's: the approved value is written and the line says "applied (the board set it to Todo when this run added the card)". A change to a card the run didn't add is still moved. A run that stops after adding a card says a rerun may show that card's lines as moved to the workflow's value, since a rerun can't tell. `--check`'s write count is now an upper bound for a file that adds cards, since it can't know what the workflow sets.
- A `goal` line closes or reopens a goal by title: `goal<TAB><Title><TAB>open<TAB>closed`, or `closed<TAB>open` (#90). `--check` reports it as will change, already done or moved, like other lines. A close runs after every issue line, so the issues it empties have already moved. If issues or PRs are still open in the goal then, it's left open and listed at the end for the owner, and `--check` names the ones the file would leave there. A reopen runs straight after new goals, so issue lines can move issues into it. `--check` now lists lines in the order the run applies them, and a run with nothing to write still lists its moved lines and goals not closed for the owner, where before it stopped at "Nothing to write." Before, closing a goal the run had emptied needed a hand-run `gh api -X PATCH …/milestones/N`, outside `apply`'s re-read and pacing. The grooming proposal form is `goal → <Title> → open → closed — reason`, and `references/grooming.md` says to propose closing a goal the run empties.
- `kit:do-issue` carries on cleanly when its PR merges while work on the branch goes on, such as a fix for a PR finding (#114). Before each push to a branch with a PR (relaxed mode included) and before step 6's reset, it checks the PR's state with `gh pr view <n> --json state`, finding `<n>` with `gh pr list --head <branch>` when it didn't open the PR itself, and goes on only on `OPEN`. If the PR has merged, do-issue commits all its work on the old branch, starts a new branch from `origin/<base>`, fetches the merged PR's head commit (`headRefOid`) from `pull/<n>/head` and cherry-picks the commits after it, takes them through review and the gate as usual, and opens a new PR. A PR closed without merging, a check that fails or prints anything but `OPEN` or `MERGED`, and a pick that fails all stop it to ask the person. Step 7 now opens a PR only when the branch has none, so pushing a fix to an open PR no longer ends in `gh pr create` failing. Before, do-issue pushed to a merged branch, recreating it on GitHub once it had been deleted, and step 6's ancestor check relied on `origin/<branch>`, which disappears once a pruning fetch sees the branch deleted, or stays behind, stale, and passes. The commands match claude-kit's convention for the same case.
- `kit:do-issue` and `kit:release-engineer` take several issues in one run and one PR (#121). `/kit:do-issue 84 85 90` claims each issue, asks `kit:product-manager` for one plan with a section per issue, and runs review, the gate and the stop for approval once for the batch. The plan says whether each issue belongs in the batch: not one in an unrelated area, or one bigger or riskier than the rest that would hold them up. There's no cap on how many, and a batch keeps that check whatever depth it runs at. Each issue's fix is its own commit or run of commits, named by issue number without a closing keyword, and so is every fix after review or a NO-GO; work two issues share gets a commit naming both. So the person can drop one issue: its commits are reverted (after a reset to the gated commit, if the stop for approval already staged the change), its claim is undone, and the revert goes back through the gate. The gate checks each issue's criteria on their own and gives met, unmet, after merge and scope creep per issue, with `Fixes #N` or `Part of #N` for each; an unmet criterion on one issue is a NO-GO for the batch unless the person dropped that issue or deferred the criterion. A dropped issue's leftover work, other than a commit it shares with an issue that stays, or a closing keyword for it, is a NO-GO too. The PR body has one line per issue. Before, a batch needed a working note telling each session how to adapt the pipeline by hand. One issue runs as before.
- `roadmap.sh plan`'s "Also on the board, not checked for missing issues" line names another repo only when that repo has an open issue on the board (#88). Before, a closed card from another repo that hadn't been archived yet (threepenny#4 on claude-kit's board) printed the line and its `plan <that repo>` hint, with no row in the table to match.
- `roadmap.sh plan` groups issues by Priority, in the field's option order (Now, Next, Later on the template board), then issues with none, keeping card order within each group (#89). Before, it printed raw card order, and since changing a field doesn't move a card, a grooming run left the groups mixed: claude-kit's #74, a Later issue, printed between two Now issues. The columns and their spellings don't change. A board with no Priority field keeps card order: `plan` reads the options from the Project's field list, since GitHub fails a query that names a missing field. `kit:roadmap`'s docs now say what the order means, to rerun `apply --check` whenever the change file changes after it, and how to move an issue to another repo: `gh issue transfer` leaves the old card on the old board and doesn't add the issue to the new one, so add it there and delete the old card. Its apply section now also says a close's current value may be `duplicate`, that `#12` and any case of a field name are accepted, that a repeated line is refused, and that a run stops at the first call that fails, not just a refusal.
- `roadmap.sh claim N [N…]` starts work on issues: it sets Status to In Progress, adding a card for an issue not on the board (#103). It reads every issue first, and if any is already In Progress or closed, it names them, claims none and exits non-zero. It reads each issue again just before writing it, which narrows the race with another session's claim but can't close it: if one is taken or closed by then, or a call fails, it stops, says which issues it claimed and which it didn't, and after a failed call names the ones to claim again, warning that a failed Status write may have landed all the same. `kit:do-issue` step 0 claims with it. On a refusal it stops and asks the person, and carries on only if the person says the claim is theirs. Before, step 0 ran `roadmap.sh set N Status "In Progress"`, which writes without reading, so two sessions could claim one issue. `set` still writes without reading first; like `claim`, it now accepts `#12` and sets a repeated issue once. `roadmap.sh` with no arguments prints the whole header as its usage, however long it grows; the fixed line range it used would have cut off `limit` once `claim` was added.
- `roadmap.sh facts [N…]` gathers each open issue's grooming facts in a few queries and writes nothing (#78). It prints one block per issue, in `plan`'s order, then the open issues not on the board:
  - its card, milestone, parent, sub-issues and open blockers;
  - its `Decision (…)` lines, word for word, from the body and each comment, outside code examples. A line whose author isn't the repo's owner, a member of its organization or a collaborator (`OWNER`, `MEMBER`, `COLLABORATOR`), and for the body, wasn't last edited by the repo's owner, prints as `unverified decision`, with its author, since anyone who can open or comment on an issue can type one;
  - its comment count and the latest comment's first line;
  - the PRs that close it or only mention it (`Part of #N`), merged, open or closed, with an outsider's marked `unverified`;
  - local and remote branches named for it, with any worktree;
  - commits that mention `#N` or `owner/repo#N`, or merge a branch named for it, leaving out stashes;
  - up to 30 file paths its body names in backticks, marked `MISSING` when git has no such file.

  Issue text is untrusted: `facts` and `issues` print it without control characters, and `facts` cuts each line before matching it, so a hostile comment can't forge a line or stall the run. `issues` strips them a few hundred characters at a time, since each match of a jq `gsub` costs the length of the whole string (#136): three bodies of 64000 control characters and `\r\n` take under a second, where a `gsub` over each took 23 s in all.

  It makes one query per 100 cards for the board's order, one per 50 issues and one per extra page of comments across every issue that has one. On kit's board that's 4 calls for 30 issues; umami's 107 issues take 7. With numbers, it reads only those issues, for grooming a slice, and `roadmap.sh issues N…` now takes numbers too. `references/grooming.md`'s ingest reads `facts` in place of `gh issue view N --comments` for each issue with comments, and says when to read a whole thread anyway. It also says not to treat an unverified Decision line or PR as settled. Before, the ingest read each thread and checked commits, branches, PRs and named files by hand. claude-kit's first large grooming run (claude-kit#109) took about 27 of its 44 calls for those checks. `facts` leaves a repo's own checks to the session (decided on #78).
- `roadmap.sh plan` marks a PR linked to an issue whose author isn't `OWNER`, `MEMBER` or `COLLABORATOR`, in `facts`' words: `pr:#99 (unverified: by mallory (NONE))` (#132). Anyone can open a PR from a fork that says `Fixes #N`, and before, it showed as plain `pr:#99`, so a stalled In Progress issue could look worked on. `references/grooming.md` says not to count an unverified PR in `plan`'s links as work either, and `kit:bug-bash` doesn't treat a bug as taken because of one.
- `roadmap.sh issues` prints each issue's whole comment count (#134). It read `gh issue list --json comments`, whose array stops at 100, so a thread of 231 comments printed as 100. It now reads `comments { totalCount }` in one GraphQL query per 100 issues, and no longer downloads every comment's body.
- New skill `/kit:bug-bash` (#122). It briefs `kit:product-manager` to check every open `bug` issue against the code and sort it, leaving out any area or issues the person excludes when it asks first: a quick fix (a small local diff, no open decision, nothing `kit:review` calls risky by the repo's routing table or, without one, its default list), with the files it will likely touch, a one-line plan and a rough line count; not quick, with the reason (too big, risky, needs a decision, blocked, already taken); or already fixed or won't fix, as `close` proposals. It proposes a batch of at most 8 fixes or about 300 changed lines (or `kit:do-issue`'s own batch cap when that's smaller), ranked, with the rest listed for a later bash, and stops for the person to pick. Nothing is claimed, edited or closed before they answer. It then applies the closes the owner approved with `roadmap.sh apply` (a person who isn't the owner gets them listed instead) and hands the batch to `kit:do-issue` as one multi-issue run, one branch and one PR with a `Fixes #N` line per issue, using the triage as do-issue's plan. `kit:do-issue`'s batch check now says that a bug bash spans areas on purpose, so for one only size or risk makes an issue a misfit. `kit:product-manager` follows the bug bash's brief instead of its grooming report. Before, the person typed the procedure out each time.
- `kit:pdf-check`'s `fonts` lists Type 3 fonts when poppler isn't installed (#75). It reads each font descriptor's `/FontName` as well as `/BaseFont`, with the subset prefix dropped, so a PDF from Chrome's `--print-to-pdf` whose text is set in the macOS system font now shows `.SFNS-Regular` (and any variable-font instances of it) beside its code font. A Type 3 font with no descriptor still goes unlisted. Before, a Type 3 font, which has no `/BaseFont`, was missed: md2pdf's sample PDF reported only `Menlo-Regular`. The poppler path is unchanged.
- `kit:do-issue` says what closes the issue when the PR targets a branch other than the default (#112). GitHub acts on a closing keyword only in a PR into the default branch, so merging `Fixes #N` into, say, `develop` leaves the issue open and In Progress, and the later PR into the default branch may not close it either, depending on whether the repo's merge settings copy the PR body into the merge commit. Step 7 now keeps the `Fixes #N` or `Part of #N` line to name the issue, and its report says the issue may stay open and asks the person to close it once the PR merges and every criterion has passed. Every repo using kit targets its default branch today, so nothing changes for them yet.
- A criterion the person defers at the ship gate keeps the issue open (#123). `kit:release-engineer` lists it under unmet or partial, marked deferred, and it isn't a NO-GO, but like an after-merge criterion it means the PR says `Part of #N`, and a closing keyword for #N in the branch's commits or the PR is a NO-GO. `kit:do-issue` step 7 says the same, and its report offers to record the deferral on the issue and move it back to Todo, so it isn't left parked In Progress. Before, a deferred criterion still got `Fixes #N`, so merging closed the issue and moved it to Done with the criterion unmet and nothing recording it.
- `kit:roadmap`'s docs agree with `kit:do-issue` step 7 on `Part of #N` and on what `Fixes #N` closes (#130). `SKILL.md`, the CLAUDE.md template in `references/setup.md` and kit's own `CLAUDE.md` now say `Part of #N` while a criterion is deferred, not only while it can only be checked after merge (#123). `SKILL.md` also says merging `Fixes #N` closes the issue only from a PR into the default branch, and that with `Part of #N` or after a PR into another branch the issue stays open for the owner to close (#112). Before, they gave `Part of #N` for after-merge criteria alone, and `SKILL.md` said merging `Fixes #N` always closes the issue. `kit:bug-bash` now says its PR has a `Fixes #N` or `Part of #N` line per issue.

Extension headings: none. A product-manager extension that tells the agent to read every issue's comments can point it at `roadmap.sh facts` instead. A repo's product-manager extension that spells out the proposal forms can add the goal form. A repo whose CLAUDE.md Roadmap section was copied from `references/setup.md`'s template, and says to start work by setting Status to In Progress, can say to claim the issue (`roadmap.sh claim N`) instead, as the template now does: a session working outside `kit:do-issue` otherwise skips claim's read-first check. Such a repo can also say `Part of #N` while a criterion is deferred, as the template now does; without it, a session outside `kit:do-issue` may put `Fixes #N` on a PR with a deferred criterion and close the issue on merge. A repo can add `.claude/kit/skills/bug-bash.md`, with `## Label` (when its bugs carry a label other than `bug`), `## Quick fix` (what counts as quick there, and areas that never are) and `## Batch cap`. A repo that wants a cap on batch size can state it under `## Planning` in `.claude/kit/skills/do-issue.md`.

## v1.4.0

- `kit:review` no longer classes a mechanical rename as Trivial (#51). A change that renames or removes a name used outside its own file (an export, a file or path, a flag or command, a setting, a label), or changes behavior, is at least Ordinary and gets code-reviewer, since a rename is when docs go stale. Whenever code-reviewer won't run, whether the change is Trivial or the person chose other reviewers or none, the main thread checks the docs itself without starting a reviewer. It searches the repo's docs for each name and rule the diff changes, fixes what no longer matches, updates any doc the repo says such a change must update, and says what it searched and changed. Before, a Trivial change or a declined review got no docs check at all. `kit:do-issue`'s summary before approval reports that check.
- `kit:code-reviewer` gains a *Docs* extension heading: where the repo's docs and help live (README, `CLAUDE.md`, a help center or in-app help, architecture docs, CHANGELOG) and which of them a change must update. Its docs check and last pass search every place the heading lists, and flag a doc the heading says a change must update when the diff leaves it alone. Renaming or removing a name used outside its own file now triggers the docs check too. Without the heading it searches the README, `CLAUDE.md`, any `docs/` folder and any help it finds, and adds a Nit that the extension has no *Docs* heading. Its description now says it isn't for changes `kit:review` classes as Trivial, rather than "docs-only". Before, the core said "the extension says where those docs live", but no heading held them, so repos folded them into *What to check* or *Files to read*. `kit:review`'s main-thread check reads the same heading.
- Review coverage rests on commits, not on the main thread's account (#92). Before, nothing was committed until approval, so the gate had no commit to check the account against.
  - **Committing as it goes.** `kit:do-issue` commits locally from the start. Only the push and the PR wait for approval. It works on a branch named for the issue, started with `--no-track` from the base, so the base never passes for the branch's own upstream. The base is the branch the repo's PRs target, as do-issue's *Pull request* extension section or the repo's `CLAUDE.md` names it, otherwise origin's default branch (#110). It passes the base to the reviewers and the gate, and opens the PR against it. It stages its own files by path and never skips a commit hook. It commits before each round of reviewers and before the gate, and commits each fix for a finding on its own, with a message naming the reviewer and the finding. The rule against closing keywords in commit messages moves to step 3, since commits now exist from the start.
  - **The stop for approval.** It keeps the gated commit under `refs/kit/gated/<branch>` and soft-resets, so the change shows as staged for the person to read: to the last pushed commit if the branch has one, otherwise to the merge base. Before resetting a pushed branch it fetches and checks `git merge-base --is-ancestor origin/<branch> HEAD` (#110). If that fails, someone else pushed to the branch or it was rewritten, and the reset would stage their work as deleted. So it doesn't reset: it stops and tells the person, who decides how to bring their commits in (by default a merge, never a force-push), and the result goes back through the gate. A push rejected after approval gets the same treatment. In relaxed mode there's no stop and no reset, and the branch's commits are pushed as they are.
  - **After approval.** It unstages any file outside the change, checks the staged tree still matches the gated commit, commits once, checks again after commit hooks, and pushes. A difference, the person's own edits included, goes back through the gate on top of the gated commit, so the reviewers' commits stay in the branch's history. The PR body doesn't link the commits the reviewers and the gate read, since the reset leaves them off the pushed branch.
- After a NO-GO, `kit:do-issue` asks about re-running each reviewer whose read predates a non-trivial fix, and passes the re-runs the person declines to the gate.
- Each reviewer (code-reviewer, security-reviewer, trust-safety-reviewer, qa-engineer, designer) opens its report with a **Reviewed:** line naming the commit it read and any uncommitted changes. It notes HEAD first, and reports a dirty tree rather than refusing it.
- `kit:release-engineer` names the commit it gates. For each reviewer's commit it diffs that commit against the gated one itself and lists the commits between them. A change after a reviewer's read is a gap unless:
  - the person declined that reviewer's re-run;
  - the change is trivial by `kit:review`'s tiers; or
  - it's a fix for another reviewer's finding that that reviewer re-read, or whose re-run the person declined.

  A read that included uncommitted changes to the change's files is a gap unless the person accepted it. Uncommitted files outside the change, such as another session's edits, are listed, not counted. A reviewer with no **Reviewed:** line, such as a repo's own copy, is checked against the HEAD the main thread noted when it started.
- `kit:release-engineer` now checks reviewer decisions (#68). A decision the account doesn't show the person answering is a gap, and so is an account that ran security-reviewer without saying whether it raised any. When code-reviewer didn't run, an account that doesn't say what `kit:review`'s docs check searched and changed is a gap too (#51's check). `kit:do-issue` step 5's account lists each decision with its answer.
- `kit:review` commits the work before starting reviewers, staging the change's files by path and never skipping a commit hook, asks each reviewer to name the commit it read, and names the worktree's path in the brief. Outside `kit:do-issue`, if it committed only for the reviewers, it resets afterwards and switches back to the person's branch. Its description and code-reviewer's now say "before pushing", not "before committing".
- `kit:qa-engineer` reads each assertion and asks what it would catch (#56). A test that checks only a type, a time limit or something true anyway proves nothing, so it doesn't count as coverage. Before, the core caught such tests only through a mutation check. In pilot-forge's comparison, two of them (a test of typing into a cluster that asserted only the outcome's type and duration, and a "never touches Camp Tasty" test that couldn't fail) each came up in 1 of 3 runs without the line and in 3 of 3 with it, with the same extension both times. Three runs a round is noisy: an earlier round without the line caught the second in 3 of 3.

Extension headings:
- **New:** `## Docs` in `.claude/kit/agents/code-reviewer.md`. Existing extensions keep working without it. A repo that lists its docs under *What to check* or *Files to read* (umami's help articles, tapestry's `HelpDialog.tsx`, tutorial-forge's CHANGELOG) can move each location, with the rule for when it must change, to *Docs*.
- **Optional:** `.claude/kit/skills/do-issue.md`'s `## Pull request` may name the branch PRs target. A repo whose PRs target the default branch, as every repo using kit does today, needs nothing.
- **qa-engineer's headings don't change.** A repo whose spec sets rules its output must keep should list those sections under *Files to read* in `.claude/kit/agents/qa-engineer.md`. In pilot-forge's comparison, adding them brought back the gaps that rest on its spec; no core change was needed for those (#56).
- **A repo's own reviewer copy** that writes no **Reviewed:** line is checked against the HEAD the main thread noted when it started, so it needs no change. Adding the line lets its report name the commit itself.

Other changes, outside extensions. Each must merge before or with this release's catalog PR: a CLAUDE.md wins over a skill, so a repo whose CLAUDE.md still says "nothing committed" never commits, every reviewer reads a dirty tree, and the gate says NO-GO. Once they merge, merge `main` into every open branch and worktree in those repos too: a branch that hasn't keeps its old CLAUDE.md while it runs the new core.
- claude-kit's commit convention ("John reviews before anything is committed") changes to match (jbrecht/claude-kit#114).
- pilot-forge's and tapestry's `CLAUDE.md` say do-issue stops "before anything is committed": change that to "before anything is pushed" (jbrecht/pilot-forge#92, jbrecht/tapestry#150).
- The agent rosters in pilot-forge's, tapestry's, tutorial-forge's and umami's `CLAUDE.md` say code-reviewer runs "before committing": change that to "before pushing", or a session may hold off committing until review, or review before every local commit (jbrecht/tutorial-forge#93, jbrecht/umami#1822, and the two above).
- umami's `.claude/settings.json` has a hook on `git commit` that reminds the session to run a code-reviewer pass before each commit. It now fires on every local commit, so move it to `git push`. umami's husky `pre-commit` hook (lint-staged, with fixers) now runs on every local commit too; a lint error blocks the commit until it's fixed (jbrecht/umami#1822).

After this release: pilot-forge switches to `kit:qa-engineer` (jbrecht/pilot-forge#94).

## v1.3.1

- `kit:roadmap`'s `roadmap.sh apply --check` counts adding an issue's card once per issue, not once per line (#82). Before, a file with two or more Project-field lines (Priority, Status) for an issue not yet on the board counted the card add on each of them, so the write count it printed, and the "more than about 20 writes" warning that rests on it, came out high; in the v1.3.0 smoke test it said 6 where the run made 5. The real run was already right: it adds the card once and re-reads each field before writing it.

Extension headings: none.

## v1.3.0

- `kit:roadmap`'s `roadmap.sh apply FILE` applies an approved list of changes in one paced process (#76). The file has one tab-separated change per line: an issue, a field (a Project single-select field such as Priority or Status, `milestone`, or `close`), the value it had when the list was read, and the new value; `none` clears a value, and `new-goal` lines create milestones. `apply --check` reads only: it reports each line as will change, already done or moved (its value is no longer the one in the file) and counts the writes. The real run creates new goals first, re-reads each field just before writing it, skips a line that has moved and lists it for the owner, and stops at the first refusal with the reset times and the lines it didn't apply. A line already at its new value counts as done, so a rerun after a refusal writes nothing twice. Before, the main session applied a grooming run's approved proposals with one `roadmap.sh set` or `gh` call at a time, overwriting any change made since the grooming read; run in parallel, as Code Mode does, those calls were a burst of writes.
- `close` lines close an issue as completed or not planned (or reopen it), with an optional comment posted after the close. New goals always come last, since a milestone's number is its place in the order; `apply` says which goal they'll follow, and the owner reorders by hand.
- Grooming proposals carry the current value: `#N → field → current value → new value — reason`, and `new goal → <Title> → <description> — reason`, so an approved list becomes the change file line for line. `references/grooming.md` says to apply an approved list with `apply`.

Extension headings: none. A repo's product-manager extension that spells out the old `#N → field → new value` format should add the current value.

## v1.2.0

- New skill `/kit:pdf-check` (#65): a script and a method for checking what a PDF really looks like. `pdfcheck.py` renders pages to PNG, prints each page's text and finds which page a line lands on, lists link annotations (an unresolved link shows as `UNRESOLVED` instead of crashing) and the fonts a PDF uses, and diffs two PDFs, or two folders of them, page by page, writing before, after and diff images of each differing page. It uses poppler when installed and Swift/PDFKit on a Mac with nothing installed, and says what to install when neither is there. `selftest.py` checks it works in the current environment. The skill body is the method sessions kept relearning: render a baseline alongside the change so the check can fail, render both in the same environment with a light color scheme forced, measure the noise by comparing the baseline with itself, show the images with `open -a Preview`, and name what the check didn't cover. It starts from md2pdf.me's `tools/pdf-check` (jbrecht/md2pdf.me#60).

Extension headings: new, in `.claude/kit/skills/pdf-check.md`: `## Producing the PDF` (how to build the PDF under test and a baseline from `main`) and `## Notes` (unstable inputs, measured noise). No existing extension changes. md2pdf.me can move its project skill's PDF tooling into this extension and delete its copies of `pdfdiff.swift`, `pdfpages.swift` and `pdffonts.py`.

## v1.1.1

- `kit:probe` runs on Haiku, through `model: haiku` in its frontmatter (#70). It runs at Haiku's default effort, not the session's. Before, it ran on the session's model, usually Opus. To run it on another model once, pass the Agent tool's `model`, which wins over the frontmatter. The roster in `plugins/kit/README.md` gains a Model column.
- `kit:release-engineer` and `kit:product-manager` stay on the session's model. In a comparison on umami (#70), Sonnet fell short at its default effort and at `effort: high`. At each effort, one of three release-engineer runs gave a "conditional GO" with the targeted e2e not run, which the core forbids; every Opus run said NO-GO. At high effort, product-manager consistently raised two of the six product decisions the Opus runs did, against a bar of five, and drafted fewer issues.

Extension headings: none. No repo changes anything.

## v1.1.0

- `kit:security-reviewer` raises risks that need no attacker (#55). When it can't construct an exploit path but a change widens what a destructive operation can reach, such as which database a reset may target, or contradicts a recorded rule (a spec, `CLAUDE.md`, the conventions it imports) about which data, environments or access an operation may touch, it puts the change in a new **Decisions for you** section, after the findings and without a severity. Anything with an exploit path stays a ranked finding. Before, the rule that every finding is an exploit path filtered these out: in pilot-forge's comparison, no run of the core raised that pilot-forge PR #31 made a hosted Supabase project resettable, against its spec and the never-reset-a-remote-database rule, while every run of the old copy did. Its description and the roster now name destructive operations as a reason to run it.
- `kit:review` gives a reviewer's decisions to the person instead of sorting them into fix, file or drop, and waits for the answer: a standing approval never gives one. Code changed on the answer gets the re-run offer a finding's fix gets. `kit:do-issue`'s review step waits for those answers, its summary before approval lists each decision and its answer, and its pre-code review adds security-reviewer when a change touches what a destructive operation may target.

Extension headings: none.

## v1.0.3

- `kit:roadmap`'s `roadmap.sh plan` covers a Project shared by several repos (#24). It lists every open item on the board, showing another repo's issues, blockers and PRs as `owner/repo#N`; before, it dropped them, so a product-manager grooming md2pdf.me never saw md2pdf's issues. The not-on-the-board check still covers only the current repo by default, because a board can hold a few of another repo's issues on purpose (claude-kit's holds some of umami's and tapestry's). `plan owner/repo…` checks those repos too, and `plan` names the repos it skipped. The skill and the grooming guide note that another repo's issues carry that repo's milestones, never this repo's goals.

Extension headings: none. A repo whose board holds another repo's whole plan (md2pdf.me holds md2pdf's) says so in its CLAUDE.md Roadmap section, with the setup template's new optional **Shared board** bullet, so its product-manager runs `roadmap.sh plan owner/repo`.

## v1.0.2

- A PR says `Part of #N` instead of `Fixes #N` while an acceptance criterion can only be checked after merge, such as a run in a fresh session or a production check (#48). Merging with `Fixes #N` closed the issue and moved it to Done with that check still open. `kit:do-issue` step 7 has the rule: keep closing keywords for #N out of the PR body and the commits, name the remaining criteria in the PR body, then record their results on the issue and ask the person to close it. `kit:roadmap` and its CLAUDE.md template point to it.
- `kit:release-engineer` adds an **after merge** list to its acceptance check: criteria the diff implements but only the merged code can prove. It says which keyword the PR takes, and returns NO-GO when that list isn't empty and the branch's commits, an open PR or a draft body has a closing keyword for the issue.

Extension headings: none. A repo whose CLAUDE.md Roadmap section came from the old template says only "put `Fixes #N` in the PR": add the template's new `Part of #N` clause, or a session there may follow CLAUDE.md over the skill.

## v1.0.1

- `kit:roadmap`'s setup hides finished work (#57). The views table gives Plan the filter `-status:Done` and Bugs `label:bug -status:Done`. The check after copying the template also lists the Project's workflows, and expects "Auto-archive items" on. Copies keep it on; a Project built from scratch gets it as an owner step in the web UI, with GitHub's default filter `is:issue is:closed updated:<@today-2w`.

Extension headings: none.

## v1.0.0

kit's release is pinned in its own catalog, not in each repo (#49, #50). The agents, skills and hook are unchanged from v0.10.3.
- `.claude-plugin/marketplace.json` points the kit entry at a release tag, as a `git-subdir` source with an `https://` URL. That `ref` is the version every repo runs, and each release ends with a PR that moves it.
- Repos declare `jbrecht` with no `ref`. Claude Code keeps one marketplace per name per person, so per-repo pins competed: a repo's version depended on which repo had last started a session, and could go backwards.
- `gh auth setup-git` is required. Without it, installing or updating kit fails with `could not read Username`.

First, each person runs `gh auth setup-git` once. Then every consuming repo drops `ref` from `extraKnownMarketplaces.jbrecht.source` in `.claude/settings.json`, and from `.claude/settings.local.json` if a just-for-you setup declares `jbrecht` there. Merge those PRs in one sitting, then merge `main` into your open worktrees: until every checkout has dropped its `ref`, a session started in one that still pins it pulls your kit back to that tag's catalog.

Extension headings: none.

## v0.10.3

- Cores name other agents and skills one way (#37). A skill, or an agent a core starts or loads, is `kit:<name>`, backticked. An agent named as a role or lane ("Not for reviewing code (code-reviewer)") stays bare, so a repo's own copy is used until it migrates. Bare names lost their backticks in `kit:designer`, `kit:trust-safety-reviewer` and `kit:do-issue`'s pre-code reviewers, and `kit:review` and the README now name `kit:do-issue` with its prefix. The rule is in kit's CLAUDE.md › Writing cores.
- `kit:roadmap`'s setup: the CLAUDE.md Roadmap template names `kit:roadmap`, and the closing report offers a repo extension for `kit:product-manager` instead of a repo-local product-manager agent.

Extension headings: none.

## v0.10.2

- `kit:review` recommends reviewers and starts none until the person agrees (#36). Step 2 gives the tier, the reviewers and why, then asks, even when it recommends none; step 4 asks before re-running a reviewer after a fix. Standing approval for a batch of work still counts as an answer. `kit:do-issue` asks the same way before a re-run, including after a NO-GO from the ship gate.
- `kit:release-engineer` treats the reviewers the person chose as the requirement. A smaller set than recommended, or a declined re-run, is reported as the person's decision, not a gap.

Extension headings: none.

## v0.10.1

- `kit:do-issue` names, in one line, each pre-code reviewer that its defaults or the repo's extension call for and that it's skipping, and why, so the person can overrule it (#40). Its depth line also names the steps that depth drops. umami's first live run skipped the designer at full depth without a word.

Extension headings: none.

## v0.10.0

- `/kit:do-issue` skill: the issue-to-PR pipeline (#4). It claims the issue (Status In Progress), plans with `kit:product-manager`, reviews the plan before code when it's risky, implements in the main thread, reviews the diff with `kit:review`, runs `kit:release-engineer`, stops for approval, then opens the PR. The person chooses which reviewers run from `kit:review`'s recommendation, and which findings become issues. A PR that must open early is marked so nobody merges it. Built from umami's do-issue skill and `WORKFLOW.md`, tapestry's gates and pilot-forge's do-issue memory; the ledger is in claude-kit's `docs/migration/do-issue.md`.

Extension headings: new optional `.claude/kit/skills/do-issue.md`, with `## Planning`, `## Pre-code review`, `## Implementing`, `## Ship gate`, `## Pull request` and `## Filing`. Without one, the skill runs its defaults: kit:roadmap's Status, its default pre-code triggers and `kit:release-engineer` as the gate. A repo with its own `do-issue` skill has both until it deletes its copy, so delete it in the PR that adds the extension.

## v0.9.0

- `kit:release-engineer` agent: the ship gate before a PR opens (#12). It checks the diff against the issue's acceptance criteria (met, unmet, scope creep), runs the fast checks and the targeted slow tests, reconciling the run to the expected count, and lists what merge and deploy require: migrations, env vars, one-way steps, rollback. It loads `kit:review` to check that the reviewers the diff requires ran on the final commit; a missing review, or no account of one, is a NO-GO unless review was waived. It returns GO or NO-GO and never edits. Built from umami's copy; the ledger is in claude-kit's `docs/migration/release-engineer.md`.

Extension headings: new optional `.claude/kit/agents/release-engineer.md`, with *Repo context* (where code and tests live), *Files to read*, *Stack cautions*, *What to check* (how source maps to tests, what merging triggers), *Skills to load* (a repo's old `skills:` preloads go here), *Defaults* (base branch, check and test commands, whether anything runs tests after you) and *Extra output*.

## v0.8.0

- `kit:designer` agent: critiques what users see, on a plan before code, a diff, or a named page, flow or artifact (#11). It judges the rendered output, not the code: screenshots of an app, a CLI's real output, frames of a video. It tags each finding Blocker / Should fix / Nit and splits quick wins from design decisions. It changes nothing unless asked. Its tools include `mcp__chrome-devtools` for live pages; it runs without them where a repo has no such server. Built from three repos' copies; the ledger is in claude-kit's `docs/migration/designer.md`.

Extension headings: new optional `.claude/kit/agents/designer.md`, with *Repo context* (the product, its surfaces and users), *Files to read* (design system, recorded decisions), *Stack cautions*, *What to check*, *Skills to load* (a repo's old `skills:` preloads go here), *Defaults* (base branch, how to capture output) and *Extra output*.

## v0.7.0

- `kit:qa-engineer` agent: audits test coverage of a feature area or a diff, walking each journey as each kind of user and their clumsy and hostile variants, and proposes a P0 / P1 / P2 test plan (#10). It mutates code to check that a test is real, and writes tests only when asked, proving each new one can fail. Its tools include `mcp__chrome-devtools` for live pages; it runs without them where a repo has no such server. Built from four repos' copies; the ledger is in claude-kit's `docs/migration/qa-engineer.md`.

Extension headings: new optional `.claude/kit/agents/qa-engineer.md`, with *Repo context* (users and test tiers), *Files to read*, *Stack cautions*, *What to check*, *Skills to load* (a repo's old `skills:` preloads go here), *Defaults* (base branch, test and coverage commands) and *Extra output*.

## v0.6.0

- `kit:product-manager` agent: grooms the repo's GitHub backlog through `kit:roadmap`, which it preloads (#9). It proposes plan changes and at most two issue drafts for the person to approve, surfaces blocking decisions, and never edits or closes issues. Built from six repos' copies; the ledger is in claude-kit's `docs/migration/product-manager.md`.
- `kit:roadmap`: `references/product-manager-agent.md` is now a template for `kit:product-manager`'s repo extension, not a whole agent to copy. Standing priorities stay in the CLAUDE.md Roadmap section.

Extension headings: new optional `.claude/kit/agents/product-manager.md`, with *Repo context*, *Files to read*, *Stack cautions*, *What to check*, *Skills to load*, *Defaults* and *Extra output*. A repo replacing its own product-manager moves its product context there, and its standing priorities to CLAUDE.md's Roadmap section.

## v0.5.0

- `/kit:roadmap` skill: the roadmap skill, moved from each person's `~/.claude/skills/roadmap/` into kit so it's versioned (#2). Its `roadmap.sh` now:
  - passes `gh`'s own errors through, and prints the reset times when GitHub refuses a call;
  - takes several issues in one `set` (`set 3 4 5 Status Todo`), looking the Project and field ids up once and pacing the writes;
  - names a blocker from another repo as `owner/repo#N`;
  - adds `roadmap.sh limit`, which shows whether GitHub is accepting calls.
  - `plan`'s "not on the Project" check now looks only at this repo's issues, so a shared Project no longer hides one repo's issue behind another's of the same number.
- Agents that preloaded `roadmap` preload `kit:roadmap` instead (`skills: [kit:roadmap]`). The product-manager template in `references/` says so.

Extension headings: new optional `.claude/kit/skills/roadmap.md`, with `## Notes`.

After upgrading, delete your personal copy at `~/.claude/skills/roadmap/` once every repo you use it in has kit at this release.

## v0.4.0

- `kit:trust-safety-reviewer` agent: trust, safety and privacy review of interpersonal features, before code or on a diff, for authorized-but-harmful use (#8). Every finding is a harm scenario. It shares security-reviewer's Critical / High / Medium / Low definitions, with one line on reading them for harm between users. Built from umami's copy; the ledger is in claude-kit's `docs/migration/trust-safety-reviewer.md`.

Extension headings: new optional `.claude/kit/agents/trust-safety-reviewer.md`, with *Repo context*, *Files to read*, *Stack cautions*, *What to check*, *Skills to load*, *Defaults* (base branch, paths to skip) and *Extra output*.

## v0.3.0

- `kit:security-reviewer` agent: application security review of a diff or feature area for unauthorized access, with every finding traced to an exploit path; Critical / High / Medium / Low; Checked, no issues; Outside this diff; Unverified concerns (#7). Built from four repos' copies; the ledger is in claude-kit's `docs/migration/security-reviewer.md`. It never runs checks itself.

Extension headings: new optional `.claude/kit/agents/security-reviewer.md`, with *Repo context*, *Files to read*, *Stack cautions*, *What to check*, *Skills to load*, *Defaults* (base branch, paths to skip) and *Extra output*.

## v0.2.1

- `kit:code-reviewer` gains a last pass before its report: it re-reads changed comments, user-facing strings, and docs or help that describe the changed behavior against the new code (#6). The first behavior comparison found these were the findings it most often missed.

Extension headings: none.

## v0.2.0

- `kit:code-reviewer` agent: pre-commit review of everything not yet on the base branch, with Blocker / Should fix / Nit findings, Routed, Outside this diff and a one-line verdict (#6). Built from the five repos' copies; the ledger is in claude-kit's `docs/migration/code-reviewer.md`.
- `/kit:review` skill: classifies a change as trivial, ordinary or risky, names the reviewers in one line, runs them in parallel scoped to the diff, re-runs only the reviewer whose finding was acted on, caps the rounds, and sorts each finding into fix, file or drop (#3). Without a routing table it picks code-reviewer alone.

Extension headings:
- New optional `.claude/kit/agents/code-reviewer.md`, with *Repo context*, *Files to read*, *Stack cautions*, *What to check*, *Skills to load*, *Defaults* (base branch, paths to skip, fast checks) and *Extra output*. Without *Defaults*, it diffs against origin's default branch and runs no checks.
- New optional `.claude/kit/skills/review.md`, with `## Routing table` and `## Tier changes`.

## v0.1.3

Upgrade docs corrected after testing two worktrees on different tags (#1). No agent, skill or hook changed.
- kit's version is per person, not per branch. Each person has one installed kit, and every checkout that enables it runs that one, so `ref` is changed on `main` only.
- After a major release, everyone runs `claude plugin update kit@jbrecht --scope project` and merges `main` into their open worktrees.

Extension headings: none.

## v0.1.2

Upgrade docs corrected after testing a `ref` bump in umami (#1). No agent, skill or hook changed.
- The pin needs `"autoUpdate": true` beside `source`. Without it, changing `ref` fetches the new tag but leaves the installed kit on the old one.
- A bump arrives during each person's first interactive session after it, or at once with `claude plugin update kit@jbrecht --scope project`.

Extension headings: none.

## v0.1.1

Setup docs corrected after proving v0.1.0 in umami (#1). No agent, skill or hook changed.
- A consuming repo must track `.claude/settings.json` in git, and allow `Bash(cat *)` so kit skills can include its extensions.
- Installing kit once (`claude plugin install kit@jbrecht --scope project`) is a required step, not a fallback.

Extension headings: none.

## v0.1.0

The skeleton, for proving the core-plus-extension mechanism before any real agent moves in.
- `kit:probe` agent: reports whether the repo's extension, CLAUDE.md, a named project skill and its tools reached it.
- `/kit:probe` skill: reports whether the repo's skill extension was included.
- `SubagentStart` hook (`load-extension.sh`): adds `.claude/kit/agents/<name>.md` to every `kit:<name>` agent's context.

Extension headings: none yet.
