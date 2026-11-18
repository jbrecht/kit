---
name: do-issue
description: The issue-to-PR pipeline. Claim the issue, plan it with `kit:product-manager`, review the plan before code when it's risky, implement in the main thread, review the diff with `kit:review`, run the ship gate (`kit:release-engineer`), stop for approval, then open the PR. Use whenever the person you're working for says "do issue N", "take #N", "pick up #N", "start on N" or otherwise hands you a GitHub issue to implement, or several related issues to ship in one PR ("do 84, 85 and 90 together"). Not for reviewing a change on its own (`kit:review`) or grooming the backlog (`kit:product-manager`).
argument-hint: <issue number> [more issue numbers]
---

# Do an issue

These steps are the strong default for taking an issue to a reviewed PR: a playbook, not a cage.

## The repo's gates

--- start of repo extension ---
!`cat "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.claude/kit/skills/do-issue.md" 2>/dev/null || true`
--- end of repo extension ---

A repo's extension may have six headings: `## Planning` (which issues get a harder validity check, and any cap on how many go in one batch), `## Pre-code review` (which reviewers read the plan, and when, in place of `kit:review`'s routing table or beside it; step 2), `## Implementing` (skills to load while writing the code), `## Ship gate` (what runs instead of, or beside, `kit:release-engineer`), `## Pull request` (the branch PRs target when it isn't the default, labels, CI facts, how to mark a PR that opens early) and `## Filing` (a cap on new issues per PR).

On the repo's gates the extension wins. It can't remove the stop for approval or move the PR earlier; only the person can relax those (step 6).

## Scale it to the risk

Before starting, say which depth you chose and which steps it drops, in one line. Risky work (auth, payments, migrations, a new endpoint, anything wide or hard to reverse) gets every step. A small localized fix may skip steps 1 and 2 and need one reviewer or none. Lean toward thoroughness for security-sensitive or hard-to-reverse work, toward brevity for the trivial.

## Several issues in one PR

Handed several issues to ship together, run the pipeline once for the batch: one plan, one review, one gate, one stop for approval and one PR. Each step below says what changes with several; the rest is as for one. There's no cap on how many issues: the plan says when one doesn't belong (step 1). Choose the depth for the riskiest issue in the batch. Whatever the depth, a batch never skips step 1's check that its issues belong together, or a cap the extension's planning section sets: a depth that drops the plan does that check in the main thread.

## 0. Claim the issue

The moment you're handed it, before planning, mark it taken so nobody else starts it. When the repo has a roadmap, load `kit:roadmap` and run its `roadmap.sh claim N`; with several issues, claim them in one call (`roadmap.sh claim 84 85 90`). It sets Status to In Progress, and refuses, claiming none, if any of them is already In Progress or closed. On a refusal, stop and ask the person: someone else may be working on that issue. Carry on only if the person says the claim is theirs (they claimed it before handing it over, or this session is resuming its own work), and then claim the rest of the batch. Check a closed issue's number with them. That's the one claim; don't add a second signal. If the work is abandoned, or an issue is dropped from the batch, undo the claim on each issue it leaves, without being asked, with `roadmap.sh set N Status` and the value `claim` printed it had, or Todo where it printed `none`, since `set` can't clear a field: a stale claim reads as "somebody has this" and parks the issue.

## 1. Plan

`kit:product-manager` reads the issue and the code and drafts a plan, naming the reviewers it expects. It also checks the issue is still right: if it looks wrong, already solved or superseded, pause and ask before writing code. The extension's planning section says which issues get a harder look. Keep the plan as a local working doc; post it to the issue only if planning substantively changes the issue's goal or nature.

With several issues, ask `kit:product-manager` for one plan with a section per issue, each checked on its own, plus the order they go in and any work they share. Ask it also whether each issue belongs in the batch: one doesn't when it's in an unrelated area, or bigger or riskier than the rest, so it would hold them up in review or at the gate. A bug bash (`kit:bug-bash`) batches quick fixes across areas on purpose, so there only size or risk makes one a misfit. Put any misfit to the person before writing code; they decide whether it stays.

**Ask about reviewers once, here.** Check the plan's reviewers against step 2's rule and `kit:review`'s routing table and tiers, loading `kit:review` as step 2 says, then ask the person one question before any reviewer starts. Name the reviewers step 2 will run on the plan, those `kit:review` expects on the diff (step 4), and each you'd skip and why, for example: "Plan: designer. Diff, Risky: code-reviewer, designer, qa-engineer (it reviews only diffs, so not on the plan). Run them, and their re-runs on fixes for their findings, without asking?" With several issues, ask once for the batch. Start nothing until they answer. They may take fewer, more or none ("none" runs no reviewer). A bare "no", "ask me" or an unclear answer approves nothing in advance: ask which plan reviewers to run before step 2 starts any, and ask again at step 4. Any other answer is the standing approval (`kit:review` step 2) that steps 2 and 4 go by. It never answers a decision a reviewer puts to them: that always waits for their answer. Ask at every depth: a depth that drops the plan asks in the main thread, right after step 0's claim, naming the reviewers the issue implies.

## 2. Review the plan before code

Run the reviewers whose lens applies, on the plan, before any code exists, and fold their concerns into it. Design and security problems are cheap to fix up front and expensive after, and consent and visibility rules are the hardest to retrofit once the schema and flows exist.

`kit:review`'s routing table picks them, the same table that picks the diff's: the repo's `## Routing table`, or kit's default table without one. Load `kit:review` with `Skill` if it isn't in your context yet, for its table and tiers: you apply them now, and its steps run at step 4. Match each row against what the plan will change, its files and its behavior. Of the reviewers the matching rows name, run only those that read plans: a reviewer does when the description of the copy that would run says it reviews a plan before code exists. The extension's pre-code section, when it names reviewers, replaces the table for plans: run the ones it names, on its triggers, whatever their descriptions say. When it says it adds to the routing table, run its reviewers as well as the table's.

Use kit's reviewer or the repo's own copy, by `kit:review`'s rule. Skip this step on plumbing. Tell each reviewer it's reading a plan, not a diff.

Name, in one line, each reviewer that the routing table or the extension calls for and that you're skipping, and why (it reviews only diffs, so step 4 brings it back; the plan is plumbing), including when the depth you chose skips this step entirely. The person can then overrule it, as with `kit:review`'s recommendation. A silent skip reads as a review that ran.

When step 1's answer approved them, run them without asking again: that question carried the skip line, so any overrule came with the answer. If folding in a reviewer's concerns changes the plan enough to call for a plan reviewer the person didn't approve, ask about that one before it starts.

## 3. Implement

Write the code per the plan, in the main thread, not in a subagent: the main thread has the conversation, the plan and the repo's instructions, and the stop for approval sits between it and the person. Load the skills the extension's implementing section names.

The base, `<base>` below, is the branch the repo's PRs target: the one the extension's pull-request section or the repo's CLAUDE.md names, otherwise origin's default branch: the part after `origin/` in what `git symbolic-ref --short refs/remotes/origin/HEAD` prints (if it fails, run `git remote set-head origin --auto`, or ask). Run `git fetch origin` first and work from `origin/<base>`; a local `<base>` may be behind it. Before the first edit, check the checkout: if it holds changes you didn't make, or is on a branch other than the base that you didn't start, another session may be live there (sessions now commit as they go, so a clean tree proves nothing). Don't switch its branch; work in a worktree. Start a branch named for the issue (for a batch, its first issue; the gate goes by the brief's issue list, not the name) from `origin/<base>`, never on the base branch itself: `git worktree add --no-track -b <branch> <path> origin/<base>`, or, in a checkout no other session is using, `git switch -c <branch> --no-track origin/<base>`. A new worktree has none of the checkout's untracked files (`.env*`, `node_modules`): copy or install what the work needs. Without `--no-track` the branch's upstream is the base, and step 6's reset would mistake it for the branch's own pushed commits. Commit locally as you go: the commits record what each reviewer read, and they keep the work if the session dies. Stage your own files by path; `git add -A` and `commit -a` sweep up another session's work. Give each commit a message that says what it does. If a commit hook fails, fix what it reports; never `--no-verify`. Keep closing keywords for #N (`Fixes`, `Closes`, `Resolves` and their other forms) out of every commit message: one that reaches the default branch closes the issue. Push nothing before the person approves (step 6).

