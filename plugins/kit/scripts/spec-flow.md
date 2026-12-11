# The living spec: target → change → current

A repo built mostly by coding agents has one big risk: an agent acting on a rule that's no longer true, from an old decision in meeting notes, a PR thread or a code comment. A living spec answers it. The repo keeps one description of how the system behaves now, changes it in the same PR as the code, and treats nothing else as a source of behavior. This doc is for a repo adopting the flow: what moves where, which kit skill does each step, and how to set it up. The format of the files is in `spec-format.md`, beside this one; `spec.py` lints, merges and gates them.

## Three layers

A rule passes through three layers:

1. **The target spec**: what the product aims to be, written up front, as free-form Markdown in one file or a folder of files, outside the spec and changes folders. It has no rule format: `spec.py` never reads it, so nothing lints it. It's aspirational: nobody builds from it directly or reads it as true. It's used up over time: as a section is sliced into issues, that section leaves the target.
2. **A change**: one issue's slice of the target, written as a delta against the current spec (rules added, modified, removed, by ID, and any reorganizing of the spec's files, sections and rule order around them). It lives in the changes folder while the work is in flight, and it's what the person reviews before code is built.
3. **The current spec**: the as-built truth. A change merges into it only in the PR that ships its code, and is then archived. An issue closed for any other reason (won't fix, duplicate) leaves the spec untouched.

**A section of the target**, what `/kit:spec-slice <section>` names, is any heading in a target file, at any level, found by its text, ignoring case. It runs from that heading to the next heading of the same or a higher level, or to the end of the file, so it takes its subheadings with it. A `#` line inside a code block isn't a heading. When the target is a folder, each `.md` file in it, at any depth, is also a section, found by its file name or its title (its first level-1 `# ` heading), and it runs the whole file. A name that matches more than one section, or none, makes `kit:spec-slice` ask which one.

Beside the three layers:
- **Decision records** hold the why. They're background, never a source of behavior.
- **The guideline** the repo cites for all this, such as umami-app's G19, "The spec says what is true now." Each repo states its own; kit's skills cite it by the name the repo gives it.

## The flow

| Step | Who | What happens |
|---|---|---|
| Slice | `/kit:spec-slice <section>` | Proposes issues for one section of the target, each with its change file's text, and the section's deletion; stops for approval. Then files the issues, writes their change files and deletes the section, on a branch. That PR changes no behavior and says `Part of #…`. It merges before Plan and build starts on any of its issues, so `/kit:do-issue` finds each issue's change on the base. |
| Write a change | `/kit:spec-change <N>` | Writes or revises one issue's change file, with IDs no other change holds, and stamps it. Also for an issue that didn't come from a slice, and for a change whose scope shifts during the work, before code relies on the new version. |
| Plan and build | `/kit:do-issue <N>` | `kit:product-manager` plans from the current spec, and a plan that contradicts a rule stops and asks. A behavior change gets its change (`kit:spec-change`) before any code, or the person decides it has no spec impact. The code is built from the current spec plus the issue's own change, never from the target, notes or decision records, and tests cite the rule IDs they cover. |
| Merge | `kit:spec-merge`, in `kit:do-issue`'s main thread once the code is written, before review | Merges the change into the spec and archives it, fixing what the merge refuses in the change, never in the spec by hand. The reviewers then read the merged spec. |
| Review and ship gate | code-reviewer, qa-engineer and release-engineer, at `kit:do-issue`'s review and gate | code-reviewer checks that the code does what the rules it touches say, and that a rule the branch adds contradicts no other spec file and carries no history. qa-engineer checks that tests cite the rules they cover. release-engineer flags tests that cite rules where no `cite` glob covers them, so CI doesn't check them, and checks that the spec changed only through the issue's merged change, by its content, or judges the `No spec impact:` reason, and flags a change to the workflows, the config, `CODEOWNERS` or the switch. |
| Gate | The repo's CI (below) | Fails a PR whose spec isn't the merge base's with the archived changes it adds merged in, or that edits or deletes an archived change. Fails a PR that changes behavior unless it merges a change, or carries the `no-spec-impact` label and a `No spec impact: <reason>` line. Lints the spec and the changes in flight, and checks that what tests and the PR cite exists. |
| Ship | The PR merges | Code, spec and the archived change land together. `Fixes #N` closes the issue. |
| Drop | A PR of its own | An issue closed without shipping: delete its change file. Nothing archived it, so its IDs are free again. |
| Audit | `/kit:spec-audit [file or prefix]`, on demand | Checks each rule against the code and proposes one issue per disagreement. It fixes nothing. Scheduling it, as a scheduled cloud task for instance, is the repo's business. |

**Two changes that pick the same ID.** `spec.py` checks an added ID against the spec and the archive, not against other changes in flight. The skills that pick IDs read every change in flight, but two branches can still each add BLK-6, and git sees no conflict. The second to merge is refused by `spec-merge` once its branch has the first's merge, and by CI's `lint` once branch protection makes it test against the base as it is: see *Branch protection* below. When the second branch had already merged its change, `kit:spec-merge` says how to take it back out and renumber (step 3, *After the change is archived*).

## Setting it up in a repo

`/kit:setup` checks each step below and, once you approve, does them in the order *Order* gives, a stage at a time: run it to set a repo up, and again to check one. What follows is what it follows.

1. **The config.** `.spec.json` at the repo's top names the folders (`spec-format.md` › The script). Every path in it is relative to it. Add it, with the spec folder, in a PR before the one that adds the CI workflow (*Order*, item 1).
2. **The spec folder**, with at least one spec file and the open-questions file. Run `spec.py lint` until it's clean.
3. **The switch.** A `## Spec` heading in `.claude/kit/skills/do-issue.md`. Without it, kit's spec skills stop, and `kit:do-issue` and the agents don't apply the spec. The reviewers and the ship gate read it, and the config, from the base, so a branch can't turn its own checks off: the PR that adds the heading gets no spec checks, and the next one does (*Order*, item 2). The agents cite its `Guideline:` line, so their own extensions need nothing for the spec. It holds four lines:
   - `Config:` the config's path from the repo's top, only when it isn't `.spec.json`. The CI below needs `.spec.json` at the top: `gate --base` refuses a config anywhere else.
   - `Target:` the target spec, a Markdown file or a folder of them (*Three layers* says what a section of it is).
   - `Background only:` decision records, notes and anything else that explains why and is never a source of behavior.
   - `Guideline:` the rule the repo cites, and where it's written.
4. **Optional skill extensions**: `.claude/kit/skills/spec-audit.md` with `## Code map`, which code makes each spec file's rules true; and `## Notes` in any of the four skills' extensions.
5. **The label.** Create the config's `label` (`no-spec-impact` by default) in the repo, `gh label create no-spec-impact`: `gh pr create --label` refuses a label the repo doesn't have.
6. **CI**, a code-owner rule and branch protection, below. The PR that adds the workflow needs the label and a `No spec impact:` line (*Order*, item 5).
7. **Generated blocks.** A block between `spec-generated` markers is regenerated by the repo's own script, in its build or test job, which then fails on `git diff --exit-code` over the spec folder. That job runs a fixed command from the workflow, never the command a marker names: the marker is text a PR can change. `spec.py gate` doesn't check what's between the markers, so make that job a required check too (*Branch protection*, below). It runs the PR's own generator and whatever that imports, so it guards a block only as far as that code is reviewed: a PR that changes the generator and the block together can write anything into it. To guard blocks against that, put the generator under the code-owner rule (below); a manifest such as `package.json` there too means every dependency bump that someone else opens, Dependabot's included, waits for the code owner's approval.

### Order

Some steps must land before others. `kit:setup` follows this list when it splits the work into stages and PRs, and never puts two steps in one PR when one must merge first:

1. **The config before the workflow.** `.spec.json` and the spec folder, linting clean, are on the base before the PR that adds the workflow: `gate --base` stops when the base has no config, so the workflow can't judge the PR that adds it.
2. **The switch before the workflow.** The PR that adds the `## Spec` switch gets no spec checks, since the reviewers and the gate read the switch from the base. So it merges in a PR that holds only setup files, before the workflow's PR, which is then the first the gate judges.
3. **The label before any PR needs it.** The config's `label` exists before the workflow's PR opens: `gh pr create --label` refuses a label the repo doesn't have.
4. **A key from an earlier setup goes secret first.** A repo set up while kit was private has a `KIT_DEPLOY_KEY` secret, perhaps a Dependabot copy, `ssh-key:` lines on its workflow's two checkouts of kit, and a deploy key on jbrecht/kit. Delete the secret and its copy first (`gh secret delete KIT_DEPLOY_KEY -R <owner>/<repo>`, and again with `--app dependabot`), then kit's owner deletes the key from kit. In the other order, the checkout of kit fails on every PR while the secret holds a key kit no longer accepts. Once the secret is gone, the `ssh-key:` lines read empty and the checkout uses the job's token, so they can come out in any later PR. kit carries no deploy keys once every repo has done this: a key that turns up on it later is a red flag.
5. **The workflow's PR carries the label and a reason.** It changes a file that counts as behavior and no spec file, so it needs the label and a `No spec impact: <reason>` line to pass its own check.
6. **Require `Spec` only once the workflow is on the base.** Until then no PR reports `Spec`, so requiring it blocks every open PR. The same goes for the job that regenerates generated blocks (step 7): require its check once that job is on the base.
7. **CODEOWNERS before code-owner review.** The full list (*What the config can't protect*) is on the base before code-owner review is required.
8. **Code-owner review last.** Once it's required, a PR that touches a code-owned file waits for the code owner's approval, unless its author is the file's only code owner, so the setup's own PRs (the config, the switch, CODEOWNERS, the workflow, `kit:setup`'s opt-outs) land first.
9. **`cite` with `refs`.** Adding `cite` to `.spec.json` and the workflow's `refs` line go in the same PR: `refs` stops on a config without `cite`, and the check expects the line exactly when the config has it. The time to add them is the first PR whose tests cite rules: release-engineer lists the fix as a follow-up at the gate of any PR that adds or changes a test citing rules that no `cite` glob covers.
10. **New protection before old protection goes.** When rulesets replace a ruleset or classic protection that doesn't fit, create the new ones first, and remove the old only once `kit:setup` reads the new protection done, so the branch is never unprotected.

### CI

The workflow below runs `spec.py` from kit itself, checked out at the release kit's catalog names, the same release every session runs. It doesn't vendor a copy. kit's repo is public, so the job reads it with its own token: no key, no secret.

What `gate --base` checks (`spec-format.md` › The script has the detail):
- **The spec changes only through merges.** It merges the archived changes the PR adds into the merge base's spec, with every check `spec.py merge` makes, and fails, naming each file, unless the result is the PR's spec, apart from what's between a generated block's markers. It also fails an edit, deletion or move of an archived change the base has, any other file added to or changed in the spec folder, and a path named like the spec or archive folder but for case or Unicode form. It reads all of this from git, not the checkout. This holds on every PR, behavior or not, so a hand edit to the spec outside a generated block can't merge whether or not kit's release-engineer reads the PR. It names each spec file whose generated blocks' contents changed; those are the regenerate job's to check (setup step 7).
- **A behavior change ships with its change.** A PR that changes behavior passes when it merged a change into the spec, or carries the label and a reason.

**When `merge` can't make the edit.** These fail the gate, label or not, so they need the check bypassed, with a code owner's read of the spec diff first (*Checking a PR by hand* says what to check first, and *Branch protection* how to bypass): removing a `##` heading, any edit a restructure line can't make (naming a section its file repeats, ignoring case and Unicode form; naming a title or section, or giving a new name, that `spec-format.md` › Change files doesn't allow in a line, a name that isn't a short label among them; naming a spec file, or moving one to a path, that a line can't hold; moving or deleting the open questions file, or a spec file with a `spec-generated` marker; putting a rule above a file's first rule when no `##` heading comes before it), adding or changing a file in the spec folder that isn't `.md` (a diagram, say), adding or removing a generated block or changing its command, moving the spec or archive folder in the config (the base's config judges that PR, so every spec file reads as deleted), and repairing a base spec that doesn't lint (`merge` refuses to merge into one). Don't revert a PR that merged a change: the revert deletes its archived change. Undo it with a change of its own, in a PR of its own: Modified rules that put back the old text under the same IDs, Removed for the rules it added, `- <file>: delete` for a file it created once those rules are gone, and restructure lines that reverse its moves, renames and retitles where a line can (a rule that was its file's first, with no `##` heading above it, can't be put back there). A rule it removed comes back only with a new ID, since IDs are never reused, and a file it deleted comes back under a new prefix unless none of its rules was ever in an archived change. A section it added stays, renamed or emptied, unless the check is bypassed to remove it. When the gate can't find the order the changes went in (more than five changes, merged out of name order), merge them again in name order: take them back out as `kit:spec-merge` step 3, *After the change is archived*, says.

What the workflow guards against, and how, on a PR that leaves the workflows alone (a PR that edits them is *What the config can't protect*'s, below):
- **The PR's code never runs here.** The job checks the PR out as data and runs only kit's `spec.py`, whose git calls run no hooks, filters or diff drivers from the checkout. Builds and tests go in another job.
- **Credentials.** The job holds only GitHub's own token for the run, read-only through `permissions: contents: read`, and no secret. `persist-credentials: false` keeps the token off disk after each checkout.
- **The PR's text** (its description, labels and base branch) reaches the shell only through `env:`, never `${{ }}` inside `run:`, and the description is written to a file with `printf '%s'`.
- **The release.** The catalog's `ref` is read from kit's `main`, must be exactly `vX.Y.Z`, and is checked out as `refs/tags/<tag>`, since checkout prefers a branch of the same name over a tag. The job relies on kit's release tags never being moved or deleted (CLAUDE.md › Releases in kit, enforced by a tag ruleset on kit).
- **Fork PRs** run the workflow as the fork has it, like any branch, and get a real `Spec` result. A fork controls those steps, so a fork's run is safe because of GitHub's fork sandbox, not because of anything in the job: on `pull_request` from a fork, the token is read-only and the repo's secrets are withheld, whatever the fork's workflow asks for. So:
  - Keep the trigger `pull_request`. Never `pull_request_target`, which runs with the base's secrets and a token that can write, and never a workflow triggered by `workflow_run` on `Spec` that holds a secret or uses what a `Spec` run uploads: a fork's edited `Spec` can upload anything.
  - In a private repo, leave "Send write tokens to workflows from fork pull requests" and "Send secrets and variables to workflows from fork pull requests" off (Settings › Actions › General). With either on, a fork that edits the workflow gets write access or every secret.
  - A fork that edits or adds a workflow or a local action can make its own `Spec` pass, or cancel another PR's run through the `concurrency` group. The code-owner rule (*What the config can't protect*) keeps such a PR from merging, once code-owner review is required (*Order*, item 8). Until then, a fork's green `Spec` means nothing for a PR that touches `.github/`.
  - Don't push a fork's branch into the repo to run the check: pushing runs that branch's workflows, with every secret the repo holds, before anyone reviews it.
  - Never add a condition that skips the job: GitHub counts a skipped job as passing a required check.
  - Run it on GitHub-hosted runners only. Don't make a self-hosted runner available to a public repo: a fork's edited workflow can choose it with `runs-on`, and the sandbox limits only the token and the secrets, not what the job does on the machine.
  - GitHub may hold a first-time contributor's run until a maintainer approves it. Approving runs it in the same sandbox, on the same runners.

Add the workflow as `.github/workflows/spec.yml`:

```yaml
name: Spec

on:
  pull_request:
    branches: [main]
    types: [opened, synchronize, reopened, edited, labeled, unlabeled]

permissions:
  contents: read

concurrency:
  group: spec-${{ github.event.pull_request.number }}
  cancel-in-progress: true

jobs:
  spec:
    name: Spec
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - name: Check out the PR, as data
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7
        with:
          path: repo
          fetch-depth: 0
          persist-credentials: false

      - name: Read kit's catalog
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7
        with:
          repository: jbrecht/kit
          ref: main
          path: kit-catalog
          sparse-checkout: .claude-plugin/marketplace.json
          sparse-checkout-cone-mode: false
          persist-credentials: false

      - name: Find the release the catalog names
        id: catalog
        run: |
          tag=$(jq -r '[.plugins[] | select(.name == "kit") | .source.ref]
                       | if length == 1 then .[0] else error("expected one kit entry") end' \
                kit-catalog/.claude-plugin/marketplace.json)
          if [[ ! $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
            echo "The catalog's kit ref isn't a release tag." >&2
            exit 1
          fi
          echo "tag=$tag" >> "$GITHUB_OUTPUT"

      - name: Check out kit at that release
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7
        with:
          repository: jbrecht/kit
          ref: refs/tags/${{ steps.catalog.outputs.tag }}
          path: kit
          sparse-checkout: plugins/kit/scripts
          persist-credentials: false

      - name: Gate, lint and check citations
        working-directory: repo
        env:
          PR_BODY: ${{ github.event.pull_request.body }}
          PR_LABELS: ${{ join(github.event.pull_request.labels.*.name, ',') }}
          BASE: ${{ github.base_ref }}
        run: |
          git -C ../kit rev-parse HEAD
          printf '%s' "$PR_BODY" > "$RUNNER_TEMP/pr-body.md"
          spec=../kit/plugins/kit/scripts/spec.py
          rc=0
          python3 -I "$spec" gate --base "origin/$BASE" --labels "$PR_LABELS" --pr-body "$RUNNER_TEMP/pr-body.md" || rc=1
          python3 -I "$spec" lint || rc=1
          python3 -I "$spec" refs --pr-body "$RUNNER_TEMP/pr-body.md" || rc=1
          exit $rc
```

`refs` with no paths scans the config's `cite` globs; a config without `cite` makes it stop with an error, so leave that line out until the repo's tests cite rules (*Order*, item 9). The `edited`, `labeled` and `unlabeled` events re-run the gate when the description or the labels change, and `concurrency` cancels an older run so it can't report after a newer one. Pin `actions/checkout` by commit, as above, and move the pin deliberately.

### What the config can't protect: the workflow

`gate --base` takes its config from the base, so a PR can't loosen the gate through `.spec.json`. But on `pull_request`, GitHub runs the workflow as the PR has it, so a PR can loosen the workflow itself and drop the gate, or add another workflow that reports a passing check of the same name. So can an agent that "fixes CI". And `lint` and `refs` read the PR's own config, so a PR can narrow what they check. A code-owner rule over the workflows, the actions they use and the config stops such a PR from merging:

```
# .github/CODEOWNERS
/.github/workflows/          @<owner>
/.github/actions/            @<owner>
/.spec.json                  @<owner>
/.github/CODEOWNERS          @<owner>
/.claude/kit/skills/do-issue.md  @<owner>
/.claude/kit/skills/setup.md     @<owner>
```

and turn on review from code owners in the base branch's *Code owner review* ruleset (*Branch protection*, below). Set up as that section says, only a PR that touches one of these files then waits for review; the rest merge once their checks pass. The rule holds a PR that someone other than the code owner opens, a fork's or Dependabot's, until the code owner approves it or an admin bypasses it. It asks nothing of a PR whose author is the file's only code owner: GitHub doesn't ask an author to review their own PR, so the rule passes with no review and no bypass, and the PR merges like any other. With one maintainer, whose agents open PRs under their account, that's every PR they and their agents open, so for those the guard is kit's release-engineer: it flags such a PR at the ship gate, and says when the base's `CODEOWNERS` leaves one of these paths unprotected. Read what it flags before you merge. A bypass skips the *Code owner review* ruleset only, never the `Spec` check, which has a ruleset of its own. The `## Spec` switch is on the list because a PR that removes it turns off every agent's spec check for the PRs after it, though not CI's; and `setup.md` because its opt-outs make `kit:setup` report a step skipped (`kit:setup` honors one only while this file is code-owned, which, with one maintainer, keeps out only an opt-out someone else proposes). `<owner>` is the maintainer you name, who has write access.

The `no-spec-impact` label is a process check, not a control: whoever can label a PR in the repo can add it, and the PR's author writes the reason. An outside contributor can't add it, so a fork's behavior change without a spec change fails until a maintainer labels it; but a label stays through later pushes and edits to the description. The reason is for a reviewer to judge, and kit's release-engineer judges it at the ship gate, against the diff and the rules it touches.

### Checking a PR by hand

A PR that has to merge with `Spec` failing (*When `merge` can't make the edit*) gets a code owner's read first. When it's someone else's, a fork's above all, check it without running its code: a checkout of it can run hooks its author wrote (a `post-checkout` hook through husky, say), and Claude Code applies a checkout's settings, hooks and kit extensions to any session started in it. So:

1. Fetch the base and the PR into refs of their own, from your usual checkout: `git fetch origin <base> +pull/<N>/head:refs/pr/<N>`. Note the commit you'll check: `git rev-parse refs/pr/<N>`.
2. Make a detached worktree with hooks, Git LFS downloads and submodules off, in a scratch folder outside every checkout and folder your editor or Claude Code trusts: `GIT_LFS_SKIP_SMUDGE=1 git -c core.hooksPath=/dev/null -c submodule.recurse=false worktree add --detach <scratch>/pr-<N> refs/pr/<N>`.
3. In it, run the released kit's `spec.py` (never a working copy of kit) as the workflow does, with the PR's labels and its description saved to a file: `python3 -I <kit>/scripts/spec.py gate --base origin/<base> --labels <labels> --pr-body <file>`, then `lint`, then `refs --pr-body <file>`.
4. Run nothing else there: no install, no editor, no session. Then `git worktree remove --force <scratch>/pr-<N>` and `git update-ref -d refs/pr/<N>`.

Merging it then takes a bypass of the failing check, which skips every rule the PR hasn't met, and merges whatever head the PR has by then. Before bypassing, check that `Spec` is the only one, read any change under `.github/` and to `.spec.json` yourself, and check that the PR's head is still the commit you checked (`gh pr view <N> --json headRefOid`). If it moved, after a push or an Update branch, check again.

### Branch protection

Protect the base branch with two rulesets (Settings › Rules › Rulesets), not one. A bypass skips every rule in its ruleset, or, under classic branch protection, every rule on the branch. Kept apart, a bypass that merges a code-owned PR without its code owner's approval can't skip the `Spec` check.

- **Spec gate**, with nothing on its bypass list. Require the `Spec` check, and the job that regenerates the spec's generated blocks (setup step 7), each with GitHub Actions as its expected source, so a commit status posted by hand can't stand in for it. Require branches to be up to date before merging, so `lint` runs on top of whatever merged first and catches two PRs that each add the same ID. Block force pushes, and restrict deletions.
- **Code owner review.** Require a pull request, with review from code owners and 0 required approvals, and dismiss stale approvals when new commits are pushed, so a code owner's approval covers only what they read. Add the repository admin role to its bypass list, for pull requests only, so a code-owned PR merges past it on purpose, through its PR, never by a direct push.

kit ships both as files beside this one, `rulesets/spec-gate.json` and `rulesets/code-owner-review.json`. `kit:setup` creates them as they are, once you approve; to create one yourself, `gh api --method POST repos/<owner>/<repo>/rulesets --input <kit>/scripts/rulesets/spec-gate.json`, where `<kit>` is the installed plugin. Spec gate's file requires `Spec` only: add the generated-blocks job's check in Settings once that job is on the base (*Order*, item 6). A repo that opts out of the spec flow's CI (`kit:setup`'s opt-outs) still blocks force pushes and deletion, with `rulesets/branch-history.json` in place of Spec gate, and keeps Code owner review: its opt-outs count only under both.

With 0 required approvals and last-push approval off (below), only a PR that touches a code-owned file (*What the config can't protect*, above), and whose author isn't its only code owner, waits for review. Every other PR merges once its required checks pass.

Leave "Require approval of the most recent reviewable push" off. It needs an approval from someone other than whoever pushed last, on every PR, whatever files it touches, even with 0 required approvals, so it makes every merge wait for a second person: with one maintainer, every PR would need a bypass.

A PR that has to merge with `Spec` failing (*When `merge` can't make the edit*, *Checking a PR by hand*) can't while Spec gate allows no bypass. Once you've made the checks those sections give, add the repository admin role to Spec gate's bypass list, for pull requests only, merge that PR, and take the entry off straight away.

## umami-app's extensions, as an example

umami-app keeps its spec under `docs/v2/`. These are its files as it would write them; kit never edits a consuming repo, so they live here only as an example.

`.spec.json`:

```json
{
  "spec": "docs/v2/spec",
  "changes": "docs/v2/changes",
  "not_behavior": ["**/*.md", "docs/**"],
  "cite": ["tests/**", "src/**/*.test.ts"]
}
```

`.claude/kit/skills/do-issue.md`:

```markdown
## Spec
- Target: `docs/v2/target-spec.md`
- Background only: `docs/v2/decisions/`, meeting notes, PR threads and code comments
- Guideline: G19 in `docs/v2/meta-architecture.md`, "The spec says what is true now"
```

`.claude/kit/skills/spec-audit.md`:

```markdown
## Code map
- `blocks.md` (BLK): `src/server/blocks/`, and the attendee list in `src/app/events/`
- `profiles.md` (PRF): `src/server/profiles/`, `src/app/members/`
- Leave out `src/generated/`: Prisma writes it.

## Notes
- Rules about email delivery can't be read from the code; the delivery tests in `tests/email/` check them.
```

The agents need no spec lines of their own: the `## Spec` heading above turns on their spec checks, and they cite its `Guideline:`. An agent's extension can still say where the repo's tests cite rules, as in `.claude/kit/agents/qa-engineer.md`:

```markdown
## What to check
- A test cites the rules it covers in its name, as `BLK-3: a block does not hide attendance`.
```

## Running spec.py by hand

```bash
python3 -I <kit>/scripts/spec.py lint
```

where `<kit>` is the installed plugin (a folder under `~/.claude/plugins/cache/jbrecht/kit/`) or `plugins/kit` in a checkout of kit. Run it from the repo's top, or pass `--config`. Inside a session, the skills run it for you: each call asks for approval in default permission mode, and each skill says how many it will make.

## Not yet: a spec-steward agent

`spec.py lint` checks the spec's form, not its meaning: two rules in different files can contradict each other and both lint clean. code-reviewer checks that a spec edit contradicts no other spec file, by searching the others for the same subject. If contradictions between spec files get past that, a `spec-steward` agent, one that reads the whole spec for coherence, is the candidate, once it passes kit's test for adding an agent.
