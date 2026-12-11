# Running Claude Code on the ND CRC: a starter package

2026-12-11. For new users of Claude Code on the Notre Dame Center for Research Computing (CRC) machines. It collects
what one research group (R. deBoer, Physics) learned over its first year (2025-2026) so that you do not have to learn it the same way: orphaned
processes, too much computation on the shared login node, jobs that never ran, and a full disk.

Contents:

| file | what it is |
|---|---|
| `FOR_CLAUDE.md` | **start here**: the instructions you give Claude to set up your account |
| `README.md` | this guide: the problems, the rules, and how to set up |
| `CLAUDE_cluster_rules.md` | the rules the installer adds to your `~/.claude/CLAUDE.md`, so every Claude session follows them |
| `skills/crc-cluster-jobs/SKILL.md` | a Claude skill: how to use the login node and the SGE queue safely (Claude reads it when it runs jobs) |
| `hooks/bash_guard.py` | a hook that blocks the commands that caused the worst trouble (whole-disk searches, endless wait loops) |
| `hooks/stale_procs.py`, `hooks/session_start_stale.sh`, `systemd/` | a report, every 6 hours, of processes Claude sessions left behind (it never kills anything) |
| `install.sh` | installs all of the above into your account (`bash install.sh` shows what it would do) |

## 1. What went wrong, and why

A Claude Code session runs shell commands on whatever machine you started it on, usually a login node (front end) that
dozens of people share. It can start long programs and background loops in seconds, and it does not clean them up when
the session is closed, crashes, or is restarted. The problems below all happened in our account; the numbers are real.

| problem | what happened | the rule now |
|---|---|---|
| **Heavy computation on the login node** | fits, builds and test suites run "just to check" on the front end, several sessions at once; a program using every core through OpenMP | over ~10 minutes, multi-core, or memory-heavy: submit it to the queue. At most ~20 minutes of login-node computing per hour. `OMP_NUM_THREADS=1` on the login node |
| **Whole-disk searches** | two `find /` searches, abandoned by sessions, ran 31 hours each over every network filesystem; the login node's load reached ~28 | search only your project directory, with `-maxdepth` and `timeout 60` (the guard hook blocks `find /`) |
| **Orphaned wait loops** | five "wait until the job is done" loops were found 3-6 days old: their job had died, or the loop could never see the end (`pgrep -f` matching itself, a zsh word-splitting bug) | every loop has a time limit (`timeout 24h bash -c '...'`); wait on a pid or job id (the guard hook blocks the bad forms) |
| **A runaway log filled the group disk** | a program started with `nohup` and an open input re-prompted forever; its log, already deleted but still being written, grew to 748 GB in 70 minutes and filled the group's 5 TB space, which killed every job in the group | start programs with `< /dev/null`; cap logs; stop a process by pid and check it is gone BEFORE deleting its log |
| **`pkill -f` hit nothing (or the wrong thing)** | the pattern is a regular expression; a name with `+` in it matched nothing, the "stopped" program kept writing | `kill <pid>`, then `ps -p <pid>` |
| **Jobs submitted from /tmp** | the Claude scratchpad is in the login node's `/tmp`, which compute nodes cannot see: jobs failed or vanished with no log | submit from `/groups/<PI>/...` or home |
| **Job scripts in the wrong shell** | older accounts have tcsh as login shell; bash syntax in a script without `#!/bin/bash` failed on the node, after hours in the queue | `#!/bin/bash` first line; `tcsh -n` to check csh scripts |
| **"job does not provide an AFS token"** | sessions asked the user to run `kinit`, which cannot work inside Claude | point `KRB5CCNAME` at the newest `/tmp/krb5cc_<uid>*` file in the same command as `qsub` (skill, section 3) |
| **Stalled jobs nobody looked at** | jobs sat in state `r`, using CPU, for 4-12 hours without progress | check every job 15 minutes after it starts: log advancing, first result right (skill, section 4) |
| **Editing a script after qsub** | SGE runs its own copy; the edited input files and the old script disagreed, and a job fitted the wrong thing for 7 hours | change a queued job by `qdel` and a new `qsub`; never rename inputs under a queued job |
| **A full home directory** | build trees and outputs in home reached 95 of 100 GB (home cannot be enlarged) | big files go in group space `/groups/<PI>/`; check `quota` |
| **Replacing a program that jobs were using** | copying a new build over the old file crashed running jobs ("Bus error") | install as `cp new x.new && mv x.new x` |