With several issues, give each issue's fix its own commit or run of commits, and name the issue in each message (`#85: …`), still without a closing keyword, so the person can drop one issue from the batch. That goes for every later commit too, a fix for a finding or a NO-GO included: it names the issue whose code it touches. Work two issues share goes in a commit of its own that names each of them (`#84, #90: …`), as the plan says, and stays when only one of them is dropped. To drop an issue, revert each commit that names only it (`git revert`; a rebase would rewrite the commits the reviewers read) and undo its claim (step 0). If step 6 has already reset the branch, run `git reset --soft <gated>` first: `git revert` won't run over staged changes. The revert is a change like any other: it goes through the gate, and through review if `kit:review` says it needs it, and you stop again as in step 6.

## 4. Review

Load `kit:review` on the diff, the whole batch's when there are several issues: one recommendation, not one per issue. Give the person its recommendation, which reviewers and why, in one line. If it classifies the diff as step 1's question expected (the same tier and reviewers), their answer there stands: run what they chose, say so, and go on. Compare with what the question expected, not with what they chose, so a person who dropped a reviewer isn't asked again for the same diff. If it classifies differently, or their answer approved nothing in advance, ask now and wait: the person decides which run. Then follow `kit:review` for the rest: scope each reviewer to the diff against `origin/<base>`, run qa-engineer's doubted mutations after the round, re-run the one whose finding you acted on, asking first unless step 1's answer covered that reviewer's re-runs, cap the rounds, sort each finding into fix, file or drop, and put each decision a reviewer raises to the person and wait for their answer, whatever they approved in step 1.

