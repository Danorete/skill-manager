# Skill Manager — Design

Date: 2026-12-06
Status: Draft, awaiting approval

## Intent and the why

The user (a Mac user of Claude Code who works by asking agents rather than
memorizing commands) has accumulated many Claude Code skills and has three
problems:

1. **Too many to keep track of.** There is no single view of what is installed.
2. **Unknown origin.** For skills downloaded in the past, they don't know where
   they came from.
3. **Unknown purpose.** They don't remember what some skills do.

They want a **skill manager**: one place to find skills on GitHub, install them
with their origin recorded, see everything they have with a plain description,
and remove old or unused ones.

## Goals

- **Inventory:** list every skill Claude Code can see on the machine, with name,
  one-to-two-sentence description (from the skill's own `SKILL.md`
  frontmatter), origin, install date, and last-used date where knowable.
- **Origin tracking:** every skill installed through the manager has its source
  (GitHub `owner/repo`, path within the repo, commit SHA) and install date
  recorded at install time. Never again a mystery skill.
- **Origin recovery:** for skills already present with no record, make a
  best-effort attempt to identify where they came from; flag the rest as
  `unknown`.
- **Find:** search GitHub for skills by topic and show what each does *before*
  installing.
- **Install:** copy a skill from GitHub into the user's skills folder and
  record it.
- **Remove / clean up:** remove skills on request, and suggest candidates that
  are stale (not used recently, or never used since install).
