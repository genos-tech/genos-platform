"""What a run costs, and whether it fits under Railway's monthly limit.

At that limit Railway stops EVERY service of the workspace, production too, so a run is refused
long before it. Prices: https://docs.railway.com/reference/pricing/plans, read 2026-12-27.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from genos_rotate.errors import RotateError as Stop

GB_MINUTE, CPU_MINUTE = 0.000231, 0.000463
# In use, not the limits: measured on a local copy of the environment (README.md, "Cost").
EXPECTED_GB, EXPECTED_CPU = 1.8, 0.15
RESERVE_USD = 3.0  # kept free for production, whose own use can rise in a day


@dataclass(frozen=True)
class Usage:
    used: float
    limit: float | None  # None: no limit is set, so nothing stops
    start: datetime
    end: datetime

    def by_period_end(self, now: datetime) -> float:
        """What this billing period comes to if production goes on as it did. A period that has just
        begun says little, so its first three days count as three."""
        days = max((now - self.start).total_seconds() / 86400, 3)
        left = max((self.end - now).total_seconds() / 86400, 0)
        return self.used + self.used / days * left


def expected(hours: float) -> float:
    return hours * 60 * (EXPECTED_GB * GB_MINUTE + EXPECTED_CPU * CPU_MINUTE)


def at_most(specs: dict[str, dict], hours: float) -> float:
    """Every service at its full limit, all the time. Network traffic (cents) is not in it."""
    memory = sum(s["memory_gb"] for s in specs.values())
    cpu = sum(s["cpu"] for s in specs.values())
    return hours * 60 * (memory * GB_MINUTE + cpu * CPU_MINUTE)


def refuse_near_limit(usage: Usage, run_usd: float, now: datetime) -> str:
    """One line for the person, or `Stop`."""
    if usage.limit is None:
        return f"used ${usage.used:.2f} this period, no spending limit is set"
    total = usage.by_period_end(now) + run_usd + RESERVE_USD
    line = (
        f"used ${usage.used:.2f} of ${usage.limit:.0f}; about ${usage.by_period_end(now):.2f} "
        f"by {usage.end:%Y-%m-%d} without this run"
    )
    if total > usage.limit:
        raise Stop(
            f"too near Railway's spending limit, where it stops production too: {line}. "
            f"With this run (at most ${run_usd:.2f}) and ${RESERVE_USD:.0f} kept free that is ${total:.2f}. "
            f"Wait for the new period, or raise the limit (Ken's decision)."
        )
    return line
