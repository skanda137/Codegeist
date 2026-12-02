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
