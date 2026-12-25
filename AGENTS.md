# Using boat-pool with a coding agent

If someone asks to try boat-pool, use one scratch worker. Have an agent create a file in T3 Code, bring the patch back and verify the file locally. Leave the user's projects alone.

If you're editing boat-pool itself, use the [offline tests](README.md#tests). If you're already on a worker, do the assigned task in its checkout. Neither case needs another sandbox.

## Check what's already there

1. Check `git --version`, `boat --version`, `t3 --version` and `t3 environment link --help`. Look in `~/.t3/bin` and `~/.local/bin` for missing tools.
2. Check `command -v boat-pool` and `boat-pool --help`. Keep existing wrappers intact. If needed, [download and verify the release](README.md#install) for this OS and CPU. For a trial, put the verified binary in a temporary directory on this shell's PATH.
3. Check `boat limits --all`. A fork uses Boat time immediately. The CLI checks for two included hours per running or requested worker. A turn also uses the chosen provider's quota. Respect the user's budget and provider choice.
4. Run `boat-pool status`. Note existing jobs. If the pool isn't configured, follow the setup below. Investigate other errors before changing anything.

## Set up only what's missing

Use a private, stopped template with a verified snapshot, T3 installed and no saved T3 state. Never run tasks on the template. Forks of a development box could inherit credentials, projects and a shared T3 identity.

Check `boat env list` for a dedicated worker environment. Keep secrets, Boat credentials, extra repositories and GitHub access out of the scratch environment. Only pass agent logins the user has authorized for workers. Keep tokens out of prompts and logs.

Reuse a suitable pool as is. If a template or environment is missing, follow [the setup guide](docs/setup.md) with fresh names. A trial doesn't need Tailscale or a background service.

For a new pool, set `TEMPLATE` to the sandbox ID and `WORKERS` to the Boat environment name.

```sh
boat-pool init --template "$TEMPLATE" --environment "$WORKERS"
```

The defaults use a local port forward and `approval-required` access. Don't use `--force` to get past a configuration mismatch. It resets omitted options.

## Try one worker

```sh
boat-pool start @scratch - codex
```

Use `claudeAgent` or `antigravity` instead when requested. Save `jobs[0].job` from the start result as `JOB`. Check that `ok` is true and the job's `phase` is `ready`. On failure, [check for an existing job](#recover-without-starting-a-duplicate).

**Starting a worker doesn't send it a task.** If T3 delegation is available and authorized, use these steps.

1. Match the job's `environment` to a reachable `environmentId` in `t3_environment_links`. The job's `sandbox` is a Boat ID.
2. Call `t3_project_list` for that environment. Match `workspaceRoot` to the job's `checkout`. For a repository, check its identity and starting commit too.
3. Check `orchestrator_capabilities` there. Set `target.environmentId`, `target.projectId`, `target.driverKind` and `target.model` in `delegate_task`. Use the prepared checkout and stay within the link's access. If the requested model is missing, report it.

Otherwise, give the user the linked environment, project and prompt to open in T3 Code. Wait for the turn to finish before collecting.

> Create only `hello.txt` in the checkout root. Write exactly `hello from boat-pool` followed by a newline. Don't commit or start another worker.

Once the turn finishes, run `boat-pool collect "$JOB"`. Set `PATCH` to the returned `patch` path. Inspect the diff and verify it in a fresh directory.

```sh
CHECK=$(mktemp -d) &&
  git init -q "$CHECK" &&
  git -C "$CHECK" apply --check "$PATCH" &&
  git -C "$CHECK" apply "$PATCH" &&
  printf 'hello from boat-pool\n' | cmp - "$CHECK/hello.txt"
```

If the patch contains only the expected file, run `boat-pool close "$JOB"` and confirm `closed` in `boat-pool status`. Closing deletes the fork. Report the patch path, what passed and any resources left behind. Never close someone else's job.

## Use it on a project

In the user's checkout, set `OWNER_REPO` to the trusted GitHub repository's `owner/name`. Verify that GitHub has the commit and the worker can read it. Local edits stay local. This example starts two workers at the same commit.

```sh
boat-pool start "$OWNER_REPO" "$(git rev-parse HEAD)" codex claudeAgent
```

Repeat the T3 steps for each entry in `jobs`, with one task per worker. Collect and review each patch separately. A review can produce an empty patch. Run `git apply --check "$PATCH"` in the intended checkout before applying approved changes. Test the result. Save ignored files and artifacts outside the checkout separately before closing.

## Recover without starting a duplicate

After an interruption or partial start, check `boat-pool status` and the existing T3 task first. Run `boat-pool reconnect "$JOB"` for a paused or disconnected worker. Recheck the link before sending anything. If collection fails, changes are unexpected or the worker is busy, preserve it and report the job ID and any continuing usage.

For ongoing use, offer [Tailscale](docs/tailscale.md) and [automatic patch backups and pausing](README.md#pause-and-resume). The optional service runs on the user's machine and also refreshes the template. After an automatic backup, reconnect and collect manually before closing.