Commit before each round of reviewers starts, so each one reads a commit, and note HEAD as it starts: a repo's own reviewer copy may not report the commit it read. Commit each fix for a finding on its own, with a message naming the reviewer and the finding (and, with several issues, the issue, as step 3 says), so the gate can tell which change after a reviewer's read answers which finding.

**Filing.** Follow `kit:review`'s filing rule (its step 6): don't file on your own; give the person the findings sorted into "file", ranked, let them choose which become issues, and describe a security or privacy gap without exploit detail. If the extension sets a cap per PR, the surplus past it goes to the person as the same ranked list. A finding in `kit:review`'s first row (data loss, the product telling a user something false, a security or privacy gap) is always on the list, never dropped to fit a cap: "nobody will schedule it" is a reason to raise its priority, not to drop it.

## 5. Ship gate

Commit, then run `kit:release-engineer` on the final diff, unless the extension's ship gate says otherwise. Give it the issue number (with several, every issue's number and each issue the person dropped), each acceptance criterion the person deferred, with their decision, the base (`origin/<base>`) and an account of the review:
- each reviewer's last **Reviewed:** line, quoted as it wrote it, or, for a reviewer that wrote none, the HEAD you noted when it started, marked as yours;
- which reviewers the person chose, and when (step 1's question, or again at step 4), so a smaller set than recommended reads as their decision, not a gap;
- each re-run the person declined;
- each decision a reviewer put to the person, and the person's answer;
- when code-reviewer didn't run, what `kit:review`'s docs check searched and changed.

The gate works out what changed after each read itself, from the commits. Continue only on GO. A NO-GO comes back to you: fix it in its own commit (naming its issue, with several), then, unless the fix is trivial by `kit:review`'s tiers, ask in one line about re-running each reviewer whose read predates it, recommending the one whose area it touched (as in `kit:review`'s step 4). Pass the ones the person declines to the gate, then re-run it.

## 6. Stop for approval

