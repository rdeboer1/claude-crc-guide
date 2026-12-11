#!/usr/bin/python3 -I -S
"""PreToolUse guard for the Bash tool: stop commands that leave orphaned processes.

Written 2026-10-18 (rdeboer1 group, ND CRC) after a login node was slowed by two 31-hour `find /` searches and five
wait loops (3 to 6 days old) that could never exit.  It blocks three patterns:

  1. find/bfs/grep -r/rg/du over the whole filesystem (`/`), or over a top-level
     network tree (/groups, /users, /afs, /software, ...) without `timeout`.
  2. A `while`/`until` loop that sleeps, with no `timeout <dur>` (<= 7 days) around it and no
     `$SECONDS -lt N` deadline in it.
  3. Inside such a loop:
       - `pgrep -f PATTERN` (it matches the loop's own shell command line, so it never
         returns empty; use `kill -0 PID`, `qstat -j ID`, or a `[x]yz` pattern);
       - an unquoted `$VAR` holding a space-separated list (the Bash tool runs zsh, which
         does not word-split it; use `bash -c '...'` or `${=VAR}`).

Blocking = exit 2 with the reason on stderr, which the session sees and can act on.
Escape hatch: a command containing the comment `# guard-ok` is always allowed.
Any internal error allows the command (fail open).  Blocks are logged to bash_guard.log.
"""
import json
import os
import re
import sys
import time

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bash_guard.log')
MAX_TIMEOUT_S = 7 * 86400

# A command word is at a command position: start, after a separator, after a wrapper.
CMD_POS = (r"(?:^|[;&|(\n`{]|\$\(|\b(?:do|then|else|xargs(?:\s+-\S+)*|nice|nohup|time|exec|"
           r"command|timeout(?:\s+-\S+)*\s+\S+)\s|-c\s+['\"]|eval\s+['\"])\s*")
SEARCH_RE = re.compile(CMD_POS + r"(find|bfs|fd|rg|grep|du|ls)\s+([^;&|\n)`]*)")
TOP_ROOTS = re.compile(r"^/(afs|groups|users|software|scratch|crc|store|home|mnt|shared)/?$")   # network trees
LOOP_RE = re.compile(r"(?:^|[;&|(\n`{'\"]|\bdo|\bthen|\belse|\s-c)\s*(while|until)\b")
SLEEP_RE = re.compile(r"\bsleep\b")
TIMEOUT_RE = re.compile(r"\btimeout\s+(?:-\S+\s+(?:\S+\s+)?)*?(\d+(?:\.\d+)?)([smhd]?)\s")
PGREP_F_RE = re.compile(r"\bpgrep\s+(?:-[a-zA-Z]*\s+(?:\w+\s+)?)*?-[a-zA-Z]*f[a-zA-Z]*\s+(?:-\S+\s+)*"
                        r"(\"[^\"]*\"|'[^']*'|\S+)")
ASSIGN_RE = re.compile(r"(?:^|[\s;&|(])([A-Za-z_]\w*)=(\"[^\"]*\"|'[^']*')")
BASH_C_RE = re.compile(r"\b(?:bash|sh)\s+(?:-\w+\s+)*(?:-c\b|-?\s*<<)|\bsetopt\s+(?:sh_?word_?split|SH_?WORD_?SPLIT)")
HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n\s*\2[ \t]*(?=\n|$)", re.S)


def strip_file_heredocs(cmd):
    """Drop heredoc bodies that are only written to a file (cat/tee > x <<EOF): not executed here."""
    def repl(m):
        line_start = cmd.rfind('\n', 0, m.start()) + 1
        head = cmd[line_start:m.start()]
        if re.search(r"(?:^|[;&|(]\s*|\s)(?:cat|tee)\b", head) and not re.search(r"(?:^|[\s;&|(])(?:bash|sh|zsh|python3?)(?:\s|$)", head):
            return '<<' + m.group(2) + '\n' + m.group(2)
        return m.group(0)
    return HEREDOC_RE.sub(repl, cmd)


def block(reasons, cmd):
    try:
        with open(LOG, 'a') as f:
            f.write(json.dumps({'t': time.strftime('%Y-%m-%d %H:%M:%S'), 'cwd': os.getcwd(),
                                'why': [r.split('\n')[0] for r in reasons], 'cmd': cmd[:600]}) + '\n')
    except Exception:
        pass
    sys.stderr.write('bash_guard: command blocked (it would leave an orphaned or runaway process).\n\n'
                     + '\n\n'.join('- ' + r for r in reasons)
                     + '\n\nFix the command and run it again. If this is a false positive and the command '
                       'is genuinely bounded, add the comment `# guard-ok` to it.\n')
    sys.exit(2)


def timeout_ok(cmd):
    for m in TIMEOUT_RE.finditer(cmd + ' '):
        v = float(m.group(1)) * {'': 1, 's': 1, 'm': 60, 'h': 3600, 'd': 86400}[m.group(2)]
        if 0 < v <= MAX_TIMEOUT_S:
            return True
    return False


def strip_quotes(tok):
    if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in '"\'':
        return tok[1:-1]
    return tok


