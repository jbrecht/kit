---
name: bug-bash
description: Clears a repo's small bugs in one go. Briefs `kit:product-manager` to check every open bug against the code and sort it into quick fix (with the files it will touch and a one-line plan), not quick (with the reason) or already fixed / won't fix (as close proposals), each with its severity, stops for the person to pick the batch, sets the severities, then hands the approved fixes to `kit:do-issue` as one multi-issue run and one PR. Use when the person you're working for says "bug bash", "fix the quick bugs", "clear the small bugs" or "do all the easy bugs in one PR". Not for one bug the person names (`kit:do-issue`), finding new bugs by running the product (`kit:bug-hunt`), or grooming the whole backlog (`kit:product-manager`).
---

# Bug bash

A bug bash finds the open bugs that are quick fixes and ships the ones the person picks, together, in one PR. This skill does the finding. The fixing is `kit:do-issue`'s multi-issue run: this skill hands off to it and doesn't repeat its steps.

## The repo's settings

--- start of repo extension ---
!`cat "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.claude/kit/skills/bug-bash.md" 2>/dev/null || true`
--- end of repo extension ---

A repo's extension may have three headings: `## Label` (the label that marks a bug, when it isn't `bug`), `## Quick fix` (what counts as quick here, and areas that never are) and `## Batch cap` (the largest batch, when it isn't the default below). On those the extension wins. It can't remove the stop for the person's pick.

## 1. Triage

First run `${CLAUDE_PLUGIN_ROOT}/skills/roadmap/scripts/roadmap.sh access` once (`kit:roadmap`'s *What the person can write*). A bash ends in a PR, so when a `cannot:` line says the person can't push, tell them now that step 4 won't start `kit:do-issue`: the triage and their pick still help, and step 4 hands the batch over as a list for someone who can push. When one says they can't label issues, step 3 sets no severity and applies no close; it lists them instead. When the repo has a roadmap but `project=` isn't `write` or `read`, add to the brief below: "This account can't see the repo's Project: read the bugs as for a repo without a roadmap." Say each of these in one line.

Then ask the person whether to leave anything out of this bash: an area, a set of issues, or bugs another plan already holds. Check the repo has `kit:roadmap`'s three severity labels (`gh label list --limit 200 --json name --jq '.[].name'`). Without them, leave the brief's severity paragraph out, so the triage ranks by reach alone, and tell the person once that `kit:roadmap`'s setup step 3 adds them. Then start `kit:product-manager` with this brief, filling in the label, the extension's `## Quick fix` text, the cap (below) and what to leave out:

> Triage this repo's open bugs for a bug bash. This is a read: propose, don't edit, claim or close anything.
>
> Leave out `<what the person excluded, or "nothing">`: don't triage those bugs, batch them or propose closing them; list them in one line as excluded.
>
> List this repo's open issues labeled `<label>` with `gh issue list --label <label> --state open --limit 1000`, which includes bugs that have no card on the board. If none are open, stop and say so. When the repo has a roadmap, read the bugs you'll triage by number with `roadmap.sh facts N…` and `roadmap.sh issues N…`; never run either without numbers, which prints every open issue. `facts` gives each bug's card (or `not on the board`), open blockers (one in another repo, shown as `owner/repo#N`, still blocks), PRs, branches, the commits that mention it and the paths its body names; `issues` gives its body and labels. Read a bug's whole thread with `gh issue view N --comments` when its facts call for it, as `kit:roadmap`'s grooming ingest says (`references/grooming.md` §1). Without a roadmap, read each with `gh issue view N --comments`. Check each bug against the code and put it in one group:
> - **Quick fix**: a small diff in one place, a fix you can state now, no open product decision, and not Risky by `kit:review`'s step 1: load `kit:review` with `Skill` and apply its tiers and routing table to the fix you'd make; don't follow its other steps. Give the files it will likely touch, a one-line plan and a rough count of the lines it will change.
> - **Not quick**: everything else, with the reason in a few words: too big, risky (name the area), needs a decision (name it), can't reproduce from the code, blocked by an open issue, or already taken (In Progress, an open PR that closes it, or a branch on it; a PR `facts` marks `unverified` is an outsider's and doesn't count).
> - **Already fixed or won't fix**: cite the evidence, and propose each as `#N → close → open → completed — reason` (or `not planned`), `kit:roadmap`'s proposal form, which becomes `apply`'s change file line for line.
>
> Give every bug you triage its severity, by `kit:roadmap`'s "Severity on bugs": the `severity:` label `issues` shows, or, where it has none, the one you propose, with the evidence in a few words, as `#N severity: none → wrong — <evidence>`. These aren't `apply` lines. Don't propose changing a severity a bug already has: if the code says otherwise, note the disagreement and its evidence. List each group most severe first, `breaks`, then `wrong`, then `minor`, then bugs with none, and by reach within a level.
>
> `<the extension's ## Quick fix text, or "The repo sets nothing more.">`
>
> Then propose a batch from the quick fixes, at most `<cap>`, with its total line count. When there are more, fill the batch most severe first (when you gave severities), then by reach, and list the rest for a later bash. Give the order the batch's fixes go in. Flag fixes that touch the same file: each still gets its own commit, but reverting one may conflict with the other. Only work two fixes genuinely share goes in a joint commit; name it.

The cap is the extension's `## Batch cap`, otherwise 8 fixes or about 300 changed lines, whichever comes first. One PR's review stays readable at that size. When `kit:do-issue`'s extension (`.claude/kit/skills/do-issue.md`) sets a smaller batch cap under `## Planning`, that one is the cap.

## 2. Stop for the person's pick

Give the person the triage as it came back: the three groups, the proposed severities, the proposed batch and the surplus. Say that their answer sets the proposed severities, whatever batch they pick, and how many labels that is. When it found no open bugs, say so and offer `/kit:bug-hunt` to look for new ones. Then stop. Nothing is claimed, edited, labeled or closed before they answer.

They may take the batch as proposed, add or drop fixes, or take none, and may correct any proposed severity. A fix they add past this skill's own cap goes in; say once that the batch is over it. `kit:do-issue`'s cap they can't override here: past that, the surplus waits for a later bash. Closing an issue is the owner's call (`kit:roadmap`'s "Who decides what"; the repo's Roadmap section names the owner; without one, ask the person who owns the repo). When the person is the owner, they approve each close line on its own. When they aren't, step 3 applies none: list the close lines in the summary for the owner.

## 3. Set severities, and close what they approved

Load `kit:roadmap` for its script and its "Severity on bugs" commands. First set each proposed severity as the person left it, one label per bug, a second apart, skipping bugs whose close line this step applies. That needs no owner's approval, so do it whoever the person is, when step 1's check says they can label issues; when it says they can't, list each as `#N severity: none → <level> — <evidence>` in the summary for someone who can, and list the approved close lines there too. There are none to set when step 1 left severity out.

Then the closes, when step 1's check says the person can close issues. Write the approved close lines to a change file in its `apply` format (`20	close	open	completed	<reason>`, with the reason as the comment) and run `roadmap.sh apply <file> --check`, then `roadmap.sh apply <file>`. Without a roadmap, close each with `gh issue close N --reason <completed or "not planned", as the line says> --comment "<reason>"`, a second apart. Skip the closes when they approved none.

## 4. Hand the batch to `kit:do-issue`

Load `kit:do-issue` with the approved issue numbers (`kit:do-issue 12 15 18`). It claims each one, and runs review, the gate and the stop for approval once, on one branch with one PR and a `Fixes #N` (or `Part of #N`) line per issue. Tell it:
- the triage is step 1's plan: each issue's files and one-line plan, the fixes that touch the same file, and any work they genuinely share. Its batch check needn't start the product-manager again;
- this is a bug bash, so the batch spans areas on purpose and only size or risk makes a fix a misfit. A fix that turns out bigger or riskier than the triage said goes to the person as a misfit, as `kit:do-issue` says; if they drop it, it follows do-issue's steps for dropping an issue and goes in the summary as not quick.

With no approved fixes, stop after step 3 and say so. When step 1's check said the person can't push, don't load `kit:do-issue`: give them the approved batch, each issue with its files and one-line plan, for someone who can push, and stop.
