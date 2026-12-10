#!/usr/bin/env python3
"""Exact 0/1 knapsack batch solver (make.fun entry).

Reads the single batch file in MAKEFUN_INPUT_DIR (default /input),
writes answers to the matching .out file in MAKEFUN_OUTPUT_DIR
(default /output).  Standard library only, deterministic.

Every case meets one of four bounds (small n*W, small n*total-value,
n <= 30, or everything fits), so each case is solved by the cheapest
exact method for its shape:

* all usable items fit      -> sum of values
* capacity DP / value DP    -> SWAR: the whole DP row is packed into
  one big integer (48-bit lanes for values, 64-bit lanes for weights)
  and each item updates every lane with a handful of C-level bigint
  operations, including a branchless parallel max/min.
* small n, huge W and values -> Pareto-frontier merge with a size cap,
  falling back to meet-in-the-middle when the frontier explodes
  (e.g. values almost proportional to weights).
"""

import os
import sys
from bisect import bisect_right


# ---------------------------------------------------------------- SWAR DP

def capacity_dp(items, cap):
    """Max value with total weight <= cap.  Values < 2**45, so 48-bit
    lanes never carry into a neighbour when an item value (< 2**30)
    is added."""
    lanes = cap + 1
    rep = int.from_bytes(b"\x01\x00\x00\x00\x00\x00" * lanes, "little")
    high = int.from_bytes(b"\x00\x00\x00\x00\x00\x80" * lanes, "little")
    full = (1 << (48 * lanes)) - 1
    dp = 0
    excess = 0  # lanes shifted past the top since the last mask
    mask_at = lanes if lanes > 64 else 64
    for w, v in items:
        cand = (dp + v * rep) << (48 * w)
        # Parallel max: (dp|high)-cand sets a lane's top bit exactly
        # where dp >= cand, with no borrow across lanes (both < 2**46).
        t = (dp | high) - cand
        th = t & high
        m = th - (th >> 47)  # 0x7fff... where dp wins, else 0
        dp = cand ^ ((dp ^ cand) & m)
        excess += w
        if excess > mask_at:
            dp &= full
            excess = 0
    return (dp >> (48 * cap)) & ((1 << 48) - 1)


def value_dp(items, cap, total_value):
    """Min weight for each exact value, packed in 64-bit lanes
    (weights and capped sums stay far below 2**63)."""
    lanes = total_value + 1
    rep = int.from_bytes((b"\x01" + b"\x00" * 7) * lanes, "little")
    high = int.from_bytes((b"\x00" * 7 + b"\x80") * lanes, "little")
    full = (1 << (64 * lanes)) - 1
    inf = cap + 1
    dp = (inf * rep) & (full ^ ((1 << 64) - 1))  # lane 0 = 0, rest inf
    excess = 0
    mask_at = lanes if lanes > 64 else 64
    low_inf = {}  # lanes below v must read as +inf, not 0, for the min
    for w, v in items:
        fill = low_inf.get(v)
        if fill is None:
            fill = (rep << 62) & ((1 << (64 * v)) - 1)
            low_inf[v] = fill
        cand = ((dp + w * rep) << (64 * v)) | fill
        t = (dp | high) - cand
        th = t & high
        m = th - (th >> 63)  # lanes where dp >= cand take cand (min)
        dp = dp ^ ((dp ^ cand) & m)
        excess += v
        if excess > mask_at:
            dp &= full
            excess = 0
    dp &= full
    # Highest value lane whose min weight fits: parallel compare of
    # the broadcast capacity against every lane at once.
    t = ((cap * rep) | high) - dp
    hits = (t & high) >> 63  # one bit at each fitting lane's base
    return (hits.bit_length() - 1) // 64


# ------------------------------------------------------- frontier / MITM

