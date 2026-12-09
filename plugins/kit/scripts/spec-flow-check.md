# Checking a repo's spec-flow setup

How `kit:setup`'s script judges each step of `spec-flow.md` › *Setting it up in a repo*, *CI*, *What the config can't protect* and *Branch protection* (beside this file). That document says what to do; this one says what counts as done. The script, `scripts/setup-check.py`, prints one line per check: `<ID> <status> <evidence>`. The statuses are as `skills/roadmap/references/setup-check.md` defines them.

The script reads two blocks out of the `spec-flow.md` that ships beside it, which is the catalog's release when `KIT-RELEASE` is done: the workflow (the fenced block whose first line is `name: Spec`) and the CODEOWNERS list (the block whose first line is `# .github/CODEOWNERS`). A change to either block in `spec-flow.md` changes what the check expects, with no change to the script.

When none of the flow exists (no `.spec.json`, no workflow named `Spec`, no `## Spec` switch, in the checkout, on the local base and, in the full check, on GitHub's default branch, which also has no ruleset requiring `Spec` and no `KIT_DEPLOY_KEY` secret), the script prints one line, `spec missing`, instead of the checks below, or `spec skipped` when the repo states `spec: not used, because …`. When none of it is in the files but GitHub's side can't be read (rulesets, protection or secrets hidden from a non-admin), the one line is `spec unchecked`; under a just-for-you install (`kit:setup`'s `KIT-SETTINGS`) it's `spec skipped`.

## Files