CRC's own rules for the front ends (https://docs.crc.nd.edu/new_user/quick_start.html): "Front-Ends are NOT for large
long running (>1hr) jobs ... Any task / process running longer than 1 (ONE) hour may be removed / killed by an
administrator", "Do not launch large mpi or smp processes on a front end." Our limits above are stricter on purpose.

## 2. Setting up: give this package to Claude

1. **Work in group space, inside tmux.** Make a working directory under your group's space, e.g.
   `/groups/<PI>/user/<netid>/` (home, `/users/<netid>`, is limited to 100 GB). Start `tmux new -s claude` so a dropped
   connection does not end the session (reattach with `tmux attach -t claude`), `cd` to the working directory, and start
   `claude`.
2. **Get the package** (it is a private repository; ask to be added):
   ```bash
   git clone https://github.com/rdeboer1/claude-crc-guide.git ~/claude-crc-guide
   ```
3. **Tell Claude:** *"Read ~/claude-crc-guide/FOR_CLAUDE.md and set up my account."* It looks at your account, shows
   you what the installer would change, installs on your OK (hooks, the skill, the rules in `~/.claude/CLAUDE.md`, the
   report timer; your existing settings are backed up), lists anything already left running, and tells you what to
   watch for in your account.
4. **Restart Claude** when it asks (hooks are read when a session starts). In the new session, ask it to run
   `find / -name x`: the guard should block it. That is the check that the setup works.

To do it by hand instead: `bash install.sh` (dry run), then `bash install.sh --apply`; it ends with "42 passed, 0 failed".
If `systemctl --user` is not available on your login node, the report timer is skipped; run
`~/.claude/hooks/stale_procs.py --print` now and then instead. To update later: `git pull`, then `bash install.sh --apply`.

## 3. Working habits

- **Tell Claude where things should run.** "Submit this to the queue" is clearer than hoping it decides. When it proposes
  to run something long on the login node, say no.
- **Read the permission prompts.** Do not choose "always allow" for `kill`, `qdel`, `rm -r`, `git push` or anything that
  changes shared files. Allowing read-only commands (`qstat`, `ls`, `cat`, `grep`) permanently is fine and saves prompts.
- **Ask for a status check** after you have been away: "what is still running from this session?" Claude can list its
  background tasks and your queued jobs (`qstat -u $USER`).
- **Before closing a session, ask it to stop its watchers** and to say which jobs are still in the queue.
- **One session per task.** Several sessions can share the account, but they share the login node, the disk and the job
  quota too. Do not let one session stop another's jobs.
- **Look at the stale-process report** when a new session shows it (it appears at session start if something was
  flagged). Kill what is yours (`kill <pid>`); ask about the rest.
- **Keep secrets out of the conversation.** Do not paste passwords or tokens; do not ask Claude to `cat` credential files.

## 4. What the hooks do

- `bash_guard.py` runs before every shell command Claude issues. It blocks (with a message that says how to fix the
  command) a search over `/` or a whole network tree without a time limit; a `while`/`until` loop that sleeps with no
  `timeout` and no `$SECONDS` deadline; `pgrep -f` inside such a loop; and an unquoted list variable inside such a loop in
  zsh. A command that is genuinely fine can carry the comment `# guard-ok`. Blocks are logged in
  `~/.claude/hooks/bash_guard.log`. If the hook itself fails, the command is allowed.
- `stale_procs.py` runs every 6 hours (systemd user timer `stale-procs.timer`) and writes
  `~/.claude/stale_procs_report.txt`: searches running more than an hour, loops or shells whose Claude session has exited,
  and Claude background tasks older than 48 hours. It only reports. `session_start_stale.sh` shows a new session the
  report when it flags something.
- To remove them: delete the two entries from `~/.claude/settings.json` (or restore the backup the installer wrote), and
  `systemctl --user disable --now stale-procs.timer`.

## 5. Notes for whoever maintains this package

- The hooks are copies of the ones in use in the rdeboer1 account since 2026-10-18 (`~/.claude/hooks/`), with
  account-specific paths removed; `hooks/test_bash_guard.py` runs the same 42 cases (all pass).
- The skill is a general version of that account's `crc-cluster-jobs` skill (about 600 lines, with many
  project-specific sections); it keeps the parts that apply to any CRC user.
- CRC facts were taken from docs.crc.nd.edu on 2026-12-11 (front-end rule, 100 GB home, 5 TB group space, 10-day `/tmp`
  cleanup, 50 running jobs per user, AFS retirement planned for May 2027). Check them again when you update this.
