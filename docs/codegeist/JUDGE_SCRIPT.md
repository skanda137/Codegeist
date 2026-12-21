# Try it: three steps

Status: DRAFT until the install link and contact are filled in and someone other than the authors has followed it.
Placeholders: `<INSTALL LINK>`, `<CONTACT>`.

**What you will see:** on a Bitbucket pull request, a panel lists the changed lines that the PR's tests never run.
For each one it shows a pytest test written by NVIDIA Nemotron, **run in an isolated sandbox** and accepted only if
it passed, ran those lines (or took the branch that was never taken) and asserts a non-constant value.

**You need** a Bitbucket Cloud **team** workspace where you are an admin (Forge apps do not install on personal
workspaces). To create one: bitbucket.org, your avatar, **Create workspace** (free).

**Time:** about 10 minutes the first time. The analysis itself is the last step: our one live run took 21.6 seconds on
the server (2026-12-20, [evidence](../evidence/codegeist_live_2026-12-20.md)), and the panel shows the result up to a few
seconds later. `[CHECK: replace with the whole-path time from the second-account test]`

## 1. Get the demo pull request into your workspace

1. **Create**, then **Repository**, then **Import repository**.
2. URL `https://bitbucket.org/codegeist936/inventory-demo.git`, name `inventory-demo`, and make it **public**
   (the analysis service accepts public repositories only).
3. In the imported repo: **Pull requests**, **Create pull request**, source `feature/stock-tools`, destination
   `main`, then **Create**.

## 2. Install the app

Open `<INSTALL LINK>`, choose your workspace, then **Install**. It asks to read repositories and pull requests, and
to send data to the analysis service.

## 3. Run it

Open the pull request, reload, and in the **Verified test gaps** panel press **Find untested changes**.

**Expected:** about 6 untested changes (our run found 6). Most should say **Verified test**; the model writes different
tests each time, so a gap can instead be labelled as not verified or skipped, and that is a valid result. Press
**Show verified test** to see the code; the mutation score is next to it, and a gap that needed a second attempt says so.

## If something goes wrong

- *"The analysis service is unreachable right now"*: the backend is down. This is the honest state, not a replay.
  Please try again later, or contact us at `<CONTACT>`.
- *"daily limit reached"*: each workspace gets 5 analyses a day, and the service 40 in total.
- *"Pull requests from forks are not supported yet"*: open the PR inside the imported repository, not from a fork.
- *"The app is not configured"*: the install is from an older version; tell us, it should not happen with the link above.
- Nothing appears in the panel: confirm the app shows under **Workspace settings → Installed apps**, and that you
  are on the PR's **Overview** tab.
