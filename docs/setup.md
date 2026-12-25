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

```sh
boat env new pool-base
boat env new pool-workers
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

Use Python 3.11 or newer on the worker. Wait for a verified snapshot before starting a worker. If the snapshot expires, rebuild it and update your config with `boat-pool init --force --template "$TEMPLATE" --environment pool-workers`. Never publish the snapshot.

## 3. Choose worker permissions

For a public repository, Git can fetch over HTTPS without your GitHub credentials. If you want Boat to pass your configured agent logins to workers, enable that explicitly:

```sh
boat env set pool-workers --agents-credentials true --github false --secrets false --boat-credentials false
```

`boat-pool start` refuses an environment that passes secrets or Boat credentials, or that adds repositories. A worker with Boat credentials could control your other sandboxes.

For `antigravity`, boat-pool enables the provider in T3. If the template holds an Antigravity CLI sign-in, workers reuse it. Such a template contains a credential, so never share it or its forks.

Check that your provider is installed and authenticated in the worker before assigning a task. Private repositories also need read access to the target repository. Review the scope of any GitHub access you grant. Keep personal files, production secrets and unrelated repositories out of this environment.

Return to the [first run](../README.md#first-run) with your template ID.
