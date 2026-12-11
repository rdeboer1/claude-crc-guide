
## Working on the ND CRC cluster (shared login node, SGE queue)

- The login node is shared with everyone. Anything expected to take more than 10 minutes, anything multi-threaded, and
  anything memory-heavy goes to the SGE queue (`qsub`), not the login node. At most ~20 minutes of login-node computing
  per hour in total. Set `OMP_NUM_THREADS=1` for what does run on the login node. When unsure, time a small piece first.
- Never search the whole filesystem (`find /`, `grep -r` over `/`, `du` over `/groups`). Search inside the project
  directory with `-maxdepth`, wrapped in `timeout 60`.
- Nothing may be left running. Every wait loop has a time limit (`timeout 24h bash -c '...'`) and waits on a pid or job id,
  never on `pgrep -f`. Prefer background commands the harness tracks. Stop your own watchers when their job is done.
- Stop a process by pid and check it is gone (`kill <pid>; ps -p <pid>`); never `pkill -f`. Never delete the log of a
  process that may still be running. Start programs that might prompt with `< /dev/null`.
- Only stop or change your own session's processes and jobs; for anything else, ask me.
- Submit jobs from a shared directory (`/groups/...` or home), never from `/tmp` or the scratchpad. Job scripts start with
  `#!/bin/bash` and set `OMP_NUM_THREADS=$NSLOTS`. Ask for the cores and memory the job needs (8 or fewer cores starts
  sooner). Check `qstat` one minute after `qsub`, and check every job 15 minutes after it starts: the log is advancing and
  the first result is right. CPU time is not progress.
- On "job does not provide an AFS token", do not ask me to run kinit: export
  `KRB5CCNAME=FILE:$(ls -t /tmp/krb5cc_$(id -u)* | head -1)` in the same command as `qsub`.
- Large files (builds, data, outputs) go in group space, not home (100 GB, cannot be raised). Check `quota`.
- Details: the `crc-cluster-jobs` skill.
