---
name: crc-cluster-jobs
description: Run work on the Notre Dame CRC cluster from a Claude Code session without hurting the shared login node or leaving orphans - decide login node vs queue (anything over ~10 minutes, any multi-core or memory-heavy run goes to SGE), write SGE job scripts (bash or csh), qsub from a shared directory, recover the "job does not provide an AFS token" rejection without kinit, check a job 15 minutes after it starts, wait on jobs with bounded loops, find why a job sits in qw or Eqw, stop processes by pid, keep big files out of the 100 GB home. Use before any long or heavy command, any qsub, any wait loop, and whenever a submitted job will not start or seems stuck.
---

# Running work on the ND CRC from Claude Code

Starter version for new users (2026-12-11), distilled from a year of problems in one research group's account. Every
rule below cost someone hours; the stories are in the package README. CRC's own documentation:
https://docs.crc.nd.edu/new_user/quick_start.html (front ends, queues, storage).

## 1. The login node is shared: decide before you run

The front ends (crcfe01, crcfe02, and any group login node) are used by everyone at the same time. CRC: "Front-Ends are
NOT for large long running (>1hr) jobs ... Any task / process running longer than 1 (ONE) hour may be removed / killed by
an administrator", and "Do not launch large mpi or smp processes on a front end."

Our rule is stricter, because a Claude session runs commands quickly and in parallel:
- **A run expected to take more than 10 minutes goes to the queue** (SGE, section 3).
- **At most about 20 minutes of login-node computing per hour** in total, across everything the session runs.
- **No multi-threaded runs on the login node**: set `OMP_NUM_THREADS=1` (and `MKL_NUM_THREADS`, `OPENBLAS_NUM_THREADS`)
  for anything you do run there. A numpy or OpenMP program otherwise takes every core of the machine.
- **Never search the whole filesystem.** `find /`, `grep -r ... /`, `du /groups` walk every network filesystem and never
  finish; two abandoned ones ran for 31 hours each and slowed the login node for everyone. Search inside your project
  directory, with `-maxdepth`, wrapped in `timeout 60`. (The `bash_guard.py` hook blocks this.)
- Estimate first: time a small piece (one iteration, one file) and multiply. If unsure, use the queue.

## 2. Nothing may be left running: bounded waits, stop by pid

A Claude session that is closed, compacted or restarted does not clean up what it started. Every background command and
every wait loop must end on its own.
- **Every wait loop gets a time limit**: `timeout 24h bash -c 'until <done>; do sleep 300; done'` (up to 7 days), or a
  `$SECONDS` deadline. A loop waiting for "done" in a log never ends if the job dies first.
- **Wait on a pid or job id, never on `pgrep -f`**: inside a loop, `pgrep -f "myscript"` matches the loop's own shell
  command (which contains the same text), so it is never empty and the loop never exits. Use `kill -0 $PID`,
  `qstat -j $ID`, or a pattern written as `"[m]yscript"`.
- **The Bash tool may run zsh**, which does not split `$LIST` into words: `L="a.log b.log"; cat $L` reads ONE file named
  "a.log b.log". Run such loops under `bash -c '...'`.
- Prefer waits the Claude harness tracks (a background command that exits when the job ends, the Monitor tool) over
  hand-made watchers, and stop your own watchers when their job is done.
- **Stop a process by its pid, then check it is gone**: `kill <pid>; sleep 1; ps -p <pid>`. `pkill -f` takes a regular
  expression: a name with `+`, `.` or `(` matches something else or nothing, and the process keeps running.
- **Never delete the log of a process that may still be running.** The writer keeps writing into the deleted file, which
  still uses disk and can no longer be seen. A GUI program started with `nohup` on an open stdin re-prompted forever and
  its hidden log grew to 748 GB in 70 minutes, filling the group's 5 TB quota and killing every job in the group. Start
  programs that might prompt with `< /dev/null`, and cap logs you do not need: `cmd < /dev/null 2>&1 | head -c 200000 > log`.