When review and the gate pass, summarize and stop: what changed, what the reviewers and the gate found and what you did about it, what `kit:review`'s docs check searched and changed when code-reviewer didn't run, each decision a reviewer put to the person and their answer, and what you couldn't verify. With several issues, say what changed for each and the line the PR will carry for it, and stop once for the batch. Local commits on the branch are fine; don't push or open a PR until the person approves.

Before you stop, keep the commit the gate passed under a ref of its own, `git update-ref refs/kit/gated/<branch> HEAD`, which isn't a branch and isn't pushed. Then soft-reset, so the change shows as staged and the person can read it in one diff. Run `git fetch origin` first. If the branch has a PR, check it's still open, as *If the PR has merged* below says; if it has merged, follow that section instead of resetting. If the branch was pushed (as when a PR opened early; `git rev-parse -q --verify origin/<branch>` prints a commit), run `git merge-base --is-ancestor origin/<branch> HEAD` before resetting. If it fails, someone else has pushed to the branch or it was rewritten, and a reset would stage their work as deleted: don't reset; stop and tell the person, naming the branch and the gated commit. The person decides how to bring in the remote commits. By default, merge them (`git merge origin/<branch>`); a rebase would rewrite the commits the reviewers read. Never force-push. The merged change then goes back through the gate, and through review if `kit:review` says it needs it, and you stop again here. If the check passes, reset to the branch's last pushed commit (`git reset --soft origin/<branch>`), so the branch never diverges from the remote. If the branch was never pushed, reset to the merge base (`git reset --soft $(git merge-base HEAD origin/<base>)`). Name the branch and the gated commit in the summary.

The person may relax this in advance ("open PRs as you go once reviewers sign off"). Like a standing approval of reviewers (`kit:review` step 2), it holds only for the work they gave it for: this change or issue, or the batch they named. It never answers a decision a reviewer puts to them. With no stop there's no reset and no gated ref: step 7 skips its checks against the gated commit and its single commit, and pushes the branch's commits as they are. The check that the PR is still open (*If the PR has merged*, below) still runs before each push.

## 7. Open the PR

After approval, with `<gated>` for `refs/kit/gated/<branch>` and the change's files those `git diff --name-only $(git merge-base <gated> origin/<base>) <gated>` lists:
- Unstage, by path, any file staged outside the change, such as another session's (`git restore --staged <file>`), and leave it as it is.
- Check the change is still the commit the gate passed: `git diff --cached --quiet <gated>` (what's staged), `git diff --quiet -- <files>` (no edits on top; pass the paths themselves or `$(git diff --name-only …)` inline, since zsh doesn't split an unquoted variable and the check would then pass on one bogus path), and no new untracked files of yours in `git status --porcelain`.
- Commit what's staged once on the branch, then check again with `git diff --quiet <gated> HEAD`: a commit hook that fixes files can change the commit's tree.

When either check finds a difference, the person's own edits or a hook's included, it goes back through the gate, and through review if `kit:review` says the change needs it. Put it on top of the gated commit, so the gate still sees the commits behind each reviewer's read: `git reset --soft <gated>`, stage the difference by path, commit it, run the gate, and stop again as in step 6.

Once both checks pass, push, after checking that the branch's PR, if it has one, is still open (*If the PR has merged*, below). If the push is rejected, someone pushed after your stop: don't force-push or pull. Run `git reset --soft <gated>` (its tree is the one you just committed), so the reviewers' commits are behind what you merge, then `git fetch origin`, bring their commits in as step 6 says when its check fails, and stop again. Once the push succeeds, delete the ref (`git update-ref -d refs/kit/gated/<branch>`), open the PR against the base (`gh pr create --base <base>`) with `Fixes #N` in its body (with several issues, one line per issue, as the gate says for each), unless the push went to a PR that's still open, and report back.

