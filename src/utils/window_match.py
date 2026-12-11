"""Window rule predicates for windows that carry no app_id.

Some apps open extra Wayland windows without an app_id or a parent, so no
``wm_class`` rule can match them. They still belong to the app's process, so a
``Match(func=...)`` can recognise them by the name in ``/proc/<pid>/comm``.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

PROC = Path("/proc")


def from_process(name: str, proc: Path = PROC) -> Callable[[Any], bool]:
    """Predicate for ``Match(func=...)``: the window's process is ``name``."""

    def check(client: Any) -> bool:
        try:
            pid = client.get_pid()
            if not pid:
                return False
            return (proc / str(pid) / "comm").read_text().strip() == name
        except Exception:
            # A rule must never break window handling: no answer means no match.
            return False

    return check
