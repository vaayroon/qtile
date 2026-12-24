"""Window rule predicates for what no single ``wm_class`` can tell.

Some apps open extra Wayland windows without an app_id or a parent, so no
``wm_class`` rule can match them. They still belong to the app's process, so a
``Match(func=...)`` can recognise them by the name in ``/proc/<pid>/comm``.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

PROC = Path("/proc")

# Rusty Files names its main window and its preview (".directlook"). Another
# window of its own may get another name, or none, as its downloads window.
_RUSTY_FILES = "com.rustyfiles."
_RUSTY_FILES_MAIN = _RUSTY_FILES + "linux"
_RUSTY_FILES_PROCESS = "rustyfiles"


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


def _wm_class(client: Any) -> list[str] | None:
    """The window's classes, empty without any; None when it cannot tell."""
    try:
        return client.get_wm_class() or []
    except Exception:
        return None


def rusty_files_main(client: Any) -> bool:
    """Whether the window is a file list of Rusty Files."""
    return _RUSTY_FILES_MAIN in (_wm_class(client) or [])


def rusty_files_extra(client: Any, proc: Path = PROC) -> bool:
    """Whether it is any other window of Rusty Files, such as its preview."""
    names = _wm_class(client)
    if names is None or _RUSTY_FILES_MAIN in names:
        return False
    if names:
        return any(name.startswith(_RUSTY_FILES) for name in names)
    return from_process(_RUSTY_FILES_PROCESS, proc)(client)
