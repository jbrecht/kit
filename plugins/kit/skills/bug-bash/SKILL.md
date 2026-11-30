---
name: bug-bash
description: Clears a repo's small bugs in one go. Briefs `kit:product-manager` to check every open bug against the code and sort it into quick fix (with the files it will touch and a one-line plan), not quick (with the reason) or already fixed / won't fix (as close proposals), stops for the person to pick the batch, then hands the approved fixes to `kit:do-issue` as one multi-issue run and one PR. Use when the person you're working for says "bug bash", "fix the quick bugs", "clear the small bugs" or "do all the easy bugs in one PR". Not for one bug the person names (`kit:do-issue`), finding new bugs by running the product (`kit:bug-hunt`), or grooming the whole backlog (`kit:product-manager`).
---

# Bug bash

A bug bash finds the open bugs that are quick fixes and ships the ones the person picks, together, in one PR. This skill does the finding. The fixing is `kit:do-issue`'s multi-issue run: this skill hands off to it and doesn't repeat its steps.

## The repo's settings

--- start of repo extension ---
!`cat "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.claude/kit/skills/bug-bash.md" 2>/dev/null || true`
--- end of repo extension ---

A repo's extension may have three headings: `## Label` (the label that marks a bug, when it isn't `bug`), `## Quick fix` (what counts as quick here, and areas that never are) and `## Batch cap` (the largest batch, when it isn't the default below). On those the extension wins. It can't remove the stop for the person's pick.

## 1. Triage

First ask the person whether to leave anything out of this bash: an area, a set of issues, or bugs another plan already holds. Then start `kit:product-manager` with this brief, filling in the label, the extension's `## Quick fix` text, the cap (below) and what to leave out:

> Triage this repo's open bugs for a bug bash. This is a read: propose, don't edit, claim or close anything.
>
> Leave out `<what the person excluded, or "nothing">`: don't triage those bugs, batch them or propose closing them; list them in one line as excluded.
>
> List this repo's open issues labeled `<label>` with `gh issue list --label <label> --state open --limit 1000`, which includes bugs that have no card on the board. If none are open, stop and say so. When the repo has a roadmap, read the bugs you'll triage by number with `roadmap.sh facts N…` and `roadmap.sh issues N…`; never run either without numbers, which prints every open issue. `facts` gives each bug's card (or `not on the board`), open blockers (one in another repo, shown as `owner/repo#N`, still blocks), PRs, branches, the commits that mention it and the paths its body names; `issues` gives its body and labels. Read a bug's whole thread with `gh issue view N --comments` when its facts call for it, as `kit:roadmap`'s grooming ingest says (`references/grooming.md` §1). Without a roadmap, read each with `gh issue view N --comments`. Check each bug against the code and put it in one group:
> - **Quick fix**: a small diff in one place, a fix you can state now, no open product decision, and not Risky by `kit:review`'s step 1: load `kit:review` with `Skill` and apply its tiers and routing table to the fix you'd make; don't follow its other steps. Give the files it will likely touch, a one-line plan and a rough count of the lines it will change.
> - **Not quick**: everything else, with the reason in a few words: too big, risky (name the area), needs a decision (name it), can't reproduce from the code, blocked by an open issue, or already taken (In Progress, an open PR that closes it, or a branch on it; a PR `facts` marks `unverified` is an outsider's and doesn't count).
> - **Already fixed or won't fix**: cite the evidence, and propose each as `#N → close → open → completed — reason` (or `not planned`), `kit:roadmap`'s proposal form, which becomes `apply`'s change file line for line.
>
> `<the extension's ## Quick fix text, or "The repo sets nothing more.">`
>
> Then propose a batch from the quick fixes, at most `<cap>`, with its total line count. When there are more, rank them (bugs users hit most, or that tell users something false, first) and list the rest for a later bash. Give the order the batch's fixes go in. Flag fixes that touch the same file: each still gets its own commit, but reverting one may conflict with the other. Only work two fixes genuinely share goes in a joint commit; name it.

The cap is the extension's `## Batch cap`, otherwise 8 fixes or about 300 changed lines, whichever comes first. One PR's review stays readable at that size. When `kit:do-issue`'s extension (`.claude/kit/skills/do-issue.md`) sets a smaller batch cap under `## Planning`, that one is the cap.

## 2. Stop for the person's pick

Give the person the triage as it came back: the three groups, the proposed batch and the surplus. When it found no open bugs, say so and offer `/kit:bug-hunt` to look for new ones. Then stop. Nothing is claimed, edited or closed before they answer.

They may take the batch as proposed, add or drop fixes, or take none. A fix they add past this skill's own cap goes in; say once that the batch is over it. `kit:do-issue`'s cap they can't override here: past that, the surplus waits for a later bash. Closing an issue is the owner's call (`kit:roadmap`'s "Who decides what"; the repo's Roadmap section names the owner; without one, ask the person who owns the repo). When the person is the owner, they approve each close line on its own. When they aren't, step 3 applies none: list the close lines in the summary for the owner.

## 3. Close what they approved

Load `kit:roadmap` for its script. Write the approved close lines to a change file in its `apply` format (`20	close	open	completed	<reason>`, with the reason as the comment) and run `roadmap.sh apply <file> --check`, then `roadmap.sh apply <file>`. Without a roadmap, close each with `gh issue close N --reason <completed or "not planned", as the line says> --comment "<reason>"`, a second apart. Skip this step when they approved none.

## 4. Hand the batch to `kit:do-issue`

Load `kit:do-issue` with the approved issue numbers (`kit:do-issue 12 15 18`). It claims each one, and runs review, the gate and the stop for approval once, on one branch with one PR and a `Fixes #N` (or `Part of #N`) line per issue. Tell it:
- the triage is step 1's plan: each issue's files and one-line plan, the fixes that touch the same file, and any work they genuinely share. Its batch check needn't start the product-manager again;
- this is a bug bash, so the batch spans areas on purpose and only size or risk makes a fix a misfit. A fix that turns out bigger or riskier than the triage said goes to the person as a misfit, as `kit:do-issue` says; if they drop it, it follows do-issue's steps for dropping an issue and goes in the summary as not quick.

With no approved fixes, stop after step 3 and say so.
