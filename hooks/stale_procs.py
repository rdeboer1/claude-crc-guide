#!/usr/bin/python3 -I -S
"""Report (never kill) stale processes left by Claude Code sessions on this login node.

Written 2026-10-18 (rdeboer1 group, ND CRC) after a login node was slowed by two 31-hour `find /` searches and five
3-6-day-old wait loops that could never exit.  Run by the systemd user timer
stale-procs.timer every 6 h; writes

    ~/.claude/stale_procs_report.txt     the current report (rewritten each run)
    ~/.claude/stale_procs_history.log    one line per flagged process per run

Flags, among processes launched by a Claude session (descendants of a `claude` process, or
shells started from ~/.claude/shell-snapshots):
  search   find/bfs/fd/rg/grep/du/locate running longer than 1 h (also when reparented to init)
  orphan   a Claude Bash shell whose Claude session has exited, or any wait loop reparented
           to init/systemd (its launching shell exited), older than 1 h
  long     a Claude Bash shell (background task) running longer than 48 h; the guard's
           known-broken patterns (pgrep -f self-match, zsh list, no timeout) are listed

Usage: stale_procs.py [--print]   (--print: also write the report to stdout)
"""
import importlib.util
import os
import re
import socket
import subprocess
import sys
import time

HOME = os.path.expanduser('~')
REPORT = os.path.join(HOME, '.claude', 'stale_procs_report.txt')
HISTORY = os.path.join(HOME, '.claude', 'stale_procs_history.log')
GUARD = os.path.join(HOME, '.claude', 'hooks', 'bash_guard.py')
SEARCH_COMMS = {'find', 'bfs', 'fd', 'rg', 'grep', 'du', 'locate', 'updatedb'}
SEARCH_AGE, ORPHAN_AGE, LONG_AGE = 3600, 3600, 48 * 3600
LOOP_RE = re.compile(r"\b(?:while|until)\b.*\bsleep\b", re.S)


def load_guard():
    try:
        spec = importlib.util.spec_from_file_location('bash_guard', GUARD)
        g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g)
        return g
    except Exception:
        return None


def fmt_age(s):
    d, s = divmod(int(s), 86400)
    h, s = divmod(s, 3600)
    return f"{d}d{h:02d}h" if d else f"{h}h{s // 60:02d}m"


def procs():
    out = subprocess.run(['ps', '-u', str(os.getuid()), '-o', 'pid=,ppid=,etimes=,pcpu=,rss=,args='],
                         capture_output=True, text=True).stdout
    P = {}
    for line in out.splitlines():
        f = line.split(None, 5)
        if len(f) < 6:
            continue
        comm = os.path.basename(f[5].split()[0]) if f[5].split() else ''
        P[int(f[0])] = dict(pid=int(f[0]), ppid=int(f[1]), age=int(f[2]), cpu=float(f[3]),
                            rss=int(f[4]), comm=comm, args=f[5])
    return P


def is_reparented(P, p):
    parent = P.get(p['ppid'])
    return p['ppid'] == 1 or (parent is not None and parent['comm'] == 'systemd')


def orphan_root(P, pid):
    """The top of pid's chain if that top was reparented to init/systemd (its launcher exited)."""
    seen = set()
    while pid in P and pid not in seen:
        seen.add(pid)
        q = P[pid]
        if is_reparented(P, q):
            return None if q['comm'] in ('tmux', 'systemd', 'tmux:') or q['args'].startswith('tmux') else q
        pid = q['ppid']
    return None


def is_claude(p):
    return p['comm'] == 'claude' or re.match(r'^claude(\s|$)', p['args'])


def claude_ancestor(P, pid):
    seen = set()
    while pid in P and pid not in seen:
        seen.add(pid)
        if is_claude(P[pid]):
            return pid
        pid = P[pid]['ppid']
    return None


def session_dir(cpid):
    try:
        d = os.readlink(f'/proc/{cpid}/cwd')
        return d.replace(HOME + '/', '~/')
    except Exception:
        return '?'


