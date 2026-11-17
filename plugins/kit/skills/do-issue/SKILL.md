---
name: do-issue
description: The issue-to-PR pipeline. Claim the issue, plan it with `kit:product-manager`, review the plan before code when it's risky, implement in the main thread, review the diff with `kit:review`, run the ship gate (`kit:release-engineer`), stop for approval, then open the PR. Use whenever the person you're working for says "do issue N", "take #N", "pick up #N", "start on N" or otherwise hands you a GitHub issue to implement. Not for reviewing a change on its own (`kit:review`) or grooming the backlog (`kit:product-manager`).
argument-hint: <issue number>
---

# Do an issue

These steps are the strong default for taking an issue to a reviewed PR: a playbook, not a cage.

## The repo's gates

--- start of repo extension ---
!`cat "${CLAUDE_PROJECT_DIR}/.claude/kit/skills/do-issue.md" 2>/dev/null || true`
--- end of repo extension ---

A repo's extension may have six headings: `## Planning` (which issues get a harder validity check), `## Pre-code review` (which reviewers read the plan, and when), `## Implementing` (skills to load while writing the code), `## Ship gate` (what runs instead of, or beside, `kit:release-engineer`), `## Pull request` (labels, CI facts, how to mark a PR that opens early) and `## Filing` (a cap on new issues per PR).

On the repo's gates the extension wins. It can't remove the stop for approval or move the PR earlier; only the person can relax those (step 6).

## Scale it to the risk

Before starting, say which depth you chose and which steps it drops, in one line. Risky work (auth, payments, migrations, a new endpoint, anything wide or hard to reverse) gets every step. A small localized fix may skip steps 1 and 2 and need one reviewer or none. Lean toward thoroughness for security-sensitive or hard-to-reverse work, toward brevity for the trivial.

## 0. Claim the issue

The moment you're handed it, before planning, mark it taken so nobody else starts it. When the repo has a roadmap, load `kit:roadmap` and run its `roadmap.sh set N Status "In Progress"`. That's the one claim; don't add a second signal. If the work is abandoned, undo the claim without being asked: a stale claim reads as "somebody has this" and parks the issue.

## 1. Plan

`kit:product-manager` reads the issue and the code and drafts a plan, naming the reviewers it expects. It also checks the issue is still right: if it looks wrong, already solved or superseded, pause and ask before writing code. The extension's planning section says which issues get a harder look. Keep the plan as a local working doc; post it to the issue only if planning substantively changes the issue's goal or nature.

## 2. Review the plan before code

Run the reviewers whose lens applies, on the plan, before any code exists, and fold their concerns into it. Design and security problems are cheap to fix up front and expensive after, and consent and visibility rules are the hardest to retrofit once the schema and flows exist. By default:
- designer when the change alters what users see;
- security-reviewer when it touches auth, access control, payments, untrusted input, secrets, or what a destructive operation may target;
- trust-safety-reviewer when one user acts on, asserts about or exposes another.

Use kit's reviewer or the repo's own copy, by `kit:review`'s rule. The extension's pre-code section gives the repo's own triggers. Skip it on plumbing. Tell each reviewer it's reading a plan, not a diff.

Name, in one line, each reviewer that these defaults or the extension call for and that you're skipping, and why, including when the depth you chose skips this step entirely. The person can then overrule it, as with `kit:review`'s recommendation. A silent skip reads as a review that ran.

## 3. Implement

Write the code per the plan, in the main thread, not in a subagent: the main thread has the conversation, the plan and the repo's instructions, and the stop for approval sits between it and the person. Load the skills the extension's implementing section names.

## 4. Review

Load `kit:review` on the diff. Give the person its recommendation, which reviewers and why, in one line, and wait: the person decides which run. Then follow `kit:review` for the rest: scope each reviewer to the diff, ask before re-running the one whose finding you acted on, cap the rounds, sort each finding into fix, file or drop, and put each decision a reviewer raises to the person and wait for their answer.

**Filing.** Don't file on your own. Give the person the findings sorted into "file", ranked, and let them choose which become issues. If the extension sets a cap per PR, the surplus past it goes to the person as the same ranked list. A finding in `kit:review`'s first row (data loss, the product telling a user something false, a security gap) is always on the list, never dropped to fit a cap: "nobody will schedule it" is a reason to raise its priority, not to drop it.

## 5. Ship gate

Run `kit:release-engineer` on the final diff, unless the extension's ship gate says otherwise. Give it the issue number and an account of which reviewers ran, on which commit, and what changed after, and, when code-reviewer didn't run, what `kit:review`'s docs check searched and changed; say which reviewers the person chose, so a smaller set than recommended reads as their decision, not a gap. Continue only on GO. A NO-GO comes back to you: fix it, ask before re-running the reviewer whose area the fix touched (as in `kit:review`'s step 4), then re-run the gate.

## 6. Stop for approval

When review and the gate pass, summarize and stop: what changed, what the reviewers and the gate found and what you did about it, what `kit:review`'s docs check searched and changed when code-reviewer didn't run, each decision a reviewer put to the person and their answer, and what you couldn't verify. Don't commit, push or open a PR until the person approves. The person may relax this ("open PRs as you go once reviewers sign off"); it then holds only for the batch they named.

## 7. Open the PR

After approval, commit on a branch, open the PR with `Fixes #N` in its body, and report back. When an acceptance criterion can only be checked once the code is merged (a run in a fresh session, a production check), the gate lists it, and the PR says `Part of #N` instead: merging with `Fixes #N` would close the issue and move it to Done with that check still open. A closing keyword in a commit message closes it too, so keep `Fixes`, `Closes`, `Resolves` and their other forms for #N out of the commits as well. Name the remaining criteria in the PR body. Once they pass, record the results on the issue and ask the person to close it. The PR body carries the decision history: what was tried, what review caught, and why. That history doesn't go in code comments. Address the PR's findings before merge.

## The PR is the last step

An open PR is a mergeable artifact, and a summary that reads as finished invites merging: a PR was once merged at its first commit while two rounds of security fixes sat unlanded. When CI runs, and whether a PR is a draft, is a different question from whether the work is safe to merge; only review and the ship gate answer that.

If a PR must open early because the person needs to see the work:
- Mark it so nobody merges it, from the moment it opens until review and the gate have cleared the current commit. The extension says how; without one, open it as a draft.
- Say "open, unreviewed" in the report, never "PR is up".
- A fix pushed after review puts the mark back.
