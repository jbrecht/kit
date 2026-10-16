# kit

A private Claude Code plugin marketplace (`jbrecht`) holding one plugin, `kit`: the agents and skills shared by jbrecht's repos. What's in it: [plugins/kit/README.md](plugins/kit/README.md). What changed in each release: [CHANGELOG.md](CHANGELOG.md).

## Using kit in a repo

Commit this to the repo's `.claude/settings.json`, with `ref` set to a release tag:
```json
{
  "extraKnownMarketplaces": {
    "jbrecht": { "source": { "source": "github", "repo": "jbrecht/kit", "ref": "v0.1.0" } }
  },
  "enabledPlugins": { "kit@jbrecht": true }
}
```
Everyone working in the repo then runs that release. To upgrade, a PR in the repo changes `ref` to the new tag and updates the repo's extensions if the changelog says so. Claude Code re-fetches kit at the next session start and says "Plugins changed. Run /reload-plugins".

Each person needs read access to `jbrecht/kit` and git credentials Claude Code can use (`gh auth login`, then `gh auth setup-git`). If kit doesn't appear after accepting the repo's trust dialog, run `claude plugin install kit@jbrecht --scope project` once.

## Trying unreleased changes

Start a session in the consuming repo with `claude --plugin-dir ~/dev/kit/plugins/kit`. For that session only, it replaces the pinned kit with this working copy.
