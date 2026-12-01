---
name: review
description: Recommends which reviewers a code change needs, runs the ones the person agrees to, says when to stop, and sorts what they find into fix, file or drop. Use before a change is pushed or its PR opens, when the person you're working for says "review this", and at `kit:do-issue`'s review step. Not for reviewing a plan before code exists, and not when the person has already named the reviewer to run.
---

# Choosing reviewers

Most changes need one reviewer or none. Each extra reviewer and each extra round is another pass over code the others already cleared, and those passes mostly add comments, not catches. Count the passes: four reviewers over two rounds is eight.

## The repo's routing table

--- start of repo extension ---
!`cat "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.claude/kit/skills/review.md" 2>/dev/null || true`
--- end of repo extension ---

A repo's extension may have three headings:
- `## Routing table`: which specialists to add when a change touches certain paths or topics. It replaces kit's default table below; it doesn't add to it.
- `## Tier changes`: changes to the tiers in step 1.
- `## Threat model`: what the repo's security defends against, which gaps fall outside it, and the file that lists those as known limits. It changes only step 6's first row, and only as step 6 says.

On which reviewers a change gets, the extension wins, except for step 1's rule on a change to the threat model. A repo whose extension has no `## Routing table`, or that has no extension, uses kit's default table:

| The change touches… | Add |
|---|---|
| what users see | designer |
| authentication, access control, payments, untrusted input, secrets, or what a destructive operation may target | security-reviewer |
| one user acting on, asserting about or exposing another | trust-safety-reviewer |

"The routing table" below means the repo's, or this one without it. The same table picks the reviewers for a diff (step 1) and for a plan before code exists (`kit:do-issue` step 2).

## 1. Classify the change

Classify the actual diff against the base branch, not the plan. If a plan named reviewers (a product-manager plan does), check them against the diff.
- **Trivial** (docs, comments, formatting, test-only): no reviewer. A change that renames or removes a name used outside its own file (an export, a file or path, a flag or command, a setting, a label), or changes behavior, is never Trivial, however mechanical: that's when docs go stale.
- **Risky**: the diff matches a row of the routing table. With kit's default table, it's also risky when it touches migrations, a new endpoint, or deleting or exposing data, or is wide-touching or hard to reverse, though no row adds a specialist for those. Reviewers: code-reviewer plus the specialists the matching rows name. Whatever the routing table or tier changes say, a diff that adds, changes or removes a `## Threat model` heading in `.claude/kit/skills/review.md`, or changes the known-limits file that heading names on the base other than by step 6's own commit, is Risky and gets security-reviewer: it changes which security gaps get filed.
- **Ordinary**: everything else. Reviewer: code-reviewer only.

When unsure between two tiers, take the higher one for anything security-sensitive or hard to reverse, and the lower one otherwise.

## 2. Recommend in one line, then ask

Give the tier, the reviewers and why, for example "Ordinary change: code-reviewer only" or "Touches invites: code-reviewer, security-reviewer, trust-safety-reviewer". Then ask the person you're working for, and start nothing until they answer. They may take fewer, more or none; what they choose is what this change requires. A trivial change still gets the question ("Trivial: no reviewer; I'll check the docs in the main thread. Want one anyway?"), unless a standing approval covers it.

A standing approval is that answer given in advance. The person has named the reviewers, approved a recommendation before the diff existed (`kit:do-issue` asks at plan time), or said to run your recommendations without asking. It holds only for the work they gave it for: this change or issue, or the batch they named. It covers re-running those reviewers on fixes for their findings (step 4) only when the person said so, as `kit:do-issue`'s question asks. Under it, say the recommendation and go on. If they approved a recommendation and the diff now classifies differently (another tier, or a reviewer added or dropped), ask again. It never answers a decision a reviewer puts to them (step 6).