When an acceptance criterion can only be checked once the code is merged (a run in a fresh session, a production check), or the person deferred it, the gate lists it, and the PR says `Part of #N` for that issue instead: merging `Fixes #N` into the default branch would close the issue and move it to Done with that criterion still open. Keep closing keywords for #N out of this commit's message too (step 3). Name the remaining criteria in the PR body. Once they pass, record the results on the issue and ask the person to close it. A deferred criterion won't pass on its own, since it needs new work, and step 0's claim would leave the issue parked In Progress. So your report says the issue stays open with that criterion outstanding, and offers to record the deferral on the issue (a `Decision (…)` comment) and, when the repo has a roadmap, move its Status back to Todo (`roadmap.sh set N Status Todo`); do both once the person agrees. The PR body carries the decision history: what was tried, what review caught, and why. That history doesn't go in code comments. Don't link the commits the reviewers and the gate read: step 6's reset leaves them off the pushed branch, so the links lead nowhere. Address the PR's findings before merge.

GitHub acts on a closing keyword only in a PR into the default branch. When `<base>` isn't the default branch, merging `Fixes #N` leaves the issue open and In Progress. The later PR that brings `<base>` into the default branch may not close it either: that depends on whether the repo's merge settings copy the PR body into the merge commit, since no commit of yours carries the keyword (step 3). So the PR still says `Fixes #N` or `Part of #N` as above, to name the issue, and your report tells the person the issue may stay open after merge and asks them to close it then, once every criterion has passed.

## If the PR has merged

The person may merge a PR as soon as it's called ready, and work on the branch can go on after that: a fix for a PR finding, or the next part of the issue. So before each push to a branch that has a PR, and before step 6's reset, check that the PR is still open: `gh pr view <n> --json state --jq .state`. If you didn't open the PR yourself, or the session resumed, find `<n>` with `gh pr list --head <branch> --state all --json number,state`: the open one if there is one, otherwise the most recent. Don't go by `origin/<branch>`. Once GitHub deletes a merged branch, that ref disappears when a fetch prunes it, or stays behind, stale, and passes step 6's check.

Go on (to the push, or to step 6's reset) only when it prints `OPEN`. If it prints `CLOSED`, the PR was closed without merging; if the command fails or prints anything else, the check didn't run. Either way, stop and tell the person. If it prints `MERGED`:
1. Commit all of your work on the old branch, staged, unstaged and new files, staging by path as in step 3. Delete its gated ref if it has one (`git update-ref -d refs/kit/gated/<old branch>`): the new branch gets gated afresh.
2. Note the merged PR's head commit, `<head>` below: `gh pr view <n> --json headRefOid --jq .headRefOid`. Use it, not `origin/<old branch>`, which may be gone or stale.
3. Run `git fetch origin` and `git fetch origin pull/<n>/head`: GitHub keeps that ref after deleting the branch, and `<head>` may be a commit someone else pushed (an "Update branch", a committed suggestion) that you never fetched. Then start a new branch, with a new name, from `origin/<base>`, as step 3 says.
4. Pick the commits the merged PR didn't include: `git cherry-pick <head>..<old branch>`. If a pick fails or conflicts (a merge commit in the range fails too), stop and tell the person.
5. Take the new branch through review (step 4) and the gate (step 5) as usual, since the reviewers read commits that aren't on it. Then, unless the person relaxed it, stop for approval (step 6, as a branch never pushed), and open a new PR (step 7) whose body names the merged one. If the merged PR closed #N (with several issues, any of them) while its work goes on, tell the person: reopening it is their call. With several, the new PR and the gate's brief carry only the issues whose work goes on.

## The PR is the last step

An open PR is a mergeable artifact, and a summary that reads as finished invites merging: a PR was once merged at its first commit while two rounds of security fixes sat unlanded. When CI runs, and whether a PR is a draft, is a different question from whether the work is safe to merge; only review and the ship gate answer that.

If a PR must open early because the person needs to see the work:
- Mark it so nobody merges it, from the moment it opens until review and the gate have cleared the current commit. The extension says how; without one, open it as a draft.
- Say "open, unreviewed" in the report, never "PR is up".
- A fix pushed after review puts the mark back.
