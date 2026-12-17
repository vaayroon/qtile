"""Contract tests for ``tools/build_wayland_ffi.py``.

The script runs in a subprocess whose ``PYTHONPATH`` puts a fake
``libqtile.backend.wayland.cffi.build`` first: it records which build steps run
and with what, so no compiler, wlroots or pkg-config is involved.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "build_wayland_ffi.py"

FAKE_BUILD = """
import os
from pathlib import Path

QW_PATH = Path(__file__).parent.parent / "qw"
LOG = os.environ["FAKE_BUILD_LOG"]
FAIL = os.environ.get("FAKE_BUILD_FAIL", "")
# Same rule as Qtile's build.py: the env value, else its own default.
WLROOTS_PATH = os.getenv("QTILE_WLROOTS_PATH", "/usr/include/wlroots-0.20")


def _record(step, *args):
    with open(LOG, "a") as log:
        log.write(" ".join([step, *map(str, args)]) + "\\n")
    if step == FAIL:
        raise RuntimeError(f"{step} failed")


class BuildConfig:
    @classmethod
    def from_environment(cls):
        _record("from_environment")
        return cls()

    def __str__(self):
        return "config"


def generate_protocols():
    _record("generate_protocols")


def build_c_objects(config, **kwargs):
    _record("build_c_objects", config)
    # What the compiler would see.
    Path(LOG).with_name("compiled.c").write_text((QW_PATH / "server.c").read_text())


def compile_ffi(config, **kwargs):
    _record("compile_ffi", config)


def build_test_clients():
    _record("build_test_clients")


def ffi_compile(**kwargs):
    _record("ffi_compile")
"""


# The part of Qtile 0.37's qw/server.c the explicit sync patch looks for.
SERVER_C = """\
#include <wlr/types/wlr_input_device.h>
#include "server.h"