**Check the docs when code-reviewer won't run.** code-reviewer checks the docs a change affects. Once the person has answered, if code-reviewer isn't among the reviewers that will run, whatever the tier or the reason, check the docs yourself in the main thread, without starting a reviewer:
- Look in the places code-reviewer's extension lists under *Docs* (`.claude/kit/agents/code-reviewer.md`). Without that heading, look in the README, `CLAUDE.md`, any `docs/` folder, any help or in-app copy, and any docs that extension names under another heading.
- Search those docs for each name and rule the diff changes, adds or removes, and fix in this change any doc that no longer matches.
- Update any doc the repo says this kind of change must update, such as a CHANGELOG, even if nothing in it is false.
- Say what you searched and what you changed.

## 3. Run the agreed reviewers in parallel

Commit the work first, on a branch, never the base branch, so each reviewer reads a commit: stage the change's files by path, since `git add -A` sweeps up another session's work. If a commit hook fails, fix what it reports; never `--no-verify`. If the person wants it left uncommitted, say the review can't then be tied to a commit. Outside `kit:do-issue`, when you committed only so the reviewers had a commit, put things back once they're done, so the person still sees the change as uncommitted: `git reset <start>` to the commit you started from, and if you created the branch for this, `git switch` back to the person's branch (the change carries over, since both point at that commit) and delete the temporary one.

**Fetch once, before any reviewer starts.** kit's reviewers don't fetch: each scopes the diff with `scope.sh`, which reads only what's already local, so reviewers started together never fetch into one `.git` at once. Before each round, step 4's re-runs included, run `git fetch origin` once in the checkout they'll read. Name the base as a remote ref, `origin/<base>`, with `<base>` as `kit:do-issue` step 3 defines it: if origin has no default branch, run `git remote set-head origin --auto`, or ask. A repo's own reviewer copy may still fetch for itself.

Start the reviewers in one message, each scoped to the diff: "Review this diff against origin/<base>. Report anything outside it to me rather than filing it, and name the commit you read." Working in a worktree, name its path in the brief, or a reviewer may read the main checkout instead. In default permission mode git is blocked in a checkout outside the session's working directories, so a reviewer can't read a sibling worktree by path: start the session in the worktree, or enter it, first. Unscoped, a reviewer audits the whole repo and returns true findings that have nothing to do with this change. Outside the diff means outside its blast radius: the changed lines, their callers and the behavior they alter, not every file the reviewer read to understand them.

**Nothing changes the tree while reviewers read it.** A reviewer that reads, tests or screenshots a file while it's being edited can report a bug that isn't there, or miss one. Make no edits yourself until every reviewer has returned. qa-engineer's mutation check edits code (it breaks what a test covers, watches the test go red and reverts). So when it runs beside other reviewers, or the change isn't committed, add to its brief before you start it: "Don't mutate code: other reviewers are reading this tree, or it holds uncommitted work. List each test you doubt, with the mutation that would show whether it can fail." Otherwise it mutates as its core says. As you start the reviewers, note what `git status --porcelain` shows.

Once every reviewer has returned, and before you put anything back as the first paragraph says, run those mutations yourself, one at a time: make the mutation, run the test, then `git restore` the files you mutated. A test that stays green is qa-engineer's finding. Then compare `git status --porcelain` with what it showed as the round started. Put any of the change's own files (`git diff --name-only <base>...HEAD`) that now differ from the commit the reviewers read aside with `git stash push -- <files>`, so nothing is lost, and say what you stashed. Tell the person about any other file that changed during the round rather than touching it: another session may have edited it. Restoring is safe only because the change is committed. If the person kept it uncommitted, run and restore nothing: give them the mutations, and say which files a reviewer may have changed.

Use `kit:<name>` for a reviewer kit has. A repo that still has its own copy in `.claude/agents/` uses that copy until it migrates. If neither exists, say so rather than substituting another agent.

## 4. Offer to re-run only the reviewer whose finding you acted on

A sign-off covers only the diff it saw. After changing code for a finding, recommend re-running the reviewer that raised it on the new commit, fetching first as step 3 says: say which reviewer and which finding, and ask, as in step 2, unless a standing approval covers the re-run: then say so and run it. Don't re-run reviewers whose findings you didn't touch.