| ID | Step | Done when | Missing | Drifted |
|---|---|---|---|---|
| `SF-CONFIG` | 1 | `.spec.json` at the repo's top loads (`spec.py` doesn't stop on it) | absent | not JSON, `spec.py` refuses it, or the switch's `Config:` names another path (CI needs `.spec.json` at the top) |
| `SF-SPEC` | 2 | the spec folder and its open-questions file exist, and `spec.py lint` is clean | the folder or the file is absent | lint's problems: the count and the first lines |
| `SF-SWITCH` | 3 | `## Spec` in `.claude/kit/skills/do-issue.md` with `Target:`, `Background only:` and `Guideline:` | no heading | a line is absent |
| `SF-TARGETS` | 3 | `Target:` names a file or folder in the repo, and `Guideline:` (`<ID> in `<file>`, "<title>"`) names a file with a line holding both the ID and the title | no `## Spec` switch | a path that's absent, outside the repo or a link; a title or ID not found |
| `SF-EXT` | 4 | `.claude/kit/skills/spec-audit.md` has `## Code map` | (optional, so absent reports **skipped**) | |
| `SF-WORKFLOW` | 6 › CI 4 | `.github/workflows/spec.yml` matches `spec-flow.md`'s workflow, line for line, apart from comments, blank lines, step display names (`- name:`), the commit `actions/checkout` is pinned to, the branch in `branches:` (the default branch), and the `refs` line, which must be there exactly when `.spec.json` has `cite` | absent, or another workflow (its `name:` isn't `Spec`) | the lines that differ; `actions/checkout` pinned to a tag or branch rather than a commit |
| `SF-CODEOWNERS` | What the config can't protect | the repo's CODEOWNERS (the first of `.github/`, the top and `docs/`, as GitHub looks) gives every path in `spec-flow.md`'s list an owner, by GitHub's rules: the last matching line wins, `*` stays within one folder, a pattern with a `/` is anchored to the top, and a line with `!` or `[` is ignored. In the full check, a user owner must be a collaborator with write access | no CODEOWNERS | the paths left unowned, or owned only by someone without write access |
| `SF-GENERATED` | 7 | no generated blocks in the spec, or the default branch requires a check from GitHub Actions besides `Spec` | blocks, and only `Spec` is required (**unchecked** for a non-admin, since classic protection may require the job) | (which job regenerates them isn't verified, and the evidence says so) |

## GitHub

| ID | Step | Done when | Missing | Drifted |
|---|---|---|---|---|
| `SF-LABEL` | 5 | the config's `label` (`no-spec-impact` by default) exists | absent | |
| `SF-KEY` | 6 › CI 1–2 | one read-only deploy key on jbrecht/kit titled `kit read: <owner>/<repo>`, the comment step 1's `ssh-keygen` gives it. Listing kit's deploy keys needs admin on kit: anyone else gets **unchecked**, with the latest `Spec` run on a PR as evidence that the key works | no key with that title | two keys with the title, or one with write access |
| `SF-SECRET` | 6 › CI 3 | the Actions secret `KIT_DEPLOY_KEY` is set. Only secret names are read, never a value, and only that name is printed. Past the first 100 names, a name not found is **unchecked** | absent | |
| `SF-PROTECT-SPEC` | Branch protection | an active ruleset, or classic branch protection, on the default branch requires `Spec` from GitHub Actions | nothing requires it | it's required from any source |
| `SF-PROTECT-UPTODATE` | Branch protection | the rule that requires `Spec` also requires branches to be up to date | nothing requires `Spec` | `Spec` is required on a branch that needn't be up to date |
| `SF-PROTECT-HISTORY` | Branch protection | force-pushes and deletion of the default branch are blocked by a source nobody can bypass outside a PR: a ruleset with no bypass actor in `ALWAYS` or `EXEMPT` mode, or classic protection that includes administrators and allows nobody to force-push | neither is | only one is, or every source that blocks one can be bypassed |
| `SF-PROTECT-BYPASS` | Branch protection | some rule that requires `Spec` from Actions can't be bypassed: a ruleset with no bypass actors, or classic protection that includes administrators | nothing requires `Spec` | every such rule can be bypassed |
| `SF-PROTECT-CODEOWNER` | Branch protection | code-owner review is required by a source that allows bypass only through a PR: a ruleset whose bypass actors are all in pull-request mode, or classic protection that includes administrators and allows nobody to bypass pull requests | not required | every source can be bypassed outside a PR (a ruleset bypass actor in `ALWAYS` or `EXEMPT` mode, or classic protection that leaves administrators out or names actors who may bypass pull requests) |
| `SF-PROTECT-FIT` | Branch protection | protection fits the number of maintainers (collaborators with write access or more): with one, no approvals are required and last-push approval is off, so an ordinary PR merges without a bypass; with more, required approvals are fewer than the maintainers | | it doesn't fit, with the setting and the ruleset |
| `SF-DEPENDABOT` | CI › Fork PRs | Dependabot updates are off (no `.github/dependabot.yml`, and security updates off), or `KIT_DEPLOY_KEY` is also a Dependabot secret. Whether security updates are on needs admin to read: otherwise, with alerts on, **unchecked** | Dependabot is on without it | |
| `SF-PROSE` | | the session judges what `CLAUDE.md` says about the spec flow against the statuses above | | the sentence that isn't true, quoted |

The protection checks judge the effect, not the mechanism: rulesets and classic branch protection both count, and every active ruleset that applies to the default branch is read together. The setup that fits a repo with one maintainer is two rulesets: *Spec gate* (requires `Spec` from GitHub Actions, up to date, blocks force-push and deletion, no bypass) and *Code owner review* (code-owner review, with admins allowed to bypass through a PR only). Classic protection that requires `Spec` passes too; with one maintainer and administrators included, `SF-PROTECT-CODEOWNER` notes that a code-owned PR can't merge without lifting protection.

GitHub shows classic protection and rulesets' bypass actors only to the repo's admins, and hides them without an error. So for anyone else, a protection check that would read missing or drifted reads **unchecked** (except `SF-PROTECT-FIT` drifted by rules they can see, which hidden protection can only make worse), as do `SF-PROTECT-FIT` when it would read done (hidden protection may require approvals), `SF-GENERATED` when it would read missing, and every check that depends on who may bypass a rule (`SF-PROTECT-BYPASS`, `SF-PROTECT-CODEOWNER`, `SF-PROTECT-HISTORY`), whatever GitHub returns for the bypass list. The same holds for a repo admin when GitHub returns an error for part of the protection, and for an organization's or enterprise's ruleset whose bypass list they can't administer. For a non-admin without `.github/dependabot.yml`, `SF-DEPENDABOT` is unchecked too.

**Never skipped:** `SF-CODEOWNERS`, `SF-PROTECT-CODEOWNER`, `SF-PROTECT-BYPASS` and `SF-PROTECT-HISTORY` guard the opt-out file itself, so an opt-out naming one of them isn't honored, whatever the number of maintainers (#220).

`--fast`, at `kit:do-issue` step 0, runs the file checks above except `SF-EXT` and `SF-GENERATED`.
