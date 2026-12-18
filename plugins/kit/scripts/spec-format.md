# The spec and change format

A repo that keeps a living spec writes it in this format, so `spec.py` (beside this file) can lint it, check citations of it, and merge a change into it without anyone rewriting files. The repo's config, `.spec.json` (below), names its folders: the current spec, the changes in flight, and their archive. The examples below use `spec/`, `changes/` and `changes/archive/`.

How a repo moves rules from its target spec through changes into the spec, which kit skill does each step, and how to set up CI, is in `spec-flow.md`, beside this file.

## Spec files

```markdown
# Blocks (BLK)

## Visibility

### BLK-1: A member can block another member.
Blocking takes effect at once and needs no approval from the blocked member.

### BLK-3: A block does not hide attendance.
Both members still see each other in an event's attendee list.
```

- **The title line names the file's prefix**: `# <Title> (<PREFIX>)`, the file's first non-blank line. A prefix is 2 to 6 capital letters or digits, starting with a letter. Each file has one prefix, and no two files share one.
- **Every level-3 heading is a rule**: `### <PREFIX>-<N>: <statement>`. The prefix is the file's own. `N` is a whole number from 1 with no leading zero. The statement is one normative sentence; a one-sentence rule has no body.
- **A rule runs from its heading to the line before the next heading of level 1, 2 or 3**, the next generated block, or the end of the file. Lines inside a fenced code block are never headings. A rule's body may hold paragraphs, lists, code and `####` headings.
- **Every `.md` file in the spec folder is a spec file.** Nothing sits outside a rule but the title, `##` section headings, blank lines and generated blocks. A sentence outside a rule is behavior with no ID, so lint refuses it. A symlink in the spec or archive folders, or directly in the changes folder, whatever its name, is refused too: `spec.py` never reads or writes through one.
- **Every sentence is normative and in the present tense.** Lint refuses a spec that contains, in any case: `previously`, `formerly`, `used to`, `no longer`, `for now`, `for the time being`, `at the moment`, `TBD`, `TODO`, `we decided`. Lint checks each line on its own, so a phrase split across two lines gets past it. A repo may add phrases.
- **IDs are never reused.** An ID that any archived change added or removed stays taken, even once its rule is gone. A test that still cites a removed rule then fails `spec.py refs` instead of quietly pointing at a new rule.
- **Open questions live in one file**, the one `.spec.json`'s `open_questions` names (`open-questions.md` by default), in the same shape with the prefix `OQ`: `### OQ-4: Does a block hide a member's comments?`. It's exempt from the banned phrases. Nothing else in the spec says a point is undecided.

### Generated blocks

Facts the code already states, such as the database schema, are generated into the spec between two markers:

```markdown
<!-- spec-generated: npm run spec:schema -->
…generated text…
<!-- /spec-generated -->
```

The opening marker names the command that writes the block. Lint skips what's between the markers, and a change can't add, modify or remove anything in it. The repo's CI runs the command and fails when the block changes. `spec.py gate` doesn't check what's between the markers, only the markers themselves, so that job is what guards a block's contents.

### Citing a rule

A test or a PR cites a rule by its bare ID: `BLK-3`. `spec.py refs` counts as a citation only an ID whose prefix some spec file declares, so `UTF-8` or `SHA-256` in a test is never read as one.

## Change files

One change per issue, in `changes/<issue>-<slug>.md`, such as `changes/42-hosts-see-blocks.md`:

```markdown
# Hosts see who's blocked at their events

Issue: #42

<summary: what changes and why, in a few sentences. Not merged into the spec.>

## Added
### <PREFIX>-<N>: <statement>
<!-- spec-after: <ID> -->           optional: where it goes; else the end of its file
<body>

## Modified
### <ID>: <the rule's whole new statement>
<!-- spec-base: <hash> -->
<the rule's whole new body>

## Removed
### <ID>
<!-- spec-base: <hash> -->
Reason: <one line: why the rule goes>

