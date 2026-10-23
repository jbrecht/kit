# Template: a product-manager extension

kit ships the `kit:product-manager` agent, which preloads this skill, so the scheme, the
helper script and the grooming process (`references/grooming.md`) come from here and stay in
step across repos. A repo doesn't copy the agent. It adds only what's specific to its product,
in `.claude/kit/agents/product-manager.md`, under these headings. Fill in the `<…>` parts and
leave out any heading with nothing to say.

```markdown
## Repo context
<Product>: <one sentence on what it is and who it's for>.
Key user journeys: <3–5 journeys, e.g. "importing a document", "sharing a board">.

## Files to read
- <the sources of truth to verify issues against, e.g. a schema, a design doc, a CHANGELOG>

## What to check
- Settled decisions (don't re-propose): <list, or "see Decision lines in the issues">.
- Where new issues come from: <e.g. a beta survey, a tester channel, a design doc>.
```

Standing priorities don't go here. The repo's `CLAUDE.md` Roadmap section owns them, and
the agent reads them there.
