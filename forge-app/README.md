# Forge app: Bitbucket PR panel + Rovo "Ship check" agent

Status tags: **VERIFIED** = run here. **INFERRED** = from docs or types, not run on Atlassian yet. **UNKNOWN** = nobody checked.

| Piece | File | Status |
|---|---|---|
| Manifest (PR overview panel, Rovo agent, action, egress, scopes) | `manifest.yml` | VERIFIED: passes `@forge/manifest` `validate()` (the validator `forge lint` uses), full mode, 0 errors |
| Pure logic (PR mapping, fork refusal, gap wording, ship-status text) | `src/lib.js` | VERIFIED: `npm test`, 8 tests |
| Resolvers + Rovo action handler | `src/index.js` | Bundles (esbuild). Behaviour on Bitbucket UNKNOWN until deployed |
| Panel UI (UI Kit) | `src/frontend/index.jsx` | Bundles (esbuild). Rendering UNKNOWN until deployed |

## Things to check on the first deploy (each was inferred, not seen)

1. `context.installContext` is set in resolver calls on Bitbucket (used as the installation id). If not, print `Object.keys(context)` once with `console.log` and use the installation field it has.
2. `context.workspaceId`, `context.extension.repository.uuid`, `context.extension.pullRequest.id` exist in the PR overview panel.
3. `requestBitbucket` follows the redirect of `/pullrequests/{id}/diff` and returns the unified diff text.
4. The PR JSON's `source.commit.hash` is the short (12-char) hash; the backend accepts 7-40 hex chars.
5. The Rovo action receives its inputs as `payload.repoFullName` and `payload.pullRequestId`.

Use `forge logs` after each check.

### Result of the first panel load (2026-12-06)

On `billing-demo` PR #1 in the `codegeist936` workspace the panel rendered with: "Something went wrong. The app is not
configured: VTGA_BACKEND_URL and VTGA_SHARED_SECRET must be set with forge variables set". Reported from a screenshot;
no `forge logs` were read. In `src/index.js`, `getLatest` runs `readPr` before `settings()` throws that message, so:

| # | Status | What this run shows |
|---|---|---|
| 1 | UNKNOWN | `context.installContext` is passed to `query()`, which does not fail when it is missing |
| 2 | VERIFIED | `prRoute` found the workspace id, repository UUID and PR id, and `requestBitbucket` returned the PR JSON |
| 3 | UNKNOWN | `getLatest` does not request the diff |
| 4 | PARTLY VERIFIED | `source.commit.hash` passed the panel's 7-40 hex check. Its length was not observed and the backend was not called |
| 5 | UNKNOWN | The Rovo action was not run |

### Result of the first analysis run (2026-12-12, development, stub generator)

On the same PR the panel button started a job on the backend and the panel showed 3 verified gaps (reported from a
screenshot). The backend log has these lines for it (installation id and client IP shortened):

```text
POST /jobs HTTP/1.1" 202 Accepted
GET /jobs/<job id>?installation_id=ari%3Acloud%3Abitbucket%3A%3Aworkspace%2F<workspace uuid> HTTP/1.1" 200 OK
```

| # | Status | What this run shows |
|---|---|---|
| 1 | VERIFIED | `context.installContext` was present: `jobRequest` throws without it, and the job was accepted. Its value is `ari:cloud:bitbucket::workspace/<uuid>` |
| 3 | VERIFIED | `startAnalysis` read the diff with `requestBitbucket` and the backend accepted it (`jobRequest` rejects an empty diff); the 3 expected gaps were found |
| 4 | VERIFIED | The backend accepted the `head_sha` Forge sent (`POST /jobs` 202; the backend requires 7-40 hex characters). That PR's head is `84df6649a4c0`, 12 characters, from Bitbucket's public API |
| 5 | UNKNOWN | The Rovo action has not run |

`forge logs` was not usable in this run (the CLI reported an expired API token), so the Forge side is shown only by the
backend's log and the panel. The tests were written by the stub generator; no model was called.

## Before the first deploy

