#!/bin/bash
# SessionStart hook: show the stale-process report to a new Claude session if it flags anything.
# The report is written every 6 h by ~/.claude/hooks/stale_procs.py (systemd user timer stale-procs.timer).
R="$HOME/.claude/stale_procs_report.txt"
[ -f "$R" ] || exit 0
[ -n "$(find "$R" -mmin -1440 2>/dev/null)" ] || exit 0      # ignore a report older than 24 h
grep -q '^PID ' "$R" || exit 0
echo "Stale processes left by Claude sessions on this login node (from $R):"
echo
cat "$R"
exit 0
