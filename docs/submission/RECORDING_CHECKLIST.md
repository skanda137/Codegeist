# Recording checklist

## Before you start (the night before, or an hour before)
- [ ] `powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1 -ExpectedLimit 15` : every line PASS (limit 15 while you record).
- [ ] `/healthz` shows `jobs_today` well under 40. Each take that presses the button uses one.
- [ ] Only one panel on the PR page: **Verified test gaps**. No "(default)" panel (development install removed).
- [ ] A **fresh pull request** so the run is live: on `inventory-demo`, branch `feature/stock-tools-take2` into `main`. If the
      first pull request has already been analysed, the panel shows its old result instead of running again, so a second one
      is needed. Do not press on it before the camera is rolling.
- [ ] Browser zoom 110%, one window, the Bitbucket PR page open, bookmarks bar hidden, notifications off.
- [ ] Close every terminal that holds a key or a secret. Nothing with a token on screen: no `.env`, no Forge variables list.
- [ ] Open in tabs, ready: the PR; `docs/evidence/codegeist_live_2026-12-20.md`; the README (results table and limitations);
      `docs/submission/architecture.svg`.
- [ ] Read `CODEGEIST_VIDEO_SCRIPT.md` once, aloud, with a timer. It should run about 3:30.

## Order of takes
1. Scenes 1 and 2 as one take: the problem, then press the button and talk through the real wait. Do not cut it.
2. Scene 3: if the panel shows a gap with more than one attempt, record it in this take; if not, record the evidence-file version.
3. Scenes 4 to 7 as voice over their screens (diagram, README), no live run needed.
4. If the live run fails (an error or "unreachable"): do **not** press again at once. Read the VM log first
   (`journalctl -u vtga-backend`), because each press uses quota.

## After recording (before submitting)
- [ ] Put the per-workspace limit **back to 5** and restart, with nothing queued:
      `ssh -i C:\Users\HP\codegeist-azure.pem azureuser@codegeist.eastasia.cloudapp.azure.com "sudo sed -i 's/^VTGA_PER_INSTALLATION_PER_DAY=.*/VTGA_PER_INSTALLATION_PER_DAY=5/' /etc/vtga-backend.env && sudo systemctl restart vtga-backend"`
- [ ] `powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1` (default limit 5): every line PASS.
- [ ] Upload to YouTube as **Public**, under 5 minutes. Open the link in a private window.
- [ ] Paste the video URL, install link and contact into the Devpost text (`<<...>>` marks).
