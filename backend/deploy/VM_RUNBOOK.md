# VM runbook: the Forge backend for the judging window (Dec 22 to Feb 3)

Status tags: **VERIFIED** = run (where is stated). **INFERRED** = from docs or code, not run. **UNKNOWN** = not checked.

What was run (Dec 5, in an Ubuntu 24.04.5 container, as root, with no systemd):
`setup_vm.sh` steps 1-6 completed. Step 6 first failed: 41 tests failed with a `TypeError` in `fastapi/telemetry`
because a fresh install pulled `opentelemetry-api` 1.46.0. Fixed with `demo/constraints.txt` (every package pinned
to a known-good version). Then 245 passed and 1 skipped as the `vtga` user. `check_isolation.py` as `vtga`, with a real
root-only `/etc/vtga-backend.env` and a real `/var/lib/vtga`: (a), (b), (c), (d) all PASS. Steps 7-8 (key file,
systemd unit) and everything below step 5 here were **not** run: the container has no systemd. All VERIFIED in that
container, not on Azure.

## 0. What you need

- An Ubuntu 24.04 VM you can SSH into (Azure for Students: a B2s-class size, 2 vCPU / 4 GB, is plenty; INFERRED).
  Inbound: SSH only. The backend listens on 127.0.0.1; nothing else is opened.
- A **freshly issued** Token Factory key. Revoke any key that was ever pasted into a chat or a file.
- The shared secret: generate it once and keep it in your password manager:
  `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. The same value goes into the VM's key file and into
  `forge variables set --encrypt VTGA_SHARED_SECRET`.
- A way to give the backend a fixed HTTPS address (step 7).

## 1. Copy the script to the VM and run it

```bash
curl -fsSLo setup_vm.sh https://raw.githubusercontent.com/<owner>/<repo>/<branch>/backend/deploy/setup_vm.sh
less setup_vm.sh                      # read it before running anything as root
sudo bash setup_vm.sh https://github.com/<owner>/<repo>.git <branch>
```

It stops with `STOP: ...` on the first failure. In particular it stops if bubblewrap cannot create a sandbox for
`vtga`, and if the offline tests fail. Do not work around either one.

## 2. Fill in the key file (never on a command line)

```bash
sudoedit /etc/vtga-backend.env
```

Fill `VTGA_SHARED_SECRET`, `TOKEN_FACTORY_API_KEY` and the three `TOKEN_FACTORY_MODEL_*` ids (the same ids as your
laptop's `.env`). Keep `VTGA_GENERATOR=llm`. The file stays `root:root 0600`: systemd reads it as root, and
generated tests running as `vtga` cannot (probe (c) below).

## 3. Isolation probes, as the service user (required)

```bash
sudo install -d -o vtga -g vtga /var/lib/vtga
sudo -u vtga -H bash -c 'cd /home/vtga/vtga && VTGA_KEY_FILE=/etc/vtga-backend.env /home/vtga/venv/bin/python demo/deploy/check_isolation.py'
```

All four lines must say PASS. (c) must say **permission denied**; "does not exist" means step 2 was skipped. If
anything says FAIL, do not start the service.

## 4. Optional: block the cloud metadata endpoint for the service user (INFERRED)

```bash
sudo iptables -A OUTPUT -d 169.254.169.254 -m owner --uid-owner vtga -j REJECT
```

Persist it with `iptables-persistent` if you keep it.

## 5. Start and check locally

```bash
sudo systemctl enable --now vtga-backend
sudo systemctl status vtga-backend --no-pager
curl -s 127.0.0.1:8100/healthz        # {"ok":true,"generator":"llm",...}
sudo journalctl -u vtga-backend -n 50 --no-pager
```

## 6. Restart survival (the daily cap lives in SQLite)

```bash
sudo systemctl restart vtga-backend && curl -s 127.0.0.1:8100/healthz
```

`jobs_today` must be the same number before and after.

## 7. HTTPS on a fixed name (pick one)

The Forge manifest must list the backend's domain, and a domain change means a redeploy, so it must not change
during judging.

- **A. Named Cloudflare Tunnel on your own domain (recommended; INFERRED).** You need a domain on Cloudflare; the
  GitHub Student Pack's free `.me` domain works. Steps: install `cloudflared` from Cloudflare's apt repo, then
  `cloudflared tunnel login`, `cloudflared tunnel create vtga`,
  `cloudflared tunnel route dns vtga api.<your-domain>`. The config maps `api.<your-domain>` to
  `http://127.0.0.1:8100`. Then run `sudo cloudflared service install`. No inbound port is opened.
- **B. No domain:** a quick tunnel (`cloudflared tunnel --url http://127.0.0.1:8100`) gives a random
  `trycloudflare.com` name that changes on every restart. Fine for a demo afternoon, **not** for judging.

Check from a different network: `curl -s https://api.<your-domain>/healthz`.

## 8. Point the Forge app at it (on your laptop; the `-e` flags are INFERRED, so check `forge variables set --help`)

```powershell
# manifest.yml: permissions.external.fetch.backend -> - address: api.<your-domain>
forge variables set -e production VTGA_BACKEND_URL https://api.<your-domain>
forge variables set -e production --encrypt VTGA_SHARED_SECRET <the secret from step 0>
forge deploy -e production
forge install --upgrade -e production      # if the egress change asks for it
```

## 9. Watch during judging

- `curl -s https://api.<your-domain>/healthz` once a day: `jobs_today` against `global_per_day`.
- Token Factory credit balance once a week.
- `sudo journalctl -u vtga-backend --since today`.
- If the VM must go down: the panel shows "The analysis service is unreachable right now". That is the honest
  state, so never put replays in its place.

## Not verified

systemd start, restart survival, the Cloudflare tunnel, reachability from outside, the Azure VM itself, and a live
job with the real model on the VM.