## Restructure
- <file>: retitle `<Title> (<PREFIX>)` to `<New title> (<PREFIX>)`
- <file>: add section `<name>` at the start | at the end | after <ID> | after section `<name>`
- <file>: rename section `<name>` to `<new name>`
- <ID>: move after <ID> | to the start of section `<name>` | to the end of section `<name>`
- <file>: move to <new path>
- <file>: delete
```

- **`Issue:`** is required, on its own line straight after the title: `#N`, or a full issue URL for an issue in another repo.
- **Each section is optional, but a change has at least one rule or one restructure line.** A rule ID appears in only one section of a change. Rule text in Added and Modified follows the same rules as the spec, banned phrases included. The summary and `Reason:` lines don't: they explain the change and are never merged.
- **Added** rules carry their new ID. The prefix picks the file. With `<!-- spec-after: BLK-3 -->` the rule goes straight after that rule, which must be in the same file, not removed by this change, and either in the spec or added above it in this change; without it, at the end of the file. Rules that name the same `spec-after` keep the change's order. Pick an ID never used: the next free one the target doesn't reserve for another rule, or, in a slice of the target, the ID the target gave this rule (`spec-flow.md` › *Three layers*, "A target's rule IDs"). If another change takes it first, the merge refuses and names the next free one, which may be one the target reserves: `spec.py` doesn't read the target (`kit:spec-merge` step 3 skips those).
- **Modified** rules are written out whole, heading and body, as they will read once merged. The ID can't change. A change to the statement alone is still the whole rule.
- **Removed** rules give the ID and a one-line `Reason:`. The reason stays in the archived change; a reason worth keeping longer goes in a decision record.
- **`spec-base`** is a short hash of the rule as it stood when the change was written. `spec.py stamp <change>` writes it on every Modified and Removed rule. The merge checks it, so a change can't silently overwrite a rule that another merged change has changed since. Run `stamp` again only after reconciling the two.
- **A new spec file** comes from a `## New files` section, before `## Added`, with one line per file: `- visibility.md: Visibility (VIS)`. The name is a path inside the spec folder with no empty, `.` or `..` folder. The merge creates each file with its title line before adding the rules.
- **Restructure** lines reorganize the spec's files without changing a rule's text, one edit a line, in the forms above:
  - **What a line names.** A file by its path in the spec folder, under the same rules as a new file's name, and after a `move to` line by its new path; a rule by its ID, whose prefix picks its file. A title or a section's name goes in backticks, exactly as its heading reads after the `#` or `##`; a title includes its `(<PREFIX>)`.
  - **A name in a line** has no backtick, `<`, `>` or `&`; no control, format, private-use or invisible character, or line or paragraph separator; no space at either end; no run of `#` at its end; and is in Unicode's composed form (NFC). A new name is a label, not a statement: at most 60 characters and not ending in `.`, `!`, `?` or `;` (for a title, both count only the part before its prefix), and a section's doesn't start with a rule ID. Behavior goes in a rule. Banned phrases apply to a new name, except in the open questions file.
  - **The lines run last**, after New files, Removed, Modified and Added, from top to bottom, and each sees the file as the lines above it left it. So a rule can be Modified and moved (it moves with its new text), and an Added rule can be moved into a section the change adds. A rule can't be both Removed and moved.
  - **Where things go.** `after <ID>`: straight after that rule. `to the start of section`: straight after its heading. `to the end of section` and `after section`: before the next `##` heading, or at the end of the file, so a generated block that ends the section stays in it. `at the start`: straight after the title. `at the end`: the end of the file. A `##` heading takes every rule below it up to the next one, so adding a section after a rule splits that rule's section.
  - **A title keeps its prefix**, and a rule moves only within its file: a rule changes prefix only as a removal plus an addition with a new ID.
  - **Moving and deleting a file.** `move to` moves a file, its title, prefix and rules with it, to a new path in the spec folder. The new path follows the rules for a new file's name; it isn't a path any file or folder has, a New files name or another line's new path, ignoring case and Unicode form; each folder on it that exists is spelled as on disk; and a folder it shares with another new path in the change is spelled the same in both. The merge creates the folders it needs. `delete` deletes a file that, once Removed, Added and the lines above it have run, holds only its title and `##` headings: remove its rules under `## Removed` in the same change or an earlier one. A file moves or is deleted once in a change, so a swap, a chain of moves or a change of case alone takes two changes. Neither works on the open questions file, on a file this change creates (give it the name you want under New files), or on a file with a `spec-generated` marker, even one in a code block. The merge removes each folder a move or a delete leaves empty. A deleted file's rule IDs are never used again, and its prefix stays taken once one of its rules has been in an archived change.
  - **No `spec-base`.** Each line names what it changes by its current name, so a line that another merged change has made stale (a section renamed, a title changed, a file moved or deleted) names something that's gone, and the merge refuses it. A move writes no rule text, and names its rule by ID, which never goes stale: a move written before another merged change moved the same rule moves it again, from wherever it now is, and so do Modified and Removed rules whose file another change moved.
