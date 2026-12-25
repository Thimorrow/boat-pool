# Preparing a Boat template

A template is a stopped Boat sandbox with the tools you want on every worker. Build it from an empty environment. Keep project checkouts, sign-ins and T3 session state out of the snapshot.

## 1. Check your local tools

```sh
export PATH="$HOME/.t3/bin:$HOME/.local/bin:$PATH"
boat --version
boat limits --all
t3 --version
t3 environment link --help
```

Check that your T3 CLI supports pairing from stdin with `--from -`. Use compatible versions of T3 on both machines. Creating a template and starting workers consume Boat time.

## 2. Prepare the snapshot

Pick unused names for the two environments. If you already have a suitable stopped template, keep it and create only the worker environment. A template created with [`--no-env`](https://docs.boat.dev/cli-reference) cannot pass agent logins to its forks through a Boat environment.

```sh
boat env new pool-base --safe-for-third-parties true
boat env new pool-workers --safe-for-third-parties true
boat new --environment pool-base --name pool-template --ttl 1800
```

Set `TEMPLATE` to the sandbox ID printed by Boat. The following commands run inside that sandbox. Review the [T3 installer](https://t3.codes/install.sh) before running it.

```sh
export TEMPLATE=bx_REPLACE_ME
boat exec "$TEMPLATE" 'curl -fsSL https://t3.codes/install.sh -o /tmp/install-t3.sh && sh /tmp/install-t3.sh'
boat exec "$TEMPLATE" '~/.local/bin/t3 --version && git --version && python3 --version && command -v bash'
boat stop "$TEMPLATE"
boat info "$TEMPLATE"
```

Use Python 3.11 or newer on the worker. Wait for a verified snapshot before starting a worker. If the snapshot expires, rebuild it and update the template ID using [your current settings](../README.md#configuration). Never publish the snapshot.

## 3. Choose worker permissions

The [Safe for third parties setting](https://docs.boat.dev/environments/access) overrides the individual credential switches. If you want trusted workers to use your configured agent logins, change only the new worker environment. Keep GitHub access, secrets and Boat credentials off for the first run.

```sh
boat env set pool-workers --safe-for-third-parties false --agents-credentials true --github false --secrets false --boat-credentials false
```

Check the effective settings with `boat env list`. `start` refuses an environment that passes secrets or Boat credentials, or adds repositories. A worker with Boat credentials could control your other sandboxes.

For `antigravity`, boat-pool enables the provider in T3. If the template holds an Antigravity CLI sign-in, workers reuse it. Such a template contains a credential, so never share it or its forks.

Check that your provider is installed and authenticated in the worker before assigning a task. Private repositories also need read access to the target repository. Review the scope of any GitHub access you grant. Keep personal files, production secrets and unrelated repositories out of this environment.

## 4. Pause idle workers (optional)

For a trial, skip this step. For ongoing use, [initialize the pool](../README.md#first-run) first and install the service from a permanent location.

```sh
boat-pool service install
```

The service remembers the PATH from this moment. Install it again after you move `boat-pool`, `boat` or `t3`. If you start `boat-pool` through a wrapper script, let the wrapper export its own absolute path as `BOAT_POOL_PROGRAM`, and the service runs the wrapper. Its log is `~/.local/state/boat-pool/sweep.log`.

Return to the [first run](../README.md#first-run) with your template ID.
