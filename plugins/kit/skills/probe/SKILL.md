---
name: probe
description: Checks that a kit skill can include the repo's skill extension from .claude/kit/skills/probe.md. Use only when checking kit's setup in a repo; not for any real task.
---

# kit probe skill

This skill loaded. kit skills include the repo's extension from `.claude/kit/skills/<name>.md` under the extension root, the git top level of the session's working directory. This one's appears between the markers below. When the repo has none, only Claude Code's note that the command printed nothing appears there.

Extension root: !`git rev-parse --show-toplevel 2>/dev/null || pwd`

--- start of repo extension ---
!`cat "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.claude/kit/skills/probe.md" 2>/dev/null || true`
--- end of repo extension ---

Report to the person you're working for, quoting exactly:
1. The extension root above.
2. Whether extension text appears between the markers above, and its first line if so.
3. Whether `.claude/kit/skills/probe.md` exists under that root. If it does and no extension text appeared above, the include failed: say so.