- **Conversational use:** the main way in is talking to Claude Code
  ("what skills do I have?", "find me a skill for SQL practice", "where did
  this one come from?", "remove ones I haven't used in 3 months").

## Non-goals

- Managing plugins. Plugin skills are **listed** (so the inventory is complete)
  but never modified or deleted; the user is told to disable the plugin instead.
- A web dashboard or GUI.
- Windows or Linux support (Mac is the target; nothing should be gratuitously
  Mac-only, but it isn't tested elsewhere).
- Auto-updating installed skills (could be a later addition).
- Publishing skills.

## Anti-goals (failure even if it "works")

- Deleting anything without the user seeing exactly what will be removed and
  confirming.
- Installing a skill without first showing what it contains — skills can ship
  scripts that Claude will run, so the user must see the file list (scripts
  called out) and description first.
- Silently touching plugin-managed skills or project skills the user didn't
  point at.
- Losing the record of origins (registry corruption on a partial write).
- Requiring the user to remember commands to get value from it.

## Constraints

- Runs on the user's Mac, where their real `~/.claude/skills/` lives. (It is
  built in a cloud session and pushed to GitHub; the user clones it.)
- Python 3 standard library only, so it runs with the `python3` that ships with
  macOS Command Line Tools (target Python 3.9+), no `pip install`.
- GitHub access goes through the `gh` CLI (`brew install gh`, `gh auth login`).
  GitHub's code-search API requires authentication, and `gh` handles that
  without the user handling tokens. Install from a known `owner/repo` should
  still work without `gh` via a plain `git clone` of a public repo.
- Skill locations Claude Code reads:
  - personal: `~/.claude/skills/<name>/SKILL.md`
  - project: `<project>/.claude/skills/<name>/SKILL.md`
  - plugin: inside `~/.claude/plugins/...` (read-only for us)

## Approaches considered

| Approach | Trade-off |
|---|---|
| **A. A "skill-manager" skill + Python script behind it** *(chosen)* | User just talks to Claude Code; the script does the work and can also be run directly. Needs Claude Code open for the easy path. |
| B. Standalone command-line tool only | Fast, works without Claude, but the user would have to remember commands or ask an agent anyway. A is B plus the conversation. |
| C. Local web dashboard | Most visual, but much more to build and maintain, and needs a server running. Too heavy for an occasional check. |

**Chosen: A**, by the user. It matches how they work, and the script is usable
on its own as a bonus.

## Design

### Repo layout

```
skill-manager/
  README.md                  # setup on a Mac, in plain steps
  skillm.py                  # the script (single file, stdlib only) — entry point
  skill/
    skill-manager/
      SKILL.md               # the skill Claude Code loads; tells Claude how to use skillm.py
  uninstall.sh               # removes the link, PATH entry, and hooks it added
  install.sh                 # adds usage hooks; links skill/skill-manager into ~/.claude/skills/ and puts skillm on PATH
  tests/                     # unit tests (stdlib unittest)
  docs/superpowers/specs/    # this document
```

`skillm.py` may be split into a small package if it grows; single file is the
starting point.

### The registry (the record of origins)

- Location: `~/.claude/skill-manager/registry.csv` (outside the repo, so it
  survives re-cloning; outside `skills/` so Claude doesn't mistake it for a
  skill).
- CSV, chosen so the user can open it in Excel or load it in pandas.
- One row per skill the manager knows about. Columns:
  `name, scope, path, description, source_type, source_repo, source_path,
  source_commit, installed_at, last_used_at, notes`
  - `scope`: `personal` | `project` | `plugin`
  - `source_type`: `github` | `plugin:<plugin-name>` | `guessed` | `unknown`
  - dates are ISO 8601.
- Writes are atomic: write to a temp file, then rename. A backup copy of the
  previous registry is kept (`registry.csv.bak`).
- The registry is the source of truth for **origin**; the filesystem is the
  source of truth for **what exists**. `scan` reconciles them (new folders get
  rows, rows whose folders vanished are marked removed, not silently dropped).

### Commands (`skillm <command>`)

Every command prints human-readable output by default and supports `--json`
so the skill can have Claude parse it reliably.

- **`scan`** — walk personal skills, plugin skills, and project skills; read
  each `SKILL.md` frontmatter (`name`, `description`); reconcile with the
  registry. First run populates the registry from what's already there.
  Project folders are discovered automatically from the projects Claude Code
  has opened (decoded from `~/.claude/projects/`), plus any `--project <dir>`.
  Discovery is **read-only listing**; changing a project skill only happens
  when the user names it. Reconciliation only marks a row removed if its
  folder's parent directory was actually scanned in this run and the folder is
  gone (a project that no longer exists or wasn't reachable leaves its rows
  untouched). Rows record `last_seen_at`.
- **`list`** — table of skills: name, scope, origin, installed, last used,
  short description. Filters: `--scope`, `--unknown`, `--stale <days>`.
- **`info <name>`** — everything known about one skill, plus its file list
  (scripts highlighted) and full description.
- **`search <topic>`** — search GitHub for `SKILL.md` files matching the topic
  (via `gh search code` / `gh api`), and show for each hit: repo, skill name,
  description (fetched from its frontmatter), stars, last updated. Results are
  shown, never auto-installed.
- **`preview <owner/repo>[/path]`** — fetch a skill without installing; show
  description, file list, and any scripts' names and first lines.
- **`install <owner/repo>[/path] [--project <dir>]`** — requires a
  confirmation code from a prior `preview` (see "Confirmation" below), then copy the skill folder into the target skills
  directory and record source repo, path, commit SHA, and date. Refuses to
  overwrite an existing skill of the same name unless `--replace`. If a repo
  contains several skills, list them and require choosing.
- **`remove <name>...`** — without `--confirm`, only shows what would be
  deleted and prints a confirmation code; with `--confirm <code>`, moves the folder to `~/.claude/skill-manager/trash/<date>/` (recoverable)
  rather than hard-deleting; mark the registry row removed. Refuses plugin
  skills with a message explaining how to disable the plugin.
- **`stale [--days N]`** — suggest cleanup candidates: never used since
  install, or not used in N days (default 90). Suggestion only.
- **`whence <name>`** — run origin recovery for one (or `--all` unknown)
  skill(s); see below.
- **`confirm-origin <name> <owner/repo>[/path]`** — the user confirms a
  `guessed` origin, turning it into `github`.
- **`report`** — export the registry to a CSV/Markdown summary the user can
  read or open in Excel.

### Confirmation (enforced by the script, not just the skill)

Claude runs commands non-interactively, so interactive y/n prompts can't be
relied on, and the anti-goals must not rest only on Claude following
`SKILL.md`. So destructive/installing actions are two-step:

1. `preview` / `remove` (without `--confirm`) prints exactly what will happen
   and a short code derived from a hash of that exact content (repo + commit +
   file list, or the set of folders to delete).
2. `install --confirm <code>` / `remove --confirm <code>` recomputes the hash
   and refuses if it differs (the content changed, or no preview was shown).

The skill tells Claude to show the preview to the user and only pass the code
after the user says yes. When the user runs the script by hand in a terminal,
an interactive y/n prompt is offered instead (detected via a TTY).

### Last-used detection

**Primary: a usage-logging hook (decided by the user).** `install.sh` adds
Claude Code hooks to `~/.claude/settings.json` that call
`skillm log-usage`, which appends one line (timestamp, skill name, project
dir) to `~/.claude/skill-manager/usage.log`. This log never expires, so
staleness becomes reliable over time.

- A `PostToolUse` hook with matcher `Skill` catches Claude invoking a skill
  (skill name from the hook's JSON input on stdin).
- A `UserPromptSubmit` hook catches the user typing `/<skill-name>`; it logs
  only if the name matches a known skill, and never blocks or alters the prompt.
- `log-usage` must be fast, never print to stdout, and always exit 0 — a
  logging failure must never disrupt a Claude Code session.
- `install.sh` backs up `settings.json` (`settings.json.skillm-bak-<date>`)
  before editing, merges into existing `hooks` without disturbing other
  entries, and is idempotent. `uninstall.sh` removes exactly the entries it
  added (identified by the `skillm log-usage` command string).
- `scan` merges `usage.log` into `last_used_at`.

**Backfill: transcripts.** Claude Code session transcripts live in `~/.claude/projects/**/*.jsonl`. When
Claude invokes a skill, the transcript records a `Skill` tool call with the
skill's name. `scan` parses these (incrementally, remembering how far it got)
to fill `last_used_at`. If a skill was loaded in some way that isn't logged,
it reads as "never used" — `stale` output must say "no recorded use" rather
than claiming it was never used.

### Origin recovery (for existing mystery skills)

In order, stopping at the first confident hit:

1. Folder is a git checkout → use its `origin` remote and HEAD commit.
2. Folder is inside a plugin directory → `plugin:<name>`.
3. Search GitHub code for a `SKILL.md` whose frontmatter `name` matches, then
   compare file contents (hash of `SKILL.md`). Exact match → `github`
   (confident). Name match only → `guessed`, with candidate repos listed in
   `notes` for the user to confirm.
4. Otherwise → `unknown`.

### The skill (`SKILL.md`)

Frontmatter description makes Claude reach for it whenever the user asks about
their skills, finding, installing, removing, or cleaning up skills. The body
tells Claude to:

- run `skillm ... --json` and present results in plain language;
- always run `preview` and show the user the contents before `install`;
- always show exactly what will be removed and get a yes before `remove`;
- never touch plugin skills;
- run `scan` first when the registry may be stale.

### Setup (README, for the user's Mac)

1. Install `gh` (`brew install gh`) and run `gh auth login` (only needed for
   search and origin recovery).
2. Clone the repo; run `./install.sh` (symlinks the skill into
   `~/.claude/skills/skill-manager` and `skillm.py` onto PATH as `skillm`).
3. In Claude Code: "scan my skills and tell me what I have."

## Decided by the user

- It is a skill manager covering: browse, find, install with origin, remove,
  and spot stale skills.
- It covers skills already on the machine, including recovering origins.
- Plugin skills: listed, not deleted.
- Mac; user works through agents rather than memorized commands.
- Approach A.
- Usage-logging hook in Claude Code settings (installer backs up settings;
  uninstall removes it). Transcript history only covers ~30 days by default.

## My calls (user may override)

- Python stdlib only; `gh` CLI for GitHub.
- Registry as CSV at `~/.claude/skill-manager/registry.csv`.
- Removal goes to a trash folder, not a hard delete.
- Default staleness threshold 90 days.
- Transcripts used as a backfill for the first ~30 days of history.
- Project skills discovered automatically, read-only.
- Confirmation codes enforced by the script for install and remove.
- Same-name skills in different scopes are separate rows (keyed by path).
- Repo name `skill-manager`.

## Left to the builder

- Exact output formatting and table widths.
- How `search` ranks results.
- Internal module structure and test layout.
