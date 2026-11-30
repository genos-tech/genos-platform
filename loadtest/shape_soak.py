"""Load shape (MIP-2736). Loaded next to locustfile.py only when run.sh gets LOADTEST_SHAPE=Soak,
because a shape in a file overrides -u/-r for every run, and Locust takes one shape per run: each
shape is its own file (shape_spike.py, shape_soak.py).
"""

import os

from locust import LoadTestShape


class Soak(LoadTestShape):
    """`LOADTEST_SHAPE=Soak`: ramp to `LOADTEST_SOAK_USERS` over `LOADTEST_SOAK_RAMP` seconds and hold
    until Locust's own `-t` stops it (a soak runs for hours: pass `-t 4h`)."""

    users = int(os.environ.get("LOADTEST_SOAK_USERS", "10"))
    ramp = max(1, int(os.environ.get("LOADTEST_SOAK_RAMP", "60")))

    def tick(self):
        t = self.get_run_time()
        return (min(self.users, max(1, int(self.users * t / self.ramp))), max(1, self.users // self.ramp))
