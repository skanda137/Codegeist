# Deploying the public demo on a plain VM

Status tags: **VERIFIED** = I ran it. **INFERRED** = follows from docs or code, not run. **UNKNOWN** = not
checked. Everything in this file that touches the VM is INFERRED or UNKNOWN: no systemd unit, service user
or public address has been tried. The offline tests and `check_isolation.py` were run in WSL2 (VERIFIED there).

The demo is `demo/server.py` (FastAPI). A request can pick only an allowlisted case and `replay` or `live`.
Live mode runs `files-c/section-c/cli.py`, which runs every repo and test command in the bubblewrap sandbox
(`files-c/section-a/sandbox_client.py`): read-only root, no network, private `/tmp`, `$HOME` hidden, secret-looking
variables removed, 120 s per command, a 300 s wall clock per job. The sandbox sets no memory or process caps;
the systemd unit's `MemoryMax` and `TasksMax` are the only ones. The key never leaves the service's environment.

## 0. What you need

- An Ubuntu 22.04 or 24.04 VM you can SSH into, with outbound HTTPS to Nebius Token Factory.
- A Token Factory key, **freshly issued** (a key that has been pasted into a chat or a file must be revoked first).
- Port 8000 reachable (cloud firewall / security group), or a reverse proxy in front. TLS is not set up here.

## 1. Packages and the service user

```bash
sudo apt-get update
sudo apt-get install -y python3-venv git bubblewrap
sudo adduser --system --group --home /home/vtga --shell /bin/bash vtga
```

## 2. Check that the sandbox can work here (do this before anything else)

`bwrap` needs unprivileged user namespaces, which many PaaS hosts and some hardened images block.

```bash
sudo -u vtga -H bash -c '
  bwrap --version &&
  unshare -U true && echo "unshare -U: ok" &&
  bwrap --ro-bind /usr /usr --ro-bind /bin /bin --ro-bind /lib /lib --ro-bind /lib64 /lib64 \
        --proc /proc --dev /dev --unshare-all --die-with-parent -- /bin/true && echo "bwrap sandbox: ok"'
```

All three lines must print. If the last one fails with `setting up uid map: Permission denied` on Ubuntu 24.04,
the AppArmor restriction on user namespaces is the likely cause (INFERRED). Decided: lift it on the VM, the same
line the CI workflow runs (`.github/workflows/tests.yml`), and keep it across reboots:

```bash
sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
echo 'kernel.apparmor_restrict_unprivileged_userns=0' | sudo tee /etc/sysctl.d/60-vtga-userns.conf
```

This is a host setting: it lets any local user create user namespaces (a larger kernel attack surface for local
users), and changes nothing inside the sandbox. The narrower alternative is an AppArmor profile that allows only
`/usr/bin/bwrap`. Then rerun the three checks above. If it still fails, **stop**: the live path must not be offered without the sandbox. `cli.py` has no unsandboxed
mode, so a live run would fail rather than run unsandboxed (INFERRED from the code).

## 3. Code and venv (venv under the service user's home)

```bash
sudo -u vtga -H git clone --branch demo-site https://github.com/<owner>/<repo>.git /home/vtga/vtga
sudo -u vtga -H python3 -m venv /home/vtga/venv
sudo -u vtga -H /home/vtga/venv/bin/pip install -r /home/vtga/vtga/demo/requirements-dev.txt
```

`demo/requirements.txt` pulls in the root `requirements.txt`, so `pytest` and `coverage` are installed on purpose:
the sandboxed verification runs them with this venv's Python. The sandbox hides `$HOME` but binds a venv under it
back in, read-only. The venv must be under `$HOME`: under `/tmp` the sandbox client refuses to start.

## 4. Run the offline tests (no key, no network, no model)

```bash
sudo -u vtga -H bash -c 'cd /home/vtga/vtga && /home/vtga/venv/bin/python -m pytest -q -p no:cacheprovider files-c eval demo/tests'
```

Expect all tests to pass. This is the command that was run in WSL2 for this branch.

## 5. Seed the cases

```bash
sudo -u vtga -H /home/vtga/venv/bin/python /home/vtga/vtga/demo/seed.py
```

This builds `demo/seed_out/` (git-ignored): local repos and diffs. A live run clones from these local paths
because the sandbox has no network.

## 6. The key and settings, outside the repo

```bash
sudo install -m 0600 -o root -g root /dev/null /etc/vtga-demo.env
sudoedit /etc/vtga-demo.env
```