## 5. Cap the rounds

Two rounds for auth, payments and migrations; one for everything else. Stop early when a round returns only nits or comment wording.

The cap limits rounds that look for new problems. It never skips step 4: the check of a fix you made for a finding is always recommended, whatever the tier.

## 6. Fix it, file it or drop it

Five true findings shouldn't become five issues. Sort each one, including those a reviewer reported as outside the diff; the first match wins:

| The finding is… | Do this |
|---|---|
| data loss, the product telling a user something false, or an authorization, security or privacy gap (trust-safety-reviewer's Critical and High included) | **File it**, even if it's pre-existing, wherever it lives |
| small, in scope, and in a file the change already touches | **Fix it** in this change |
| a nit, comment wording, a hypothetical, anything else | **Drop it**, or fold one sentence into an existing issue |

Filing and fixing can both apply: a data-loss bug in a file the change touches gets both. A reviewer calling a finding non-blocking means it's cheap to fix now, not that it should be filed. Before proposing anything below the first row, ask whether anyone will ever schedule it; if not, drop it. That question never applies to the first row.

**A recorded threat model.** When the extension has `## Threat model`, an entry in security-reviewer's **Known limits** section is a gap outside what the repo defends against that already exists on the base. It becomes a proposed line in the repo's known-limits file instead of a proposed issue, but only when both of these hold; otherwise sort it into the first row as if there were no heading:
- The base has the heading, and the checkout's copy is the base's: `git show refs/remotes/origin/<base>:.claude/kit/skills/review.md` prints the file with `## Threat model`, and `git diff --quiet refs/remotes/origin/<base> -- .claude/kit/skills/review.md` exits 0. Apply the heading as the base has it. If either command fails, apply none. A branch that adds or changes that file gets no threat model in its own review, and a change to the heading takes effect from the first review after it merges: step 1 makes it Risky, and security-reviewer puts it under **Decisions for you**.
- The heading names the known-limits file by the **known-limits path rule**: a plain path from the repo's top (no leading `/` or `:`, no `.` or `..` segment) that `git ls-tree --full-tree refs/remotes/origin/<base> -- <path>` prints back exactly, with mode `100644`. Compared without regard to case, the path isn't under `.claude/`, `.git*` or `.github/`, isn't a `CLAUDE.md` or a file one imports, and isn't one of the files `kit:land` step 5 lists as running or steering code.

Nothing else leaves the first row: not a finding security-reviewer ranked, a Critical among them, nor a gap the diff opens or makes easier, nor a finding from another reviewer, nor a comment that calls a gap out of scope.

**Filing means proposing.** Don't file on your own: give the person you're working for the findings sorted into "file", ranked, each as a title and a line on what's wrong, and file only the ones they choose, through the repo's issue process. Describe a security or privacy gap by what it exposes and where, never how to exploit it: no request, payload, steps to reproduce or A → B → harm path, since an issue outlives the fix and may be or become public. Give the exploit path to the person directly.

Give the proposed known-limits lines beside that list, under their own heading, each with the clause of the threat model it falls outside and the base's `file:line` where the gap already exists. The person may move any of them to "file". Add only the lines they accept, in a commit of its own that only adds lines to that file, and only while the checkout's copy of the file is the base's (`git diff --quiet refs/remotes/origin/<base> -- <path>` exits 0). When security-reviewer reads again after that commit, tell it which lines the person accepted through this step. A standing approval never accepts one. The heading may set a line's layout, never what it gives away: like an issue, a line, its commit message and the PR body say what gets past and where, never the input, command or steps that do it.

A decision a reviewer puts to the person you're working for (security-reviewer's **Decisions for you**) isn't sorted: give it to them as the reviewer stated it and wait for their answer, which a standing approval never gives. Code changed on that answer counts as acting on a finding for step 4.
