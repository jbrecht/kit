## Repo context
kit is a Claude Code plugin marketplace (`jbrecht`) with one plugin, `kit`: agent cores in `plugins/kit/agents/`, skills in `plugins/kit/skills/`, and the SubagentStart hook in `plugins/kit/hooks/` that loads each repo's agent extensions (skills include their own with `cat`). Most of a diff is prompt text that other repos' sessions follow, so a wrong or ambiguous instruction is a bug, and consuming repos' extensions (`.claude/kit/` in each repo) are its callers. The paths every consuming session crosses are the hook (`plugins/kit/hooks/load-extension.sh`, on every kit agent start), `plugins/kit/scripts/scope.sh` (which every reviewer and the gate run on the diff, in a checkout that may hold a hostile change), and the catalog (`.claude-plugin/marketplace.json`, which every install and update reads).

## Defaults
- Base branch: `origin/main`.
- Checks:
  - `claude plugin validate .` and `claude plugin validate plugins/kit`. CI runs the same with a pinned version, in `.github/workflows/catalog.yml`. The verdict is the exit status and the "Validation passed" line. The warnings and plugin-directory advice it prints under them (no `version`, a missing LICENSE or icon, install-line suggestions) are expected: `plugin.json` has no `version` on purpose (`CLAUDE.md` › Releases), and kit isn't submitted to the plugin directory.
  - `.github/scripts/check-catalog.sh` when the diff touches `.claude-plugin/marketplace.json`.
  - `bash -n` on each changed `.sh` file, and `shellcheck` on it if installed.
  - `python3 -I plugins/kit/skills/pdf-check/scripts/selftest.py` when the diff touches `plugins/kit/skills/pdf-check/scripts/`.
  - `/bin/bash tests/hooks/run.sh` when the diff touches `plugins/kit/hooks/` or `tests/hooks/`. A change to the hook that adds no case is a finding.
  - `/bin/bash tests/scope/run.sh` when the diff touches `plugins/kit/scripts/`, `plugins/kit/agents/`, `plugins/kit/skills/land/`, `plugins/kit/skills/review/`, `.claude/kit/skills/land.md` or `tests/scope/`. A change to `scope.sh`, or to `kit:land`'s keep-both check, that adds no case is a finding.
  - `/bin/bash tests/fixtures/run.sh --offline` when the diff touches `tests/fixtures/`, `plugins/kit/agents/` or `plugins/kit/scripts/`. Never the paid mode: it starts model sessions and costs money.
  - `/bin/bash tests/roadmap/run.sh` when the diff touches `plugins/kit/skills/roadmap/scripts/` or `tests/roadmap/`. It takes about a minute. A change to `roadmap.sh` that adds no scenario is a finding.

## Docs
- `CHANGELOG.md`: a change under `plugins/` adds to the next release's entry, with what changed, what happened before, and its "Extension headings:" line. Flag a diff under `plugins/` that leaves it alone, and an entry whose semver bump doesn't match `CLAUDE.md` › Releases.
- `plugins/kit/README.md`: the roster. A change to an agent's or skill's `description`, `model`, when to use it or what it produces updates its row.
- `README.md`: setting kit up in a repo, which kit you run, and upgrading. A change to the settings consumers commit, the catalog, the hook or install behavior updates it.
- `CLAUDE.md`: the release rules and the rules for writing cores. A diff that changes either updates it.
- The cores themselves, and kit's own extensions in `.claude/kit/`. Cores name each other's steps, tiers, headings and output sections (`kit:do-issue` and `kit:release-engineer` cite `kit:review`; every agent core lists its own extension headings), and the extensions fill those headings in. A rename or a changed rule is searched across `plugins/kit/` and `.claude/kit/`.
- `plugins/kit/skills/roadmap/references/`: templates repos copy (the CLAUDE.md Roadmap section, the product-manager extension). A change to what they describe updates them.
- rig's `docs/architecture.md`, in John's private setup repo, also describes the extension headings and the review tiers. It can't change in this diff: when the diff makes it stale, say so under **Outside this diff**.
