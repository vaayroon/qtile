"""Contract tests for ``tools/build_wayland_ffi.py``.

The script runs in a subprocess whose ``PYTHONPATH`` puts a fake
``libqtile.backend.wayland.cffi.build`` first: it records which build steps run
and with what, so no compiler, wlroots or pkg-config is involved.
"""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "build_wayland_ffi.py"

FAKE_BUILD = """
import os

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


def compile_ffi(config, **kwargs):
    _record("compile_ffi", config)


def build_test_clients():
    _record("build_test_clients")


def ffi_compile(**kwargs):
    _record("ffi_compile")
"""


def _fake_libqtile(base: Path) -> None:
    package = base / "libqtile" / "backend" / "wayland" / "cffi"
    package.mkdir(parents=True)
    for directory in (base / "libqtile", package.parent.parent, package.parent):
        (directory / "__init__.py").write_text("")
    (package / "build.py").write_text(FAKE_BUILD)


def _wlroots(tmp_path: Path) -> Path:
    headers = tmp_path / "wlroots-0.20"
    (headers / "wlr").mkdir(parents=True)
    (headers / "wlr" / "config.h").write_text("#define WLR_HAS_XWAYLAND 1\n")
    return headers


def _run(
    tmp_path: Path, **env: str
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    _fake_libqtile(tmp_path / "site")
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
