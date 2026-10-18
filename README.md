# kit

A private Claude Code plugin marketplace (`jbrecht`) holding one plugin, `kit`: the agents and skills shared by jbrecht's repos. What's in it: [plugins/kit/README.md](plugins/kit/README.md). What changed in each release: [CHANGELOG.md](CHANGELOG.md).

## Using kit in a repo

Commit this to the repo's `.claude/settings.json`, with `ref` set to a release tag:
```json
{
  "extraKnownMarketplaces": {
    "jbrecht": { "source": { "source": "github", "repo": "jbrecht/kit", "ref": "v0.1.2" }, "autoUpdate": true }
  },
  "enabledPlugins": { "kit@jbrecht": true },
  "permissions": { "allow": ["Bash(cat *)"] }
}
```
The file must be tracked in git. If the repo ignores `.claude/settings.json`, un-ignore it and move personal permissions and hooks to `.claude/settings.local.json`, which stays ignored. `Bash(cat *)` lets kit skills include the repo's extensions. Without it, a session that doesn't allow the command refuses the whole skill.

Everyone working in the repo then runs that release. To upgrade, a PR in the repo changes `ref` to the new tag and updates the repo's extensions if the changelog says so. `autoUpdate` brings the new tag to each person during their first interactive session after the bump, within about 10 minutes of their first message. Without it, changing `ref` doesn't upgrade an installed kit. To get it at once, run `claude plugin update kit@jbrecht --scope project` and start a new session.

Each person needs read access to `jbrecht/kit` and git credentials Claude Code can use (`gh auth login`, then `gh auth setup-git`). Then install kit once: `claude plugin install kit@jbrecht --scope project`, or `/plugin` → kit → project scope. Starting a session registers the marketplace but doesn't install kit, at least in a folder that's already trusted.

## Trying unreleased changes

Start a session in the consuming repo with `claude --plugin-dir ~/dev/kit/plugins/kit`. For that session only, it replaces the pinned kit with this working copy.
