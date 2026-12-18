#!/usr/bin/env python3
"""Free Solana hourly sprint: breakwater rotation.

Beating buy-and-hold over 72 forward hours is
mostly about not donating to chop. This edition
ranks each symbol by risk-adjusted drift: the
12h and 36h log returns, penalised by the worst
drawdown inside the last day and by realised
hourly volatility, so a name that climbed in a
straight line outranks one that arrived by
falling off a cliff and bouncing. Hold the top
three at 24% each, rebalance every 6 bars, and
when every score is negative sit in the steadiest
names at half size instead of riding it down.
Deterministic throughout; ties by symbol name.
"""

import math
import os

# Revision pass: wording tightened, output unchanged.
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

HISTORY = {}
REBALANCE_EVERY = 6
HOLD = 3
TARGET_BPS = 2400
STEADY = ("JITOSOL", "SOL", "WETH")


def grade(closes):
    """Drift minus drawdown pain, per unit of chop."""
    if len(closes) < 13:
        return None
    def logret(back):
        return math.log(closes[-1] / closes[-1 - back])
    drift = 0.65 * logret(12) + 0.35 * (logret(36) if len(closes) > 36 else logret(12))
    window = closes[-25:]
    peak, worst = window[0], 0.0
    for c in window:
        peak = max(peak, c)
        worst = min(worst, c / peak - 1.0)
    moves = [abs(math.log(closes[i] / closes[i - 1]))
             for i in range(max(1, len(closes) - 24), len(closes))]
    chop = sum(moves) / len(moves) if moves else 0.0
    return (drift + 0.8 * worst) / (chop + 0.0015)


def choose(state):
    scored = []
    for symbol in sorted(state.symbols):
        value = grade(HISTORY.get(symbol, []))
        if value is not None:
            scored.append((value, symbol))
    if not scored:
        return [s for s in STEADY if s in state.symbols][:HOLD], 0.5
    scored.sort(reverse=True)
    if scored[0][0] < 0:
        return [s for s in STEADY if s in state.symbols][:HOLD], 0.5
    return [symbol for _v, symbol in scored[:HOLD]], 1.0


def on_batch(state, batch):
    for bar in batch.get("bars", []):
        HISTORY.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    seq = state.seq - state.warmup_bars
    if seq % REBALANCE_EVERY != 0:
        return []
    wanted, scale = choose(state)
    orders = []
    for symbol, holding in sorted(state.positions.items()):
        if symbol not in wanted and holding.qty > 0:
            orders.append({"side": "sell", "symbol": symbol,
                           "qty": holding.qty, "max_slippage_bps": 300})
    target = int(state.equity * TARGET_BPS * scale) // 10000
    cash = state.cash
    for symbol in wanted:
        held = state.positions.get(symbol)
        held_value = state.value(symbol, held.qty) if held else 0
        room = min(target - held_value, state.weight_room(symbol), cash)
        if room > 2_000_000:
            orders.append({"side": "buy", "symbol": symbol,
                           "notional_quote_units": room,
                           "max_slippage_bps": 300})
            cash -= room
    return orders[: state.hello["caps"]["max_orders_per_bar"]]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
