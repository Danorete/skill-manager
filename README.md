# skill-manager

A skill manager for Claude Code. It answers three questions about your skills:

- **What do I have?** One list of every skill: your own, project skills, and plugin skills.
- **What does this one do?** A plain description for each skill.
- **Where did it come from?** The GitHub repo, the plugin, or "unknown", plus when it arrived and when you last used it.

It also helps you **find** new skills on GitHub, **install** them with their source
recorded, and **clean up** ones you no longer use.

You mostly use it by talking to Claude Code. A command-line tool, `skillm`, does
the real work behind the scenes, and you can also run it yourself.

## Setup (Mac)

1. Install GitHub's command-line tool and sign in. This is only needed for
   searching GitHub and working out where old skills came from:

   ```bash
   brew install gh
   ```

   ```bash
   gh auth login
   ```

2. Download this repo and run the installer:

   ```bash
   git clone https://github.com/Danorete/skill-manager.git ~/skill-manager
   ```

   ```bash
   cd ~/skill-manager && ./install.sh
   ```

   The installer:
   - links the skill into `~/.claude/skills/skill-manager`
   - puts the `skillm` command in `~/.local/bin`
   - adds a small usage logger to your Claude Code settings (your old settings
     are backed up first, as `~/.claude/settings.json.skillm-bak-<date>`)
   - scans the skills you already have

   If it says `~/.local/bin` is not on your PATH, run the line it prints.

3. Restart Claude Code.

You need Python 3.9 or newer. Macs have it once the developer tools are
installed (`xcode-select --install`). There's nothing else to install.

## Things you can ask Claude

- "Scan my skills and tell me what I have."
- "What does the `xlsx` skill do, and where did it come from?"
- "Find me a skill for SQL practice."
- "Install the second one."
- "Which skills haven't I used in 3 months?"
- "Remove `old-skill` and `another-one`."
- "Figure out where my mystery skills came from."
- "Make me a spreadsheet of all my skills."

Claude always shows you what a skill contains, including any scripts, before
installing it, and exactly what will be deleted before removing anything.

## Where your data lives

Everything is in `~/.claude/skill-manager/`:

| File | What it is |
|---|---|
| `registry.csv` | One row per skill: name, description, origin, install date, last used. Opens in Excel or pandas. |
| `usage.log` | One line each time a skill is used (written by the usage logger). |
| `trash/<date>/` | Skills you removed. To restore one, move its folder back into `~/.claude/skills/` and run `skillm scan`. |

## How "last used" works

Claude Code deletes its own chat history after about 30 days, so the manager
keeps its own usage log from the day you install it. On day one it only knows
about the last month or so. "No recorded use" means exactly that, not "never
used". Clean-up suggestions get more reliable over time.

## Using `skillm` directly

```bash
skillm --help
```

Main commands: `scan`, `list`, `info`, `search`, `preview`, `install`, `remove`,
`stale`, `whence`, `confirm-origin`, `report`. Add `--json` to any of them for
machine-readable output.

Installing and removing take two steps: `preview` (or `remove` without
`--confirm`) shows what will happen and prints a short code, and the real
command needs that code. When you run `skillm` yourself in a terminal, it asks
y/N instead.

## Uninstall

```bash
cd ~/skill-manager && ./uninstall.sh
```

This removes the skill link, the `skillm` command and the usage logger. Your
records in `~/.claude/skill-manager/` are kept.

## Development

```bash
python3 -m unittest discover -s tests -v
```

Standard library only. Tests run against temporary folders and local git repos,
so they never touch your real `~/.claude`.