- Only stop your own session's processes and jobs. Another session's (or another person's) are the user's to decide.

The `stale_procs.py` report (every 6 h, shown to new sessions) lists what was left behind: searches over an hour,
loops whose session has exited, background tasks over 48 h. It never kills anything.

## 3. SGE job scripts

```bash
#!/bin/bash
#$ -N myjob
#$ -q long
#$ -pe smp 8                 # cores; 8 or fewer starts much sooner than 24
#$ -l m_mem_free=4G          # memory PER CORE (here 32 GB reserved); size it from a test run
#$ -cwd                      # run in the directory you submitted from
#$ -j y -o logs/myjob.log    # one log, in a directory that exists
module load python           # what the job needs (module avail)
export OMP_NUM_THREADS=$NSLOTS
python3 run.py
```

- **Submit from a shared directory** (`/groups/<PI>/...` or your home), never from `/tmp` or the Claude scratchpad: the
  compute node has its own `/tmp`, so a job submitted from the login node's `/tmp` cannot start ("can't chdir") or
  vanishes with no log.
- **Match the thread count to the slots**: `OMP_NUM_THREADS=$NSLOTS`. A job that uses more cores than it asked for
  slows every other job on the node.
- **Ask for what the job needs.** A 24-core request waits for a node with 24 free cores; most short jobs start
  within minutes at 8 or fewer. Memory is not reserved unless you ask (`m_mem_free`, per slot); a program killed with
  exit 137 ran out of memory.
- **Check your limits** with `qquota -u $USER`: a job that will not start is often only waiting for your own
  quota. CRC documents a limit of 50 running jobs per user across all queues.
- **If your login shell is tcsh** (older accounts), a script without `#!/bin/bash` runs under csh, where bash syntax
  fails on the node after the job waited for a slot (`2>&1`, `export`, `$(...)`, `if [ ]`, `for ... do`). Put
  `#!/bin/bash` (or `#$ -S /bin/bash`) first, or check a csh script with `tcsh -n script` before qsub.
- **`qsub -v NAME=a,b` splits the value at the comma.** Write arguments into the script instead.
- **Editing a job script after `qsub` changes nothing**: SGE runs the copy it took at submission. Files the script only
  names (inputs) are read when it runs, so the two get out of step. To change a queued job: `qdel` and submit again,
  with new input files under new names.
- `qdel`-ing a job that others wait on with `-hold_jid` RELEASES them at once. To rewire a chain: `qhold` the
  dependents first, then `qdel`, resubmit, `qalter -hold_jid <new>`, `qrls`.

### "job does not provide an AFS token": do not ask the user to run kinit

```
Unable to run job: job rejected: job does not provide an AFS token.
```
A Claude session cannot run `kinit` (it asks for a password on a terminal the session does not own), and it is not
needed: `qsub` reads the file named by `$KRB5CCNAME`, and that variable often names a cache file that no longer exists
while other cache files are there. Point it at the newest one in the same Bash call as the qsub:
```bash
export KRB5CCNAME=FILE:$(ls -t /tmp/krb5cc_$(id -u)* 2>/dev/null | head -1); qsub job.sh
```
The file is enough; an expired ticket inside it has worked. Only if no `/tmp/krb5cc_<uid>*` exists at all does the user
need to log in again (from their own terminal). (CRC plans to retire AFS in May 2027; this section will change then.)

## 4. After qsub: check at 1 minute and at 15 minutes

- **One minute after qsub:** `qstat -u $USER`. `Eqw` means it failed before running: `qstat -j <id> | grep error`.
  "can't stat() ... Permission denied" with a node name in the path has been a broken node, not your job: keep the job
  off it with `qalter -l 'h=!<node>*' <id>` and `qmod -cj <id>`.
- **Fifteen minutes after it starts:** state `r`; the log is growing at the rate it should; the first result is the
  expected one (the right input file was read, no "error", "nan" or "not found"); output files exist. **CPU time is not
  progress**: a stalled job keeps using CPU. Several jobs here sat for 4-12 hours doing nothing before anyone looked.
- After that, a waiter should stop and report when the log has been silent for about ten times its normal interval.

## 5. Files and space

- **Home (`/users/<netid>`) is 100 GB and cannot be increased.** Builds, data and outputs go in group space
  (`/groups/<PI>/...`, 5 TB shared by the whole group). Check with `quota` and `du -sh <dir>` before anything large.
- `/tmp` on the login node is cleaned of files older than 10 days, and compute nodes cannot see it.
- **Never copy a new version over a program or library that running jobs use** (`cp new old`): the running jobs then
  read the new code and crash ("Bus error", "file too short"). Install as `cp new prog.new && mv prog.new prog`, and keep a
  hard link to the old one (`ln prog prog.keep_<date>`) until those jobs end.
- Do not print credentials (`~/.git-credentials`, API keys, rclone or ssh config) into the session; read them into a
  variable inside the command that uses them.

## 6. HTCondor

CRC's HTCondor pool (submit from `condorfe.crc.nd.edu`) has many cores but mostly runs on idle SGE nodes, so jobs are
evicted when SGE needs the node. Use it only for short jobs (minutes) or jobs that checkpoint and resume.
