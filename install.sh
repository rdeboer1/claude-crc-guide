#!/bin/bash
# Install the Claude Code safety hooks for the ND CRC into your own account.
#
#   bash install.sh            show what would be done (nothing is changed)
#   bash install.sh --apply    do it
#
# What it installs (all under your own home; nothing system-wide, nothing that kills processes):
#   ~/.claude/hooks/bash_guard.py         blocks searches over / and wait loops with no time limit (PreToolUse hook)
#   ~/.claude/hooks/stale_procs.py        REPORTS (never kills) processes left behind by Claude sessions
#   ~/.claude/hooks/session_start_stale.sh  shows that report to a new session (SessionStart hook)
#   ~/.claude/settings.json               the two hook entries are added; a backup is written first
#   ~/.config/systemd/user/stale-procs.{service,timer}  runs the report every 6 h (crontab is often not allowed)
#   ~/.claude/skills/crc-cluster-jobs/    the starter skill for SGE jobs
#   ~/.claude/CLAUDE.md                   the cluster rules appended once (a backup is written first)
# Re-running it is safe: files are replaced, the settings entries are not duplicated.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPLY=0; [ "${1:-}" = "--apply" ] && APPLY=1
run() { if [ $APPLY = 1 ]; then "$@"; else echo "would run: $*"; fi; }

PY=/usr/bin/python3
[ -x $PY ] || { echo "no $PY; edit PY= in this script"; exit 1; }

run mkdir -p "$HOME/.claude/hooks" "$HOME/.claude/skills/crc-cluster-jobs" "$HOME/.config/systemd/user"
for f in bash_guard.py test_bash_guard.py stale_procs.py session_start_stale.sh; do
  run install -m 755 "$HERE/hooks/$f" "$HOME/.claude/hooks/$f"
done
run install -m 644 "$HERE/skills/crc-cluster-jobs/SKILL.md" "$HOME/.claude/skills/crc-cluster-jobs/SKILL.md"
for f in stale-procs.service stale-procs.timer; do
  run install -m 644 "$HERE/systemd/$f" "$HOME/.config/systemd/user/$f"
done

# Add the hook entries to ~/.claude/settings.json (kept: everything already there).
MERGE='
import json, os, sys, time
p = os.path.expanduser("~/.claude/settings.json")
s = json.load(open(p)) if os.path.exists(p) and os.path.getsize(p) else {}
want = {
  "PreToolUse": {"matcher": "Bash", "hooks": [{"type": "command",
                 "command": "/usr/bin/python3 -I -S " + os.path.expanduser("~/.claude/hooks/bash_guard.py"), "timeout": 10}]},
  "SessionStart": {"hooks": [{"type": "command",
                   "command": "bash " + os.path.expanduser("~/.claude/hooks/session_start_stale.sh"), "timeout": 10}]},
}
hooks = s.setdefault("hooks", {})
changed = False
for event, entry in want.items():
    cmd = entry["hooks"][0]["command"]
    have = [h.get("command") for e in hooks.get(event, []) for h in e.get("hooks", [])]
    if cmd in have:
        print(f"settings.json: {event} hook already present"); continue
    hooks.setdefault(event, []).append(entry); changed = True
    print(f"settings.json: {event} hook added")
if changed and sys.argv[1] == "1":
    if os.path.exists(p):
        b = p + ".before_crc_hooks_" + time.strftime("%Y%m%d_%H%M%S")
        open(b, "w").write(open(p).read()); print("backup:", b)
    tmp = p + ".new"; json.dump(s, open(tmp, "w"), indent=2); os.replace(tmp, p)
elif changed:
    print("(not written: dry run)")
'
$PY -I -c "$MERGE" $APPLY

# The cluster rules in ~/.claude/CLAUDE.md (read by every Claude session); appended once, marked by its heading.
MARK="## Working on the ND CRC cluster"
if grep -qF "$MARK" "$HOME/.claude/CLAUDE.md" 2>/dev/null; then
  echo "CLAUDE.md: cluster rules already present"
elif [ $APPLY = 1 ]; then
  [ -f "$HOME/.claude/CLAUDE.md" ] && cp "$HOME/.claude/CLAUDE.md" "$HOME/.claude/CLAUDE.md.before_crc_rules_$(date +%Y%m%d_%H%M%S)"
  cat "$HERE/CLAUDE_cluster_rules.md" >> "$HOME/.claude/CLAUDE.md"
  echo "CLAUDE.md: cluster rules appended to ~/.claude/CLAUDE.md"
else
  echo "would append: CLAUDE_cluster_rules.md to ~/.claude/CLAUDE.md"
fi

# The report timer. systemd --user needs a running user manager (it has one on the CRC login nodes we use).
if [ $APPLY = 1 ]; then
  if systemctl --user daemon-reload 2>/dev/null && systemctl --user enable --now stale-procs.timer 2>/dev/null; then
    echo "timer: $(systemctl --user list-timers stale-procs.timer --no-legend 2>/dev/null | head -1)"
  else
    echo "timer: systemctl --user is not available here; run ~/.claude/hooks/stale_procs.py --print by hand now and then"
  fi
  $PY ~/.claude/hooks/test_bash_guard.py | tail -1
else
  echo "would run: systemctl --user enable --now stale-procs.timer"
  echo
  echo "Dry run only. Run again with --apply to install."
fi
