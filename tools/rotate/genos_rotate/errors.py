class RotateError(Exception):
    """A problem the operator can act on. Its text is shown, scrubbed, without a traceback."""


class Aborted(RotateError):
    """The operator said no, or pressed Ctrl-C."""


class Unconfirmed(RotateError):
    """The new value may or may not have reached the only place that uses it: keep both."""
