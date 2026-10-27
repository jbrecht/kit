# kit

A private Claude Code plugin marketplace (`jbrecht`) holding one plugin, `kit`: the agents and skills shared by jbrecht's repos. What's in it: [plugins/kit/README.md](plugins/kit/README.md). What changed in each release: [CHANGELOG.md](CHANGELOG.md).

## Using kit in a repo

Commit this to the repo's `.claude/settings.json`, with `ref` set to a release tag:
```json
{
  "extraKnownMarketplaces": {
    "jbrecht": { "source": { "source": "github", "repo": "jbrecht/kit", "ref": "v0.1.3" }, "autoUpdate": true }
  },
  "enabledPlugins": { "kit@jbrecht": true },
  "permissions": { "allow": ["Bash(cat *)"] }
}
```
The file must be tracked in git. If the repo ignores `.claude/settings.json`, un-ignore it and move personal permissions and hooks to `.claude/settings.local.json`, which stays ignored. `Bash(cat *)` lets kit skills include the repo's extensions. Without it, a session that doesn't allow the command refuses the whole skill.

Everyone working in the repo then runs that release.

kit's version is per person, not per branch. You have one installed kit, and every checkout that enables it runs that one, whatever its own `ref` says. So:
- **Upgrade on `main`.** A PR changes `ref` to the new tag and updates the repo's extensions if the changelog says so. Each person then picks it up as [Upgrading kit](#upgrading-kit) describes.
- **After a major release,** everyone updates straight away and merges `main` into their open worktrees, because a worktree still on the old extensions would otherwise run them with the new core.
- **Don't pin a different `ref` on a branch.** To try an unreleased kit, use `--plugin-dir` (below).

Each person needs read access to `jbrecht/kit` and git credentials Claude Code can use (`gh auth login`, then `gh auth setup-git`). Then install kit once: `claude plugin install kit@jbrecht --scope project`, or `/plugin` → kit → project scope. Starting a session doesn't install kit, even on a machine that has never had it. Until the install, `/plugin` shows kit with the error `Plugin "kit" not cached`.

## Upgrading kit

Once a bump to `ref` is on your checkout's `main`, the new tag lands in two steps:
1. **A session starts in the repo.** This syncs the new `ref` into `~/.claude/plugins/known_marketplaces.json`; a headless `claude -p "hi"` is enough. That session still runs the old kit. Until a session has started, `claude plugin update` says "already at latest" and `claude plugin marketplace update` doesn't sync the new `ref`.
2. **The next session starts.** With `autoUpdate` on, it installs the new tag into the repo's entry and runs it, unless a stale entry takes the update instead (below). A session that's already open keeps the kit it started with. If it doesn't show the new agents or skills, run `/reload-plugins` or restart it.

To see which kit a session runs, load any kit skill: it prints its base directory, `~/.claude/plugins/cache/jbrecht/kit/<sha>/…`. `git ls-remote --tags https://github.com/jbrecht/kit | grep <sha>` names the tag; the matching line ends in `^{}`.

If the upgrade didn't land, check your install entries. `~/.claude/plugins/installed_plugins.json` has one project-scope kit entry per repo:
```bash
jq '.plugins["kit@jbrecht"][] | {projectPath, gitCommitSha}' ~/.claude/plugins/installed_plugins.json
```
- **An entry whose `projectPath` no longer exists** (a deleted worktree, say) can take the update meant for your repo. Remove it first: back up the file, delete only that entry, then rerun the upgrade from the repo. So far this alone has fixed every stuck upgrade.
  ```bash
  f=~/.claude/plugins/installed_plugins.json; cp "$f" "$f.bak"
  jq --arg p /path/that/is/gone '.plugins["kit@jbrecht"] |= map(select(.projectPath != $p))' "$f.bak" > "$f"
  ```
- **No entry for the repo** means no kit there, whatever its settings say. Run `claude plugin install kit@jbrecht --scope project` from the repo.
- **An entry's `gitCommitSha` may not be what that repo's sessions run.** Sessions in one repo have run a newer kit than their entry showed. Trust the skill's base directory over the entry.

Then, if the repo's sessions still run the old tag:
1. **Run `claude plugin update kit@jbrecht --scope project` from the repo,** then start a new session. It doesn't always update the repo's own entry: it has updated a stale entry listed first in the file instead, which is why the stale entries go first.
2. **If it says "already at latest" but the repo's sessions still run the old tag,** uninstall and reinstall from the repo: `claude plugin uninstall kit@jbrecht --scope project`, then `claude plugin install kit@jbrecht --scope project`, then start a new session. Afterwards `git diff .claude/settings.json` should show nothing; if it does, restore the file.

## Trying unreleased changes

Start a session in the consuming repo with `claude --plugin-dir ~/dev/kit/plugins/kit`. For that session only, it replaces the pinned kit with this working copy.
