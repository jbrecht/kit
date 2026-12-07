# kit

The `jbrecht` plugin marketplace and its one plugin, `kit`: the cores of the agents and skills shared by jbrecht's repos, and the hook that loads each repo's extensions. Consumers and collaborators read [README.md](README.md); the roster is [plugins/kit/README.md](plugins/kit/README.md).

The design lives in rig, John's private setup repo: `docs/architecture.md` (layers 2 and 3, "Standards for shared agents", "To verify before migrating"). Ledgers for migrating an agent into kit live there too, in `docs/migration/`, because they quote private repos' agents. Don't copy them here: collaborators can read kit.

## Releases

- Changes go through PRs; John merges.
- A release is three steps: merge to `main`, tag the merge commit (`vX.Y.Z`), then a PR that moves the catalog's `ref` to the new tag. Merging that PR ships the release. Never move or delete a tag: the catalog pins one, and there's no other pin.
- The catalog (`.claude-plugin/marketplace.json`) tracks `main`, so an edit to it ships the moment it merges. Only release PRs edit it. Its kit entry is a `git-subdir` source with the full `https://github.com/jbrecht/kit.git` URL; the `owner/repo` short form clones over SSH and fails on a machine without a GitHub SSH key (#50). The `Catalog` check (`.github/workflows/catalog.yml`) fails a PR whose kit entry has another `url` or a `ref` that isn't a tag, and runs `claude plugin validate`.
- No repo pins a `ref`, kit included: its `.claude/settings.json` declares `jbrecht` like every consuming repo. To try unreleased changes, start a session with `claude --plugin-dir plugins/kit`. Never review a PR you didn't write that way from its own checkout: kit's hook, `scope.sh` and the skills' scripts would run the PR's code as you. Use the released kit, or `--plugin-dir` pointed at a checkout of `main` (README › Trying unreleased changes).
- `plugin.json` has no `version`. The catalog's tag fixes the content, and Claude Code keys its cache by the commit SHA. A `version` that isn't bumped silently stops updates.
- Before tagging a release that changes a file in `plugins/kit/agents/`, run `tests/fixtures/run.sh` and put its `summary:` line in the release PR. A full run (eight fixtures, three runs each) costs about $7.30 at list price on Opus 5.5 (about $0.30 a run, 2026-11-23; copy-claim's about $0.34, 2026-12-07); on Sonnet 5.5 single runs cost about $0.13, so about $3.10 for a full run; it states its estimate and asks before it starts. Run it only from `main` or a branch of your own: like `--plugin-dir`, it runs the checkout's cores, scripts and fixtures as you.
- Every release adds a `CHANGELOG.md` entry: what changed, and which extension headings a repo may need to change.
- Semver: a major bump when an existing extension heading or an output contract changes, so a repo's extensions or the agents that parse the output must change too, or when every consuming repo's settings must change; a minor bump for a new agent, skill or heading; a patch for anything else.
- Everyone runs the one version the catalog names (#49). A worktree that hasn't merged `main` runs the new core with its old extensions, so a minor or patch release must still work with every repo's existing extensions. A major release's changelog entry names the extension changes each repo makes, in PRs merged straight after the catalog PR, and tells everyone to merge `main` into their open worktrees.

## Tests

- `tests/roadmap/run.sh` runs scenarios for `roadmap.sh apply`, `plan`, `claim`, `set`, `facts` and `issues` offline against a stub `gh` (`tests/roadmap/stub/gh`, whose GraphQL executor `stub/gql.py` refuses the queries GitHub refuses), and exits non-zero if any fails. A change to `roadmap.sh` runs it under `/bin/bash`, macOS's bash 3.2, and adds a scenario for what it changes. The `Roadmap script` check (`.github/workflows/roadmap.yml`) runs it on macOS and Linux for a PR that touches either.
- `tests/hooks/run.sh` runs `load-extension.sh` against a scratch repo and worktree, checking which extension root it resolves and what it prints, and exits non-zero if any case fails. A change to the hook runs it under `/bin/bash` and adds a case for what it changes. The `Hook` check (`.github/workflows/hooks.yml`) runs it on macOS and Linux for a PR that touches either.
- `tests/scope/run.sh` runs `scope.sh` against scratch repos with a local bare origin: what it prints, the base it resolves or refuses, and that a hostile checkout or argument can't make it run code, write, fetch or forge a line. It also checks that every reviewer core calls it and none fetches, and that every core with `Bash` among its tools says to run one command per Bash call. A change to `scope.sh` runs it under `/bin/bash` and adds a case for what it changes. The `Scope script` check (`.github/workflows/scope.yml`) runs it on macOS and Linux for a PR that touches the script, the agents or the tests.
- `tests/fixtures/run.sh` runs kit's cores on small synthetic repos with known verdicts (security-reviewer's Decisions for you, release-engineer's NO-GO and GO, code-reviewer's clean diff, copy-reader's claim marks) in headless `claude -p` sessions, three runs each, and scores each run from its stream-json. Under each fixture it prints the cost per passing run and the median of each run's figures (the subagent's and the main session's tokens, turns, tool calls and tool output by tool), and it writes a row per run to `figures.tsv` beside the transcripts, with the kit commit and model, for comparing releases. It costs money, so CI runs only `run.sh --offline`: the fixtures build, the stub `gh` serves their issues, `score.py` passes `score_test.py`, each core still has the words the scorer reads, a paid run's lock on the fixtures directory holds, and a paid run fed a recorded transcript prints its figures and writes `figures.tsv`. A core change that renames an output section updates `score.py` and the words `run.sh` checks for (`core_words`) too. A new fixture adds no `.claude/` file other than an agent extension, since the harness trusts the directories it builds. A paid run holds a lock on the fixtures directory (`$KIT_FIXTURES_DIR`, default `~/.cache/kit-fixtures`), so a second paid run there stops before it builds, whichever checkout starts it; wait for the first, since a directory of your own adds new trust entries to `~/.claude.json`. An offline run builds in a scratch directory of its own, so it's safe beside a paid run. The `Fixtures` check (`.github/workflows/fixtures.yml`) runs the offline checks on macOS and Linux for a PR that touches the fixtures, the agents or the scripts.
- `plugins/kit/skills/pdf-check/scripts/selftest.py` writes its own PDFs and checks every `pdfcheck.py` command, exiting non-zero if one fails or no back end is available. It ships with the skill, so sessions can check the script works where they are. A change to `pdfcheck.py` or `pdfkit.swift` runs it, on PDFKit on a Mac and on poppler if you can, and adds a check for what it changes. The `PDF check` check (`.github/workflows/pdf-check.yml`) runs it for a PR that touches the skill: PDFKit on macOS, poppler on Linux.
- `tests/costs/run.sh` builds a scratch repo, a worktree and sample session transcripts (`tests/costs/samples.py`), runs `tools/agent-costs.py` on them, and checks its figures, its do-issue stages, what it lists as not counted, that no transcript text reaches its output (every text field in the samples holds a sentinel), and that it only reads: every run goes through an audit hook that stops it on a write, a process, a socket or a change to the file system, and its imports are pinned. A change to the script adds a case for what it changes. Its price table is a copy of rig's `machine-state.py`'s: update both, with the fetch date, together. The `Agent costs` check (`.github/workflows/costs.yml`) runs it on macOS and Linux for a PR that touches `tools/` or the tests.
- Tests and tools live outside `plugins/kit/`: everything in there ships to every repo that uses kit. The one exception is pdf-check's `selftest.py`, which ships on purpose.

## Adding an agent

A role becomes a kit agent only when it passes both parts of this test. Apply it to a proposal before writing a core, whoever proposes it:

1. **A second repo needs it.** Until one does, it stays an agent in the repo that has it, in that repo's `.claude/agents/`, however general its brief.
2. **It needs a fresh context or an independent second opinion.** If it needs neither, it's a skill, which the main thread loads or a repo names under `kit:do-issue`'s `## Implementing` heading. An implementer such as a frontend engineer fails here: `kit:do-issue` keeps implementation in the main thread.

A role that passes is still written as a general brief, with each repo's specifics in its extension.

## Writing cores

- Write for whoever is driving: "the person you're working for", never "John". Jen and other collaborators run these agents.
- Nothing about one repo goes in a core. It goes in that repo's extension.
- Every agent core keeps the fallback line: "If no extension appears in your context but `.claude/kit/agents/<name>.md` exists, read it first."
- Every skill includes its extension with `` !`cat "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.claude/kit/skills/<name>.md" 2>/dev/null || true` ``: the same root the hook uses, the git top level of the session's working directory. Keep the `|| true`, or a repo without one breaks the skill, and keep the path inside the working directory, or Claude Code refuses the whole skill.
- A core names a plugin script as `${CLAUDE_PLUGIN_ROOT}/…`, which Claude Code expands in an agent's body. A command a core tells an agent to run has no `$(…)` and no `$VAR`: the permission check refuses both. Running a plugin script asks for approval in default permission mode, so keep it to one call per agent (#102).
- Every core with `Bash` among its tools carries the "One command per Bash call" line: the permission check judges each part of a chained command on its own, so a part the session doesn't allow gets the whole call refused or stopped for approval (#174).
- Naming other agents and skills:
  - A skill is always `` `kit:<name>` ``, backticked. Where the reader types it (the README's skills table, the CHANGELOG entry that adds a skill), `` `/kit:<name>` ``.
  - An agent the core starts or loads is `` `kit:<name>` ``, backticked: "plan it with `kit:product-manager`". The hook loads a repo's extension only for an agent started by that name.
  - A reviewer, wherever it's listed, stays bare without backticks: `kit:review`'s step 3 picks kit's copy or the repo's own until it migrates. So does an agent named as a role or lane: "Not for reviewing code (code-reviewer)", "route it to security-reviewer".
  - Never backtick a bare name: backticks mark an exact name to invoke. Literal strings (hook section headers, frontmatter `skills:`, file paths) stay as they are.
- Frontmatter: `name`, `description` (when to use it and when not to), `tools` (always including `Skill`). Reviewers leave out `Agent` and editing tools. No `model` or `effort` unless a comparison shows the agent holds up on that model at that effort (#70); the agent then runs at that model's default effort unless `effort` says otherwise, and the README roster's Model column records it. No `hooks`, `mcpServers` or `permissionMode`; plugin agents ignore them.

## Roadmap

The roadmap is GitHub issues, managed with the `kit:roadmap` skill. Each kind of decision lives in exactly one place:
- **Labels** say what kind of work: `bug`/`enhancement` plus areas `agents`, `skills`, `hooks`, `docs`, `accessibility` for a barrier to people with disabilities, and a bug's severity (`severity: breaks`/`wrong`/`minor`): how bad, never when. Never priority.
- **Milestones** are goals worked through in order: kit proven → First-wave agents → Second wave. No milestone means backlog.
- **Owner:** John, who sets Priority and milestones and approves new issues.
- **Standing priorities:** never break a repo that already uses kit; umami and tapestry come first.
- **The "kit Roadmap" Project** (https://github.com/users/jbrecht/projects/4) holds **Priority** (Now/Next/Later) and **Status** (Todo/In Progress/Done). Card order within a column is the sequence.
- **Blocked-by links** record real dependencies, including ones to rig and the consuming repos. Big issues split into sub-issues.
- **Why** a decision was made goes in the issue, as a "Decision (John, date)" line or a comment.

New work becomes an issue first (labels, milestone, Status Todo); John sets Priority.
Starting work on an issue: claim it (`roadmap.sh claim N` sets Status to In Progress), and put `Fixes #N` in the PR (`Part of #N` while a criterion is deferred or can only be checked after merge or release; `kit:do-issue` step 7 has the rule).
Change Priority or milestones only with John's approval.

A kit issue filed in rig (label `kit`) moves here with `gh issue transfer`. A transfer keeps blocked-by links and sub-issues, but not a milestone kit lacks, and bare `#N` references in the body then point at kit's issues: repoint them. It leaves the old card behind on rig's board, still showing its Priority and Status, and doesn't add the issue to kit's board: add it here and delete the old card, as `kit:roadmap`'s "Move an issue to another repo" says.