def shell_body(args):
    m = re.search(r"eval '(.*)' < /dev/null", args, re.S) or re.search(r"eval '(.*)", args, re.S)
    return (m.group(1) if m else args).replace("'\"'\"'", "'")


def main():
    P = procs()
    guard = load_guard()
    flagged = []
    for p in P.values():
        if is_claude(p):
            continue
        snap = '.claude/shell-snapshots' in p['args']
        cpid = claude_ancestor(P, p['pid'])
        reparented = is_reparented(P, p)
        loop = bool(LOOP_RE.search(p['args']))
        root = orphan_root(P, p['pid'])
        if cpid is None and not snap and root is None:
            continue                                    # not launched by Claude, not orphaned
        why = None
        if p['comm'] in SEARCH_COMMS and p['age'] > SEARCH_AGE:
            why = 'search'
        elif reparented and loop and p['age'] > ORPHAN_AGE:
            why = 'orphan'
        elif cpid is None and not snap:
            continue
        elif snap and cpid is None and p['age'] > ORPHAN_AGE:
            parent = P.get(p['ppid'])
            if not (parent and '.claude/shell-snapshots' in parent['args']):   # report the top shell only
                why = 'orphan'
        elif snap and p['age'] > LONG_AGE:
            parent = P.get(p['ppid'])
            if not (parent and '.claude/shell-snapshots' in parent['args']):
                why = 'long'
        if not why:
            continue
        body = shell_body(p['args']) if snap else p['args']
        notes = []
        if guard and (snap or loop):
            try:
                notes = [r.split('\n')[0] for r in guard.check(body)]
            except Exception:
                pass
        kids = [q for q in P.values() if q['ppid'] == p['pid']]
        flagged.append(dict(p, why=why, claude=cpid, sess=session_dir(cpid) if cpid else '(launcher exited)',
                            body=body, notes=notes, kids=kids))

    now = time.strftime('%Y-%m-%d %H:%M')
    host = socket.gethostname().split('.')[0]
    L = [f"Stale-process report, {host}, {now}. Report only: nothing was killed.",
         f"Generated by ~/.claude/hooks/stale_procs.py (systemd user timer stale-procs.timer, every 6 h).", ""]
    if not flagged:
        L.append("No stale Claude-launched processes found.")
    else:
        L.append(f"{len(flagged)} flagged. Kill a process only if it belongs to your own session, or if "
                 "the user asks; otherwise tell the user. Kill the shell PID; its `sleep` child exits with it.")
        label = {'search': 'SEARCH running > 1 h', 'orphan': 'ORPHAN: the shell or Claude session that started it has exited',
                 'long': 'BACKGROUND TASK running > 48 h'}
        for f in sorted(flagged, key=lambda f: -f['age']):
            L += ["", f"PID {f['pid']}  {label[f['why']]}  age {fmt_age(f['age'])}  cpu {f['cpu']:.0f}%  "
                      f"rss {f['rss'] / 1048576:.1f} GB",
                  f"  session: {f['sess']}" + (f"  (claude PID {f['claude']})" if f['claude'] else ''),
                  f"  command: {f['body'][:300].strip()}"]
            L += [f"  known problem: {n}" for n in f['notes']]
            if f['kids']:
                L.append("  children: " + ', '.join(f"{k['pid']} {k['comm']}" for k in f['kids'][:5]))
            L.append(f"  to stop it: kill {f['pid']}")
    text = '\n'.join(L) + '\n'
    tmp = REPORT + '.new'
    with open(tmp, 'w') as fh:
        fh.write(text)
    os.replace(tmp, REPORT)
    if flagged:
        with open(HISTORY, 'a') as fh:
            for f in flagged:
                fh.write(f"{now}\t{f['why']}\t{f['pid']}\t{fmt_age(f['age'])}\t{f['sess']}\t"
                         f"{f['body'][:160].strip()!r}\n")
    if '--print' in sys.argv:
        sys.stdout.write(text)


if __name__ == '__main__':
    main()
