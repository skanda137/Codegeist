"""setup_vm.sh --print-caddyfile: the Caddyfile the VM gets, and which host names are refused. No root, no changes."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "backend" / "deploy" / "setup_vm.sh"
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def print_caddyfile(host):
    return subprocess.run(["bash", str(SCRIPT), "--print-caddyfile", host], capture_output=True, text=True)


def test_caddyfile_is_exactly_one_site_that_proxies_to_the_backend():
    r = print_caddyfile("vtga-skanda.centralindia.cloudapp.azure.com")
    assert r.returncode == 0
    assert r.stdout == "vtga-skanda.centralindia.cloudapp.azure.com {\n\treverse_proxy 127.0.0.1:8100\n}\n"


@pytest.mark.parametrize("bad", [
    "",
    "example.com",
    "vtga.centralindia.cloudapp.azure.com.evil.com",
    "VTGA.centralindia.cloudapp.azure.com",
    "a b.centralindia.cloudapp.azure.com",
    "x.centralindia.cloudapp.azure.com/x",
    "x.centralindia.cloudapp.azure.com\n{ respond 200 }",   # a newline must not smuggle a second Caddyfile block
])
def test_other_host_names_are_refused_and_print_nothing(bad):
    r = print_caddyfile(bad)
    assert r.returncode == 1
    assert r.stdout == ""
    assert "hostname must look like" in r.stderr


def test_the_host_pattern_in_the_script_is_the_one_the_runbook_names():
    text = SCRIPT.read_text()
    assert re.search(r"HOST_RE='\^\[a-z0-9-\]\+\\\.\[a-z0-9\]\+\\\.cloudapp\\\.azure\\\.com\$'", text)


def test_unit_does_not_over_mount_proc():
    """ProtectKernelTunables makes parts of /proc read-only, and then bwrap cannot mount its own /proc:
    every job failed at clone with "Can't mount proc on /newroot/proc" (VM, 2026-12-17)."""
    unit = (SCRIPT.parent / "vtga-backend.service").read_text(encoding="utf-8")
    assert not re.search(r"(?m)^ProtectKernelTunables=(true|yes|1)\s*$", unit)
    assert re.search(r"(?m)^NoNewPrivileges=true\s*$", unit)
