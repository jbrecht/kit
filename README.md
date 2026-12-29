# kit

A Claude Code plugin marketplace (`jbrecht`) holding one plugin, `kit`: agents and skills for planning, reviewing and shipping changes, shared by the repos that use it. What's in it: [plugins/kit/README.md](plugins/kit/README.md). What changed in each release: [CHANGELOG.md](CHANGELOG.md).

## What you do

Most of kit's setup is done once per repo, by its owner. What you do depends on your role:
- **You're on the team of a repo that uses kit.** Trust the repo and install kit, once per repo, and sign in to GitHub's CLI if you'll use the skills that need it: [Each person, once](#each-person-once). After that, new releases install themselves.
- **You're contributing to a repo that uses kit**, such as a public project you can't push to. You don't need kit to contribute, unless the repo asks for it: [Contributing to a repo that uses kit](#contributing-to-a-repo-that-uses-kit).
- **You're setting kit up in a repo you own.** Commit the settings ([For everyone in the repo](#for-everyone-in-the-repo)), set kit up for yourself ([Each person, once](#each-person-once)), then run `/kit:setup`. It checks each step of the setup and asks which optional parts the repo wants. Then it proposes the next stage of what's missing and does it once you approve, listing the few steps only you can take, in the browser or as an admin. Its report opens with whether the setup works and what's left. Run it again until nothing required is left; the optional steps can wait.
- **A new kit release comes out.** It installs itself in your next session. The repo's owner then runs `/kit:setup` once, to see whether anything no longer matches. After a major release, the owner also makes the extension changes its changelog entry names, and everyone merges `main` into their open worktrees: [Upgrading kit](#upgrading-kit).

### The roadmap and the spec flow are optional

kit's agents and skills work in any repo that installs it. Two bigger parts are each optional:
- **The roadmap**: the repo's plan as GitHub issues, milestones and a Roadmap Project, which `/kit:roadmap` and `kit:product-manager` keep. Without one, `/kit:do-issue` claims nothing on a board.
- **The spec flow**: a living spec, one description of how the system behaves now, changed in the same PR as the code and checked by CI on every PR ([spec-flow.md](plugins/kit/scripts/spec-flow.md)). It's worth its setup in a repo built mostly by coding agents, where the big risk is an agent acting on a rule that's no longer true. Most of that setup stops a PR from switching off its own checks: a workflow that runs from the base branch, rulesets, code-owner review and, in a public repo, an Actions policy.

A repo that doesn't want one says so in one line, under `## Not used` in `.claude/kit/skills/setup.md` on its default branch:
```markdown
## Not used
- spec: not used, because <reason>
```
`roadmap: not used, because <reason>` does the same for the roadmap. You needn't write it yourself: `/kit:setup` asks whether the repo wants each part, and when you say no, it puts the line in the PR it proposes. Once that's on the default branch, `/kit:setup` reports the part as skipped, with the reason. The line counts only while none of that part exists; once any of it does, `/kit:setup` warns that the opt-out isn't honored.

### Contributing to a repo that uses kit

kit is a Claude Code plugin. Its agents (reviewers, a planner, a ship gate) and skills (commands such as `/kit:review` and `/kit:do-issue`) help a repo's maintainers plan, review and ship changes. Each repo adapts them with its own files under `.claude/kit/`, its extensions: read those to see how kit works there.

