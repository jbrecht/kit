#!/bin/bash
# SubagentStart hook. When agent kit:<name> starts, prints the repo's
# .claude/kit/agents/<name>.md as additionalContext, which Claude Code adds to
# the agent's context before its first prompt. Prints nothing when the repo
# has no extension for that agent (except kit:probe, which is told the root it
# was given), or jq is missing; every core also tells its agent to read the
# file itself if no extension reached it.
#
# The repo is the git top level of the agent's cwd, the root the skills'
# includes use too. CLAUDE_PROJECT_DIR stays on the checkout the session
# started in, even after it enters a worktree, so it's only the fallback
# outside git.

command -v jq >/dev/null || exit 0

input=$(cat)
type=$(jq -r '.agent_type // ""' <<<"$input")
name=${type#kit:}
[[ $type == kit:* && $name =~ ^[a-z0-9-]+$ ]] || exit 0

cwd=$(jq -r '.cwd // ""' <<<"$input")
root=
[ -n "$cwd" ] && root=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null)
root=${root:-${CLAUDE_PROJECT_DIR:-$cwd}}
file="$root/.claude/kit/agents/$name.md"

if [ ! -f "$file" ]; then
  # kit:probe reports the root it was given even when the repo has no extension.
  [ "$name" = probe ] || exit 0
  jq -n --arg root "$root" '{
    hookSpecificOutput: {
      hookEventName: "SubagentStart",
      additionalContext: "kit hook: extension root \($root); no .claude/kit/agents/probe.md there."
    }
  }'
  exit 0
fi

jq -n --arg name "$name" --arg root "$root" --rawfile ext "$file" '{
  hookSpecificOutput: {
    hookEventName: "SubagentStart",
    additionalContext: ("# Repo extension for kit:\($name)\n\nFrom .claude/kit/agents/\($name).md in \($root).\n\n" + $ext)
  }
}'
