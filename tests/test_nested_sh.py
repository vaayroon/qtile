"""Contract tests for ``test-nested.sh``.

The script runs from a copy of the repo layout in a temp dir, where
``.venv/bin/qtile`` is a fake that records its arguments and the backend
environment, so no compositor ever starts.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "test-nested.sh"
BASH = "/bin/bash"

FAKE_QTILE = f"""#!{BASH}
{{
    printf 'args=%s\\n' "$*"
    printf 'WLR_BACKENDS=%s\\n' "${{WLR_BACKENDS-unset}}"
    printf 'WLR_X11_OUTPUTS=%s\\n' "${{WLR_X11_OUTPUTS-unset}}"
    printf 'WAYLAND_DISPLAY=%s\\n' "${{WAYLAND_DISPLAY-unset}}"
}} >> "$FAKE_QTILE_LOG"
if [[ "$1" == check && -n "${{FAKE_CHECK_FAIL:-}}" ]]; then
    echo "config error" >&2
    exit 1
fi
exit 0
"""


class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.dir = root / "repo"
        self.log = root / "qtile.log"

    @property
    def config(self) -> Path:
        return self.dir / "src" / "config.py"

    @property
    def qtile(self) -> Path:
        return self.dir / ".venv" / "bin" / "qtile"

    def run(
        self, *args: str, env_extra: dict[str, str | None] | None = None
    ) -> subprocess.CompletedProcess[str]:
        env: dict[str, str | None] = {
            "PATH": os.environ["PATH"],
            "FAKE_QTILE_LOG": str(self.log),
            "DISPLAY": ":0",
            "WAYLAND_DISPLAY": "wayland-1",
        }
        env.update(env_extra or {})
        return subprocess.run(
            [BASH, str(self.dir / "test-nested.sh"), *args],
            env={key: value for key, value in env.items() if value is not None},
            capture_output=True,
            text=True,
            cwd=self.root,  # not the repo: the script must not rely on cwd
            timeout=30,
            check=False,
        )

    def calls(self) -> list[dict[str, str]]:
        if not self.log.exists():
            return []
        calls: list[dict[str, str]] = []
        for line in self.log.read_text().splitlines():
            key, _, value = line.partition("=")
            if key == "args":
                calls.append({})
            calls[-1][key] = value
        return calls


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    repo = Repo(tmp_path)
    repo.config.parent.mkdir(parents=True)
    repo.config.write_text("")
    repo.qtile.parent.mkdir(parents=True)
    repo.qtile.write_text(FAKE_QTILE)
    repo.qtile.chmod(0o755)
    shutil.copy(SCRIPT, repo.dir / "test-nested.sh")
    return repo


def test_checks_the_config_then_starts_qtile_on_the_x11_backend(repo: Repo) -> None:
    result = repo.run()
    assert result.returncode == 0, result.stderr
    check, start = repo.calls()
    assert check["args"] == f"check -c {repo.config}"
    assert start == {
        "args": f"start -b wayland -c {repo.config}",
        "WLR_BACKENDS": "x11",
        "WLR_X11_OUTPUTS": "1",
        # wlroots would pick its wayland backend, which is not built.
        "WAYLAND_DISPLAY": "unset",
    }


def test_outputs_argument_sets_the_number_of_nested_outputs(repo: Repo) -> None:
    result = repo.run("2")
    assert result.returncode == 0, result.stderr
    assert repo.calls()[-1]["WLR_X11_OUTPUTS"] == "2"


@pytest.mark.parametrize("outputs", ["0", "abc", "-1", "1.5", ""])
def test_invalid_outputs_fail_with_usage_before_anything_runs(
    repo: Repo, outputs: str
) -> None:
    result = repo.run(outputs)
    assert result.returncode == 2
    assert "Usage" in result.stderr
    assert repo.calls() == []


def test_check_only_validates_without_starting(repo: Repo) -> None:
    result = repo.run(env_extra={"CHECK_ONLY": "1", "DISPLAY": None})
    assert result.returncode == 0, result.stderr
    assert [call["args"] for call in repo.calls()] == [f"check -c {repo.config}"]


def test_failing_check_never_starts_qtile(repo: Repo) -> None:
    result = repo.run(env_extra={"FAKE_CHECK_FAIL": "1"})
    assert result.returncode != 0
    assert "config error" in result.stderr
    assert [call["args"] for call in repo.calls()] == [f"check -c {repo.config}"]


def test_without_an_x11_display_it_fails_naming_the_reason(repo: Repo) -> None:
    result = repo.run(env_extra={"DISPLAY": None})
    assert result.returncode != 0
    assert "DISPLAY" in result.stderr
    assert "x11 backend" in result.stderr
    assert not any(call["args"].startswith("start") for call in repo.calls())


def test_missing_venv_points_to_install_sh(repo: Repo) -> None:
    repo.qtile.unlink()
    result = repo.run()
    assert result.returncode != 0
    assert str(repo.qtile) in result.stderr
    assert "install.sh" in result.stderr
