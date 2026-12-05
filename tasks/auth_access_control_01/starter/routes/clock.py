"""Clock used for session expiry and revocation timestamps."""

from __future__ import annotations

import time

from hooks import hook


def current_time() -> int:
    clock = {"now": int(time.time())}
    hook("current_time", clock=clock)
    return int(clock["now"])
