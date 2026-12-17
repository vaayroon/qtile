"""Compile Qtile's Wayland backend (``libqtile.backend.wayland._ffi``) in place.

The PyPI wheel ships the backend's C sources but not the compiled ffi, so the
venv cannot run ``qtile start -b wayland`` until this has run. It runs the first
three steps of Qtile's own cffi build script. The fourth one,
``build_test_clients()``, compiles Qtile's test clients from
``test/wayland_clients``, which the wheel does not ship, so it would fail here.

Before compiling it adds explicit sync (linux-drm-syncobj-v1) to the backend,
see ``add_explicit_sync()``.

Run it with the venv interpreter after every ``uv sync`` that reinstalls Qtile
(``install.sh`` does). It needs ``setuptools`` in the venv, a C compiler, the
wlroots 0.20 headers (``QTILE_WLROOTS_PATH``) and the packages listed in
``packages/apt.txt``. Missing headers exit non-zero with a message before any
step runs; any failing step raises and exits non-zero.
"""

import os
import shutil
import sys
from pathlib import Path

# Qtile 0.37 never offers linux-drm-syncobj-v1. NVIDIA has no implicit sync, so
# without it the compositor can sample a window before the client's GPU work is
# done, and damage tracking then keeps the half-drawn area on screen. Same
# conditions as Sway: both the renderer and the backend must support timelines.
SYNC_MANAGER = "wlr_linux_drm_syncobj_manager_v1_create"
SYNC_INCLUDE = "#include <wlr/types/wlr_linux_drm_syncobj_v1.h>\n"
INCLUDE_ANCHOR = "#include <wlr/types/wlr_input_device.h>\n"
INIT_ANCHOR = """\
    if (!wlr_renderer_init_wl_display(server->renderer, server->display)) {
        wlr_log(WLR_ERROR, "failed to initialize wl_display");
        return false;
    }
"""
SYNC_INIT = f"""
    int drm_fd = wlr_renderer_get_drm_fd(server->renderer);
    if (drm_fd >= 0 && server->renderer->features.timeline &&
        server->backend->features.timeline) {{
        // Optional: clients fall back to implicit sync without it.
        if ({SYNC_MANAGER}(server->display, 1, drm_fd) == NULL) {{
            wlr_log(WLR_ERROR, "failed to create linux_drm_syncobj manager");
        }}
    }}
"""


def add_explicit_sync(server_c: Path) -> None:
    """Make Qtile's ``qw_server_init()`` offer explicit sync to clients.

    Does nothing when the source already does. A source it does not recognise
    (a newer Qtile) is left alone with a warning: the session works without it.
    """
    source = server_c.read_text()
    if SYNC_MANAGER in source:
        return
    if source.count(INCLUDE_ANCHOR) != 1 or source.count(INIT_ANCHOR) != 1:
        print(
            f"warning: {server_c} changed, so explicit sync was not added; "
            "windows may flicker on NVIDIA. Update tools/build_wayland_ffi.py.",
            file=sys.stderr,
        )
        return
    source = source.replace(INCLUDE_ANCHOR, INCLUDE_ANCHOR + SYNC_INCLUDE)
    source = source.replace(INIT_ANCHOR, INIT_ANCHOR + SYNC_INIT)
    # Replaced, never written in place: uv hardlinks installed files to its
    # cache, so an in-place write would reach every other venv too.
    patched = server_c.with_name(f"{server_c.name}.new")
    patched.write_text(source)
    shutil.copymode(server_c, patched)
    os.replace(patched, server_c)


def main() -> None:
    # Imported here: the module runs pkg-config as soon as it is imported.
    from libqtile.backend.wayland.cffi import build

    # Qtile's own resolution of QTILE_WLROOTS_PATH; it would only fail later,
    # with a bare FileNotFoundError, when it reads this file.
    config_h = Path(build.WLROOTS_PATH) / "wlr" / "config.h"
    if not config_h.is_file():
        sys.exit(
            f"wlroots 0.20 headers not found: {config_h} is missing. Build "
            "wlroots 0.20.2 as docs/setup/ubuntu.md explains, or set "
            "QTILE_WLROOTS_PATH to its include directory."
        )

    add_explicit_sync(build.QW_PATH / "server.c")
    config = build.BuildConfig.from_environment()
    build.generate_protocols()
    build.build_c_objects(config)
    build.compile_ffi(config)


if __name__ == "__main__":
    main()
