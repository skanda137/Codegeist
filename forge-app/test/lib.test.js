import { test } from 'node:test';
import assert from 'node:assert/strict';
import { describeMissingBranch, jobRequest, prFromBitbucket, query, recordView, shipStatus, summary } from '../src/lib.js';

const pr = (over = {}) => ({
  id: 7, title: 't',
  source: { repository: { full_name: 'acme-team/billing' }, commit: { hash: 'abcdef123456' } },
  destination: { repository: { full_name: 'acme-team/billing' } }, ...over,
});

test('PR from Bitbucket: same-repo PR maps to the backend fields', () => {
  assert.deepEqual(prFromBitbucket(pr()), { repoFullName: 'acme-team/billing', prId: 7, headSha: 'abcdef123456', title: 't' });
});

test('PR from a fork is refused with a clear message', () => {
  assert.throws(() => prFromBitbucket(pr({ source: { repository: { full_name: 'x/fork' }, commit: { hash: 'abcdef1' } } })), /forks/);
});

test('bad commit or name from Bitbucket is refused', () => {
  assert.throws(() => prFromBitbucket(pr({ source: { repository: { full_name: 'acme-team/billing' }, commit: { hash: 'HEAD' } } })), /Unexpected/);
});

test('job request needs an installation and a non-empty diff', () => {
  const p = prFromBitbucket(pr());
  assert.throws(() => jobRequest('', p, 'diff'), /installation/);
  assert.throws(() => jobRequest('ari:x', p, '  '), /empty diff/);
  assert.deepEqual(Object.keys(jobRequest('ari:x', p, 'd')), ['installation_id', 'repo_full_name', 'pr_id', 'head_sha', 'diff']);
});

test('query encodes values', () => {
  assert.equal(query({ a: 'x/y', b: 1 }), 'a=x%2Fy&b=1');
});

test('missing branch tokens read as sentences', () => {
  assert.equal(describeMissingBranch('5:8'), 'line 5 → line 8 was never taken');
  assert.match(describeMissingBranch('5:exit'), /leaving the function/);
});

const result = {
  counts: { gaps_found: 2, verified: 1, skipped_budget: 0 },
  records: [
    { gap: { file: 'b.py', start_line: 5, end_line: 5, function_context: 'f', reason: 'partial_branch', missing_branches: ['5:8'], label: 'b.py:5' },
      final_status: 'verified_pass', covered_by: null, attempts: [{ tier: 'nano', code: 'def test_x(): assert f(1) == 2', verdict: { verified: true, message: 'ok' } }] },
    { gap: { file: 'b.py', start_line: 9, end_line: 11, function_context: '', reason: 'uncovered', missing_branches: [], label: 'b.py:9-11' },
      final_status: 'exhausted', covered_by: null, attempts: [{ tier: 'ultra', code: 'x', verdict: { verified: false, message: 'AttributeError' } }] },
  ],
};

test('record view shows where, why and the verified test', () => {
  const v = recordView(result.records[0]);
  assert.equal(v.where, 'b.py, line 5 in f()');
  assert.equal(v.why, 'line 5 → line 8 was never taken');
  assert.equal(v.statusText, 'Verified test');
  assert.equal(v.test, 'def test_x(): assert f(1) == 2');
  const w = recordView(result.records[1]);
  assert.equal(w.test, null);
  assert.equal(w.lastMessage, 'AttributeError');
});

test('mutation score reads as small code changes, with the equivalent-mutant caveat', () => {
  const withScore = (mutation) => recordView({ ...result.records[0], mutation });
  assert.equal(withScore({ killed: 4, total: 6 }).mutationText,
    'kills 4 of 6 small code changes (survivors can be equivalent mutants)');
  assert.equal(withScore({ killed: 0, total: 0 }).mutationText, null);
  assert.equal(withScore(null).mutationText, null);
  assert.equal(recordView(result.records[1]).mutationText, null);
});

test('mutation score: budget and timed-out mutants are said plainly', () => {
  const rec = (over) => recordView({ ...result.records[0], ...over });
  assert.equal(rec({ mutation: null, mutation_skipped: 'budget' }).mutationText,
    'mutation score not measured (time budget)');
  assert.equal(rec({ mutation: { killed: 2, total: 3, timed_out: 1 } }).mutationText,
    'kills 2 of 3 small code changes (survivors can be equivalent mutants); 1 more timed out, not counted');
  assert.equal(rec({ mutation: { killed: 0, total: 0, timed_out: 2 } }).mutationText,
    '2 small code changes timed out, so no mutation score');
  assert.equal(recordView({ ...result.records[1], mutation_skipped: 'budget' }).mutationText, null);
});

test('summary and ship status never overclaim', () => {
  assert.equal(summary(result).flagged, 1);
  const done = { status: 'done', repo_full_name: 'acme-team/billing', pr_id: 7, head_sha: 'abc1234', result };
  assert.match(shipStatus(done), /Not safe to call fully tested.*b\.py, lines 9-11/);
  const clean = { ...done, result: { counts: { gaps_found: 1, verified: 1 }, records: [result.records[0]] } };
  assert.match(shipStatus(clean), /not proof the code is correct/);
  assert.match(shipStatus(null), /not been analysed/);
  assert.match(shipStatus({ ...done, status: 'running' }), /running/);
});

test('gaps skipped by the time budget are labelled and counted with skipped', () => {
  const skippedTime = { gap: { file: 'b.py', start_line: 20, end_line: 21, function_context: 'g', reason: 'uncovered', missing_branches: [], label: 'b.py:20-21' },
    final_status: 'skipped_time', covered_by: null, attempts: [] };
  assert.equal(recordView(skippedTime).statusText, 'Skipped (time budget)');
  const partial = { counts: { gaps_found: 2, verified: 1, skipped_budget: 0, skipped_time: 1 }, records: [result.records[0], skippedTime] };
  const s = summary(partial);
  assert.equal(s.skipped, 1);
  assert.match(s.line, /1 skipped \(time budget\)/);
  const job = { status: 'done', repo_full_name: 'acme-team/billing', pr_id: 7, head_sha: 'abc1234', result: partial };
  assert.match(shipStatus(job), /Not safe to call fully tested.*b\.py, lines 20-21/);
});

test('a gap closed by an earlier gap reads as a place, not the internal label', () => {
  const view = (covered_by) => recordView({ ...result.records[0], final_status: 'verified_pass', covered_by, attempts: [] });
  assert.equal(view('billing.py:5 (in calculate_discount) [partial_branch]').reusedFrom, 'billing.py line 5');
  assert.equal(view('billing.py:8-9 (in calculate_discount) [uncovered]').reusedFrom, 'billing.py lines 8-9');
  assert.equal(view('billing.py:14 [uncovered]').reusedFrom, 'billing.py line 14');
  assert.equal(view('something unexpected').reusedFrom, 'something unexpected');
  assert.equal(view(null).reusedFrom, null);
});
