"""Reference loop for the paper engine: the executable specification (test-only).

A plain day-by-day loop that follows design.md "Timeline of Day i" literally, with explicit units
and equity and no closed form. It works with float or fractions.Fraction inputs, so the worked
examples can be checked exactly. Entertainment and educational project; not financial advice.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence


@dataclass
class RefFill:
    day: int
    side: str  # "buy" | "sell"
    action: str  # "open" | "close"
    position: int  # +1 long, -1 short (the position being opened or closed)
    units: Any  # positive
    ref_price: Any
    fill_price: Any
    commission: Any
    slippage: Any
    equity_after: Any


@dataclass
class RefLiquidation:
    day: int
    price: Any
    kind: str  # "gap" (a), "cost" (b), "open" (c), "intra"
    gapped: bool
    shortfall: Any
    position: int
    units: Any  # signed
    equity_before: Any


@dataclass
class RefResult:
    equity: list = field(default_factory=list)
    equity_open: list = field(default_factory=list)
    held: list = field(default_factory=list)
    units: list = field(default_factory=list)
    funding: list = field(default_factory=list)
    fills: list = field(default_factory=list)
    liquidation: RefLiquidation | None = None
    # Smallest relative distance of any liquidation check from its boundary (for `assume`).
    min_margin: float = float("inf")


def reference_run(
    O: Sequence,
    H: Sequence,
    Lo: Sequence,
    C: Sequence,
    f: Sequence,
    decisions: Sequence[int],
    mode: str,
    L: int,
    c: Any,
    s: Any,
    E0: Any,
) -> RefResult:
    T = len(O)
    kb = s + c * (1 + s)
    ks = s + c * (1 - s)
    res = RefResult()
    E, q, h_prev, dead = E0, 0, 0, False
    res.equity.append(E0)
    res.equity_open.append(E0)
    res.held.append(0)
    res.units.append(0)
    res.funding.append(0)

    def near(x, scale):
        if scale != 0:
            res.min_margin = min(res.min_margin, abs(float(x)) / abs(float(scale)))

    def die(i, price, kind, gapped, shortfall, pos, units):
        res.liquidation = RefLiquidation(i, price, kind, gapped, shortfall, pos, units, res.equity[i - 1])
        res.equity.append(0)
        res.equity_open.append(0)

    for i in range(1, T):
        if dead:
            res.equity.append(0)
            res.equity_open.append(0)
            res.held.append(0)
            res.units.append(0)
            res.funding.append(0)
            continue
        d = decisions[i - 1]
        h = max(d, 0) if mode == "spot" else d
        res.held.append(h)
        fund = 0
        # 1. gap mark of the old position
        E = E + q * (O[i] - C[i - 1])
        if h != h_prev and h_prev != 0:
            # 2. check (a)
            near(E, res.equity[i - 1])
            if E <= 0:
                die(i, O[i], "gap", True, -E, h_prev, q)
                res.held[-1] = h_prev  # the liquidated position is the one shown as held
                res.units.append(q)
                res.funding.append(0)
                dead = True
                continue
            # 3. closing fill
            if q > 0:
                side, px = "sell", O[i] * (1 - s)
            else:
                side, px = "buy", O[i] * (1 + s)
            comm = c * abs(q) * px
            slip = abs(q) * O[i] * s
            E = E - comm - slip
            res.fills.append(RefFill(i, side, "close", h_prev, abs(q), O[i], px, comm, slip, E))
            old_q = q
            q = 0
            # 4. check (b)
            near(E, res.equity[i - 1])
            if E <= 0:
                die(i, O[i], "cost", True, -E, h_prev, old_q)
                res.held[-1] = h_prev
                res.units.append(old_q)
                res.funding.append(0)
                dead = True
                continue
        if h != h_prev and h != 0:
            # 5. opening fill
            k = kb if h > 0 else ks
            N = L * E / (1 + L * k)
            q = h * N / O[i]
            px = O[i] * (1 + s) if h > 0 else O[i] * (1 - s)
            comm = c * abs(q) * px
            slip = abs(q) * O[i] * s
            E = E - N * k
            res.fills.append(RefFill(i, "buy" if h > 0 else "sell", "open", h, abs(q), O[i], px, comm, slip, E))
        # 6. funding
        if mode == "futures" and q != 0:
            fund = q * O[i] * f[i]
            E = E - fund
        res.units.append(q)
        res.funding.append(fund)
        if q != 0:
            # 7. check (c)
            near(E, res.equity[i - 1])
            if E <= 0:
                die(i, O[i], "open", True, -E, h, q)
                dead = True
                continue
            # 8. intraday check
            p_liq = O[i] - E / q
            e_close = E + q * (C[i] - O[i])
            near(e_close, res.equity[i - 1])
            for px in (O[i], H[i], Lo[i]):
                near(px - p_liq, O[i])
            if (q > 0 and Lo[i] <= p_liq) or (q < 0 and H[i] >= p_liq) or e_close <= 0:
                die(i, p_liq, "intra", False, 0, h, q)
                dead = True
                continue
        res.equity_open.append(E)
        # 9. mark at the close
        E = E + q * (C[i] - O[i])
        res.equity.append(E)
        h_prev = h
    return res
