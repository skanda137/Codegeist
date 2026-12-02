# D1 kill test: can a second person install our Bitbucket Forge app from a link?

**Who runs it:** person X (Forge app), with the third person as the second installer.
**Why it's a kill test:** the whole Codegeist plan assumes judges can install our Bitbucket
pull-request panel from an install link. If that fails, the main surface changes, and we need
to know on day 1, not day 10.
**Written:** 2026-11-30, from Atlassian docs fetched that day. Each step is tagged
**VERIFIED (URL)** if the page says so, or **UNKNOWN** if nobody has checked it. Docs change,
so re-check any step that errors.

---

## 0. Before you start: Node.js on this machine is too old

| Check | Result on the dev laptop (2026-11-30) |
|---|---|
| Windows `node --version` | **v24.18.1** |
| Windows `npm --version` | 11.16.0 |
| WSL `node` | **not installed** (WSL's `npm` resolves to the Windows one at `/mnt/c/Program Files/nodejs/npm`) |
| Forge CLI requirement | Node **22.x ≥ 22.23.4** or **24.x ≥ 24.22.1**. VERIFIED: https://developer.atlassian.com/platform/forge/getting-started/ (page updated 2026-11-26). A web search summary also mentions 26.12.1 from an Oct 2026 changelog entry; that entry was **not read** (UNKNOWN). |

**Verdict: v24.18.1 < 24.22.1, so the laptop does not meet the requirement.** Upgrade Node to the
latest 24.x LTS (Windows installer from nodejs.org, or nvm-windows) **before** installing the
Forge CLI. Nothing was installed by the agent.

Pick one side and stay on it. Running the Forge CLI on **Windows** (PowerShell) is the simpler
choice, since Node is already there. The Forge app is Node and needs no bwrap, so it doesn't
have to live in WSL. The Python backend stays in WSL. (INFERRED, medium: no doc says which is better.)

## 1. Accounts you need (both people)

1. An Atlassian account.
2. **A shared Bitbucket team workspace.** "Forge apps are not supported on personal
   workspaces"; installing onto one gives an insufficient-permissions error. A free team
   workspace allows up to 5 users. VERIFIED:
   https://developer.atlassian.com/platform/forge/build-a-hello-world-app-in-bitbucket/
   - Person X: workspace A (where we develop).
   - Second person: **their own** workspace B, created from their own account. Don't use
     workspace A: the test is whether a stranger can install.
3. Workspace A needs a **public demo repo with at least one open PR**, so the panel has a
   page to appear on.
4. **Workspace B needs its own repo with an open PR too**, before the link install. Import the
   demo repo into workspace B and open a PR there. The panel can only appear on PRs in the
   workspace where the app is installed, so without a PR in B a working install shows nothing
   and looks like a fail. (INFERRED, high: modules render in the installing workspace.)

## 2. Install the Forge CLI and log in

1. Upgrade Node (step 0), then:
   ```
   npm install -g @forge/cli
   forge --version
   ```
   VERIFIED: getting-started page. Don't use `sudo` or run as root (same page). If you see
   `Error: spawn ts-node ENOENT`, clear `NODE_ENV` first (Windows: `set NODE_ENV=`) (same page).
   As of the 2026-11-24/30 changelog, the current CLI is **16.0.0**, and versions ≤ 13.2.0 stop
   working on 2027-02-03. VERIFIED: https://developer.atlassian.com/platform/forge/changelog/
2. Create an API token at https://id.atlassian.com/manage-profile/security/api-tokens:
   1. Select **Create API token with scopes**.
   2. Enter a name and pick an expiry.
   3. Choose app **Forge** and keep the default scopes.
   4. Select **Create token**, then **Copy**.

   VERIFIED: getting-started page. **Treat the token like the Token Factory key:** never paste it
   into chat, a commit or a shared terminal.
3. Run `forge login`. It asks three things in order: the usage-analytics opt-in, your email, and
   the API token. On Windows, credentials are saved under
   `%LOCALAPPDATA%\Atlassian\Forge\credentials.json`. VERIFIED: getting-started page. CLI 16.0.0
   moved credentials to a dedicated file, so run `forge login` once after upgrading.
   VERIFIED: changelog, 2026-11-30.

## 3. Create the app

```
forge create --template bitbucket-repository-code-overview-card-ui-kit vtga-forge
```
- `-t, --template <name>` is the flag. VERIFIED:
  https://developer.atlassian.com/platform/forge/cli-reference/create/
- `bitbucket-repository-code-overview-card-ui-kit` is the template the Bitbucket hello-world
  uses. It creates a **repository code overview card** (`bitbucket:repoCodeOverviewCard`), not
  a PR panel. VERIFIED: hello-world-in-Bitbucket page.
- **A pull-request template name: UNKNOWN.** No doc page fetched lists one, the `create` page
  doesn't say how to list templates, and its presets are all Jira, Confluence or Rovo.
  1. Run `forge create` with no `--template` and read the interactive list. If a
     `bitbucket-…pull-request…` template exists, use it and write its name here.
  2. If none exists, keep the code-overview-card template and change the manifest module to
     `bitbucket:repoPullRequestOverviewPanel`, keeping the same `key`, `resource`,
     `render: native`, `resolver` and `title` shape. The module exists: it adds "an expandable
     panel on the overview tab of the pull request page", with `key` and `title` required, and
     receives the repository UUID and pull request ID in its context. VERIFIED from a search
     snippet of
     https://developer.atlassian.com/platform/forge/manifest-reference/modules/bitbucket-repository-pull-request-overview-panel/.
     The page itself was not read in full. Note: `.../bitbucket-repo-pull-request-overview-panel/`
     (with "repo") returns 404.
  3. Run `forge lint` to confirm the manifest. Whether the PR panel needs extra scopes is
     **UNKNOWN**; `forge lint` should say.
- `forge create` may ask for a Developer Space (`-s, --developer-space-id`; list them with
  `forge developer-spaces list`). VERIFIED: create page.

**Hello-world is enough for the kill test.** A static "VTGA panel loaded" text in the PR panel
proves install and rendering. No backend is needed today.

## 4. Deploy and install on workspace A (development)

```
cd vtga-forge
forge deploy
forge install            # choose Bitbucket with the arrow keys, then enter https://bitbucket.org/<workspace-A>/
```
VERIFIED: hello-world-in-Bitbucket page. `forge install` also accepts `-p, --product`
(Jira, Confluence, Compass, Bitbucket) and `-s, --site`. VERIFIED:
https://developer.atlassian.com/platform/forge/cli-reference/install/

**Check:**
1. In Bitbucket, go to workspace settings → **Installed apps**. The app should be listed under
   the *Forge apps* section (VERIFIED: hello-world page).
2. Open the demo repo's PR. The panel should show on the **Overview** tab (UNKNOWN until seen).

## 5. Deploy to production and turn on sharing

1. Deploy to production. VERIFIED:
   https://developer.atlassian.com/platform/forge/distribute-your-apps/ (sharing requires a
   production deploy) and
   https://developer.atlassian.com/platform/forge/staging-and-production-apps/
   ```
   forge deploy -e production
   ```
