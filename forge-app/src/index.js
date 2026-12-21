// Forge backend functions: the PR panel's resolver and the Rovo agent's action.
//
// The heavy work (cloning, pytest, coverage, the sandbox, the model) runs on our HTTPS backend
// (backend/ in this repository), because Forge functions are Node.js with short time limits.
// This file only reads the pull request from Bitbucket, forwards it, and relays results.
//
// Configuration (Forge environment variables, set once per environment):
//   forge variables set VTGA_BACKEND_URL https://<your backend domain>
//   forge variables set --encrypt VTGA_SHARED_SECRET <same value as the backend's>
// The backend domain must also be listed in manifest.yml under permissions.external.fetch.backend.

import Resolver from '@forge/resolver';
import api, { fetch, route } from '@forge/api';
import { isTerminal, jobRequest, prFromBitbucket, query, shipStatus } from './lib';

function settings() {
  const url = process.env.VTGA_BACKEND_URL;
  const secret = process.env.VTGA_SHARED_SECRET;
  if (!url || !secret) {
    throw new Error('The app is not configured: VTGA_BACKEND_URL and VTGA_SHARED_SECRET must be set with forge variables set');
  }
  return { url: url.replace(/\/+$/, ''), secret };
}

async function backend(path, init = {}) {
  const { url, secret } = settings();
  let res;
  try {
    res = await fetch(`${url}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', 'X-VTGA-Secret': secret },
    });
  } catch (err) {
    return { status: 503, body: { detail: 'The analysis service is unreachable right now. Try again later.' } };
  }
  const text = await res.text();
  let body;
  try {
    body = JSON.parse(text);
  } catch {
    body = { detail: `The analysis service answered HTTP ${res.status}` };
  }
  return { status: res.status, body };
}

async function bitbucketJson(r) {
  const res = await api.asApp().requestBitbucket(r, { headers: { Accept: 'application/json' } });
  if (!res.ok) throw new Error(`Bitbucket API answered HTTP ${res.status}`);
  return res.json();
}

async function bitbucketText(r) {
  const res = await api.asApp().requestBitbucket(r);
  if (!res.ok) throw new Error(`Bitbucket API answered HTTP ${res.status} for the diff`);
  return res.text();
}

// context.workspaceId and context.extension.repository.uuid are UUIDs in braces; route`` encodes them.
function prRoute(context) {
  const ws = context.workspaceId;
  const repo = context.extension?.repository?.uuid;
  const prId = context.extension?.pullRequest?.id;
  if (!ws || !repo || !prId) throw new Error('This panel only works on a pull request page');
  return { ws, repo, prId };
}

async function readPr(context) {
  const { ws, repo, prId } = prRoute(context);
  const prJson = await bitbucketJson(route`/2.0/repositories/${ws}/${repo}/pullrequests/${prId}`);
  return prFromBitbucket(prJson);
}

const resolver = new Resolver();

// Panel load: the latest analysis of this PR (if any), so reopening the page shows the result.
resolver.define('getLatest', async ({ context }) => {
  try {
    const pr = await readPr(context);
    const { status, body } = await backend(`/prs/latest?${query({
      installation_id: context.installContext, repo_full_name: pr.repoFullName, pr_id: pr.prId,
    })}`);
    if (status === 404) return { pr, job: null };
    if (status !== 200) return { pr, error: body.detail ?? `HTTP ${status}` };
    return { pr, job: body };
  } catch (err) {
    return { error: err.message };
  }
});

resolver.define('startAnalysis', async ({ context }) => {
  try {
    const { ws, repo, prId } = prRoute(context);
    const pr = await readPr(context);
    const diff = await bitbucketText(route`/2.0/repositories/${ws}/${repo}/pullrequests/${prId}/diff`);
    const { status, body } = await backend('/jobs', {
      method: 'POST',
      body: JSON.stringify(jobRequest(context.installContext, pr, diff)),
    });
    if (status !== 202) return { error: body.detail ?? `HTTP ${status}` };
    return { id: body.id, status: body.status };
  } catch (err) {
    return { error: err.message };
  }
});

resolver.define('getJob', async ({ payload, context }) => {
  if (!/^[A-Za-z0-9_-]{8,64}$/.test(payload?.id ?? '')) return { error: 'bad job id' };
  const { status, body } = await backend(`/jobs/${payload.id}?${query({ installation_id: context.installContext })}`);
  if (status !== 200) return { error: body.detail ?? `HTTP ${status}` };
  return { job: body, done: isTerminal(body.status) };
});

export const handler = resolver.getDefinitions();

// Rovo action "get PR test status". Inputs are declared in manifest.yml.
// The agent is installed on the Atlassian site, the panel on the Bitbucket workspace: they are
// different installations, so this action reads by repository and PR (public repositories only),
// not by installation.
export async function getPrTestStatus(payload) {
  const repoFullName = String(payload?.repoFullName ?? '').trim();
  const prId = Number(payload?.pullRequestId);
  if (!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,61}\/[A-Za-z0-9][A-Za-z0-9_.-]{0,61}$/.test(repoFullName) || !Number.isInteger(prId) || prId < 1) {
    return 'I need the repository as workspace/repo-slug and the pull request number.';
  }
  const { status, body } = await backend(`/public/prs/latest?${query({ repo_full_name: repoFullName, pr_id: prId })}`);
  if (status === 404) return shipStatus(null);
  if (status !== 200) return `The analysis service could not answer: ${body.detail ?? `HTTP ${status}`}`;
  return shipStatus(body);
}
