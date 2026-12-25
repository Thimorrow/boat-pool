# boat-pool

Give two coding agents the same starting commit and a machine each. Open both in T3 Code, then bring their changes back as separate Git patches.

I use this when I want to try two approaches to a bug without having either agent touch my working tree.

```sh
# From a GitHub checkout, after setup
boat-pool start owner/repo "$(git rev-parse HEAD)" codex claudeAgent
```

Each worker gets a fork of your Boat template. The CLI checks out the requested commit, starts T3 Code on the worker and connects it to your machine through a local port forward, or through [Tailscale](docs/tailscale.md) if you set it up. **You give each agent its task in T3 Code.** Starting a worker alone uses Boat time.

## Install

Choose the archive for your machine. The CLI is written in [Blood](https://github.com/anomalyco/blood) and ships as a native executable. You still need Git, Boat and T3 Code on your PATH.

| Host | Archive |
| --- | --- |
| Apple Silicon | `boat-pool-macos-arm64.tar.gz` |
| Linux x86-64 | `boat-pool-linux-x86_64.tar.gz` |
| Linux ARM64 | `boat-pool-linux-arm64.tar.gz` |

Download the build artifact for your platform, unzip it and locate the archive and its matching `.sha256` file. In an empty directory containing those two files, run:

```sh
shasum -a 256 -c boat-pool-*.tar.gz.sha256
tar xzf boat-pool-*.tar.gz
./boat-pool --help
```

Put the executable on your PATH. Check for an existing `boat-pool` first. The macOS build is not notarized. If you prefer to build locally, install [Blood 0.0.23](https://github.com/anomalyco/blood/releases/tag/v0.0.23) and run `./scripts/build.sh` from the source checkout. This puts the executable in `dist/`.

## First run

Sign in to Boat and [prepare a private template](docs/setup.md) once. Set `TEMPLATE` to its sandbox ID.

```sh
boat-pool init --template "$TEMPLATE" --environment pool-workers
boat-pool start @scratch - codex
boat-pool status
```

Open the linked environment in T3 Code. The provider name is a label for your task. It does not configure or restrict T3. Select Codex and ask it to create a file called `hello.txt` containing one line. Once the turn finishes, use the job ID from `status`:

```sh
boat-pool collect "$JOB"
```

Open the printed patch and look for the new file. Save anything else you want from the worker before running `boat-pool close "$JOB"`. Closing deletes that fork.

## Working on a repository

Use a commit the worker can fetch from GitHub. Local edits and unpushed commits stay on your machine. If the worker is paused or your connection drops, run `boat-pool reconnect "$JOB"` and check the existing thread before assigning the task again.

Collect each job separately. Review the patch in a clean checkout at the starting commit:

```sh
git apply --stat "$PATCH"
less "$PATCH"
git apply --check "$PATCH"
git apply "$PATCH"
```

Run the project's tests before keeping the changes. Two patches made against the same commit may overlap. Check the second one again after applying the first.

A patch captures the working tree, including new non-ignored files and binary changes. It leaves out ignored files, files outside the checkout, other branches and commit history. Copy any build artifacts you need separately. Treat patches as private. Even an untracked file can contain a token.

## Pause idle workers

```sh
boat-pool service install
```

This runs `boat-pool sweep` every minute, with launchd on macOS or a systemd user timer on Linux. For each open job, a sweep:

- stores the changes as a patch and stops the sandbox once the worker has been idle for five minutes
- extends a worker that is still busy ten minutes before Boat would stop it, as long as your plan has two hours left
- removes the T3 link of a worker that has stopped

An unfinished T3 run or a process running in the checkout counts as busy, so a forgotten dev server keeps a worker awake. If the patch cannot be stored, the worker keeps running until its lifetime ends, and `status` shows the reason. A sweep never deletes a worker.

`boat-pool reconnect "$JOB"` brings a paused worker back with its files and threads. `boat-pool touch "$JOB"` restarts the five minutes. `close` still asks you to run `collect` yourself first. An automatic patch does not count as reviewed.

Boat keeps a stopped sandbox for 14 days, and that includes your template. Twice a day the sweep checks its age. After 12 days it starts the template for a moment, checks it and stops it again. This uses a few minutes of Boat time. `boat-pool maintain` does the same check by hand.

The service remembers the PATH from when you installed it. Install it again after moving `boat-pool`, `boat` or `t3`. If you start `boat-pool` through a wrapper script, let the wrapper export its own absolute path as `BOAT_POOL_PROGRAM`, and the service runs that instead. `boat-pool service remove` turns it off. It only works while your machine is awake.

## Operations

Commands print JSON. Read `jobs[].job` for the job ID and `jobs[].sandbox` for the Boat ID. A failed batch may still have created workers. Check `status` and reconnect individual jobs before retrying.

Configuration lives in `~/.config/boat-pool/config.json`. Job records and patches live under `~/.local/state/boat-pool/jobs/`. The CLI respects `XDG_CONFIG_HOME` and `XDG_STATE_HOME`. Keep both directories until you have closed all jobs.

Set defaults with `boat-pool init`. Running it again needs `--force` and replaces all options below except `environments`.

| Option | Meaning |
| --- | --- |
| `--access LEVEL` | What your agents may do on a worker. Default `approval-required`. Use `full-access` for unattended work. |
| `--tailscale FILE` | Connect new workers through [Tailscale](docs/tailscale.md). |

To give single repositories their own Boat environment, add them to `config.json`:

```json
"environments": [{ "repo": "owner/repo", "environment": "with-github-access" }]
```

Before deleting a launched worker, it checks ownership, active T3 runs and the patch against the local copy. Stop other writers first. A background process can still change files during shutdown.

## Tests

After building, run the offline suite with Python 3.11+:

```sh
BOAT_POOL_BIN="$PWD/dist/boat-pool" python3 -m unittest discover -s tests
```

The tests use temporary Git repositories and local stand-ins for Boat and T3. The CLI itself needs no local Python installation. It sends a Python helper to each Linux worker.

## Limits

- Workers request a two-hour lifetime, and a pool runs at most ten at a time. Budget for each fork and check Boat directly if a start is interrupted.
- The port forward, the tailnet link and the idle service all need your machine online.
- Use trusted repositories and a dedicated Boat environment. Code running on a worker can read credentials available to that worker. See [setup and access](docs/setup.md).
- This is an independent project. The integration depends on the Boat CLI and T3 Code's CLI and local database schema.

[MIT](LICENSE)