- `spec.py diff <change>` prints each Modified and Removed rule's current text beside the change, for review, each file the change moves or deletes, and the outline (title, `##` headings and rule IDs) of each file it restructures, now and after.

## Merging

`spec.py merge <change>` in the PR that ships the code:
1. Reads every spec file and every archived change, and checks the whole change against them before it writes anything: each Modified and Removed rule exists and its `spec-base` matches, each Modified rule changes its rule, the change as a whole changes the spec, each Added ID is unused and never used, each `spec-after` rule exists, no rule touches a generated block, and the result passes lint (a deleted file's prefix still counts, so a citation of one of its rules fails). A new file's name isn't a path any file or folder has, ignoring case and Unicode form, each folder on it that exists is spelled as on disk, and the change's new paths, New files names and moves' alike, spell each folder they share the same way. For each restructure line: the file, section, rule or title it names is there as the lines above left it; a section name matches exactly one `##` heading in its file (a name the file repeats, ignoring case and Unicode form, can't be told apart, so it's refused); a new or renamed section's name isn't one the file already has, ignoring case and Unicode form; nothing goes after a rule this change removes; a rule an Added rule names in `spec-after` doesn't move unless that Added rule moves too; a file it moves or deletes has no `spec-generated` marker; a move's new path passes the checks a new file's name does, and leads to no file where a folder goes; and a file it deletes has nothing left but its title and `##` headings. Only headings outside code blocks and generated blocks are sections.
2. If any check fails, it writes nothing and exits 1. When the change or the spec doesn't lint, it lists those problems and stops there; otherwise it lists every conflict, not only the first.
3. Otherwise it applies the change in one order: new files, removals, modifications, additions, then the restructure lines in order, with one blank line either side of whatever a line adds or moves, and one where a moved rule was. Then it writes, leaving the other files byte for byte (a file it writes has LF line endings, and a moved file keeps its permissions):
   1. It writes each file it changes in place to a temp file beside it, and creates each new file and each moved file at its new path, never over a file that appeared there since the checks. If any of that fails, it removes what it made and writes nothing.
   2. It renames the temp files into place, deletes each file a line moved or deleted from its old path, and removes the folders that leaves empty. A failure here, after the new files are in place, stops it with a list of what it did.
   3. It moves the change to `changes/archive/<YYYY-MM-DD>-<issue>-<slug>.md`, dated in UTC.

`spec.py merge --check <change>` runs the same checks, lists each file it would write, move or delete, and writes nothing.

What a refusal looks like:

```
changes/42-hosts-see-blocks.md: nothing merged
  BLK-5 (Removed): BLK-5, which was removed by changes/archive/2026-11-30-37-profile-privacy.md.
  BLK-3 (Modified): BLK-3 changed after this change was stamped (base bd0e90e7, now 5a6f5b8d). Reconcile, then run spec.py stamp.
  BLK-1 (Added): BLK-1 is in use (spec/blocks.md:5). The next free ID is BLK-6.
```

## A worked example

Issue #42 adds a rule, modifies one and removes one. Before, `spec/blocks.md`:

```markdown
# Blocks (BLK)

## Visibility

### BLK-1: A member can block another member.
Blocking takes effect at once and needs no approval from the blocked member.

### BLK-2: A blocked member doesn't see the blocker's profile.

### BLK-3: A block does not hide attendance.
Both members still see each other in an event's attendee list.
```

The change, `changes/42-hosts-see-blocks.md`:

```markdown
# Hosts see who's blocked at their events

Issue: #42

Hosts need to seat members who've blocked each other apart, so the host's attendee list marks those pairs. Profiles stop being hidden: a block now covers messages only.

## Added
### BLK-4: A host sees which attendees of their event have blocked each other.
<!-- spec-after: BLK-3 -->
The attendee list marks each such pair. Neither member sees the mark.

## Modified
### BLK-3: A block does not hide attendance from either member.
<!-- spec-base: bd0e90e7 -->
Both members still see each other in an event's attendee list. Only the host sees the mark BLK-4 describes.

## Removed
### BLK-2
<!-- spec-base: 060b345d -->
Reason: a block covers messages only, so profiles stay visible.
```

After `spec.py merge changes/42-hosts-see-blocks.md`, `spec/blocks.md`:

```markdown
# Blocks (BLK)

## Visibility

### BLK-1: A member can block another member.
Blocking takes effect at once and needs no approval from the blocked member.

### BLK-3: A block does not hide attendance from either member.
Both members still see each other in an event's attendee list. Only the host sees the mark BLK-4 describes.

### BLK-4: A host sees which attendees of their event have blocked each other.
The attendee list marks each such pair. Neither member sees the mark.
```

The change is now `changes/archive/2026-12-07-42-hosts-see-blocks.md`. BLK-2 is never used again.

Issue #43 then reorganizes the file and changes no rule. The change, `changes/43-hosts-get-a-section.md`:

```markdown
# Hosts get a section of their own

Issue: #43

The blocks file covers more than who sees what, so it gets a broader title, its one section is named for the members it's about, and the rule about hosts moves to a section for hosts. No rule changes.

## Restructure
- blocks.md: retitle `Blocks (BLK)` to `Blocking (BLK)`
- blocks.md: rename section `Visibility` to `Members`
- blocks.md: add section `Hosts` at the end
- BLK-4: move to the end of section `Hosts`
```

After `spec.py merge changes/43-hosts-get-a-section.md`, `spec/blocks.md`:

```markdown
# Blocking (BLK)

## Members

### BLK-1: A member can block another member.
Blocking takes effect at once and needs no approval from the blocked member.

### BLK-3: A block does not hide attendance from either member.
Both members still see each other in an event's attendee list. Only the host sees the mark BLK-4 describes.

## Hosts

### BLK-4: A host sees which attendees of their event have blocked each other.
The attendee list marks each such pair. Neither member sees the mark.
```

A change with only restructure lines describes no behavior, so on its own it doesn't stand for a behavior change in the same PR (`gate`, below).

Issue #44 then moves the file to match its title and deletes another. Before, `spec/guests.md`:

```markdown
# Guests (GST)

## Invitations

### GST-1: A member can bring one guest to an event.
```

The change, `changes/44-files-follow-their-titles.md`:

```markdown
# The spec's files follow their titles

Issue: #44

Since #43 the blocks file is titled Blocking, so it moves to blocking.md. Members can't bring guests to events any more, so the rule about guests goes, and with it the guests file.

## Removed
### GST-1
<!-- spec-base: 1ed09af6 -->
Reason: members can't bring guests to events.

## Restructure
- blocks.md: move to blocking.md
- guests.md: delete
```

After `spec.py merge changes/44-files-follow-their-titles.md`, `spec/blocking.md` is `spec/blocks.md` as #43 left it, byte for byte, and `spec/guests.md` is gone. GST-1 is never used again, and no new file can take the prefix GST, since an archived change names one of its rules.

## The script

`spec.py` runs with `python3 -I`, on Python 3.9 or later, with nothing outside the standard library. Keep the config at the repo's top and run `spec.py` from there, or pass `--config <file>`. Every path in the config is relative to the config file and must stay inside its folder, and none of `spec`, `changes` or `archive` may be that folder itself.

```json
{
  "spec": "docs/spec",
  "changes": "docs/changes",
  "archive": "docs/changes/archive",
  "open_questions": "open-questions.md",
  "banned": ["going forward"],
  "label": "no-spec-impact",
  "not_behavior": ["**/*.md", "docs/**"],
  "cite": ["tests/**", "src/**/*.test.ts"]
}
```

`spec` and `changes` are required. The rest show their defaults, except `banned` (phrases added to the list above; default none) and `cite` (the files `refs` scans; default none). In a glob, `*` and `?` stay within a folder and `**` crosses folders. `refs` reads regular files only, up to 5 MB each, and fails on a path you name, or a PR body, that it can't read. `archive` defaults to `<changes>/archive`, and `open_questions` is a file name inside `spec`.

```
spec.py lint                     every spec file, and the format of every change in flight
spec.py refs [--pending] [--pr-body FILE] [PATH...]
                                 citations, in the cite files or the paths given, of rule IDs that don't
                                 exist; --pending also accepts IDs a change in flight adds
spec.py stamp CHANGE             writes spec-base on each Modified and Removed rule
spec.py diff CHANGE              each rule the change touches, and the outline of each file it restructures,
                                 as it is now and as it will be
spec.py merge [--check] [--date YYYY-MM-DD] CHANGE
spec.py gate (--base REF [--new-config] | --files FILE) [--labels CSV] [--pr-body FILE]
```

- **`lint`** checks only the format of a change in flight, never whether it still merges: when one change merges, another's `spec-base` can go stale, and that mustn't fail every other PR. `merge --check` answers that for one change.
- **`gate`** reads the files a PR changes (from `git diff` between HEAD and its merge base with `<REF>`, or a file listing them). It passes when none is behavior (everything outside the spec folder, other than a `.md` file in the changes or archive folder, that `not_behavior` doesn't match), when the PR merged a change into the spec, or when the PR carries the `label` and its description has a line `No spec impact: <reason>`. A change file alone doesn't pass it: the spec changes in the PR that ships the code. With `--base`, the gate takes its config from the base and reads its folders as plain paths, never through links, so a PR can't loosen the gate through the config (the workflow that runs the gate is the repo's to guard: `spec-flow.md` › CI): it needs the config at the repo's top and refuses one that is a link, and a change to the config file, or any link, submodule or path with a `.` or `..` part that the PR adds or changes, always counts as behavior. It stops when the base has moved the spec or archive folder since the merge base, or the two have more than one merge base: merge the base in first.
  - **The spec changes only through merges.** With `--base`, whatever the diff holds, behavior or not, the gate reads the merge base's spec and archive and HEAD's spec from git, never from the checkout, and fails, naming each file, unless:
    - the archive only gained `.md` files: an archived change the merge base has is never edited, deleted or moved. The replay ignores its other files, which count as behavior, as they do in the changes folder;
    - merging the archived changes the PR adds into the merge base's spec, with every check `merge` makes, gives HEAD's spec `.md` files exactly. The changes go in name order: date, then issue number. When that order doesn't match and the PR adds two to five, the gate tries every order, since any order that matches is one `merge` could have run. What's between a generated block's markers doesn't count; the markers do;
    - nothing else was added to, changed in or deleted from the spec folder (a file the replay moves or deletes is gone from HEAD's spec), the merged changes changed the spec, and HEAD's spec lints clean;
    - no path the PR changes is named like the spec or archive folder but for case or Unicode form, and no name the PR adds or changes there differs from another there only that way, since a Mac's disk would fold those names into the spec; each `.md` file there is a regular file under 5 MB with a UTF-8 name and text, and the PR adds at most 100 archived changes.

    It names each spec file whose generated blocks' contents changed, which only the repo's regenerate job checks.

    Here, "the PR merged a change" means it added an archived change holding at least one Added, Modified or Removed rule, and the replay matched; a change with only restructure lines, or a spec edit inside a generated block alone, doesn't count. An edit `merge` can't make fails, label or not (`spec-flow.md` › CI says what to do). When the base has no config, the gate stops unless you pass `--new-config`, for the PR that adds the spec; that PR's spec isn't replayed, and the next PR's is. With `--files`, it trusts the checkout's config and can't replay, so any `.md` change in the spec folder passes a behavior change; CI uses `--base`.
- **Exit status:** 0 pass, 1 a check failed or a merge was refused, 2 a usage or config error.
