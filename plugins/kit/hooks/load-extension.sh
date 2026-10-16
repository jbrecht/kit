#!/bin/bash
# SubagentStart hook. When agent kit:<name> starts, prints the repo's
# .claude/kit/agents/<name>.md as additionalContext, which Claude Code adds to
# the agent's context before its first prompt. Prints nothing when the repo
# has no extension for that agent, or jq is missing; every core also tells its
# agent to read the file itself if no extension reached it.

command -v jq >/dev/null || exit 0

input=$(cat)
type=$(jq -r '.agent_type // ""' <<<"$input")
name=${type#kit:}
[[ $type == kit:* && $name =~ ^[a-z0-9-]+$ ]] || exit 0

root=${CLAUDE_PROJECT_DIR:-$(jq -r '.cwd // ""' <<<"$input")}
file="$root/.claude/kit/agents/$name.md"
[ -f "$file" ] || exit 0

jq -n --arg name "$name" --rawfile ext "$file" '{
  hookSpecificOutput: {
    hookEventName: "SubagentStart",
    additionalContext: ("# Repo extension for kit:\($name)\n\nFrom .claude/kit/agents/\($name).md in this repo.\n\n" + $ext)
  }
}'
