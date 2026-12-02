// Bitbucket pull-request overview panel (UI Kit). Shows the latest analysis of this PR,
// starts a new one, and polls until it finishes. All data comes from src/index.js resolvers.
import React, { useEffect, useRef, useState } from 'react';
import ForgeReconciler, {
  Box, Button, CodeBlock, Heading, Inline, Lozenge, SectionMessage, Spinner, Stack, Text,
} from '@forge/react';
import { invoke } from '@forge/bridge';
import { isTerminal, recordView, summary } from '../lib';

const POLL_MS = 5000;
const MAX_POLLS = 180; // 15 minutes

const Gap = ({ record }) => {
  const v = recordView(record);
  const [open, setOpen] = useState(false);
  return (
    <Box padding="space.100">
      <Stack space="space.075">
        <Inline space="space.100" alignBlock="center" shouldWrap>
          <Lozenge appearance={v.statusAppearance}>{v.statusText}</Lozenge>
          <Text>{v.where}</Text>
        </Inline>
        <Text>Why it was untested: {v.why}</Text>
        {v.reusedFrom && <Text>Closed by the same test as {v.reusedFrom}.</Text>}
        {v.test && (
          <Stack space="space.050">
            <Inline space="space.100" alignBlock="center">
              <Button appearance="subtle" onClick={() => setOpen(!open)}>
                {open ? 'Hide test' : 'Show verified test'}
              </Button>
              {v.tier && <Text>written by {v.tier}, {v.attempts} attempt(s)</Text>}
              {v.mutationText && <Text>{v.mutationText}</Text>}
            </Inline>
            {open && <CodeBlock language="python" text={v.test} showLineNumbers />}
          </Stack>
        )}
        {!v.test && v.lastMessage && <Text>Last attempt: {v.lastMessage.slice(0, 300)}</Text>}
      </Stack>
    </Box>
  );
};

const Result = ({ job }) => {
  if (job.status === 'error' || job.status === 'timeout') {
    return <SectionMessage appearance="error" title="The analysis did not finish"><Text>{job.error}</Text></SectionMessage>;
  }
  const s = summary(job.result);
  return (
    <Stack space="space.150">
      <SectionMessage appearance={s.flagged || s.skipped ? 'warning' : 'success'} title={s.line}>
        <Text>
          Commit {job.head_sha}. A test counts as verified only if it passed in an isolated sandbox, ran the untested
          lines (or took the branch that was never taken) and asserts a non-constant value. Verified does not mean
          the code is correct.
        </Text>
      </SectionMessage>
      {job.result.records.map((r) => <Gap key={r.gap.label} record={r} />)}
    </Stack>
  );
};

const App = () => {
  const [state, setState] = useState({ phase: 'loading' });
  const polls = useRef(0);
  const mounted = useRef(true); // false once the panel closes: no more polls or state updates

  const poll = async (id) => {
    if (!mounted.current) return;
    const res = await invoke('getJob', { id });
    if (!mounted.current) return;
    if (res.error) return setState({ phase: 'error', message: res.error });
    if (res.done) return setState({ phase: 'result', job: res.job });
    polls.current += 1;
    if (polls.current > MAX_POLLS) return setState({ phase: 'error', message: 'Still running after 15 minutes. Reload the page later.' });
    setState({ phase: 'running', job: res.job });
    setTimeout(() => poll(id), POLL_MS);
  };

  const load = async () => {
    const res = await invoke('getLatest');
    if (res.error) return setState({ phase: 'error', message: res.error });
    if (!res.job) return setState({ phase: 'idle' });
    if (isTerminal(res.job.status)) return setState({ phase: 'result', job: res.job });
    setState({ phase: 'running', job: res.job });
    poll(res.job.id);
  };

  const start = async () => {
    setState({ phase: 'starting' });
    const res = await invoke('startAnalysis');
    if (res.error) return setState({ phase: 'error', message: res.error });
    polls.current = 0;
    setState({ phase: 'running', job: { status: res.status } });
    poll(res.id);
  };

  useEffect(() => {
    mounted.current = true;
    load();
    return () => { mounted.current = false; };
  }, []);

  const busy = ['loading', 'starting', 'running'].includes(state.phase);
  return (
    <Stack space="space.200">
      <Inline spread="space-between" alignBlock="center">
        <Heading size="small">Untested changes in this pull request</Heading>
        <Button appearance="primary" isDisabled={busy} onClick={start}>
          {state.phase === 'result' ? 'Analyse again' : 'Find untested changes'}
        </Button>
      </Inline>
      {state.phase === 'loading' && <Spinner label="Loading" />}
      {state.phase === 'idle' && (
        <Text>Not analysed yet. The analysis runs this PR's tests with branch coverage, finds the new or changed lines they
          never run, and writes a test for each one that is accepted only if it really runs them.</Text>
      )}
      {(state.phase === 'starting' || state.phase === 'running') && (
        <Inline space="space.100" alignBlock="center">
          <Spinner size="small" label="Running" />
          <Text>{state.job?.status === 'queued' ? 'Queued' : 'Running'}: cloning, running the existing tests, generating and verifying tests. This usually takes 1 to 5 minutes.</Text>
        </Inline>
      )}
      {state.phase === 'error' && <SectionMessage appearance="error" title="Something went wrong"><Text>{state.message}</Text></SectionMessage>}
      {state.phase === 'result' && <Result job={state.job} />}
    </Stack>
  );
};

ForgeReconciler.render(<React.StrictMode><App /></React.StrictMode>);
