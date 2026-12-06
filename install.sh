#!/usr/bin/env bash
# Install skill-manager: link the skill into Claude Code, put `skillm` on PATH,
# add the usage-logging hooks, and do a first scan. Safe to run again.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_HOME="${CLAUDE_HOME:-$HOME/.claude}"
SKILL_LINK="$CLAUDE_HOME/skills/skill-manager"
BIN_DIR="$HOME/.local/bin"
BIN_LINK="$BIN_DIR/skillm"

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 not found. On a Mac, run: xcode-select --install" >&2
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
  echo "skill-manager needs Python 3.9 or newer (found $(python3 --version))." >&2
  exit 1
fi

chmod +x "$REPO/skillm.py"

mkdir -p "$CLAUDE_HOME/skills"
if [ -e "$SKILL_LINK" ] || [ -L "$SKILL_LINK" ]; then
  if [ -L "$SKILL_LINK" ] && [ "$(cd "$SKILL_LINK" 2>/dev/null && pwd -P)" = "$(cd "$REPO/skill/skill-manager" && pwd -P)" ]; then
    :
  else
    echo "Something else is already at $SKILL_LINK (a different skill-manager skill?)." >&2
    echo "Move or remove it, then run install.sh again." >&2
    exit 1
  fi
else
  ln -s "$REPO/skill/skill-manager" "$SKILL_LINK"
fi

mkdir -p "$BIN_DIR"
ln -sfn "$REPO/skillm.py" "$BIN_LINK"

python3 "$REPO/skillm.py" hooks install
python3 "$REPO/skillm.py" scan

echo
echo "skill-manager installed."
echo "  skill:   $SKILL_LINK"
echo "  command: $BIN_LINK"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *)
    echo
    echo "Note: $BIN_DIR is not on your PATH yet. Add it by running:"
    echo "  echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.zshrc && source ~/.zshrc"
    ;;
esac
echo
echo "Restart Claude Code, then ask: \"scan my skills and tell me what I have\"."
