# kit

Shared agents and skills. Each one is a **core** here, plus an optional **extension** in each repo that uses it, holding what it must know about that repo.

## Agents

| Agent | Model | Use it when | It produces |
|---|---|---|---|
| `kit:product-manager` | Session's | Grooming the backlog, deciding what's next, shaping an idea into issues, surfacing the decisions that block work; not for writing or reviewing code | A Now / Next / Later / close table with proposed plan changes, up to two issue drafts for approval, and the decisions only the owner can make |
| `kit:code-reviewer` | Session's | Before pushing an ordinary or risky code change; not for changes `/kit:review` classes as Trivial or an in-depth security review | The commit it reviewed, a two-sentence summary, Blocker / Should fix / Nit findings on the diff, Routed, Outside this diff, and a one-line verdict |
| `kit:security-reviewer` | Session's | A change touches auth, access control, endpoints, payments or webhooks, untrusted input, migrations or RLS, secrets, or what a destructive operation may target; or to audit a feature area. Not for authorized-but-harmful use (trust-safety-reviewer) | The commit it reviewed; Critical / High / Medium / Low findings, each with its exploit path and fix; Decisions for you; Checked, no issues; Outside this diff; Unverified concerns |
| `kit:trust-safety-reviewer` | Session's | An interpersonal feature, one user acting on, asserting about or exposing another, as a plan before code or as a diff. Not for unauthorized access (security-reviewer) | The commit it reviewed; Critical / High / Medium / Low harm scenarios (A → B → harm) with product, schema or flow fixes; Checked, no issues; Outside this diff; Unverified concerns |
| `kit:qa-engineer` | Session's | After a feature lands, on a diff that adds behavior or changes tests, or to audit a feature area's coverage; writes tests only when asked. Not for reviewing code for bugs (code-reviewer) | The commit it reviewed, then a P0 / P1 / P2 gap report (each gap's scenario, expected behavior, layer, test sketch and cost), tests at the wrong layer or green for the wrong reason, and the three to five tests to write first |
| `kit:designer` | Session's | A plan before code, a diff that changes anything users see, or an audit of a page, flow or artifact (an app's pages, a CLI's output, a rendered video); changes nothing unless asked. Not for correctness bugs (code-reviewer) or test gaps (qa-engineer) | The commit it reviewed, then findings per page, state or artifact, ordered by impact and tagged Blocker / Should fix / Nit: what you see (the capture, timestamp or quoted output), why it hurts, and a concrete suggestion; quick wins split from design decisions |
| `kit:release-engineer` | Session's | A change is code-complete and reviewed, before the PR opens; runs and reports, never edits. Not for reviewing code (code-reviewer) or judging coverage (qa-engineer) | GO / NO-GO, with the issue's criteria as met, unmet, after merge and scope creep, and whether the PR says `Fixes #N` or `Part of #N`, per issue when one PR ships several; the tests run and skipped, with expected versus passed counts; a release-readiness checklist; whether the reviewers you chose from `kit:review`'s recommendation ran on the final diff, each reviewer's commit compared with the gated one, and whether every reviewer decision got your answer; follow-ups for the product-manager |
| `kit:probe` | Haiku | Checking that kit works in a repo, after setting it up or after a kit release | One yes/no line per mechanism: the repo's extension, CLAUDE.md, a project skill, its tools |

The Model column is the model each agent runs on. Session's is the session's model, or `CLAUDE_CODE_SUBAGENT_MODEL` when that's set. An agent that names its own model runs at that model's default effort, not the session's, unless `CLAUDE_CODE_SUBAGENT_EFFORT` is set. To run one on another model once, pass the Agent tool's `model`, which wins over the agent's own.

## Skills

| Skill | Use it when | It produces |
|---|---|---|
| `/kit:probe` | Checking that a kit skill can include the repo's skill extension | Whether `.claude/kit/skills/probe.md` reached the skill |
| `/kit:roadmap` | Planning a repo's work in GitHub: setting up a roadmap, grooming, deciding what's next, filing or starting an issue, recording a decision | The plan from GitHub (`roadmap.sh plan`), paced Project writes, `roadmap.sh claim` to start an issue only if nobody has, `roadmap.sh apply` for an approved list of changes, and the owner-decides rules |
| `/kit:review` | Before pushing a change, when someone says "review this", or at `/kit:do-issue`'s review step | A one-line recommendation of reviewers (often one or none), a wait for your answer, the ones you agree to run in parallel, a stop rule for re-runs, each finding sorted into fix, file or drop, and, when code-reviewer doesn't run, a docs check in the main thread that says what it searched and changed |
| `/kit:do-issue` | Someone hands you a GitHub issue to implement ("do issue N"), or several to ship in one PR; not for a review on its own (`/kit:review`) or grooming (`kit:product-manager`) | The issue claimed (or each issue in a batch), a plan, work committed locally on a branch, the reviewers you agreed to, a GO from the ship gate, then a stop for approval with the unpushed change staged for you to read; nothing is pushed and the PR opens only after it |
| `/kit:bug-bash` | Clearing a repo's small bugs in one go ("bug bash", "fix the quick bugs"); not for one named bug (`/kit:do-issue`) or grooming the whole backlog (`kit:product-manager`) | `kit:product-manager`'s triage of every open bug: quick fixes with the files each will touch and a one-line plan, not quick with the reason, close proposals for what's already fixed or won't be fixed, and a proposed batch under the cap (8 fixes or about 300 lines unless the repo sets one); a stop for your pick; then the approved closes applied and the batch handed to `/kit:do-issue` as one run and one PR |
| `/kit:pdf-check` | Checking what a PDF a change produces really looks like: its pages, which page a line lands on, its links and fonts, or whether the change moved anything against a baseline. Not for producing the PDF (the repo's extension says how) | A script (`pdfcheck.py`) that renders pages to PNG, prints page text, lists links and fonts, and diffs two PDFs page by page with images of each differing page, on poppler or, on a Mac with nothing installed, Swift/PDFKit; and the method that makes the check able to fail: a baseline rendered alongside, the noise measured, the images shown to you, what wasn't covered named |

## Extensions

A repo tailors a shared agent or skill without copying it:
- **Agent:** `.claude/kit/agents/<name>.md`. kit's `SubagentStart` hook (`hooks/load-extension.sh`) adds it to the agent's context when `kit:<name>` starts. It needs `jq`, which macOS 15 and later ship.
- **Skill:** `.claude/kit/skills/<name>.md`. The skill includes it with `` !`cat "${CLAUDE_PROJECT_DIR}/.claude/kit/skills/<name>.md" 2>/dev/null || true` ``. Keep the `|| true`: a failing command aborts the whole skill. The include is a Bash command, so the repo allows `Bash(cat *)`. Where Bash is denied, the skill is refused before `|| true` can help.

On facts about the repo (its checks, defaults, cautions) the extension wins. On the output format, the core wins, because other agents and skills parse it. Each core names the headings its extension may fill in.

A repo that needs something an extension can't change (the agent's `tools`, `model` or preloaded `skills:`) replaces the core with a same-named agent in its own `.claude/agents/`. That's the last resort; the repo's CLAUDE.md says why.
