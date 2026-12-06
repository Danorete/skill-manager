---
name: skill-manager
description: Manage the user's Claude Code skills. Use when they want to list or browse the skills they have, ask what a skill does or where a skill came from, find or search for new skills on GitHub, install a skill, remove a skill, or clean up old and unused skills.
---

# Skill Manager

You manage the user's Claude Code skills with the `skillm` command. It keeps a
record (registry) of every skill: what it does, where it came from, when it was
installed, and when it was last used.

## Ground rules

- Always add `--json` when you run `skillm`, read the JSON, and explain the
  result to the user in plain language. Don't paste raw JSON at them.
- Run `skillm scan` first whenever the registry may be out of date (start of a
  conversation about skills, or after the user added or deleted skills by hand).
- **Installing:** always run `skillm preview <spec> --json` first and show the
  user the skill's name, description, the files it contains, and every script
  (with its first lines). Scripts are code Claude may run later, so point them
  out. Only after you get a yes from the user, run
  `skillm install <spec> --confirm <code> --json` with the code from the
  preview. Never invent or reuse a code from another preview. If installing
  into a project, pass the same `--project <dir>` to both preview and install.
- If the preview has a `replaces` entry, a skill with that name already exists
  there. Tell the user which folder it is and where it came from, and add
  `--replace` only if they agree (the old one goes to the trash). Skills that
  contain links to other files are refused; explain why.
- **Removing:** run `skillm remove <name> --json` first. It removes nothing and
  returns a plan and a code. Show the user exactly which folders will go and get
  a yes before running `skillm remove <name> --confirm <code> --json`.
  Removed skills go to the trash (`~/.claude/skill-manager/trash/`), so they can
  be restored.
- Never remove, edit, or move plugin skills. If the user wants to stop using a
  plugin skill, tell them to turn off the plugin with `/plugin`.
- Never change the user's skill folders yourself with shell commands; go
  through `skillm`.
- If a command fails with exit code 2, there were several matches (several
  skills with the same name, or a repo with several skills). Show the choices
  and ask the user to pick, then rerun with `--path <path>` or the full
  `owner/repo/path` spec.
- Exit code 3 means a confirmation code is missing or out of date: preview or
  plan again, show the user, and ask again.
- If `skillm` says GitHub's `gh` tool is missing or not signed in, tell the user
  to run these two commands in their terminal, then try again:
  `brew install gh` and `gh auth login`.
- If `skillm` itself isn't found, tell the user to rerun `./install.sh` in their
  skill-manager folder, or to add `~/.local/bin` to their PATH.

## Commands

| What the user wants | Command |
|---|---|
| Refresh the registry | `skillm scan --json` (add `--project <dir>` for a project not opened in Claude Code yet) |
| See all skills | `skillm list --json` (filters: `--scope personal\|project\|plugin`, `--unknown`, `--stale <days>`) |
| What does a skill do / where is it from | `skillm info <name> --json` |
| Find skills on GitHub | `skillm search <topic words> --json` |
| See what a GitHub skill contains | `skillm preview <owner/repo[/path]> --json` |
| Install | `skillm install <spec> --confirm <code> --json` (`--project <dir>` to install into one project; `--replace` to swap out a skill with the same name) |
| Remove | `skillm remove <name...> --json`, then `--confirm <code>` |
| What should I clean up | `skillm stale --json` (`--days N`, default 90) |
| Work out where mystery skills came from | `skillm whence <name> --json` or `skillm whence --all --json` (a recorded origin is kept; `--recheck` searches anyway) |
| User confirms a guessed origin | `skillm confirm-origin <name> <owner/repo[/path]> --json` |
| A spreadsheet / summary of everything | `skillm report --out <folder> --json` |

## Reading results

- `source_type`: `github` (recorded or matched exactly), `guessed` (a skill with
  the same name exists on GitHub; candidates are in `notes`, so ask the user
  whether one is right and record it with `confirm-origin`), `unknown`, or
  `plugin:<name>`.
- `last_used_at` empty means **no recorded use**, not "never used". Usage is
  logged from the day skill-manager was installed, plus about 30 days of earlier
  Claude Code history. Say this when suggesting cleanups.
- `stale` only suggests. Let the user choose what to remove.
