"""Load shape (MIP-2736). Loaded next to locustfile.py only when run.sh gets LOADTEST_SHAPE=Spike,
because a shape in a file overrides -u/-r for every run, and Locust takes one shape per run: each
shape is its own file (shape_spike.py, shape_soak.py).
"""

import os

from locust import LoadTestShape


class Spike(LoadTestShape):
    """`LOADTEST_SHAPE=Spike`: `LOADTEST_BASE` users, then at `LOADTEST_SPIKE_AT` seconds a jump to
    `LOADTEST_SPIKE_USERS` in `LOADTEST_SPIKE_RAMP` seconds, held for `LOADTEST_SPIKE_HOLD`, then back.
    The jump is what shows a queue building and draining; a gentle ramp hides it."""

    base = int(os.environ.get("LOADTEST_BASE", "5"))
    top = int(os.environ.get("LOADTEST_SPIKE_USERS", "50"))
    at = int(os.environ.get("LOADTEST_SPIKE_AT", "30"))
    ramp = max(1, int(os.environ.get("LOADTEST_SPIKE_RAMP", "10")))
    hold = int(os.environ.get("LOADTEST_SPIKE_HOLD", "30"))
    after = int(os.environ.get("LOADTEST_SPIKE_AFTER", "60"))

    def tick(self):
        t = self.get_run_time()
        if t < self.at:
            return self.base, self.base
        if t < self.at + self.ramp + self.hold:
            return self.top, max(1, (self.top - self.base) // self.ramp)
        if t < self.at + self.ramp + self.hold + self.after:
            return self.base, max(1, (self.top - self.base) // self.ramp)
        return None
