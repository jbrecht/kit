---
name: review
description: Recommends which reviewers a code change needs, runs the ones the person agrees to, says when to stop, and sorts what they find into fix, file or drop. Use before committing a change, when the person you're working for says "review this", and at `kit:do-issue`'s review step. Not for reviewing a plan before code exists, and not when the person has already named the reviewer to run.
---

# Choosing reviewers

Most changes need one reviewer or none. Each extra reviewer and each extra round is another pass over code the others already cleared, and those passes mostly add comments, not catches. Count the passes: four reviewers over two rounds is eight.

## The repo's routing table

--- start of repo extension ---
!`cat "${CLAUDE_PROJECT_DIR}/.claude/kit/skills/review.md" 2>/dev/null || true`
--- end of repo extension ---

A repo's extension may have two headings:
- `## Routing table`: which specialists to add when the diff touches certain paths or topics.
- `## Tier changes`: changes to the tiers in step 1.

On which reviewers a change gets, the extension wins. If nothing appears between the markers, the repo has no routing table, and every change that needs review gets code-reviewer alone.

## 1. Classify the change

Classify the actual diff against the base branch, not the plan. If a plan named reviewers (a product-manager plan does), check them against the diff.
- **Trivial** (docs, comments, a mechanical rename, test-only): no reviewer.
- **Risky**: the diff matches a row of the routing table. Without a table, risky means it touches authentication or authorization, payments, migrations, a new endpoint, deleting or exposing data, or is wide-touching or hard to reverse. Reviewers: code-reviewer plus the specialists the matching rows name.
- **Ordinary**: everything else. Reviewer: code-reviewer only.

When unsure between two tiers, take the higher one for anything security-sensitive or hard to reverse, and the lower one otherwise.

## 2. Recommend in one line, then ask

Give the tier, the reviewers and why, for example "Ordinary change: code-reviewer only" or "Touches invites: code-reviewer, security-reviewer, trust-safety-reviewer". Then ask the person you're working for, and start nothing until they answer. They may take fewer, more or none; what they choose is what this change requires. A trivial change still gets the question ("Trivial: no reviewer. Want one anyway?").

If the person has already named the reviewers, or said to run your recommendations without asking for a batch of work, that's their answer: say the recommendation and go on.

## 3. Run the agreed reviewers in parallel

Start them in one message, each scoped to the diff: "Review this diff against <base branch>. Report anything outside it to me rather than filing it." Unscoped, a reviewer audits the whole repo and returns true findings that have nothing to do with this change. Outside the diff means outside its blast radius: the changed lines, their callers and the behavior they alter, not every file the reviewer read to understand them.

Use `kit:<name>` for a reviewer kit has. A repo that still has its own copy in `.claude/agents/` uses that copy until it migrates. If neither exists, say so rather than substituting another agent.

## 4. Offer to re-run only the reviewer whose finding you acted on

A sign-off covers only the diff it saw. After changing code for a finding, recommend re-running the reviewer that raised it on the new diff: say which reviewer and which finding, and ask, as in step 2. Don't re-run reviewers whose findings you didn't touch.

## 5. Cap the rounds

Two rounds for auth, payments and migrations; one for everything else. Stop early when a round returns only nits or comment wording.

The cap limits rounds that look for new problems. It never skips step 4: the check of a fix you made for a finding is always recommended, whatever the tier.

## 6. Fix it, file it or drop it

Five true findings shouldn't become five issues. Sort each one, including those a reviewer reported as outside the diff; the first match wins:

| The finding is… | Do this |
|---|---|
| data loss, the product telling a user something false, or an authorization or security gap | **File it** through the repo's issue process, even if it's pre-existing, wherever it lives |
| small, in scope, and in a file the change already touches | **Fix it** in this change |
| a nit, comment wording, a hypothetical, anything else | **Drop it**, or fold one sentence into an existing issue |

Filing and fixing can both apply: a data-loss bug in a file the change touches gets both. A reviewer calling a finding non-blocking means it's cheap to fix now, not that it should be filed. Before filing anything below the first row, ask whether anyone will ever schedule it; if not, drop it. That question never applies to the first row.

A decision a reviewer puts to the person you're working for (security-reviewer's **Decisions for you**) isn't sorted: give it to them as the reviewer stated it and wait for their answer, which a standing approval never gives. Code changed on that answer counts as acting on a finding for step 4.