**`root:root 0600`, not group-readable by `vtga`.** systemd reads `EnvironmentFile` as root before it switches to
the service user, so the service still gets the key (INFERRED from systemd's documented behaviour; not run on a VM).
Generated tests run as `vtga`, and the sandbox mounts `/etc` read-only. A file `vtga` could read, a generated test
could read too, and print the key into a failure message shown on the page.

File contents (type them in the editor; do not pass the key on a command line, so it stays out of shell history).
`cli.py` refuses to start without the base URL and one model ID per attempt tier:

```
TOKEN_FACTORY_API_KEY=<paste here>
TOKEN_FACTORY_BASE_URL=https://api.tokenfactory.nebius.com/v1/
TOKEN_FACTORY_MODEL_NANO=nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B
TOKEN_FACTORY_MODEL_SUPER=nvidia/nemotron-3-super-120b-a12b
TOKEN_FACTORY_MODEL_ULTRA=nvidia/Nemotron-3-Ultra-550b-a55b
VTGA_REPO_URL=https://github.com/<owner>/<repo>
```

Do not create a `.env` inside the checkout. `generator.py` reads a repo-root `.env` if one exists; variables
already in the environment win (VERIFIED from the code).

## 6b. Check the sandbox isolation, as the service user (required)

Run this after step 6, with the key file in place, and before step 8:

```bash
sudo -u vtga -H bash -c 'cd /home/vtga/vtga && /home/vtga/venv/bin/python demo/deploy/check_isolation.py'
```

It plants a random canary as `TOKEN_FACTORY_API_KEY` in its own environment. Then it runs a probe through the
same sandbox generated tests use. All three lines must say PASS:

- **(a)** the probe's environment has no `TOKEN_FACTORY_*` variable;
- **(b)** no `/proc/*/environ` the probe can read contains the canary;
- **(c)** `/etc/vtga-demo.env` cannot be opened. On the VM this must say **permission denied**. "does not exist"
  means step 6 was skipped.

If anything says FAIL, do not start the service.

## 7. Record the replays (once, real model calls, at most 40)

Do this on a trusted machine (your WSL), then commit `demo/replays/*.json`. On the VM `vtga` cannot read the
root-only key file, which is the point. Export the five `TOKEN_FACTORY_*` variables in that shell only, then:

```bash
python demo/seed.py
python demo/record_replays.py --check     # no model calls
python demo/record_replays.py             # real calls, writes demo/replays/*.json
```

The recorder refuses to run without the key, refuses a dirty working tree (the replay states a commit), and stops
starting new cases once its upper-bound estimate of model calls (2 x tests generated) reaches 40.

## 8. Install and start

```bash
sudo cp /home/vtga/vtga/demo/deploy/vtga-demo.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now vtga-demo
sudo systemctl status vtga-demo --no-pager
```

## 9. Check it

```bash
curl -s localhost:8000/healthz             # {"ok":true,"live_available":true,...}
curl -s localhost:8000/api/cases
curl -s -X POST localhost:8000/api/run -H 'content-type: application/json' -d '{"case_id":"billing-toy","mode":"replay"}'
```

A live run spends model calls and counts against the caps (3 per IP per hour, 60 per day, one at a time):

```bash
curl -s -X POST localhost:8000/api/run -H 'content-type: application/json' -d '{"case_id":"billing-toy","mode":"live"}'
# then poll: curl -s localhost:8000/api/run/<id>
```

**Public reachability** (open the port, then from a different network): `curl -s http://<vm-ip>:8000/healthz`.
UNKNOWN until you do it.

## 10. Optional hardening (INFERRED, not tested)

- The sandboxed code has no network at all, so it cannot reach the cloud metadata endpoint. The server process itself
  can (it needs the network to call Token Factory). To block it for the service user:
  `sudo iptables -A OUTPUT -d 169.254.169.254 -m owner --uid-owner vtga -j REJECT` (persist it your usual way).
- The sandbox sets no process or memory limits of its own. `TasksMax=256` and `MemoryMax=2G` in the unit bound the
  whole service, including a fork bomb in a generated test. Do not run other workloads as `vtga`.

## 11. Adding cases

`demo/allowlist.json` holds at most 6 cases. For each new one:

1. Add a builder to `demo/seed.py` that writes a **local** repo and a diff file under `{seed_dir}/<id>/` (local, because
   the sandbox has no network; the allowlist loader rejects `--repo-url` values with a URL scheme).
2. Add an entry: `id`, `label`, `kind` (`seeded` | `pr` | `constructed`), and `cli_args` using only `--repo-url`, `--ref`,
   `--diff-file`, `--changed-files`, `--max-attempts`, `--repo-path`. Pin an exact `--ref` SHA.
3. `python demo/record_replays.py --check`, then record.

Live runs never pass `--install-deps`, so a case can use only what the venv has (pytest, coverage, the standard
library).

## 12. Static fallback for GitHub Pages

```bash
python demo/build_replay_site.py --repo-url https://github.com/<owner>/<repo>
```

writes `docs/replay/` (plain HTML, no JavaScript, no server). In the repo settings, serve Pages from the `/docs`
folder; the page is then at `/replay/`. It exits non-zero if there are no recorded replays, rather than publishing an
empty site.

## Not verified (read before announcing a URL)

- The VM, the service user and systemd: the unit file was only syntax-checked with `systemd-analyze verify`.
- Public reachability, TLS, the reverse proxy.
- The live path with a **real** key. Offline, the server's exact argv was run against the real `cli.py` with
  `--generator stub` (VERIFIED in WSL2), but never with `--generator llm`, the default the server uses.
- That systemd's sandboxing options (`ProtectHome=read-only`, `PrivateTmp`) leave bubblewrap working.
- Whether user namespaces work on your VM image (step 2 tells you).
