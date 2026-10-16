---
name: probe
description: Checks that a kit skill can include the repo's skill extension from .claude/kit/skills/probe.md. Use only when checking kit's setup in a repo; not for any real task.
---

# kit probe skill

This skill loaded. kit skills include the repo's extension from `.claude/kit/skills/<name>.md`; this one's appears between the markers below, or nothing does if the repo has none.

--- start of repo extension ---
!`cat "${CLAUDE_PROJECT_DIR}/.claude/kit/skills/probe.md" 2>/dev/null || true`
--- end of repo extension ---

Report to the person you're working for, quoting exactly:
1. Whether text appears between the markers above, and its first line if so.
2. Whether `.claude/kit/skills/probe.md` exists in the repo. If it does and nothing appeared above, the include failed: say so.