def search_paths(prog, args):
    """Path operands of a search command (rough tokenization, quotes stripped)."""
    toks = [strip_quotes(t) for t in re.findall(r"\"[^\"]*\"|'[^']*'|\S+", args)]
    if prog in ('find', 'bfs'):
        out, i = [], 0
        while i < len(toks):               # leading options: -H -L -P -O3 -D x -S dfs -j8 ...
            t = toks[i]
            if t in ('-D', '-S', '-f'):
                i += 2
                continue
            if re.match(r'^-([HLPEXsxj]|O\d|j\d+)$', t):
                i += 1
                continue
            break
        while i < len(toks) and not (toks[i].startswith('-') or toks[i] in ('(', '!', '\\(', ',')):
            out.append(toks[i])
            i += 1
        return out
    if prog == 'grep':
        if not any(re.match(r'^-[a-zA-Z]*[rR]', t) or t in ('--recursive', '--dereference-recursive')
                   for t in toks):
            return []
        return [t for t in toks if t.startswith('/')]
    if prog == 'ls':
        if not any(re.match(r'^-[a-zA-Z]*R', t) or t == '--recursive' for t in toks):
            return []
    return [t for t in toks if t.startswith('/')]


def unquoted_refs(cmd, name):
    """Positions of $name / ${name} that are outside double and single quotes."""
    pat = re.compile(r"\$(?:%s\b|\{%s\})" % (name, name))
    hits, q, i = [], None, 0
    while i < len(cmd):
        c = cmd[i]
        if q is None:
            if c in '"\'':
                q = c
            elif c == '\\':
                i += 1
            elif c == '$' and pat.match(cmd, i):
                hits.append(i)
        elif c == q:
            q = None
        elif q == '"' and c == '\\':
            i += 1
        i += 1
    return hits


def check(cmd):
    cmd = strip_file_heredocs(cmd)
    reasons = []
    has_timeout = timeout_ok(cmd)
    has_deadline = bool(re.search(r"\$\{?SECONDS\}?\s*-(?:lt|le|gt|ge)\s|\(\(\s*SECONDS\s*[<>]", cmd))

    # 1. whole-filesystem searches
    for m in SEARCH_RE.finditer(cmd):
        prog, args = m.group(1), m.group(2)
        for p in search_paths(prog, args):
            p2 = p.rstrip('/') or '/'
            if p2 in ('/', '/.'):
                reasons.append(f"`{prog} {p}` searches the WHOLE filesystem, including every AFS/NFS "
                               "mount; it never finishes and loads the shared login node for everyone.\n"
                               "  Search inside the project tree instead (e.g. "
                               "your project directory under /groups/<PI>) with -maxdepth, "
                               "wrapped in `timeout 60`.")
            elif TOP_ROOTS.match(p) and not has_timeout:
                reasons.append(f"`{prog} {p}` walks a whole network filesystem tree. Narrow the path, "
                               "add -maxdepth, and wrap it in `timeout 60`.")

    # 2./3. wait loops
    if LOOP_RE.search(cmd) and SLEEP_RE.search(cmd):
        if not (has_timeout or has_deadline):
            reasons.append("A `while`/`until` loop that sleeps has no time limit, so if its exit "
                           "condition never comes true it runs for days (five such loops were found "
                           "3-6 days old on 2026-10-18).\n"
                           "  Wrap it: `timeout 24h bash -c '...loop...'` (any duration up to 7d), or put a deadline "
                           "in the condition: `SECONDS=0; while [ $SECONDS -lt 86400 ] && ...; do sleep 300; done`.")
        for m in PGREP_F_RE.finditer(cmd):
            pat = strip_quotes(m.group(1))
            if '[' not in pat:
                reasons.append(f"`pgrep -f {m.group(1)}` inside a loop matches the loop's own shell "
                               "command line (which contains that same text), so it never returns "
                               "empty and the loop never exits.\n"
                               "  Wait on the PID (`while kill -0 PID 2>/dev/null`), on the job "
                               "(`qstat -j ID >/dev/null 2>&1`), or write the pattern as `[w]ig.py`.")
        if not BASH_C_RE.search(cmd):
            for m in ASSIGN_RE.finditer(cmd):
                name, val = m.group(1), strip_quotes(m.group(2))
                if re.search(r'\s', val.strip()) and unquoted_refs(cmd, name):
                    reasons.append(f"`${name}` holds a space-separated list but the Bash tool runs zsh, "
                                   "which does NOT word-split unquoted parameters: it is passed as ONE "
                                   "argument (e.g. one nonexistent file name), silently.\n"
                                   f"  Run the loop under `bash -c '...'`, or write `${{={name}}}`.")
                    break
    return reasons


def main():
    try:
        data = json.load(sys.stdin)
        if data.get('tool_name') not in (None, 'Bash'):
            return
        cmd = (data.get('tool_input') or {}).get('command') or ''
        if not cmd or '# guard-ok' in cmd:
            return
        reasons = check(cmd)
    except Exception:
        return                              # fail open
    if reasons:
        block(reasons, cmd)


if __name__ == '__main__':
    main()
