# Try it in 10 minutes (judge script)

DRAFT, Dec 5. Not yet cold-tested; P6 in the team's prompt list does that. Placeholders: `<INSTALL LINK>`, `<WORKSPACE>`.

**What you will see:** on a Bitbucket pull request, a panel lists the new or changed lines that the PR's tests
never run. For each one it shows a pytest test that was written by NVIDIA Nemotron, **run in an isolated sandbox**,
and accepted only if it passed, ran those exact lines (or took the branch that was never taken) and asserts
a non-constant value.

## You need

- A Bitbucket Cloud **team** workspace where you are an admin. Forge apps do not install on personal
  workspaces. To create one: bitbucket.org, your avatar, **Create workspace** (free).

## Steps

1. **Copy the demo repository into your workspace.** In Bitbucket choose **Create**, then **Repository**,
   then **Import repository**. Use URL `https://bitbucket.org/<WORKSPACE>/billing-demo.git`, name `billing-demo`,
   and make it **public**. (The analysis service accepts public repositories only.)
2. **Open the pull request.** In the imported repo choose **Pull requests**, **Create pull request**, source
   `feature/discount`, destination `main`, then **Create**.
3. **Install the app.** Open `<INSTALL LINK>`, choose your workspace, then **Install**. It asks to read
   repositories and pull requests, and to send data to the analysis service.
4. **Run it.** Reload the pull request. In the **Verified test gaps** panel press **Find untested changes**.
   It takes about 1 to 3 minutes: the service clones the repo, runs its tests with branch coverage, then writes and
   verifies tests.
5. **Expected result:** 3 untested changes, each **Verified test**, with the branch that was never taken named
   ("line 5 -> line 8 was never taken"). Press **Show verified test** to see the code, and the mutation score
   next to it.

## If something goes wrong

- *"The analysis service is unreachable right now"*: the backend is down. This is the honest state, not a replay.
  Please try again later or tell us at `<CONTACT>`.
- *"daily limit reached"*: each installation gets 5 analyses per day, and the service 40 in total.
- *"Pull requests from forks are not supported yet"*: open the PR inside the imported repository, not from a fork.

## Optional: the Rovo agent

On an Atlassian site with Rovo (for example a Forge demo site), install the same link, open Rovo chat, pick the
**Ship check** agent and ask: *"Is `<your-workspace>/billing-demo` pull request 1 safe to ship?"*
UNKNOWN until checked: whether one install link covers both Bitbucket and the site.
