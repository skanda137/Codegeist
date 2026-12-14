// Pure helpers shared by the resolver, the Rovo action and the panel.
// No Forge imports here, so `node --test` can exercise every rule (see test/lib.test.js).

const SHA_RE = /^[0-9a-f]{7,40}$/;
const FULL_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,61}\/[A-Za-z0-9][A-Za-z0-9_.-]{0,61}$/;
const TERMINAL = ['done', 'error', 'timeout'];

// Bitbucket PR JSON (GET /2.0/repositories/{ws}/{repo}/pullrequests/{id}) -> what the backend needs.
// Throws with a message the panel shows as is.
export function prFromBitbucket(pr) {
  const src = pr?.source?.repository?.full_name;
  const dst = pr?.destination?.repository?.full_name;
  const sha = pr?.source?.commit?.hash;
  if (!src || !dst || !sha || !Number.isInteger(pr.id)) {
    throw new Error('Bitbucket returned a pull request without source, destination or commit');
  }
  if (src !== dst) {
    throw new Error('Pull requests from forks are not supported yet: the head commit is not in this repository');
  }
  if (!FULL_NAME_RE.test(dst) || !SHA_RE.test(sha)) {
    throw new Error(`Unexpected repository name or commit from Bitbucket: ${dst} @ ${sha}`);
  }
  return { repoFullName: dst, prId: pr.id, headSha: sha, title: pr.title ?? '' };
}

export function jobRequest(installationId, pr, diff) {
  if (!installationId) throw new Error('Forge did not provide an installation context');
  if (!diff || !diff.trim()) throw new Error('This pull request has an empty diff');
  return {
    installation_id: installationId,
    repo_full_name: pr.repoFullName,
    pr_id: pr.prId,
    head_sha: pr.headSha,
    diff,
  };
}

export function query(params) {
  return Object.entries(params)
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
    .join('&');
}

export const isTerminal = (status) => TERMINAL.includes(status);

// coverage.py missing-branch token "<line>:<dest>" (dest is a line number or "exit").
export function describeMissingBranch(token) {
  const [from, to] = String(token).split(':');
  if (to === 'exit' || (to && to.startsWith('-'))) return `line ${from} → leaving the function was never taken`;
  return `line ${from} → line ${to} was never taken`;
}

const STATUS = {
  verified_pass: { text: 'Verified test', appearance: 'success' },
  exhausted: { text: 'Flagged for human review', appearance: 'removed' },
  skipped_budget: { text: 'Skipped (per-run budget)', appearance: 'default' },
  skipped_time: { text: 'Skipped (time budget)', appearance: 'default' },
};

// The backend sends the earlier gap as its internal label: "file:5 (in fn) [partial_branch]" or "file:8-9 [uncovered]".
// Show a place instead; anything unrecognised is shown as it came.
export function describeCoveredBy(label) {
  if (!label) return null;
  const m = /^(.+?):(\d+)(?:-(\d+))?(?: \(in [^)]*\))? \[[a-z_]+\]$/.exec(String(label));
  if (!m) return label;
  return `${m[1]} ${m[3] ? `lines ${m[2]}-${m[3]}` : `line ${m[2]}`}`;
}

export function recordView(record) {
  const g = record.gap;
  const lines = g.start_line === g.end_line ? `line ${g.start_line}` : `lines ${g.start_line}-${g.end_line}`;
  const where = `${g.file}, ${lines}${g.function_context ? ` in ${g.function_context}()` : ''}`;
  const why = g.reason === 'partial_branch'
    ? (g.missing_branches ?? []).map(describeMissingBranch).join('; ') || 'a branch was never taken'
    : 'these lines never ran under the existing tests';
  const status = STATUS[record.final_status] ?? { text: record.final_status, appearance: 'default' };
  const verifiedAttempt = (record.attempts ?? []).find((a) => a.verdict?.verified);
  const last = (record.attempts ?? []).at(-1);
  const m = record.mutation;
  return {
    where,
    why,
    statusText: status.text,
    statusAppearance: status.appearance,
    reusedFrom: describeCoveredBy(record.covered_by),
    test: verifiedAttempt?.code ?? null,
    tier: verifiedAttempt?.tier ?? null,
    attempts: (record.attempts ?? []).length,
    lastMessage: verifiedAttempt ? verifiedAttempt.verdict.message : last?.verdict?.message ?? null,
    mutationText: verifiedAttempt ? mutationText(m, record.mutation_skipped) : null,
  };
}

// Only for a verified test. Timed-out mutants are not in total (mutants.py says why).
function mutationText(m, skipped) {
  if (skipped === 'budget') return 'mutation score not measured (time budget)';
  if (!m) return null;
  const t = m.timed_out ?? 0;
  if (m.total > 0) {
    return `kills ${m.killed} of ${m.total} small code changes (survivors can be equivalent mutants)`
      + (t ? `; ${t} more timed out, not counted` : '');
  }
  return t ? `${t} small code changes timed out, so no mutation score` : null;
}

export function summary(result) {
  const c = result.counts;
  const flagged = result.records.filter((r) => r.final_status === 'exhausted').length;
  const budget = c.skipped_budget ?? 0;
  const time = c.skipped_time ?? 0;
  return {
    gaps: c.gaps_found,
    verified: c.verified,
    flagged,
    skipped: budget + time,
    line: c.gaps_found === 0
      ? 'Every changed line is covered by the existing tests.'
      : `${c.gaps_found} untested change(s): ${c.verified} now have a verified test, ${flagged} flagged for human review`
        + (budget ? `, ${budget} skipped (per-run budget)` : '')
        + (time ? `, ${time} skipped (time budget)` : '') + '.',
  };
}

// Rovo action answer. A plain-text answer the agent quotes; it never claims more than the job shows.
export function shipStatus(job) {
  if (!job) return 'This pull request has not been analysed yet. Open it in Bitbucket and press "Find untested changes".';
  if (!isTerminal(job.status)) return `An analysis of ${job.repo_full_name}#${job.pr_id} is ${job.status}. Ask again in a few minutes.`;
  if (job.status !== 'done') return `The last analysis of ${job.repo_full_name}#${job.pr_id} did not finish (${job.status}): ${job.error ?? 'no detail'}`;
  const s = summary(job.result);
  const head = `Pull request ${job.repo_full_name}#${job.pr_id} at commit ${job.head_sha}: ${s.line}`;
  if (s.flagged === 0 && s.skipped === 0) {
    return `${head} Every new or changed line is either covered by existing tests or by a generated test that passed in a sandbox, ran the untested lines (or took the untaken branch) and asserts a non-constant value. This is not proof the code is correct.`;
  }
  const open = job.result.records.filter((r) => r.final_status !== 'verified_pass').map((r) => recordView(r).where);
  return `${head} Not safe to call fully tested. Still untested: ${open.join('; ')}.`;
}
