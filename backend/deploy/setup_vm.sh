#!/usr/bin/env bash
# Set up the Forge backend on a fresh Ubuntu 24.04 VM. Run as root (sudo), from anywhere:
#
#   sudo bash setup_vm.sh https://github.com/<owner>/<repo>.git <branch> [<label>.<region>.cloudapp.azure.com]
#
# The optional third argument is the VM's Azure DNS name. With it, step 9 installs Caddy and gives the
# backend automatic HTTPS on that name (VM_RUNBOOK.md option A). Without it nothing about HTTPS is touched.
#
# Idempotent: safe to run again after a failure or to pull a newer commit.
# It never prints the contents of /etc/vtga-backend.env and never asks for the API key.
# It stops before starting the service: fill in the key file and run check_isolation.py first
# (backend/deploy/VM_RUNBOOK.md steps 2 and 3).
#
# Dry run, no root and no changes: bash setup_vm.sh --print-caddyfile <hostname>
set -euo pipefail

HOST_RE='^[a-z0-9-]+\.[a-z0-9]+\.cloudapp\.azure\.com$'
CADDYFILE=/etc/caddy/Caddyfile

die() { printf 'STOP: %s\n' "$*" >&2; exit 1; }

# The whole Caddy configuration: HTTPS on the name, everything proxied to the backend on localhost.
render_caddyfile() {
  printf '%s {\n\treverse_proxy 127.0.0.1:8100\n}\n' "$1"
}

if [[ "${1:-}" == "--print-caddyfile" ]]; then
  [[ "${2:-}" =~ $HOST_RE ]] || die "hostname must look like <label>.<region>.cloudapp.azure.com"
  render_caddyfile "$2"
  exit 0
fi

REPO_URL="${1:?usage: sudo bash setup_vm.sh <git https url> <branch> [<hostname>]}"
BRANCH="${2:?usage: sudo bash setup_vm.sh <git https url> <branch> [<hostname>]}"
VTGA_HOSTNAME="${3:-}"
SVC_USER=vtga
SVC_HOME=/home/vtga
CHECKOUT="$SVC_HOME/vtga"
VENV="$SVC_HOME/venv"
KEY_FILE=/etc/vtga-backend.env
UNIT=/etc/systemd/system/vtga-backend.service
SYSCTL_FILE=/etc/sysctl.d/60-vtga-userns.conf

say() { printf '\n== %s\n' "$*"; }

[[ $EUID -eq 0 ]] || die "run with sudo"
[[ -z "$VTGA_HOSTNAME" || "$VTGA_HOSTNAME" =~ $HOST_RE ]] || die "hostname must look like <label>.<region>.cloudapp.azure.com"
[[ "$REPO_URL" =~ ^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(\.git)?$ ]] || die "repo url must be https://github.com/<owner>/<repo>"
[[ "$BRANCH" =~ ^[A-Za-z0-9._/-]+$ ]] || die "bad branch name"

say "1. packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git bubblewrap python3-venv curl >/dev/null
bwrap --version

say "2. service user"
if ! id "$SVC_USER" >/dev/null 2>&1; then
  adduser --system --group --home "$SVC_HOME" --shell /bin/bash "$SVC_USER"
fi

say "3. user namespaces for bubblewrap (Ubuntu 24.04 AppArmor restriction)"
# Host setting, not a sandbox change: lets local users create user namespaces. See demo/deploy/README.md step 2.
if [[ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]]; then
  echo 'kernel.apparmor_restrict_unprivileged_userns=0' > "$SYSCTL_FILE"
  sysctl -q -p "$SYSCTL_FILE"
fi
sudo -u "$SVC_USER" -H bash -c '
  unshare -U true &&
  bwrap --ro-bind /usr /usr --ro-bind /bin /bin --ro-bind /lib /lib --ro-bind /lib64 /lib64 \
        --proc /proc --dev /dev --unshare-all --die-with-parent -- /bin/true' \
  || die "bubblewrap cannot create a sandbox for $SVC_USER here. Do not continue: the backend must not run without it."
echo "bwrap sandbox as $SVC_USER: ok"

say "4. code ($BRANCH)"
if [[ -d "$CHECKOUT/.git" ]]; then
  sudo -u "$SVC_USER" -H git -C "$CHECKOUT" fetch -q origin "$BRANCH"
  sudo -u "$SVC_USER" -H git -C "$CHECKOUT" checkout -q -B "$BRANCH" "origin/$BRANCH"
else
  sudo -u "$SVC_USER" -H git clone -q --branch "$BRANCH" "$REPO_URL" "$CHECKOUT"
fi
sudo -u "$SVC_USER" -H git -C "$CHECKOUT" log --oneline -1

say "5. venv (must be under \$HOME: the sandbox refuses /tmp)"
[[ -x "$VENV/bin/python" ]] || sudo -u "$SVC_USER" -H python3 -m venv "$VENV"
sudo -u "$SVC_USER" -H "$VENV/bin/pip" install -q -r "$CHECKOUT/demo/requirements-dev.txt"