You don't need kit, or Claude Code, to contribute to a repo that uses it, unless the repo's contributing guide asks for it. If you use Claude Code, set kit up as [Each person, once](#each-person-once) says, in a clone of the repo itself, not your fork. Trusting a repo loads its `CLAUDE.md`, `.claude/` folder and `.mcp.json`, and its hooks run as you, so in a project you don't know, read them before you trust it. Without write access to the repo, the reviewers, `/kit:review` and `/kit:bug-hunt`'s hunt work for you, but `/kit:do-issue` and `/kit:land` don't: [Without write access](#without-write-access) says why, and how to review your own change before you open the PR.

**Text for a repo's contributing guide.** A repo that uses kit can tell its contributors with these lines, in its CONTRIBUTING.md or README:
```markdown
## Claude Code and kit

This repo's maintainers use [kit](https://github.com/jbrecht/kit), a set of Claude Code agents and skills for planning, review and shipping.
You don't need kit or Claude Code to contribute.
[kit's README](https://github.com/jbrecht/kit#contributing-to-a-repo-that-uses-kit) says how to set it up and what works without write access. How kit works in this repo is in [`.claude/kit/`](/.claude/kit/).
```
A repo that asks contributors to use kit replaces the second line with what it asks, for example: "Before you open a PR, run `/kit:review` on your branch. That needs Claude Code with kit installed."

In a public repo, `/kit:setup` checks for a link to kit's README in a README or CONTRIBUTING file at the top, in `.github/` or in `docs/` (`KIT-CONTRIBUTING`), and offers to add these lines when there's none. A repo that doesn't want them states `- KIT-CONTRIBUTING: <reason>` under `## Not used`.

## Using kit in a repo

A repo can require kit for everyone who works in it, or one person can turn it on just for themselves. Either way, everyone runs the same kit release: see [Which kit you run](#which-kit-you-run).

### For everyone in the repo

Commit this to the repo's `.claude/settings.json`:
```json
{
  "extraKnownMarketplaces": {
    "jbrecht": { "source": { "source": "github", "repo": "jbrecht/kit" }, "autoUpdate": true }
  },
  "enabledPlugins": { "kit@jbrecht": true }
}
```
Committing it is what turns kit on for everyone, so the file must be tracked in git. If the repo ignores `.claude/settings.json`, un-ignore it and move personal permissions and hooks to `.claude/settings.local.json`, which stays ignored. kit skills include the repo's extensions with a `cat`, which Claude Code runs without asking (tested on 2.1.327 in its default permission mode). If a session refuses a kit skill's include, on an older Claude Code or a stricter permission setup, add `"permissions": { "allow": ["Bash(cat *)"] }`.

Then each person sets up once, as below.

### Each person, once

Everyone who works in a repo that uses kit sets it up once on each machine: steps 1 and 2 for each repo, step 3 for all of them.
1. **Trust the repo.** Until you do, Claude Code ignores the repo's `.claude/settings.json`, so it doesn't know about kit. Run `claude` in the repo from a terminal once and accept the dialog. Working in the repo from VS Code hasn't brought the dialog up, and `claude -p` in an untrusted repo warns "this workspace has not been trusted".
2. **Install kit:** `claude plugin install kit@jbrecht --scope project` from the repo, or `/plugin` → kit → project scope. Trusting the repo doesn't install it, even on a machine that has never had kit. Until you do, `/plugin` shows kit with the error `Plugin "kit" not cached`. After the install:
   - **Reload any VS Code window that was already open.** A new `claude` session in a terminal loads kit straight away, but chats in a VS Code window opened before the install don't show kit's `/kit:` commands until you run **Developer: Reload Window** from the command palette.
   - **Restore `.claude/settings.json` if the install rewrote it.** The install can reorder and reformat the file while keeping the same keys (seen on Claude Code 2.1.333). Run `git restore .claude/settings.json`, so `git diff .claude/settings.json` shows nothing.
3. **Sign in to GitHub's CLI**, if you'll use the skills that read or write GitHub: `/kit:setup`, `/kit:roadmap`, `/kit:do-issue`, `/kit:land`, `/kit:review #N`, and the skills that file issues, such as `/kit:bug-hunt`. Run `gh auth login`, then, in a repo with a Roadmap Project, `gh auth refresh -s project` to add the scope the Project needs.

If a session refuses a kit skill's include, on an older Claude Code or a stricter permission setup, add `"permissions": { "allow": ["Bash(cat *)"] }` to `.claude/settings.local.json`.

After that, releases install themselves. After a major release, merge `main` into your open worktrees: see [Upgrading kit](#upgrading-kit).

### Just for you

If the repo doesn't use kit, put the same JSON as in [For everyone in the repo](#for-everyone-in-the-repo) in `.claude/settings.local.json` instead, and check that git ignores that file. Then trust the repo as in [Each person, once](#each-person-once), step 1, and install with `claude plugin install kit@jbrecht --scope local`. Nobody else working in the repo is affected. Reload any VS Code window that was already open, as in step 2, and sign in to GitHub's CLI as in step 3. The install can rewrite `.claude/settings.local.json` the same way, but git ignores that file, so there's nothing to restore.

### Without write access

A contributor without write access to the repo, such as someone sending a PR to a public project, can run kit's reviewers, `/kit:review` and `/kit:bug-hunt`'s hunt: they only read. What GitHub would refuse, the skills say up front, before any work leads to it, and offer a draft for a maintainer instead. `/kit:do-issue` and `/kit:land` stop: they claim issues and push to the repo itself, and don't work from a fork. Each checks with `roadmap.sh access`, which prints your permission on the repo, whether you can write to its Project, and what each allows (`kit:roadmap` › *What the person can write*).

To review your own change, clone the repo itself, not your fork, so `origin` is the repo your PR targets and the reviewers compare against its default branch. Add your fork as a second remote, work on a branch, run `/kit:review`, then push the branch to your fork and open the PR.

### Reviewing a PR you didn't write

A PR from someone else, a fork's included, can change what loads when you open it. A Claude Code session started in a checkout of it loads its `CLAUDE.md`, its `.claude/` settings, hooks and agents, its `.mcp.json` and its kit extensions, and its hooks and scripts run as you. So never review one from a checkout of its own:
- Don't check it out (`git checkout`, `git switch`, `gh pr checkout`), and don't open a session of any kind (the CLI, `claude -p`, an IDE extension) or an editor in a worktree or clone of it. Folder trust doesn't protect you: on Claude Code 2.1.339, a worktree of a repo you've trusted is trusted wherever it lives, with no prompt, and so is any folder under one you've trusted (your home folder, if you've trusted it). Only a clone outside every trusted folder asks first, and accepting loads everything.
- Don't install it or run its tests or scripts, and for a kit PR, don't point `--plugin-dir` at it.

Instead, from your usual checkout of the base, where only its own settings and extensions load, run `/kit:review #N`. It checks the PR on GitHub, fetches its head into `refs/pr/<N>` without checking it out, and shows you what the PR would change in how sessions and checkouts here run once it merges: `.claude/`, `CLAUDE.md`, `.mcp.json`, `.github/`, git hooks and the like. Then it briefs the reviewers with that commit's SHA. They read its diff and files from git, run nothing from it, and apply your checkout's rules, not the PR's. designer doesn't run, since judging what renders means running the PR, and qa-engineer runs no test or mutation. By hand, the same reading is `git -c transfer.fsckObjects=true fetch --no-recurse-submodules origin +refs/pull/<N>/head:refs/pr/<N>`, then `git diff --no-ext-diff --no-textconv --ignore-submodules=none --submodule=short origin/<base>...refs/pr/<N>` and `git show 'refs/pr/<N>:<path>'`.

The review covers one commit, and the author can push another, or retarget the PR at another branch, at any moment. Just before merging, check that `gh pr view <N> --json baseRefName` still names the branch you reviewed against, then merge with `gh pr merge <N> --match-head-commit <sha>`, which GitHub refuses if the head has moved since. On GitHub's page, which has no such guard, make the same check first. Either way, straight after merging, check that `gh pr view <N> --json headRefOid,baseRefName` still prints the commit and branch you reviewed, and revert at once if it doesn't: the base can change between your check and the merge. A push after the review is a new review. `/kit:land` doesn't take a fork's PR and the ship gate doesn't run on one, since both run its code. To check its spec by hand, see [`spec-flow.md` › *Checking a PR by hand*](plugins/kit/scripts/spec-flow.md#checking-a-pr-by-hand).

## Which kit you run

Everyone runs the release that kit's catalog, [`.claude-plugin/marketplace.json`](.claude-plugin/marketplace.json), names in its `ref`. Repos don't pin a version.

Don't add a `ref` to the `jbrecht` entry in any checkout's settings, not even on a branch. Claude Code keeps one `jbrecht` marketplace per person, so a `ref` in one checkout pulls that shared marketplace back to that tag's catalog, for every repo. To try an unreleased kit, use `--plugin-dir` (below).

To see which kit a session runs, load any kit skill: it prints its base directory, `~/.claude/plugins/cache/jbrecht/kit/<sha>-<suffix>/…`. `git ls-remote --tags https://github.com/jbrecht/kit | grep <sha>` names the tag; the matching line ends in `^{}`.

### Running roadmap.sh outside a session

`kit-roadmap` runs `roadmap.sh` from the release the current repo's sessions run, so a VS Code task, a shell alias or an editor extension can use it without naming a cache directory, whose name changes with every release. Copy it once, from a release, to a directory on your PATH. Run this from the top of the main checkout (not a worktree) of a repo that has kit installed for the project or just for you, once that repo runs a release that has `kit-roadmap`:
```bash
inst=$(jq -r --arg p "$PWD" '[.plugins["kit@jbrecht"][]? | select(.projectPath == $p)] | last | .installPath // empty' "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/installed_plugins.json")
if [ -f "$inst/skills/roadmap/scripts/kit-roadmap" ]; then mkdir -p ~/.local/bin && cp "$inst/skills/roadmap/scripts/kit-roadmap" ~/.local/bin/; else echo "no kit install for this checkout has kit-roadmap"; fi
```
Not from the marketplace clone (`~/.claude/plugins/marketplaces/jbrecht`), which follows `main`, not the release. macOS doesn't put `~/.local/bin` on your PATH: if `kit-roadmap` says `command not found`, add `export PATH="$HOME/.local/bin:$PATH"` to `~/.zprofile`.
Then, from inside a repo that uses kit, `kit-roadmap open` opens the repo's Roadmap Project in your browser, and `kit-roadmap open --no-browser` prints only its URL. Any other `roadmap.sh` command works too.

It finds the repo's kit in `~/.claude/plugins/installed_plugins.json` (or under `$CLAUDE_CONFIG_DIR`): this checkout's entry, else its main checkout's for a worktree, else a user-scope install. It runs only kit's copy in the plugin cache, never a clone, a working copy or another plugin's files, and says what to do when it finds none. The copy holds only that lookup, so it rarely needs updating; the `roadmap.sh` it runs updates with kit. An entry can lag the release a session runs ([If an upgrade doesn't land](#if-an-upgrade-doesnt-land)).

A VS Code task that opens the Project, for your user `tasks.json` (bind it to a key with `workbench.action.tasks.runTask` and the task's label):
```json
{ "label": "Open roadmap", "type": "shell", "command": "kit-roadmap open",
  "options": { "cwd": "${workspaceFolder}" }, "presentation": { "reveal": "silent" }, "problemMatcher": [] }
```
A VS Code opened from the Dock reads your login shell's PATH, so `~/.zprofile` covers it; if the task still says `command not found`, give the full path.

## Upgrading kit

Most releases need no edits. Once kit's catalog names a new release, `autoUpdate` installs it when a session launches, or in that session's background check, up to about 10 minutes after its first message. A session that's already open keeps the kit it started with, so the next session runs the new release; to switch sooner, restart or run `/reload-plugins`.

Then the owner of each repo that uses kit runs `/kit:setup` there once (with a just-for-you install, you do): a release can change what the spec flow expects of the workflow or CODEOWNERS, and the check says what no longer matches. It writes nothing unless the owner approves the fixes it proposes.

After a major release, the owner makes the extension changes its changelog entry names, in a PR merged straight away, and everyone merges `main` into their open worktrees. A worktree still on the old extensions would otherwise run them with the new core.

### If an upgrade doesn't land

First check that the repo is trusted ([step 1](#each-person-once)). Then check that nothing still pins a `ref`:
```bash
jq '.jbrecht.source' ~/.claude/plugins/known_marketplaces.json
```
If it shows a `ref`, some checkout's `.claude/settings.json` or `.claude/settings.local.json` still has one, and the last session started there pulled your kit back to that tag. Remove that `ref`, then start a session in any repo that uses kit.

Then check your install entries. `~/.claude/plugins/installed_plugins.json` has one kit entry per repo:
```bash
jq '.plugins["kit@jbrecht"][] | {projectPath, gitCommitSha}' ~/.claude/plugins/installed_plugins.json
```
- **An entry whose `projectPath` no longer exists** can take a `plugin update` meant for your repo when it's inside the repo's checkout, like a deleted worktree under `.claude/worktrees/`. Remove it first: back up the file, delete only that entry, then rerun the update from the repo. In one repo, this alone fixed a stuck upgrade.
  ```bash
  f=~/.claude/plugins/installed_plugins.json; cp "$f" "$f.bak"
  jq --arg p /path/that/is/gone '.plugins["kit@jbrecht"] |= map(select(.projectPath != $p))' "$f.bak" > "$f"
  ```
- **No entry for the repo** means no kit there, whatever its settings say. Install it from the repo ([step 2](#each-person-once)).
- **An entry's `gitCommitSha` may not be what that repo's sessions run.** Sessions in one repo have run a newer kit than their entry showed. Trust the skill's base directory over the entry.

Then, if the repo's entry is still behind after 10 minutes:
1. **Run `claude plugin update kit@jbrecht --scope project` from the repo,** then start a new session. It picks the entry by path, not by order in the file, but it has updated a stale worktree entry inside the repo instead of the repo's own, which is why the stale entries go first.
2. **If it says "already at latest" but the repo's sessions still run the old release,** uninstall and reinstall from the repo: `claude plugin uninstall kit@jbrecht --scope project`, then `claude plugin install kit@jbrecht --scope project`, then start a new session. Afterwards `git diff .claude/settings.json` should show nothing; if it does, restore the file.

For a [just-for-you](#just-for-you) setup, use `--scope local` in these commands.

## Trying unreleased changes

Start a session in the consuming repo with `claude --plugin-dir ~/dev/kit/plugins/kit`. For that session only, it replaces the installed kit with this working copy.

That session runs whatever the working copy holds, as you: kit's hook each time a kit agent starts, `scope.sh` each time an agent scopes a diff, and a skill's scripts (`roadmap.sh`, `pdf-check`'s, `spec.py`) when it runs them. Its agents and skills also follow the working copy's instructions. So don't review a kit PR you didn't write in a session whose `--plugin-dir` points at that PR's checkout: the PR's code would run as you, and the PR could rewrite the reviewers that judge it. Review it with the released kit (start the session without `--plugin-dir`), or with `--plugin-dir` pointed at a checkout of `main`, not the PR's, and from a checkout of `main` too, as [Reviewing a PR you didn't write](#reviewing-a-pr-you-didnt-write) says.

## Measuring what agents cost

`tools/agent-costs.py`, run from a checkout of kit, reports what each agent cost in a repo's real sessions. It reads the transcripts Claude Code keeps under `~/.claude/projects` for the repo's main checkout and its worktrees:

```bash
python3 ~/dev/kit/tools/agent-costs.py --repo ~/dev/myrepo --since 2026-12-01 --until 2026-12-07
```

- **Per agent type** (`kit:code-reviewer`, `kit:release-engineer`, a repo's own agents, built-in ones), it prints the median and total of each figure: runs, cost, tokens (uncached input, cache read, cache write, output), turns, tool output by tool, and the size of the report the agent returned. The main sessions get a row of their own.
- **For each `kit:do-issue` run**, it prints the cost by stage (plan, implement, review, gate), and the reviewer and gate runs and re-runs. The stages are read from the order of events in the transcript: implement starts at the first edit that isn't to a scratch file (under `/tmp` or `~/.claude`) or the first `git commit`, review at the first reviewer launched after that, gate at the first `kit:release-engineer`. The report says what that can't tell apart.
- **Costs are estimates at API list price**, from a price table in the script, with the date its prices were fetched. A subscription isn't billed this way. Requests a transcript doesn't record, such as titles and classifiers, aren't counted.
- **Nothing is counted as zero without saying so.** A transcript or line it can't read is listed under "Not counted". A cost that leaves out messages it couldn't read or price is marked `≥`, with the reasons beneath the table.
- **Sessions are matched by working directory.** A session that ran in a worktree you've since removed is counted only if you add its path with `--also PATH`. The report says how many transcripts it left out.
- **The defaults** are the checkout holding the working directory and the last seven days. `--json` prints the same figures as JSON.

It reads only local files, writes nothing but its output and runs no other program. Its output holds numbers, agent and tool names, model ids, short session ids and the checkout paths it searched, never text from a transcript.

## License

kit is released under the MIT license: see [LICENSE](LICENSE).
