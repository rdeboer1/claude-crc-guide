# For Claude: set this user up to work cleanly on the ND CRC

The user handed you this package so that you and every later Claude session in their account run cleanly on the Notre
Dame CRC cluster: heavy work goes to the SGE queue, nothing is left running, the shared login node and disks stay healthy.
`README.md` explains why (real incidents); `skills/crc-cluster-jobs/SKILL.md` is the working how-to. Do the steps in
order. Each ends on a check; a step is done only when its check holds.

## Rules for this session, starting now

Until the setup is finished you work without the guard hook, so hold yourself to its rules: keep every command short
(under a few minutes) and bounded, search only inside named directories with `-maxdepth` and `timeout 60`, start no wait
loops, and stop anything you start by pid.

## 1. Look at the account

Run, and keep the answers for the report:
```bash
hostname; id -un; getent passwd $(id -un) | cut -d: -f7     # machine, netid, login shell (bash or tcsh)
quota 2>/dev/null | tail -3                                  # home usage against its 100 GB
ls -d /groups/*/ 2>/dev/null | head -20                      # group spaces this account can see
ls ~/.claude/settings.json ~/.claude/CLAUDE.md 2>&1          # what Claude config exists already
ls -t /tmp/krb5cc_$(id -u)* 2>/dev/null | head -1            # a Kerberos cache file (qsub needs one)
```
Ask the user which group space is theirs (`/groups/<PI>`) and where their working directory should be, e.g.
`/groups/<PI>/user/<netid>/`. Done when you know the login shell, home usage, and the working directory.

## 2. Install (with the user's consent)

```bash
bash <this folder>/install.sh            # dry run: lists every change, changes nothing
```
Show the user that list in plain words: two hooks in `~/.claude/settings.json` (backed up first), the
`crc-cluster-jobs` skill, the cluster rules appended to `~/.claude/CLAUDE.md` (backed up first), and a report timer that
never kills anything. On their OK:
```bash
bash <this folder>/install.sh --apply
```
Done when the output ends with `42 passed, 0 failed` and names the settings, CLAUDE.md and timer results. If the timer
line says `systemctl --user` is not available, tell the user the report will not run by itself (they can run
`~/.claude/hooks/stale_procs.py --print`).

## 3. Clean up what is already running

```bash
/usr/bin/python3 ~/.claude/hooks/stale_procs.py --print
qstat -u $(id -un) 2>/dev/null | head -30
```
Show the user any flagged process and any job in `Eqw`. Stop only what the user says to stop, by pid
(`kill <pid>; sleep 1; ps -p <pid>`), and jobs with `qdel <id>`. Done when every flagged item is stopped or the user has
said to keep it.

## 4. Fix the account-specific traps

- Login shell `tcsh`: job scripts need `#!/bin/bash` as the first line (or `#$ -S /bin/bash`), or csh syntax throughout.
  Tell the user; nothing to change.
- Home above ~70 GB: list the largest directories (`du -sh ~/* 2>/dev/null | sort -h | tail`) and suggest moving builds,
  data and outputs to the group working directory. Move nothing without the user's word.
- No Kerberos cache file: `qsub` will be refused with "job does not provide an AFS token" until the user logs in again
  from their own terminal (a Claude session cannot run `kinit`).

## 5. Report and restart

Tell the user, briefly: what was installed (and the backups' names), what was found and stopped, the traps from step 4,
and three habits from `README.md` section 3 that matter most for them. Then ask them to **restart Claude** (exit, then
`claude`, or `claude --resume`): hooks and CLAUDE.md are read at session start. In the new session, a test command
`find / -name x` must be blocked by `bash_guard`; that is the check that the setup works.