say "6. offline tests as $SVC_USER (no key, no network, no model)"
# shellcheck disable=SC2024  # the log is written by root on purpose; only the tests run as vtga
if ! sudo -u "$SVC_USER" -H bash -c "cd '$CHECKOUT' && '$VENV/bin/python' -m pytest -q -p no:cacheprovider files-c eval demo/tests backend" > /tmp/vtga-setup-tests.log 2>&1; then
  tail -n 30 /tmp/vtga-setup-tests.log
  die "offline tests failed as $SVC_USER (full log: /tmp/vtga-setup-tests.log). Do not start the service."
fi
tail -n 1 /tmp/vtga-setup-tests.log

say "7. key file (root:root 0600, empty values on first run only)"
if [[ ! -e "$KEY_FILE" ]]; then
  install -m 0600 -o root -g root /dev/null "$KEY_FILE"
  cat > "$KEY_FILE" <<'EOF'
VTGA_SHARED_SECRET=
VTGA_GENERATOR=llm
TOKEN_FACTORY_API_KEY=
TOKEN_FACTORY_BASE_URL=https://api.tokenfactory.nebius.com/v1/
TOKEN_FACTORY_MODEL_NANO=
TOKEN_FACTORY_MODEL_SUPER=
TOKEN_FACTORY_MODEL_ULTRA=
EOF
  echo "created $KEY_FILE with empty values: fill it with: sudoedit $KEY_FILE"
else
  chown root:root "$KEY_FILE"; chmod 0600 "$KEY_FILE"
  echo "$KEY_FILE exists; ownership and mode reset to root:root 0600 (contents not shown)"
fi

say "8. systemd unit (installed, NOT started)"
install -m 0644 "$CHECKOUT/backend/deploy/vtga-backend.service" "$UNIT"
systemctl daemon-reload
# Step 3 runs bwrap outside the unit's restrictions. Run it again inside them, read from the installed unit.
unit_props=()
while IFS= read -r line; do unit_props+=(-p "$line"); done \
  < <(grep -E '^(NoNewPrivileges|Private[A-Za-z]+|Protect[A-Za-z]+|Restrict[A-Za-z]+|SystemCall[A-Za-z]+|MemoryDenyWriteExecute)=' "$UNIT")
systemd-run --quiet --wait --pipe --collect -p User="$SVC_USER" -p Group="$SVC_USER" "${unit_props[@]}" \
  /usr/bin/bwrap --unshare-all --die-with-parent --ro-bind / / --dev /dev --proc /proc /bin/true \
  || die "bubblewrap cannot create a sandbox under the service's hardening settings. Do not start the service."
echo "bwrap sandbox under the unit's settings: ok"

if [[ -n "$VTGA_HOSTNAME" ]]; then
  say "9. HTTPS on $VTGA_HOSTNAME with Caddy"
  if ! command -v caddy >/dev/null 2>&1; then
    # Caddy's official apt repository: https://caddyserver.com/docs/install (Debian, Ubuntu, Raspbian)
    apt-get install -y -qq debian-keyring debian-archive-keyring apt-transport-https curl gpg >/dev/null
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
    chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -qq
    apt-get install -y -qq caddy >/dev/null
  fi
  caddy version
  # The docs page does not name the config path, so confirm the packaged service reads it.
  caddy_unit="$(systemctl cat caddy)"   # captured first: "cmd | grep -q" can fail under pipefail when grep exits early
  [[ "$caddy_unit" == *"$CADDYFILE"* ]] || die "the caddy service does not read $CADDYFILE; check 'systemctl cat caddy' before going on"
  new_caddyfile="$(mktemp)"
  render_caddyfile "$VTGA_HOSTNAME" > "$new_caddyfile"
  caddy validate --config "$new_caddyfile" --adapter caddyfile >/dev/null 2>&1 || { rm -f "$new_caddyfile"; die "Caddy rejected the generated Caddyfile"; }
  if cmp -s "$new_caddyfile" "$CADDYFILE"; then
    echo "$CADDYFILE already says what it should"
  else
    install -m 0644 -o root -g root "$new_caddyfile" "$CADDYFILE"
    echo "wrote $CADDYFILE"
  fi
  rm -f "$new_caddyfile"
  systemctl enable --now caddy
  systemctl reload caddy
  ufw_state=""
  if command -v ufw >/dev/null 2>&1; then ufw_state="$(ufw status)"; fi
  if [[ "$ufw_state" == "Status: active"* ]]; then
    ufw allow 80,443/tcp
  else
    echo "ufw is not active: ports 80 and 443 are controlled by the Azure network security group only"
  fi
fi

say "done. Next: VM_RUNBOOK.md step 2 (fill the key file), step 3 (check_isolation.py), step 5 (start)."
