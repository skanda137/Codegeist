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
  The backend listens on 127.0.0.1 only. With option A in step 7 the VM also accepts inbound **80 and 443** (Caddy);
  nothing else is opened except SSH.
- A **freshly issued** Token Factory key. Revoke any key that was ever pasted into a chat or a file.
- The shared secret, **generated into a file so nobody has to read it** (on your laptop, in an Ubuntu/WSL window):

  ```bash
  umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(32), end="")' > ~/vtga-prod-secret.txt
  ```

  The same file feeds `forge variables set --encrypt` (step 8) and, copied to the VM, the key file (step 2).
- A fixed HTTPS address for the backend (step 7).

## 1. Copy the script to the VM and run it

```bash
curl -fsSLo setup_vm.sh https://raw.githubusercontent.com/<owner>/<repo>/<branch>/backend/deploy/setup_vm.sh
less setup_vm.sh                      # read it before running anything as root
sudo bash setup_vm.sh https://github.com/<owner>/<repo>.git <branch> <label>.<region>.cloudapp.azure.com
```

The third argument is the VM's Azure DNS name (step 7, option A). It installs Caddy and writes the Caddyfile. Leave it
off if you use a Cloudflare tunnel instead. To see what Caddy would be given, with no root and no changes:
`bash setup_vm.sh --print-caddyfile <label>.<region>.cloudapp.azure.com`.

It stops with `STOP: ...` on the first failure. In particular it stops if bubblewrap cannot create a sandbox for
`vtga`, and if the offline tests fail. Do not work around either one.

## 2. Fill in the key file (never on a command line)

The secret, without ever showing it. From the laptop: `scp ~/vtga-prod-secret.txt <vm>:/tmp/vtga-secret.txt`. On the VM:

```bash
sudo python3 -c "import re,sys; p=sys.argv[2]; s=open(sys.argv[1]).read().strip(); t=open(p).read(); open(p,'w').write(re.sub(r'(?m)^VTGA_SHARED_SECRET=.*$', lambda m: 'VTGA_SHARED_SECRET='+s, t))" /tmp/vtga-secret.txt /etc/vtga-backend.env
shred -u /tmp/vtga-secret.txt
sudoedit /etc/vtga-backend.env        # the Token Factory key and model ids; the secret line is already filled
```

