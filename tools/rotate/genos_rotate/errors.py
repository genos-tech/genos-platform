class RotateError(Exception):
    """A problem the operator can act on. Its text is shown, scrubbed, without a traceback."""


class Aborted(RotateError):
    """The operator said no, or pressed Ctrl-C."""
