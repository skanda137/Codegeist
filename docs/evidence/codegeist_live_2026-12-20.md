# Live run through the Bitbucket panel, 2026-12-20

One analysis, **one run, not a rate.** Production Forge app on `codegeist936`, backend on the Azure VM, real Nemotron on
Nebius Token Factory (`generator: llm`). Pull request 1 of `codegeist936/inventory-demo`
(`feature/stock-tools` into `main`), started by pressing **Find untested changes** once. Raw data:
[codegeist_live_2026-12-20.json](codegeist_live_2026-12-20.json) (the backend's job result; no secrets, no server paths).

## Totals
| | |
|---|---|
| Gaps found | 6 |
| Verified | 6 (4 by their own test, 2 closed by an earlier test) |
| Not verified, errored, skipped (budget / time) | 0, 0, 0, 0 |
| Tests the model wrote | 5 (one rejected, see below) |
| Model calls | 6: 5 Nano, 1 Super; one of the Nano calls was the lint repair round |
| Tokens | not recorded: the backend's reply log has no usage field (Token Factory's dashboard has the total) |
| Time | 21.6 s from press to finished job; 18.98 s in the pipeline |
| Mutation check | 10 of 12 mutants killed, over the 4 tests that have their own score |

## Per gap
| Gap | Reason | Branch never taken | Result | Verified by | Mutants killed | Seconds |
|---|---|---|---|---|---|---|
| `inventory.py:22` `remove` | partial_branch | 22:23 | verified_pass | nano #1 | 1/2 | 3.51 |
| `inventory.py:23` `remove` | uncovered | - | verified_pass | earlier test (inventory.py:22 (in remove)) | none (reused test) | 0.78 |
| `inventory.py:24` `remove` | partial_branch | 24:25 | verified_pass | nano #1 | 2/2 | 2.44 |
| `inventory.py:25` `remove` | uncovered | - | verified_pass | earlier test (inventory.py:24 (in remove)) | none (reused test) | 1.31 |
| `inventory.py:31-36` `reserve` | uncovered | - | verified_pass | nano #1 | 4/4 | 3.89 |
| `inventory.py:39-43` `low_stock` | uncovered | - | verified_pass | nano #1 (rejected), super #2 | 3/4 | 6.49 |

## The rejected, then verified moment
Gap `inventory.py:39-43` (`low_stock`): attempt 1, Nano, **rejected**: the test failed (`coverage_hit: False`). Pytest said
`E       AssertionError: assert ['sku_b', 'sku_c'] == ['sku_c', 'sku_b']`. The model had assumed the result is ordered from the lowest stock up; the code returns
the SKUs in alphabetical order (`sorted(self._stock.items())`). Attempt 2, Super, passed and executed the target lines. This is a real failed attempt followed by a
verified one on the same gap, so the video uses it.

## Other things in this run
- Gap `inventory.py:22`: Nano's first reply used `pytest` without importing it. The lint caught it and the one repair call
  fixed it; the test then took the branch the suite never took. That is the defect class our earlier evals found.
- Gaps 23 and 25 are the bodies of the `if`s at 22 and 24. The tests written for 22 and 24 also run them, so no extra call.
- "Verified" means: passes, executes the gap, asserts a non-constant value. It does not mean the test catches every bug
  (here 2 of 12 mutants survived).
