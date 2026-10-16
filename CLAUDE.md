# kit

The `jbrecht` plugin marketplace and its one plugin, `kit`: the cores of the agents and skills shared by jbrecht's repos, and the hook that loads each repo's extensions. Consumers and collaborators read [README.md](README.md); the roster is [plugins/kit/README.md](plugins/kit/README.md).

The design lives in claude-kit, John's private setup repo: `docs/architecture.md` (layers 2 and 3, "Standards for shared agents", "To verify before migrating"). Ledgers for migrating an agent into kit live there too, in `docs/migration/`, because they quote private repos' agents. Don't copy them here: collaborators can read kit.

## Releases

- Changes go through PRs; John merges.
- A release is a tag (`vX.Y.Z`) on `main`, made after the PR merges. Never move or delete a tag: consuming repos pin to it, and there's no other pin.
- `plugin.json` has no `version`. The pinned tag fixes the content, and Claude Code keys its cache by the commit SHA. A `version` that isn't bumped silently stops updates.
- Every release adds a `CHANGELOG.md` entry: what changed, and which extension headings a repo may need to change.
- Semver: a major bump when an existing extension heading or an output contract changes, so a repo's extensions or the agents that parse the output must change too; a minor bump for a new agent, skill or heading; a patch for anything else.

## Writing cores

- Write for whoever is driving: "the person you're working for", never "John". Jen and other collaborators run these agents.
- Nothing about one repo goes in a core. It goes in that repo's extension.
- Every agent core keeps the fallback line: "If no extension appears in your context but `.claude/kit/agents/<name>.md` exists, read it first."
- Every skill includes its extension with `|| true` on the `cat`, or a repo without one breaks the skill.
- Frontmatter: `name`, `description` (when to use it and when not to), `tools` (always including `Skill`). Reviewers leave out `Agent` and editing tools. No `hooks`, `mcpServers` or `permissionMode`; plugin agents ignore them.

## Issues

kit issues filed in claude-kit (label `kit`) transfer here with `gh issue transfer` once this repo's roadmap is set up.
