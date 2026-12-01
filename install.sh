#!/usr/bin/env bash
# Job Radar — One-Command Installer for macOS & Linux
# Automatically installs into Antigravity, Claude Code, Codex, and/or Cursor.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${1:-auto}"

install_copy() {
  local dest="$1"
  mkdir -p "$(dirname "$dest")"
  rm -rf "$dest"
  mkdir -p "$dest"
  if command -v rsync >/dev/null 2>&1; then
    rsync -a --exclude='.git' --exclude='__pycache__' --exclude='*.pyc' "$SCRIPT_DIR/" "$dest/"
  else
    cp -R "$SCRIPT_DIR"/. "$dest/"
    rm -rf "$dest/.git" "$dest/__pycache__"
  fi
  chmod +x "$dest"/scripts/*.py 2>/dev/null || true
  # Ensure macOS/Linux non-interactive hooks find Homebrew/python.org python3
  if [ -f "$dest/hooks.json" ]; then
    python3 -c "
import json, pathlib
p = pathlib.Path('$dest/hooks.json')
data = json.loads(p.read_text(encoding='utf-8'))
for cfg in data.values():
    for h in cfg.get('SessionStart', []):
        cmd = h.get('command', '')
        if cmd.startswith('python3 '):
            h['command'] = 'PATH=\"/opt/homebrew/bin:/usr/local/bin:\$PATH\" ' + cmd
p.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
" 2>/dev/null || true
  fi
}

install_skills_only() {
  local skills_root="$1"
  local support_dir="$HOME/.job-radar/repo"
  install_copy "$support_dir"
  mkdir -p "$skills_root"
  for skill in job-radar-setup job-radar-scan; do
    rm -rf "$skills_root/$skill"
    cp -R "$support_dir/skills/$skill" "$skills_root/$skill"
  done
  # Keep scripts & templates reachable relative to skills if needed
  ln -sfn "$support_dir/scripts" "$skills_root/scripts" 2>/dev/null || true
  ln -sfn "$support_dir/templates" "$skills_root/templates" 2>/dev/null || true
}

echo ""
echo "=== Job Radar Installer (macOS / Linux) ==="
echo ""

if ! command -v python3 >/dev/null 2>&1; then
  echo "WARNING: python3 was not found in your PATH."
  echo "Please install Python 3.9+ from https://www.python.org/downloads/ before running Job Radar."
  echo ""
fi

INSTALLED_ANY=0

if [ "$TARGET" = "auto" ] || [ "$TARGET" = "all" ] || [ "$TARGET" = "antigravity" ]; then
  if [ "$TARGET" = "antigravity" ] || [ "$TARGET" = "all" ] || [ -d "$HOME/.gemini" ]; then
    install_copy "$HOME/.gemini/config/plugins/job-radar"
    echo "[OK] Installed for Antigravity  -> $HOME/.gemini/config/plugins/job-radar"
    INSTALLED_ANY=1
  fi
fi

if [ "$TARGET" = "auto" ] || [ "$TARGET" = "all" ] || [ "$TARGET" = "claude" ]; then
  if [ "$TARGET" = "claude" ] || [ "$TARGET" = "all" ] || [ -d "$HOME/.claude" ]; then
    install_skills_only "$HOME/.claude/skills"
    echo "[OK] Installed for Claude Code  -> $HOME/.claude/skills/job-radar-{setup,scan}"
    INSTALLED_ANY=1
  fi
fi

if [ "$TARGET" = "auto" ] || [ "$TARGET" = "all" ] || [ "$TARGET" = "codex" ]; then
  if [ "$TARGET" = "codex" ] || [ "$TARGET" = "all" ] || [ -d "$HOME/.codex" ]; then
    install_skills_only "$HOME/.codex/skills"
    echo "[OK] Installed for OpenAI Codex -> $HOME/.codex/skills/job-radar-{setup,scan}"
    INSTALLED_ANY=1
  fi
fi

if [ "$TARGET" = "auto" ] || [ "$TARGET" = "all" ] || [ "$TARGET" = "cursor" ]; then
  if [ "$TARGET" = "cursor" ] || [ "$TARGET" = "all" ] || [ -d "$HOME/.cursor" ]; then
    install_skills_only "$HOME/.cursor/skills"
    echo "[OK] Installed for Cursor       -> $HOME/.cursor/skills/job-radar-{setup,scan}"
    INSTALLED_ANY=1
  fi
fi

if [ "$INSTALLED_ANY" -eq 0 ]; then
  install_copy "$HOME/.gemini/config/plugins/job-radar"
  echo "[OK] No existing agent folder detected; installed to default Antigravity path:"
  echo "     $HOME/.gemini/config/plugins/job-radar"
  echo "     Tip: You can also run: ./install.sh claude | codex | cursor | all"
fi

echo ""
echo "Next Step:"
echo "  Open your AI coding app (Antigravity, Claude Code, Codex, or Cursor) and type:"
echo '  "Set up my automated Job Radar profile and schedule"'
echo ""
