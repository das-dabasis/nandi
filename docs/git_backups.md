# GitHub code backup

Genie can save code changes as ordinary commits and push to an existing remote
branch at midnight Bangladesh time (UTC+6), while the unlocked app is running.
This service is independent of the E-drive memory backup. It never creates or
switches local branches, automatically merges, rebases, resets, force-pushes,
marks a task complete, creates releases or restores application data.

## Enable once

Restart Genie to load the feature. Open **Settings → GitHub code backup** in Qt,
or the same Settings menu entry in the alternate Tk interface. Choose a registered
project. The panel shows its repository root, actual current branch, remote names
and push destination. Choose the remote, then **Enable nightly for this branch**.
This stores standing authorization for that exact repository, branch and URL.
No authorization is enabled by default. **Commit and push now** uses that same
authorization. **Disable nightly** revokes future automatic and manual runs.

The project must point to a Git repository root with an existing commit and an
existing remote branch. Detached HEADs cannot be enabled. Git identity and remote
authentication must already work on this computer. Genie uses installed Git and
its credential manager; it does not copy API tokens into policy records. Embedded
HTTP URL credentials and remotes with multiple push destinations are rejected.
Changing the configured push URL requires new authorization. The panel verifies
that the branch and destination still match what was displayed before enabling.

## What is committed

The service considers modified/deleted tracked files and untracked files allowed
by Git ignore rules. It stages explicit paths, never the entire working tree.
Only eligible source/document/configuration formats are included: Python, QML,
common web/language source, Markdown, text, configuration, SQL, shell/batch scripts,
SVG, Git configuration files and common build/license files. Binary archives,
databases, media and executables are excluded. Files of 50 MiB or larger require
manual review and stop the operation before staging.

Runtime/data/log/cache/environment/artifact/backup/build directories are excluded
even when their contents are already tracked. Environment backup folders whose
names start with `.venv` are excluded too. Known credential/configuration filenames
are excluded; source files such as `tests/test_password.py` remain eligible.
This is a source backup policy, not a secret scanner: credentials embedded in code
must still be removed. Existing commits are not cleaned or rewritten by this feature.
The exclusions live in `development/git_backup.py`; unsupported asset formats
remain local and should be committed manually when appropriate.

Changes across the selected repository are eligible, including code outside Genie
when Genie is housed inside a larger project. These are progress/WIP commits,
not release certification. Existing Git hooks still run. No tests are run nightly
and no earlier test result is presented as evidence for a new checkpoint.

## Concurrency and failures

Genie's code-edit engines and the Git backup worker acquire the same cross-process
repository lock in the Git common directory. Only one such Genie operation can
run at a time, conservatively including linked worktrees. The worker checks for
conflicts, merge/rebase/cherry-pick/bisect operations and staged work before staging.
Existing staged changes are left untouched and defer the backup. It checks source
fingerprints, branch, HEAD and the staged path set again before committing. An
external change detected during staging leaves staged work available for review;
the service does not unstage or discard it automatically. The lock coordinates
Genie operations, not external editors or Git clients; use them when Genie is idle.

Git network commands are noninteractive and have a 90-second timeout. The service
first saves eligible code locally, then checks the remote branch. If it already
matches the local commit, it avoids another push. Otherwise it performs a normal
push with an explicit branch refspec and tag following disabled, then independently reads the push destination
and verifies the exact commit. Divergence or connectivity/authentication failure
preserves the local commit. No automatic pull, merge or history rewrite occurs.
The panel distinguishes the last local checkpoint from the last verified remote
backup and shows recent operation phases and failures. Empty commits are avoided.

## Scheduling and recovery

The in-app scheduler checks every 30 seconds. During the first ten minutes after
midnight it queues that day's authorized backup. Busy or failed jobs retry at most
every five minutes for the rest of the same day, until a remote verification
succeeds. A computer asleep or an app closed throughout the midnight window skips
that day's schedule unless it was already queued. Pending same-day authorization
can continue after reopening Genie. A manual run does not consume the nightly run.
No Windows scheduled task or Codex automation is created. Closing/restarting Genie
waits for its active backup workers to finish, so a slow network can delay exit.

Policies and operation phases are stored in additive tables in Genie's existing
SQLite database and therefore travel with its local memory backup. On startup,
unfinished operations are reconciled against actual repository state and marked
interrupted. Recovery itself does not replay Git writes. Later authorized manual
or scheduled jobs inspect afresh and verify the remote before pushing existing
commits, covering a push that succeeded just before an interruption. Staged work
from an interrupted or rejected commit requires review rather than blind replay.

## Integration and tests

`app.py` owns the service lifecycle. Qt bridge and Tk dialog submit background
actions. `GitBackupStore` stores standing policy and operation history;
`GitBackupService` owns Git and scheduling; `repository_operation` provides the
shared lock. Existing task/session records continue to hold development objectives,
results and next steps. Branch transitions and branch-specific task execution are
separate future work, not enabled by this backup manager. Trading execution is
neither imported nor controlled by the service.

Tests use isolated working trees and bare local remotes to verify real commits,
pushes, exclusions, staged-work preservation, branch/remote authorization,
divergence, push failures/retries, shared locking, midnight scheduling and
interruption recovery. No test writes to a user's GitHub repository.