2. Go to developer console → your app → **Distribution** (left menu) → under *Distribution
   controls* select **Edit** → **Sharing** → fill in the app details → **Save changes**. Then
   choose the Atlassian apps it can be installed on (pick **Bitbucket** if offered) and copy the
   **installation link**. VERIFIED: distribute-your-apps page.
   - Pick **Sharing** (anyone with the link), not *Sharing within organization*: judges are not
     in our org. VERIFIED: same page.
   - Apps with a license in the manifest, or submitted for Marketplace, cannot be shared by link.
     VERIFIED: same page. So don't add licensing.
   - **Whether Bitbucket appears in that list, and whether the link flow works for Bitbucket
     workspaces: UNKNOWN.** The distribute page doesn't mention Bitbucket. The hello-world page
     says a distributed Bitbucket app shows a direct distribution link through a **Manage** link
     in the workspace's Forge apps section. **This is the question the kill test answers.**
   - **Generate new link** invalidates the old link and can't be undone. VERIFIED: same page.
     Don't click it after sending the link to judges.

## 6. Second person installs from the link (the actual test)

1. The second person, logged in to **their own** Atlassian account, opens the link in a
   private or incognito window.
2. They choose **their own** team workspace B. They must be an admin of it (VERIFIED:
   distribute-your-apps page says installers must be admins of the target site).
3. They open the PR prepared in step 1.4 (a repo in workspace B) and look for the panel.
4. Record: screenshots of each screen, any error text verbatim, and the time taken.

## 7. Rovo demo site (Jira + Rovo; Bitbucket not included)

```
forge site provision          # one active demo site per developer
forge install --demo-site     # or -d; cannot be combined with --site
```
- The demo site is "a fully featured Atlassian cloud site with realistic seeded data and
  enterprise editions of Jira, Confluence, Jira Service Management, and Rovo". It is active
  **90 days** by default and the CLI can't extend it. Ctrl+C doesn't cancel provisioning.
  VERIFIED:
  https://developer.atlassian.com/platform/forge/provision-a-demo-development-site/ and
  https://developer.atlassian.com/platform/forge/cli-reference/site/
- **Bitbucket on demo sites: UNKNOWN.** It isn't listed, so assume the PR panel can't be tested
  there. The demo site is for the Jira issue panel and Rovo work.
- `CODEGEIST_PLAN.md` section 1 says provisioning "may be temporarily unavailable (retry later)",
  from a community thread. That wasn't re-checked (UNKNOWN). Start this first on D1, because it
  can take a while.
- **What to check there:**
  1. The site URL opens and you can log in.
  2. **Rovo Chat** opens; this is the reason to use a demo site, since free developer sites lack it.
  3. You can create a Jira issue.
  4. `forge install --demo-site` of a trivial Jira app succeeds (for example
     `forge create --preset global-ui-jira-issue-panel`; the preset name is VERIFIED on the create
     page).
  5. Note the expiry date. 90 days from Dec 1 is **about Mar 1, 2027**, after judging ends
     around Feb 3. Write the real date here.

## 8. Pass / fail

**PASS** means all of these, by **tomorrow (Dec 1) 20:00 IST**:
1. The app is deployed to production and sharing is on, with an installation link.
2. The second person, on their own account, installs it from the link onto their own Bitbucket
   team workspace without any CLI.
3. The panel renders on a PR Overview tab in their workspace.

**FAIL** means any of these:
- Bitbucket isn't selectable as an install target for link sharing.
- The link install errors out on a team workspace.
- The panel never renders for the second person.

**Fallback if FAIL:** switch the main surface to a **Jira issue panel**.
1. Run the same steps 3–6 with `forge create --preset global-ui-jira-issue-panel` (or a Jira
   template), installed on the demo site or a Jira site.
2. The second person installs from the link onto their own Jira site.
3. The app still reads Bitbucket PR data through the backend, since public repos need no token,
   and shows the verified-test status on the issue.

Record the decision and the evidence (screenshots, error text) in `CODEGEIST_PLAN.md` section 9.

## 9. Still unknown after reading the docs

- Bitbucket PR template name for `forge create`.
- Exact scopes the PR overview panel needs.
- Whether installation-link sharing supports Bitbucket workspaces.
- Whether demo sites include Bitbucket.
- The Oct 2026 changelog entries (Node 26 support, anything on Bitbucket distribution); only
  Nov 20–30 was read.