bool qw_server_init(struct qw_server *server) {
    if (!wlr_renderer_init_wl_display(server->renderer, server->display)) {
        wlr_log(WLR_ERROR, "failed to initialize wl_display");
        return false;
    }

    server->allocator = wlr_allocator_autocreate(server->backend, server->renderer);
    return true;
}
"""


def _server_c(tmp_path: Path) -> Path:
    return tmp_path / "site" / "libqtile" / "backend" / "wayland" / "qw" / "server.c"


def _fake_libqtile(base: Path, server_c: str) -> None:
    package = base / "libqtile" / "backend" / "wayland" / "cffi"
    package.mkdir(parents=True)
    for directory in (base / "libqtile", package.parent.parent, package.parent):
        (directory / "__init__.py").write_text("")
    (package / "build.py").write_text(FAKE_BUILD)
    sources = package.parent / "qw"
    sources.mkdir()
    # Like uv, which hardlinks the installed files to its cache.
    cached = base / "uv-cache-server.c"
    cached.write_text(server_c)
    (sources / "server.c").hardlink_to(cached)


def _wlroots(tmp_path: Path) -> Path:
    headers = tmp_path / "wlroots-0.20"
    (headers / "wlr").mkdir(parents=True, exist_ok=True)
    (headers / "wlr" / "config.h").write_text("#define WLR_HAS_XWAYLAND 1\n")
    return headers


def _run(
    tmp_path: Path, *, server_c: str = SERVER_C, **env: str
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    if not (tmp_path / "site").exists():
        _fake_libqtile(tmp_path / "site", server_c)
    log = tmp_path / "steps.log"
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        env={
            "PYTHONPATH": str(tmp_path / "site"),
            "FAKE_BUILD_LOG": str(log),
            "QTILE_WLROOTS_PATH": str(_wlroots(tmp_path)),
            **env,
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    steps = log.read_text().splitlines() if log.exists() else []
    return result, steps


def test_runs_the_three_build_steps_on_one_config(tmp_path: Path) -> None:
    result, steps = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert steps == [
        "from_environment",
        "generate_protocols",
        "build_c_objects config",
        "compile_ffi config",
    ]


def test_never_builds_the_test_clients_the_wheel_does_not_ship(
    tmp_path: Path,
) -> None:
    _, steps = _run(tmp_path)
    assert "build_test_clients" not in steps
    assert "ffi_compile" not in steps  # it would run build_test_clients


@pytest.mark.parametrize(
    "failing", ["generate_protocols", "build_c_objects", "compile_ffi"]
)
def test_a_failing_step_fails_the_script_and_stops(
    tmp_path: Path, failing: str
) -> None:
    result, steps = _run(tmp_path, FAKE_BUILD_FAIL=failing)
    assert result.returncode != 0
    assert f"{failing} failed" in result.stderr
    assert steps[-1].split()[0] == failing


def test_missing_wlroots_headers_fail_before_any_step(tmp_path: Path) -> None:
    missing = tmp_path / "no-wlroots"
    result, steps = _run(tmp_path, QTILE_WLROOTS_PATH=str(missing))
    assert result.returncode != 0
    assert f"{missing}/wlr/config.h" in result.stderr
    assert "docs/setup/ubuntu.md" in result.stderr
    assert "QTILE_WLROOTS_PATH" in result.stderr
    assert "Traceback" not in result.stderr
    assert steps == []


# --- Explicit sync ------------------------------------------------------------


def test_compiles_the_backend_with_explicit_sync(tmp_path: Path) -> None:
    result, _ = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    compiled = (tmp_path / "compiled.c").read_text()
    assert "#include <wlr/types/wlr_linux_drm_syncobj_v1.h>" in compiled
    created = compiled.index("wlr_linux_drm_syncobj_manager_v1_create(")
    # After the renderer is ready, and only where both ends support timelines.
    assert compiled.index("wlr_renderer_init_wl_display(") < created
    assert created < compiled.index("wlr_allocator_autocreate(")
    assert "server->renderer->features.timeline" in compiled
    assert "server->backend->features.timeline" in compiled
    assert "wlr_renderer_get_drm_fd(server->renderer)" in compiled


def test_explicit_sync_is_added_once(tmp_path: Path) -> None:
    _run(tmp_path)
    first = _server_c(tmp_path).read_text()
    result, _ = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert _server_c(tmp_path).read_text() == first
    assert first.count("wlr_linux_drm_syncobj_manager_v1_create(") == 1


def test_the_uv_cache_copy_of_the_source_is_left_alone(tmp_path: Path) -> None:
    _run(tmp_path)
    assert "syncobj" in _server_c(tmp_path).read_text()
    assert (tmp_path / "site" / "uv-cache-server.c").read_text() == SERVER_C


def test_a_qtile_with_its_own_explicit_sync_is_not_patched(tmp_path: Path) -> None:
    own = SERVER_C + "// wlr_linux_drm_syncobj_manager_v1_create(display, 1, fd);\n"
    result, _ = _run(tmp_path, server_c=own)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert _server_c(tmp_path).read_text() == own


def test_an_unknown_server_source_warns_and_still_compiles(tmp_path: Path) -> None:
    other = "bool qw_server_init(void) { return true; }\n"
    result, steps = _run(tmp_path, server_c=other)
    assert result.returncode == 0, result.stderr
    assert "explicit sync" in result.stderr
    assert _server_c(tmp_path).read_text() == other
    assert steps[-1] == "compile_ffi config"


def test_the_installed_qtile_can_still_be_patched():
    # SERVER_C above is an excerpt. When a Qtile update moves the real code, the
    # build only warns and NVIDIA would silently lose explicit sync.
    spec = importlib.util.spec_from_file_location("build_wayland_ffi", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    package = importlib.util.find_spec("libqtile")
    assert package is not None
    assert package.submodule_search_locations
    root = Path(package.submodule_search_locations[0])
    source = (root / "backend" / "wayland" / "qw" / "server.c").read_text()

    anchors = (builder.INCLUDE_ANCHOR, builder.INIT_ANCHOR)
    assert builder.SYNC_MANAGER in source or all(
        source.count(anchor) == 1 for anchor in anchors
    )
