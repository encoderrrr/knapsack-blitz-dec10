# knapsack-blitz-dec10

[![make.fun · u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)
[![rank](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/encoderrrr/knapsack-blitz-dec10/rank.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)
[![reward](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/encoderrrr/knapsack-blitz-dec10/reward.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)

Entry for the [make.fun "0/1 Knapsack Blitz: Fastest Solver Wins" bounty](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313).

## The solver

`main.py` (Python 3.13, standard library only) reads the batch of
0/1 knapsack cases from the single file in `/input` and writes one
exact maximum-value answer per case to the matching file in
`/output`. Every case meets one of four bounds (small `n * W`, small
`n * total value`, `n <= 30`, or everything fits), and each case is
solved by the cheapest exact method for its shape:

- **Everything fits** — the answer is the sum of usable values.
- **Capacity DP / value DP, SWAR-packed** — the whole DP row lives in
  one big integer (48-bit lanes for values, 64-bit lanes for
  weights). Each item shifts the packed row, adds its value/weight
  to every lane at once, and takes a branchless parallel max/min via
  a guard-bit subtraction, so a DP row update is a handful of
  C-level bigint operations instead of a Python loop over cells.
  When many items share a small capacity, items are first trimmed
  per weight to the highest-value ones that could ever be taken.
- **Small n, huge weights and values** — a Pareto-frontier merge
  (fast when the frontier stays small), falling back to
  meet-in-the-middle when the frontier explodes, as it does when
  values are almost proportional to weights.

Input is parsed with a single `map(int, data.split())`; the program
is deterministic and uses no network.
