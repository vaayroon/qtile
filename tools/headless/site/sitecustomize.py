"""Loaded by the headless Qtile only (see tools/headless-shot.sh).

The headless backend has no keyboard, and Qtile refuses to grab a key bound by
keycode without one: it gets a dummy keysym instead.
"""

import sys
from typing import Any

if "start" in sys.orig_argv:
    from libqtile.backend.wayland.core import Core

    def dummy_keysym(_self: Any, _keycode: int) -> int:
        return 0xFFFFFF

    Core._get_sym_from_code = dummy_keysym  # type: ignore[assignment, method-assign]