The first command replaces only the `VTGA_SHARED_SECRET=` line and keeps the file's mode (VERIFIED on temp files with
fake values, not on the VM). Then `sudoedit` the rest: `TOKEN_FACTORY_API_KEY` and the three `TOKEN_FACTORY_MODEL_*` ids
(the same ids as your laptop's `.env`). Keep `VTGA_GENERATOR=llm`. The file stays `root:root 0600`: systemd reads it as
root, and generated tests running as `vtga` cannot (probe (c) below). Delete `~/vtga-prod-secret.txt` on the laptop
after step 8, or keep it in a place only you can read.

## 3. Isolation probes, as the service user (required)

```bash
sudo install -d -o vtga -g vtga /var/lib/vtga
sudo -u vtga -H bash -c 'cd /home/vtga/vtga && VTGA_KEY_FILE=/etc/vtga-backend.env /home/vtga/venv/bin/python demo/deploy/check_isolation.py'
```

All four lines must say PASS. (c) must say **permission denied**; "does not exist" means step 2 was skipped. If
anything says FAIL, do not start the service.

## 4. Block the cloud metadata endpoint for the service user (VERIFIED on the Azure VM, 2026-12-20)

Before the rule, `curl http://169.254.169.254/` as `vtga` got HTTP 200. `setup_vm.sh` does not add this rule; run it by hand:

```bash
sudo iptables -A OUTPUT -d 169.254.169.254 -m owner --uid-owner vtga -j REJECT
echo iptables-persistent iptables-persistent/autosave_v4 boolean true | sudo debconf-set-selections
echo iptables-persistent iptables-persistent/autosave_v6 boolean true | sudo debconf-set-selections
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent && sudo netfilter-persistent save
```

Afterwards the same request as `vtga` fails (curl exit 7) and as root still answers 200 (the Azure agent needs that).
It survived a reboot.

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

The Forge manifest must list the backend's domain, and a domain change means a redeploy and an install upgrade, so it
must not change during judging.

### A. Azure DNS name + Caddy (no domain to buy)

Sources are in `notes/VM_DOMAIN_NOTE.md`. Tags: VERIFIED = a page says it; INFERRED = not tested.

1. **DNS label.** Azure portal → the VM → **Overview** → **DNS name** → **Configure** (INFERRED click path; the doc says
   VM → Properties → "DNS name label", VERIFIED: https://learn.microsoft.com/en-us/azure/virtual-machines/create-fqdn).
   Enter a label such as `vtga-skanda`, then **Save**. The name is `<label>.<region>.cloudapp.azure.com`, and labels
   "must be unique within its Azure location" (VERIFIED: public-ip-addresses doc).
2. **Keep the address stable.** The VM's public IP must be a **Standard** SKU, which is static only (VERIFIED: Basic SKU
   was retired on 2025-09-30). Check the IP resource → **Configuration**.
3. **Ports 80 and 443.** VM → **Networking** → **Network settings** → **Create port rule** → **Inbound port rule**:
   destination port ranges `80,443`, protocol TCP, action Allow, priority between 100 and 4096 (VERIFIED: NSG rule
   model). Creating the VM with HTTP and HTTPS ticked already does this; confirm the rules exist. Port 80 is needed for
   the certificate challenge.
4. **Caddy.** `setup_vm.sh ... <label>.<region>.cloudapp.azure.com` (step 1) installs Caddy from its official apt
   repository (VERIFIED: https://caddyserver.com/docs/install) and writes `/etc/caddy/Caddyfile` with exactly the site
   name and `reverse_proxy 127.0.0.1:8100`. The docs page does not name the config path (INFERRED); the script stops if
   `systemctl cat caddy` does not mention it. Caddy gets and renews the certificate on its own.
5. **Check, from the laptop (a different network from the VM):** `curl -s https://<label>.<region>.cloudapp.azure.com/healthz`.
   It answers 502 until the backend is started in step 5, and may take a minute after the first start while Caddy
   obtains the certificate. Without the backend secret, `curl -s -o /dev/null -w '%{http_code}\n' https://<host>/prs/latest?installation_id=x\&repo_full_name=a/b\&pr_id=1`
   must print 401.

**Risk to know about (INFERRED):** `cloudapp.azure.com` is not in the Public Suffix List (checked on 2026-12-06,
list version 2026-12-04), so Let's Encrypt may count every `*.cloudapp.azure.com` name as one registered domain with
a limit of 50 certificates per 7 days shared by all Azure users. If the first certificate is refused, Caddy falls back
to ZeroSSL, its other default CA (VERIFIED: https://caddyserver.com/docs/automatic-https). Read the failure with
`sudo journalctl -u caddy --since "10 min ago" --no-pager`. Do not test against Let's Encrypt's staging CA for the
final setup: its certificates are not trusted, so Forge could not call the backend.

### B. Named Cloudflare Tunnel on your own domain (INFERRED)

You need a domain on Cloudflare; the GitHub Student Pack's free `.me` domain works. Install `cloudflared` from
Cloudflare's apt repo, then `cloudflared tunnel login`, `cloudflared tunnel create vtga`,
`cloudflared tunnel route dns vtga api.<your-domain>`. The config maps `api.<your-domain>` to `http://127.0.0.1:8100`.
Then `sudo cloudflared service install`. No inbound port is opened. Do not pass the hostname argument to
`setup_vm.sh` in this case.

### C. Quick tunnel (demo only)

`cloudflared tunnel --url http://127.0.0.1:8100` gives a random `trycloudflare.com` name that changes on every restart
(and on every laptop or WSL reboot). **Not** for judging.

## 8. Point the Forge app at it (on your laptop)

The exact production commands, with placeholders, are in `forge-app/README.md`, section "Production deploy". In short:
manifest egress = the host from step 7, `VTGA_BACKEND_URL` and the secret as production variables (the secret read from
the file with `--read-secret-value`), then `forge deploy -e production` and `forge install --upgrade -e production`.

## 9. Watch during judging

- `curl -s https://api.<your-domain>/healthz` once a day: `jobs_today` against `global_per_day`.
- Token Factory credit balance once a week.
- `sudo journalctl -u vtga-backend --since today`.
- If the VM must go down: the panel shows "The analysis service is unreachable right now". That is the honest
  state, so never put replays in its place.

## Verified on the Azure VM (2026-12-16)

Azure VM, Ubuntu 24.04.5, 2 vCPU / 3.8 GiB, East Asia, branch `feat/judge-polish`.

- `setup_vm.sh` with the DNS-name argument finished with no `STOP:`, including the Caddy install; its offline tests
  gave 247 passed, 1 skipped.
- Certificate issued and valid as seen from a laptop outside Azure; `/healthz` answers 200 with `generator: llm`.
- `POST /jobs` without the secret: 401. With it, a job for a nonexistent repository ended in a clear error.
- `systemctl enable --now` started the service; `jobs_today` was 1 before and after a restart.
- `check_isolation.py` as `vtga`: (a) to (d) PASS, (c) "permission denied", (d) rerun with the state directory present.
- The three model ids match the names Token Factory lists, and each tier answered one short call.

Correction (2026-12-17): the checks above that used `sudo -u vtga` ran **outside** the service's hardening. Under it,
every job failed at clone: `ProtectKernelTunables=true` stopped bwrap mounting `/proc`. That line is removed from
the unit. Rerun inside the unit's settings (`systemd-run` with the same properties): bwrap starts, the offline
pipeline runs, and `check_isolation.py` (a) to (d) PASS.

## Verified on 2026-12-20 (same VM)

- **First live job** through the panel on a real pull request (6 gaps, 6 verified): `docs/evidence/codegeist_live_2026-12-20.md`.
- **Reboot, twice**, with nothing queued. `/healthz` over HTTPS was down about 6 s after the command and answered 200
  again 26 s and 23 s after it. `vtga-backend`, `caddy` and the metadata rule all came back with no manual step;
  `jobs_today` was unchanged. The VM is not reachable for roughly that long during a reboot.
- `check_isolation.py` (a) to (d) PASS under the unit's own settings, after the first reboot.
- Disk 9% of 29 GB used, memory 3.8 GiB with about 3.3 GiB free, 2 vCPUs.

## Cost to plan for (INFERRED: no bill was read)

A B2s Linux VM plus a Standard public IP is roughly US$35 to US$45 a month at pay-as-you-go prices; check the portal's
Cost Management for the real figure. Keep it running until the judging window ends (Feb 3), then **delete the resource
group**, not just the VM, so the disk and the public IP stop costing too.

## Not verified

Certificate renewal (the first certificate is days old; Caddy renews on its own), the `ufw` branch (ufw is inactive on
this image), the Cloudflare tunnel options, and a second job after the reboot (the one live job ran before it).
