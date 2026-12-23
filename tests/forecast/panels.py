"""Slot panels built by hand: what the target arithmetic reads, without a catalog."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date

import numpy as np
from numpy.typing import NDArray

from kanso.forecast.targets import NO_STAMP, Bars, Extended

MINUTE = 60 * 10**9
DAY = 86_400 * 10**9
START = 20_000 * DAY + 14 * 60 * MINUTE + 30 * MINUTE
"""The first session's open: a 14:30 UTC on a day of 2024, which no arithmetic reads."""

EVENING = 630 * MINUTE
"""How long after its open a session's trade date ends: 09:30 to 20:00 on one clock."""

Slot = tuple[float, float, float, float] | None
"""A slot's open, high, low and close, or `None` where it holds no bar."""


def panel(
    sessions: Sequence[Sequence[Slot] | None],
    *,
    slot: int = 5 * MINUTE,
    lengths: Sequence[int] | None = None,
    lead: int | Sequence[int] = 10 * MINUTE,
    through: int | None = None,
    offsets: Sequence[Sequence[int]] | None = None,
) -> Bars:
    """Bars of one session a day, each `lengths[s]` slots long (all of its own slots if not
    given) and decided `lead` (or `lead[s]`) before its close, a slot's bar stamped at the slot's
    end less `offsets[s][k]`; `None` for a session the catalog left without a bar."""
    count = len(sessions)
    lengths = list(lengths) if lengths is not None else [len(row or [None]) for row in sessions]
    width = max(lengths)
    opens = START + DAY * np.arange(count, dtype=np.int64)
    closes = opens + slot * np.asarray(lengths, dtype=np.int64)
    ohlcv = np.full((count, width, 5), np.nan)
    stamps = np.full((count, width), NO_STAMP, dtype=np.int64)
    for s, row in enumerate(sessions):
        for k, bar in enumerate(row or []):
            if bar is not None:
                ohlcv[s, k, :4] = bar
                ohlcv[s, k, 4] = 1.0
                offset = offsets[s][k] if offsets is not None else 0
                stamps[s, k] = opens[s] + slot * (k + 1) - offset
    return Bars(
        opens=opens,
        closes=closes,
        decisions=closes - np.asarray(lead, dtype=np.int64),
        slot=slot,
        ohlcv=ohlcv,
        stamps=stamps,
        through=int(closes[-1]) if through is None else through,
    )


def outside(bars: Bars, printed: Sequence[tuple[int, tuple[float, float, float, float]]]) -> Bars:
    """The same sessions with bars outside them, each `(stamp, (open, high, low, close))`."""
    rows = sorted(printed)
    return replace(
        bars,
        extended=Extended(
            ohlcv=np.array([[*bar, 1.0] for _, bar in rows], dtype=np.float64).reshape(-1, 5),
            stamps=np.array([stamp for stamp, _ in rows], dtype=np.int64),
            ends=bars.opens + EVENING,
        ),
    )


def cut(bars: Bars, instant: int) -> Bars:
    """The same bars as a forecaster holds them at `instant`: nothing stamped after it."""
    kept = (bars.stamps != NO_STAMP) & (bars.stamps <= instant)
    held = bars.extended
    if held is not None:
        sent = held.stamps <= instant
        held = Extended(held.ohlcv[sent], held.stamps[sent], held.ends)
    return Bars(
        opens=bars.opens,
        closes=bars.closes,
        decisions=bars.decisions,
        slot=bars.slot,
        ohlcv=np.where(kept[:, :, None], bars.ohlcv, np.nan),
        stamps=np.where(kept, bars.stamps, NO_STAMP),
        through=instant,
        extended=held,
    )


def ahead(bars: Bars, reach: int) -> NDArray[np.int64]:
    """The sessions after each session of `bars` as a panel's schedule names them, a session a
    calendar day as `panel` lays them out, the next `reach` of them, past the last too: sessions
    × `reach` × (proleptic ordinal of the date, scheduled open, scheduled close)."""
    later = np.arange(1, reach + 1, dtype=np.int64)
    opens = np.concatenate([bars.opens, bars.opens[-1] + DAY * later])
    closes = np.concatenate([bars.closes, bars.closes[-1] + DAY * later])
    ordinals = opens // DAY + date(1970, 1, 1).toordinal()
    index = np.arange(bars.sessions)[:, None] + later[None, :]
    return np.stack([ordinals[index], opens[index], closes[index]], axis=-1)
