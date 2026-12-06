#!/usr/bin/env bash
# Remove skill-manager's skill link, `skillm` command and usage hooks.
# Keeps your registry, usage log and trash in ~/.claude/skill-manager/.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_HOME="${CLAUDE_HOME:-$HOME/.claude}"
SKILL_LINK="$CLAUDE_HOME/skills/skill-manager"
BIN_LINK="$HOME/.local/bin/skillm"

python3 "$REPO/skillm.py" hooks uninstall
[ -L "$SKILL_LINK" ] && rm "$SKILL_LINK"
[ -L "$BIN_LINK" ] && rm "$BIN_LINK"

echo "skill-manager uninstalled. Your records are still in $CLAUDE_HOME/skill-manager/."
