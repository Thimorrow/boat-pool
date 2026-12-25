# boat-pool

Run Codex, Claude or Antigravity side by side in T3 Code. Each worker gets its own Boat sandbox forked from your private template. You get a separate, verified Git patch from each worker.

I use it to try two fixes for the same bug without either agent touching my working tree.

```sh
# After setup, from a clone of this repository
boat-pool start Thimorrow/boat-pool "$(git rev-parse HEAD)" codex claudeAgent
```

Both workers fetch the same commit from GitHub. `start` launches T3 Code on each worker and links it to your machine. **Choose the agent and send the prompt in T3 Code.** Each fork uses Boat time immediately.

Already using Boat? Give your coding agent [AGENTS.md](AGENTS.md) and ask it to try one scratch worker, show you the patch and close the worker.

## Install

boat-pool is a native CLI written in [Blood](https://github.com/anomalyco/blood). Put Git, `boat` and `t3` on your PATH.

From the [latest GitHub release](https://github.com/Thimorrow/boat-pool/releases/latest), download `SHA256SUMS` and one archive into an empty directory.

| Host | Archive |
| --- | --- |
| macOS on Apple silicon | `boat-pool-macos-arm64.tar.gz` |
| Linux x86-64 | `boat-pool-linux-x86_64.tar.gz` |
| Linux ARM64 | `boat-pool-linux-arm64.tar.gz` |

In that directory, verify the archive you downloaded.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS
```

On Linux you can use `sha256sum --ignore-missing -c SHA256SUMS`. Continue only if your archive shows `OK`. The macOS binary is not notarized.

```sh
tar -xzf boat-pool-*.tar.gz boat-pool
mkdir -p "$HOME/.local/bin"
mv -i boat-pool "$HOME/.local/bin/"
export PATH="$HOME/.local/bin:$PATH"
boat-pool --help
```

## First run

Sign in to Boat and [prepare a private template and worker environment](docs/setup.md). Set `TEMPLATE` to the stopped sandbox ID.

**Never publish the template or share its forks.** Worker code can read any credentials you provide, including agent logins and GitHub tokens. Use trusted repositories and a dedicated Boat environment. `start` refuses environments that forward secrets or Boat credentials, or add repositories.

Try an empty Git repository first.

```sh
boat-pool init --template "$TEMPLATE" --environment pool-workers
boat-pool start @scratch - codex
boat-pool status
```

Open the linked environment in T3 Code. Confirm Codex is signed in and ask it to write one line to `hello.txt`. When it finishes, set `JOB` to `jobs[].job` from the status JSON.

```sh
boat-pool collect "$JOB"
```

Check the file named in `patch` for `hello.txt`. Once you've saved everything you need, `boat-pool close "$JOB"` deletes the fork and keeps the patch.

## Work on a repository

Use `boat-pool start OWNER/REPO SHA PROVIDER...` with a 40-character lowercase commit ID available on GitHub. Local edits and unpushed commits stay local.

Each provider name (`codex`, `claudeAgent`, `antigravity`) labels one job. Repeat a name to compare two runs of the same agent. `antigravity` also enables the provider in T3.

Run `collect` per job. It verifies the patch size and SHA-256 against the worker's copy. Set `PATCH` to the returned path. Review it in a clean checkout at the starting commit.

```sh
git apply --stat "$PATCH"
less "$PATCH"
git apply --check "$PATCH"
```

Apply your choice with `git apply "$PATCH"` and run the project's tests. Recheck any overlapping patches before applying them.

**Keep patches private.** Even an untracked file can contain a token. A patch captures working tree changes since the starting commit, including binaries, new non-ignored files and force-added files. It omits ignored untracked files, files outside the checkout, other branches and commit history. Copy artifacts separately.

Stop other writers before closing. `close` checks ownership, activity and patch contents, but a process can still change files during shutdown.

## Pause and resume

`boat-pool service install` schedules `boat-pool sweep` about once a minute via launchd or a systemd user timer. Keep your machine awake and online. `boat-pool service remove` disables it.

After five idle minutes, a sweep can pause a worker. It saves a local patch before stopping and unlinking the worker. Active T3 runs and dev servers can keep it awake. If saving fails, the sweep leaves it running and `status` shows the error. Sweeps never delete workers.

- `boat-pool touch "$JOB"` resets the idle timer.
- `boat-pool reconnect "$JOB"` resumes a paused worker or repairs a connection. Check the existing thread before repeating a task.

Reconnect before collecting or closing a paused worker. `close` requires a matching manual `collect`, even after an automatic save.

Boat keeps stopped sandboxes for 14 days. The service checks the template every 12 hours. After 12 days it briefly resumes and stops the template, using Boat time to refresh the snapshot. Run `boat-pool maintain` to check now.

## Configuration

`boat-pool init` writes `~/.config/boat-pool/config.json`. Change settings with `init --force`. It preserves the pool ID and repository overrides, but resets omitted options.

- `--access` sets permissions for new T3 links. Choose `read-only`, `approval-required` (default), `auto-accept-edits`, `auto` or `full-access`.
- `--tailscale FILE` switches new workers from local port forwarding to [Tailscale](docs/tailscale.md). Use an absolute path to the private credentials file. Keep it configured to reconnect those jobs.

To give a repository its own Boat environment, merge this into `config.json`.

```json
{"environments": [{"repo": "owner/repo", "environment": "with-github-access"}]}
```

Jobs and patches live under `~/.local/state/boat-pool/jobs/`. The CLI respects `XDG_CONFIG_HOME` and `XDG_STATE_HOME`. Keep both directories until all jobs are closed.

## Limits

- Each pool runs up to ten workers. Starts and resumes require two subscription hours per worker, including those already running. In the last ten minutes, a sweep can extend a busy worker if two hours remain on the plan.
- A failed start can leave workers running. Check `boat-pool status` and Boat before retrying. Use `reconnect` to finish an interrupted start.
- Activity checks depend on the worker's T3 database schema.

## Tests

From a source checkout with [Blood 0.0.23](https://github.com/anomalyco/blood/releases/tag/v0.0.23) and Python 3.11+, build and run the offline suite.

```sh
./scripts/build.sh
BOAT_POOL_BIN="$PWD/dist/boat-pool" python3 -m unittest discover -s tests
```

The tests use temporary Git repositories and local stand-ins for Boat, T3 and Tailscale. An end-to-end macOS run on 2026-12-25 covered startup over Tailscale, a Codex task, automatic pause, resume, collection and close. Linux builds have passed the offline suite only.

[MIT](LICENSE). Independent project. No affiliation with Boat, T3 Code or Tailscale.