def pareto(items, cap, frontier_cap):
    """Pareto frontier of (weight, value) pairs, pruned to strictly
    increasing values.  Returns None if the frontier grows past the
    cap (caller falls back to meet-in-the-middle)."""
    frontier = [(0, 0)]
    for wi, vi in items:
        shifted = [(w + wi, v + vi) for w, v in frontier if w + wi <= cap]
        both = sorted(frontier + shifted)  # Timsort merges the two runs
        pruned = []
        best = -1
        append = pruned.append
        for w, v in both:
            if v > best:
                best = v
                if pruned and pruned[-1][0] == w:
                    pruned[-1] = (w, v)  # same weight, higher value wins
                else:
                    append((w, v))
        if len(pruned) > frontier_cap:
            return None
        frontier = pruned
    return frontier[-1][1]


def meet_in_the_middle(items, cap):
    half = len(items) // 2

    def enumerate_subsets(part):
        weights = [0]
        values = [0]
        for wi, vi in part:
            weights += [x + wi for x in weights]
            values += [x + vi for x in values]
        return weights, values

    a_w, a_v = enumerate_subsets(items[:half])
    b_w, b_v = enumerate_subsets(items[half:])
    b_pairs = sorted(zip(b_w, b_v))
    bw = []
    bv = []
    best = -1
    for w, v in b_pairs:
        if w > cap:
            break
        if v > best:
            best = v
            bw.append(w)
            bv.append(v)
    return max(
        v + bv[bisect_right(bw, cap - w) - 1]
        for w, v in zip(a_w, a_v)
        if w <= cap
    )


# ----------------------------------------------------------------- solver

def solve_case(weights, values, cap):
    items = [(w, v) for w, v in zip(weights, values) if w <= cap and v]
    if not items:
        return 0
    total_weight = 0
    total_value = 0
    for w, v in items:
        total_weight += w
        total_value += v
    if total_weight <= cap:
        return total_value

    n = len(items)
    cap_cells = n * (cap + 1)
    val_cells = n * (total_value + 1)

    # Small n but both DP tables huge: frontier first (fast when it
    # stays small), meet-in-the-middle when it explodes.
    if n <= 34 and min(cap_cells, val_cells) > 400_000:
        answer = pareto(items, cap, 3000)
        if answer is not None:
            return answer
        return meet_in_the_middle(items, cap)

    if min(cap_cells, val_cells) > 60_000_000:
        # Outside the stated bounds; stay exact without allocating a
        # huge DP row.
        return pareto(items, cap, 1 << 62)

    if cap_cells <= val_cells:
        if n > 2000 and cap <= 20_000:
            items = trim_by_weight(items, cap)
        return capacity_dp(items, cap)
    return value_dp(items, cap, total_value)


def trim_by_weight(items, cap):
    """At most cap//w items of weight w can be taken, so keep only
    that many highest-value ones.  Turns e.g. 20,000 items with
    cap 60 into a few hundred."""
    by_weight = {}
    for w, v in items:
        by_weight.setdefault(w, []).append(v)
    trimmed = []
    for w, vs in by_weight.items():
        keep = cap // w
        if len(vs) > keep:
            vs.sort(reverse=True)
            del vs[keep:]
        trimmed.extend((w, v) for v in vs)
    return trimmed


# -------------------------------------------------------------------- I/O

def main(argv):
    if len(argv) > 1:  # local testing: main.py <input> [output]
        in_path = argv[1]
        out_path = argv[2] if len(argv) > 2 else None
    else:
        in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
        out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
        names = [name for name in os.listdir(in_dir) if name.endswith(".in")]
        if not names:
            names = os.listdir(in_dir)
        name = sorted(names)[0]
        in_path = os.path.join(in_dir, name)
        out_path = os.path.join(out_dir, name.rsplit(".", 1)[0] + ".out")

    with open(in_path, "rb") as handle:
        nums = list(map(int, handle.read().split()))

    answers = []
    pos = 1
    for _ in range(nums[0] if nums else 0):
        count = nums[pos]
        cap = nums[pos + 1]
        pos += 2
        end = pos + 2 * count
        answers.append(str(solve_case(nums[pos:end:2], nums[pos + 1:end:2], cap)))
        pos = end

    text = "\n".join(answers) + ("\n" if answers else "")
    if out_path is None:
        sys.stdout.write(text)
    else:
        with open(out_path, "w") as handle:
            handle.write(text)


if __name__ == "__main__":
    main(sys.argv)
