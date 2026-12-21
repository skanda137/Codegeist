<#
Preflight before recording and before submitting. Prints PASS or FAIL per line; the exit code is 1 if anything failed.
No secrets are read or printed.

    powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1                  # before submitting (per-workspace limit 5)
    powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1 -ExpectedLimit 15  # before recording

The VM checks need the SSH key; without it the per-workspace limit line is SKIPPED, not passed.
#>
param(
    [int]$ExpectedLimit = 5,
    [string]$Key = "C:\Users\HP\codegeist-azure.pem",
    [string]$VmUser = "azureuser"
)

$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
$script:failed = 0

function Report([string]$name, [string]$state, [string]$detail) {
    if ($state -eq "FAIL") { $script:failed++ }
    "{0,-5} {1}: {2}" -f $state, $name, $detail
}

# 1. The egress host in the manifest
$manifest = Join-Path $repo "forge-app\manifest.yml"
$line = Select-String -Path $manifest -Pattern '^\s*-\s*address:\s*(\S+)\s*$' | Select-Object -First 1
$manifestHost = $null
if ($line) { $manifestHost = $line.Matches[0].Groups[1].Value }
if (-not $manifestHost) {
    Report "manifest egress host" "FAIL" "no address line found"
} elseif ($manifestHost -match 'example\.com$|trycloudflare\.com$') {
    Report "manifest egress host" "FAIL" "$manifestHost is a placeholder or a quick tunnel"
} else {
    Report "manifest egress host" "PASS" $manifestHost
}

# 2. Backend health, and that it is the manifest's host
$health = $null
if ($manifestHost) {
    try {
        $health = Invoke-RestMethod -Uri "https://$manifestHost/healthz" -TimeoutSec 20
    } catch {
        Report "healthz over HTTPS" "FAIL" ("https://{0}/healthz: {1}" -f $manifestHost, $_.Exception.Message)
    }
}
if ($health) {
    if ($health.ok -eq $true -and $health.generator -eq "llm") {
        Report "healthz over HTTPS" "PASS" "ok, generator llm, same host as the manifest"
    } else {
        Report "healthz over HTTPS" "FAIL" ("ok={0} generator={1}" -f $health.ok, $health.generator)
    }
    $detail = "{0} of {1} today, {2} queued or running" -f $health.jobs_today, $health.global_per_day, $health.queued_or_running
    if ($health.queued_or_running -eq 0 -and $health.jobs_today -lt $health.global_per_day) {
        Report "daily budget" "PASS" $detail
    } else {
        Report "daily budget" "FAIL" $detail
    }
}

# 3. Per-workspace limit, read on the VM (name and number only)
if ($manifestHost -and (Test-Path $Key)) {
    $out = & ssh -i $Key -o BatchMode=yes -o ConnectTimeout=15 "$VmUser@$manifestHost" "sudo grep -E '^VTGA_PER_INSTALLATION_PER_DAY=' /etc/vtga-backend.env" 2>$null
    $value = $null
    if ($out -match '^VTGA_PER_INSTALLATION_PER_DAY=(\d+)\s*$') { $value = [int]$Matches[1] }
    if ($null -eq $value) {
        Report "per-workspace limit" "FAIL" "could not read VTGA_PER_INSTALLATION_PER_DAY (unset means the default, 5)"
    } elseif ($value -eq $ExpectedLimit) {
        Report "per-workspace limit" "PASS" "$value per day, as expected"
    } else {
        Report "per-workspace limit" "FAIL" "$value per day, expected $ExpectedLimit"
    }
} else {
    Report "per-workspace limit" "SKIP" "no SSH key at $Key; not checked"
}

# 4. A clean working tree, and where it stands against the remote
Push-Location $repo
$dirty = & git status --porcelain
if ($dirty) { Report "git working tree" "FAIL" ("{0} changed or untracked paths" -f @($dirty).Count) } else { Report "git working tree" "PASS" "clean" }
$branch = (& git rev-parse --abbrev-ref HEAD).Trim()
$upstream = (& git rev-parse --abbrev-ref --symbolic-full-name "@{u}" 2>$null)
if ($upstream) {
    $ahead = (& git rev-list --count "@{u}..HEAD").Trim()
    if ($ahead -eq "0") { Report "git pushed" "PASS" "$branch matches $upstream" } else { Report "git pushed" "FAIL" "$branch is $ahead commits ahead of $upstream" }
} else {
    Report "git pushed" "FAIL" "$branch has no upstream"
}
Pop-Location

""
if ($script:failed -eq 0) { "ALL CHECKS PASSED" ; exit 0 } else { "$script:failed CHECK(S) FAILED"; exit 1 }
