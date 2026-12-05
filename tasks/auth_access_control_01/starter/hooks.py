"""Fault-injection points. Hidden tests replace entries in HOOKS. Do not remove hook() calls."""

HOOKS = {}


def hook(name, **context):
    fn = HOOKS.get(name)
    if fn is not None:
        fn(**context)
