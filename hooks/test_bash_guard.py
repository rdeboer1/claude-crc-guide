#!/usr/bin/python3 -I
"""Tests for bash_guard.py: today's real orphan-makers must block, routine commands must pass.

Run:  /usr/bin/python3 ~/.claude/hooks/test_bash_guard.py
"""
import json
import os
import subprocess
import sys

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bash_guard.py')

BLOCK = {
    # the two searches killed on 2026-10-18 (Aeql5 session)
    'find_root': 'find / -path /proc -prune -o -type d -name "exfor-x4i" -print 2>/dev/null | head; ls ~',
    'bfs_root': 'cd /groups/mypi/user/me/project; bfs -S dfs / -name SKILL.md -path "*exfor-x4i*"',
    'find_root_L': 'find -L / -name foo',
    'grep_r_root': 'grep -rl "x4i" / 2>/dev/null',
    'find_groups_no_timeout': 'find /groups -name "*.azr" | wc -l',
    'find_in_subst': 'D=$(find / -type d -name x4i | head -1); echo $D',
    # the five loops killed on 2026-10-18 (verbatim bodies)
    'pgrep_wig': ("S=/tmp/x/scratchpad/jpi1035; until ! pgrep -f \"wig.py wig/wig.azr\" > /dev/null; "
                  "do sleep 15; done; cat $S/wig.out | grep -v \"^\\s*$\" | head -120"),
    'pgrep_bgc': ("until ! pgrep -u $USER -f \"python3 bound_gamma_check\" > /dev/null; do sleep 20; done; "
                  "grep -v \"^$\" /tmp/x/tasks/bgduq2pfj.output"),
    'zsh_split_1268991': (
        "F=/groups/x/10-14-26_add1033_f25; L=\"$F/job_1_2+.log $F/job_1_2-.log $F/job_3_2+.log\"; "
        "while true; do sleep 240; q=$(qstat -u $USER | awk '$1>=1541229 && $5 ~ /E/'); "
        "if [ -n \"$q\" ]; then echo \"EQW: $q\"; break; fi; "
        "n=$(cat $L 2>/dev/null | grep -c \"add: done (exit\"); if [ \"$n\" -ge 5 ]; then echo DONE; break; fi; done"),
    'zsh_split_with_timeout': (  # timeout fixes the orphan, not the zsh bug: still blocked
        "L=\"a.log b.log\"; timeout 6h zsh -c 'true'; while true; do sleep 60; "
        "n=$(cat $L | grep -c done); [ $n -ge 2 ] && break; done"),
    'kill0_no_timeout': 'while kill -0 12345 2>/dev/null; do sleep 30; done; tail -3 out.log',
    'qstat_no_timeout': 'until ! qstat -j 1583169 >/dev/null 2>&1; do sleep 300; done; tail trial157.log',
    'bash_heredoc_loop': "bash <<'EOF'\nwhile true; do sleep 60; date; done\nEOF",
    'find_afs_no_timeout': "find /opt /usr/local /afs -maxdepth 4 -iname '*srim*'",
    'timeout_too_long': "timeout 30d bash -c 'while true; do sleep 60; date; done'",
}

