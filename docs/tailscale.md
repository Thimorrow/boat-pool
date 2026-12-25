# Connect through Tailscale

By default each worker needs a port forward from your machine. With Tailscale, a worker joins your private network instead. Its T3 address then also works from your other devices in the tailnet, for example your phone. Each device still has to pair with T3.

## 1. Prepare the tailnet

- Enable MagicDNS.
- Add the tag `tag:boat` and allow your own devices to reach it on TCP port 3773. Do not give the tag access to your other devices.
- Create an OAuth client that may write auth keys for `tag:boat`.

A matching part of the policy file:

```json
"tagOwners": { "tag:boat": ["autogroup:admin"] },
"grants": [{ "src": ["autogroup:member"], "dst": ["tag:boat"], "ip": ["tcp:3773"] }]
```

## 2. Store the credentials

Create a file outside any repository and make it private with `chmod 600`:

```sh
TS_CLIENT_ID=...
TS_CLIENT_SECRET=...
TS_TAILNET_ID=...
# TS_TAG=tag:boat
```

With Tailscale connected on your machine, this prints the tailnet ID:

```sh
tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["CurrentTailnet"]["StableID"])'
```

## 3. Turn it on

```sh
boat-pool init --force --template "$TEMPLATE" --environment pool-workers --tailscale "$HOME/.config/boat-pool/tailscale.env"
```

New workers now use Tailscale. Existing jobs keep the connection they started with. To go back, close all Tailscale jobs first, then run the command without `--tailscale`. Until then, `reconnect` needs the credentials file.

## What reaches the worker

The OAuth credentials stay on your machine. For each worker, boat-pool requests a key that works once and expires after five minutes. The worker reads it from a file that is deleted right after sign-in. The node is ephemeral and keeps its state in memory, so it leaves the tailnet when the worker is closed or paused. Tailscale runs in user space and forwards only port 3773.

Workers need the x86-64 build of Tailscale 1.106.6. boat-pool downloads it and checks its SHA-256. To save that step on every start, keep the binaries in your template under `~/.local/boat-ts`, together with a `binaries.sha256` file made by `sha256sum tailscale tailscaled`. Do not sign in on the template.
