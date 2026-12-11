# Checking a repo's roadmap setup

How `kit:setup`'s script judges each step of `setup.md` (beside this file). That document says what to do; this one says what counts as done. The script, `scripts/setup-check.py`, prints one line per check: `<ID> <status> <evidence>`.

Statuses: **done**; **missing** (the step wasn't done); **drifted** (done, but no longer as `setup.md` says); **skipped** (an optional step not taken, a part a just-for-you install doesn't use, or the repo states, in its opt-outs, that it doesn't use this, and why; `kit:setup` says where opt-outs live and when they count); **unchecked** (the script couldn't read what it needed, and says why); **judge** (the session judges it from the facts the script printed).

Not checked: step 1's preconditions (the `project` scope on `gh`) are machine state, which `kit:setup`'s full check reports only when rig's `machine-state.py` is installed; step 2 is the interview and step 7 the report.

When the repo has no Roadmap section in `CLAUDE.md`, no section on the default branch, and no linked Project, none of the roadmap exists, and the script prints one line, `roadmap missing`, instead of the checks below, or `roadmap skipped` when the repo states `roadmap: not used, because …`. When there's no Roadmap section but the repo's Projects can't be read (`gh` without the `project` scope), the one line is `roadmap unchecked`; under a just-for-you install it's `roadmap skipped`. With a Roadmap section and an unreadable Project, the Project's checks read **unchecked**.

| ID | Step | Needs | Done when | Missing | Drifted |
|---|---|---|---|---|---|
| `RM-LABELS` | 3 | GitHub | `bug`, `enhancement` and the three `severity:` labels exist | one is absent (named) | (colors and descriptions aren't judged) |
| `RM-MILESTONES` | 3 | GitHub | at least one milestone | none | (their order is judged in `RM-CLAUDE`) |
| `RM-PROJECT` | 4 | GitHub | the Project the Roadmap section names is linked to the repo; with no URL there, a linked Project titled "… Roadmap" | none can be found | the named Project isn't linked to the repo, or is closed |
| `RM-FIELDS` | 4 | GitHub | single-select Priority (Now, Next, Later) and Status (Todo, In Progress, Done), options in that order | a field is absent | its options differ |
| `RM-VIEWS` | 4 | GitHub | Plan, Working, Goals and Bugs as step 4's table says: layout, the field it groups by, and the filter's terms | a view is absent | its layout, grouping or filter differs |
| `RM-WORKFLOWS` | 4 | GitHub | "Auto-archive items" and "Auto-add to project" on | either is absent or off | (Auto-add's filter can't be read through the API, and the evidence says so) |
| `RM-ISSUES` | 5 | GitHub | every open issue (the first 100) has a card on the Project | no Project | the issues without one, by number |
| `RM-CLAUDE` | 6 | file, then GitHub | `CLAUDE.md` has `## Roadmap`, naming the Project's URL, the milestones (in the `**Milestones**` line, split on `→`) in their order with every open one listed, area labels that exist, and an `**Owner:**` line | no `## Roadmap` section | a wrong URL, milestones out of order, unknown or missing, a label that doesn't exist, no owner line |
| `RM-PROSE` | 6 | the session | the rest of the Roadmap section is true of what the lines above found | | the sentence that isn't, quoted |

`--fast`, at `kit:do-issue` step 0, runs only the file half of `RM-CLAUDE`: the section exists.