PASS = {
    'find_project': "find /groups/mypi/user/me/project -maxdepth 3 -name readme | head",
    'find_dot': "find . -name '*.azr' -newer 12C+a.azr",
    'find_groups_timeout': "timeout 60 find /groups/mypi -maxdepth 2 -name x4i",
    'find_tmp': "find /tmp/claude-110251 -name '*.output' -mmin -60",
    'ls_root': "ls /; ls -la /groups",
    'du_project': "du -sh /groups/mypi/user/me/project/run1",
    'grep_r_local': "grep -rn 'normgroup' ~/code/src | head",
    'echo_text': "echo \"never run find / on the login node\"",
    'git_msg': "git commit -m 'guard: block find / and unbounded loops'",
    'while_read': "ps -u $USER -o pid=,args= | while read pid rest; do echo $pid; done",
    'for_sleep': "for i in 1 2 3; do qstat -u $USER | wc -l; sleep 1; done",
    'sleep_plain': "sleep 5; tail -3 trial157.log",
    'timeout_qstat': ("timeout 24h bash -c 'until ! qstat -j 1583169 >/dev/null 2>&1; do sleep 300; done'; "
                      "tail trial157.log"),
    'timeout_kill0': "timeout 12h zsh -c 'while kill -0 12345 2>/dev/null; do sleep 30; done'",
    'pgrep_bracket': "timeout 2h bash -c 'while pgrep -f \"[w]ig.py\" >/dev/null; do sleep 15; done'",
    'pgrep_once': "pgrep -af AZURE2 | head",
    'bash_c_split': ("timeout 6h bash -c 'L=\"a.log b.log\"; while true; do sleep 60; "
                     "n=$(cat $L | grep -c done); [ $n -ge 2 ] && break; done'"),
    'zsh_eq_split': ("L=\"a.log b.log\"; timeout 6h zsh -c 'true'; while true; do sleep 60; "
                     "n=$(cat ${=L} | grep -c done); [ $n -ge 2 ] && break; done"),
    'guard_ok': "find / -maxdepth 1 -name 'x*'  # guard-ok",
    'diag_awk': ("ps -u $USER -o pid=,args= | awk '/zsh -c/ && (/until/ || /while true/)' | cut -c1-30"),
    'qsub': ("export KRB5CCNAME=FILE:/tmp/krb5cc_110251_XTTMni; qsub -terse -o trial157.log -j y run_crc_trial157"),
    'write_watch_script': ("cat > watch_105.sh <<'EOF'\n#!/bin/bash\nL=\"a.log b.log\"\nwhile true; do sleep 300; "
                           "cat $L | grep -c done; done\nEOF\nchmod +x watch_105.sh"),
    'find_opt_local': "find /opt /usr/share/modulefiles -maxdepth 7 -name '3.12*'",
    'seconds_deadline': ("SECONDS=0; until ! qstat -j 1583169 >/dev/null 2>&1 || [ $SECONDS -ge 86400 ]; "
                         "do sleep 300; done"),
    'seconds_deadline2': "SECONDS=0; while [ $SECONDS -lt 3600 ] && ! grep -q done x.log; do sleep 60; done",
    'other_tool': None,  # non-Bash tool payload
}


def run(cmd, tool='Bash'):
    payload = {'tool_name': tool, 'tool_input': {'command': cmd} if cmd is not None else {'file_path': '/x'}}
    env = dict(os.environ, HOME=os.environ.get('HOME', ''))
    r = subprocess.run(['/usr/bin/python3', '-I', '-S', HOOK], input=json.dumps(payload),
                       capture_output=True, text=True, env=env)
    return r.returncode, r.stderr


def main():
    log = os.path.join(os.path.dirname(HOOK), 'bash_guard.log')
    size0 = os.path.getsize(log) if os.path.exists(log) else None
    bad = 0
    for name, cmd in BLOCK.items():
        rc, err = run(cmd)
        ok = rc == 2 and 'bash_guard' in err
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} block  {name:24s} rc={rc}  {err.splitlines()[2][:90] if ok else err[:200]}")
    for name, cmd in PASS.items():
        rc, err = run(cmd, 'Read' if cmd is None else 'Bash')
        ok = rc == 0 and not err
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} pass   {name:24s} rc={rc}  {err[:300]}")
    rc, err = subprocess.run(['/usr/bin/python3', '-I', '-S', HOOK], input='not json',
                             capture_output=True, text=True).returncode, ''
    bad += rc != 0
    print(f"{'ok  ' if rc == 0 else 'FAIL'} pass   malformed_input_fails_open rc={rc}")
    # tests write to the block log; truncate back so it only holds real blocks
    if size0 is None:
        os.path.exists(log) and os.remove(log)
    else:
        with open(log, 'r+') as f:
            f.truncate(size0)
    print(f"\n{len(BLOCK) + len(PASS) + 1 - bad} passed, {bad} failed")
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