Every value the app needs, and where it goes. Placeholders are in `<angle brackets>`. Never paste a real value into
a chat, an issue or a commit. Taken from `manifest.yml` and `src/index.js`; the CLI flags are INFERRED, because
the Forge CLI has not been run on this laptop yet.

| # | Value | Where it lives | How to set it |
|---|---|---|---|
| 0 | Node 24.22.1 or newer, the Forge CLI, a login | your machine | `node --version`, then `npm install -g @forge/cli`, then `forge login` (it asks for your Atlassian API token: type it into the CLI only) |
| 1 | `app.id` | `manifest.yml`, `app.id` (placeholder `ari:cloud:ecosystem::app/00000000-...`) | `forge register` in `forge-app/` writes it |
| 2 | Egress address: the backend's host name, no scheme, no path | `manifest.yml`, `permissions.external.fetch.backend[0].address` (placeholder `vtga-backend.example.com`) | edit the file: `address: <backend host>`, e.g. the cloudflared tunnel host or the VM's domain |
| 3 | `VTGA_BACKEND_URL` | Forge environment variable | `forge variables set VTGA_BACKEND_URL https://<backend host>` (the same host as #2) |
| 4 | `VTGA_SHARED_SECRET`, 32+ characters, the same on both sides | Forge environment variable (encrypted), and the backend's environment | generate once: `python -c "import secrets; print(secrets.token_urlsafe(32))"`; then `forge variables set --encrypt VTGA_SHARED_SECRET <secret>`, and set `VTGA_SHARED_SECRET=<secret>` in the backend's service environment |

Forge variables are per environment (development by default). For another environment, add
`-e <environment>`. Changing the egress address (#2) changes the app's permissions, so it needs a new
`forge deploy`, and installs may have to be upgraded (`forge install --upgrade`) (INFERRED).
Check: `forge variables list` shows both names, and the secret's value is hidden.

## Production deploy (placeholders only; INFERRED until run, except where tagged)

`<host>` is the backend's fixed name, for example `<label>.<region>.cloudapp.azure.com`
(`backend/deploy/VM_RUNBOOK.md` step 7). The secret is read from a file so it is never typed, printed or put in a
command line (the Forge CLI refuses an encrypted value as an argument: VERIFIED, 2026-12-12). Never commit
`manifest.yml` with a development tunnel host in it: CI rejects `trycloudflare.com`.

```powershell
cd forge-app
# 1. manifest.yml: permissions.external.fetch.backend -> - address: <host>   (no scheme, no path)
forge.cmd lint
# 2. variables for the PRODUCTION environment (-e production)
forge.cmd variables set -e production VTGA_BACKEND_URL https://<host>
cmd /c "type \\wsl.localhost\Ubuntu-24.04\home\<wsl user>\vtga-prod-secret.txt | forge.cmd variables set -e production --encrypt --read-secret-value VTGA_SHARED_SECRET"
forge.cmd variables list -e production        # both names listed; the secret shows as ****
# 3. deploy, then upgrade the installs (an egress change is a major version)
forge.cmd deploy -e production --non-interactive --approve MAJOR_VERSION_RULE
forge.cmd install --upgrade -e production --product bitbucket --site https://bitbucket.org/<workspace>/ --non-interactive
```

Variables only reach a deployment made after they are set (VERIFIED: the CLI says so). Installs made from the share link
are upgraded by their own workspace admins; expect one confirmation prompt (INFERRED). After the deploy, restore the
placeholder in `manifest.yml` only if you do not want the host in git; a fixed domain is not a secret and may stay.

## Setup

```powershell
npm install
forge register                      # replaces app.id in manifest.yml
# edit manifest.yml: permissions.external.fetch.backend address = your backend domain
forge variables set VTGA_BACKEND_URL https://<backend domain>
forge variables set --encrypt VTGA_SHARED_SECRET <same secret as the backend>
forge deploy
forge install                       # pick Bitbucket and your team workspace
forge install                       # again, pick the Atlassian site for the Rovo agent
npm test
```
