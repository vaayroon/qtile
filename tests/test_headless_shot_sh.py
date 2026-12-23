"""Contract tests for ``tools/headless-shot.sh``.

The script runs from a small git repo in a temp dir. Qtile, dbus-daemon, grim
and wlr-randr are fakes that record their arguments and environment, so no
compositor or bus ever starts.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BASH = "/bin/bash"
GIT = ("git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false")

FAKE_QTILE = f"""#!{BASH}
echo "qtile $*" >> "$FAKE_LOG"
if [[ $1 == start ]]; then
    env > "$FAKE_DIR/env"
    config=${{@: -1}}
    cp -r "$(dirname "$config")/.." "$FAKE_DIR/copy"
    [[ -n ${{FAKE_NO_SOCKET:-}} ]] && {{ echo "Qtile crashed"; exit 1; }}
    touch "$XDG_RUNTIME_DIR/wayland-0"
    echo "WARNING something odd"
    if [[ -n ${{FAKE_IGNORES_TERM:-}} ]]; then
        trap '' TERM
        echo $$ > "$FAKE_DIR/pid"
        while :; do sleep 0.1; done
    fi
    exec sleep 60
fi
if [[ $* == *reload_config* ]]; then
    cp "$(dirname "$(cat "$FAKE_DIR/config")")/../.env" "$FAKE_DIR/env-after"
fi
exit 0
"""
# Remember which config was started, for the reload above.
FAKE_QTILE = FAKE_QTILE.replace(
    "    cp -r", '    echo "$config" > "$FAKE_DIR/config"\n    cp -r', 1
)
FAKE_DBUS = f"""#!{BASH}
echo "dbus-daemon" >> "$FAKE_LOG"
for arg in "$@"; do
    [[ $arg == --address=unix:path=* ]] && touch "${{arg#--address=unix:path=}}"
done
exec sleep 60
"""
FAKE_GRIM = f"""#!{BASH}
echo "grim $1" >> "$FAKE_LOG"
echo png > "$1"
"""
FAKE_RANDR = f"""#!{BASH}
echo "wlr-randr $*" >> "$FAKE_LOG"
[[ $# -eq 0 ]] && printf 'HEADLESS-1 "x"\\nHEADLESS-2 "x"\\n'
exit 0
"""


FAKE_PIPEWIRE = f"""#!{BASH}
echo "pipewire $*" >> "$FAKE_LOG"
mkdir -p "$XDG_RUNTIME_DIR/pulse"
touch "$XDG_RUNTIME_DIR/pulse/native"
exec sleep 60
"""


class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.dir = root / "repo"
        self.fakes = root / "fakes"
        self.out = root / "shots" / "a.png"

    def run(
        self, *args: str, env_extra: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        env = {
            "PATH": f"{self.fakes}:{os.environ['PATH']}",
            "HOME": str(self.root / "home"),
            "TMPDIR": str(self.root / "tmp"),
            "FAKE_LOG": str(self.root / "log"),
            "FAKE_DIR": str(self.root),
            "SETTLE": "0",
            # What a shell inside the user's session carries.
            "WAYLAND_DISPLAY": "wayland-1",
            "DISPLAY": ":0",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
            "PULSE_SERVER": "unix:/run/user/1000/pulse/native",
            "QTILE_PRIMARY_MONITOR": "DP-1",
            **(env_extra or {}),
        }
        return subprocess.run(
            [BASH, str(self.dir / "tools" / "headless-shot.sh"), *args],
            env=env,
            capture_output=True,
            text=True,
            cwd=self.root,
            timeout=30,
            check=False,
        )

    def log(self) -> list[str]:
        path = self.root / "log"
        return path.read_text().splitlines() if path.exists() else []

    def env(self) -> dict[str, str]:
        lines = (self.root / "env").read_text().splitlines()
        return dict(line.split("=", 1) for line in lines if "=" in line)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    repo = Repo(tmp_path)
    for name in ("fakes", "home", "tmp", "shots", "repo/src", "repo/.venv/bin"):
        (tmp_path / name).mkdir(parents=True)
    shutil.copytree(
        ROOT / "tools",
        repo.dir / "tools",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (repo.dir / "src" / "config.py").write_text("# committed\n")
    shutil.copytree(ROOT / "themes", repo.dir / "themes")
    (repo.dir / ".gitignore").write_text(".env\n.venv/\n")
    (repo.dir / ".env").write_text("SECRET=1\n")
    for path, text in (
        (repo.dir / ".venv" / "bin" / "qtile", FAKE_QTILE),
        (repo.fakes / "dbus-daemon", FAKE_DBUS),
        (repo.fakes / "pipewire", FAKE_PIPEWIRE),
        (repo.fakes / "grim", FAKE_GRIM),
        (repo.fakes / "wlr-randr", FAKE_RANDR),
    ):
        path.write_text(text)
        path.chmod(0o755)
    for command in (("init", "-q"), ("add", "."), ("commit", "-qm", "x")):
        subprocess.run([*GIT, *command], cwd=repo.dir, check=True)
    return repo


def test_takes_the_shot_and_cleans_up(repo: Repo) -> None:
    result = repo.run(str(repo.out))
    assert result.returncode == 0, result.stderr
    assert repo.out.read_text() == "png\n"
    # Problems Qtile logged reach the caller.
    assert "WARNING something odd" in result.stdout
    assert list((repo.root / "tmp").iterdir()) == []


def test_nothing_of_the_session_reaches_the_isolated_qtile(repo: Repo) -> None:
    assert repo.run(str(repo.out)).returncode == 0
    env = repo.env()
    tmp = str(repo.root / "tmp")
    for name in (
        "HOME",
        "XDG_RUNTIME_DIR",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_CACHE_HOME",
        "XDG_STATE_HOME",
    ):
        assert env[name].startswith(tmp), name
    assert env["DBUS_SESSION_BUS_ADDRESS"].startswith(f"unix:path={tmp}")
    for name in ("WAYLAND_DISPLAY", "DISPLAY", "PULSE_SERVER", "QTILE_PRIMARY_MONITOR"):
        assert name not in env, name
    assert env["WLR_BACKENDS"] == "headless"
    # theme.py signals every kitty of the user with pkill.
    pkill = shutil.which("pkill", path=env["PATH"])
    assert pkill is not None and pkill.startswith(str(repo.dir / "tools"))


def test_the_worktree_is_the_default_without_the_users_env_file(repo: Repo) -> None:
    (repo.dir / "src" / "config.py").write_text("# edited\n")
    (repo.dir / "src" / "new.py").write_text("")
    assert repo.run(str(repo.out)).returncode == 0
    copy = repo.root / "copy"
    assert (copy / "src" / "config.py").read_text() == "# edited\n"
    assert (copy / "src" / "new.py").exists()
    assert "SECRET" not in (copy / ".env").read_text()


def test_a_git_ref_is_run_as_committed(repo: Repo) -> None:
    (repo.dir / "src" / "config.py").write_text("# edited\n")
    assert repo.run("-r", "HEAD", str(repo.out)).returncode == 0
    assert (repo.root / "copy" / "src" / "config.py").read_text() == "# committed\n"


def test_outputs_theme_and_settings(repo: Repo) -> None:
    args = ("-n", "3", "-t", "tahoe", "-m", "light", "-e", "QTILE_WIDGET_X=1")
    assert repo.run(*args, str(repo.out)).returncode == 0
    env = repo.env()
    assert env["WLR_HEADLESS_OUTPUTS"] == "3"
    assert "QTILE_WIDGET_X=1" in (repo.root / "copy" / ".env").read_text()
    # One call for all, side by side: a resized monitor keeps its position, so
    # it would overlap the next one.
    assert (
        "wlr-randr --output HEADLESS-1 --custom-mode 1920x1080 --pos 0,0"
        " --output HEADLESS-2 --custom-mode 1920x1080 --pos 1920,0"
    ) in repo.log()


def test_the_theme_is_the_saved_choice(repo: Repo) -> None:
    probe = f'cp "$XDG_STATE_HOME/qtile/theme.json" {repo.root}/theme.json'
    result = repo.run("-t", "tahoe", "-m", "light", "-c", probe, str(repo.out))
    assert result.returncode == 0, result.stderr
    text = (repo.root / "theme.json").read_text()
    assert text == '{"theme": "tahoe", "mode": "light"}'


def test_qtile_on_the_path_is_the_one_under_test(repo: Repo) -> None:
    # tools/theme.py runs it by name in the copy, which has no .venv.
    result = repo.run("-c", "qtile from-the-path", str(repo.out))
    assert result.returncode == 0, result.stderr
    assert "qtile from-the-path" in repo.log()


def test_sound_is_a_test_output_and_only_when_asked_for(repo: Repo) -> None:
    assert repo.run(str(repo.out)).returncode == 0
    assert not any(line.startswith("pipewire") for line in repo.log())

    result = repo.run("-a", str(repo.out))
    assert result.returncode == 0, result.stderr
    config = repo.dir / "tools" / "headless" / "audio.conf"
    assert f"pipewire -c {config}" in repo.log()
    # No session manager and no ALSA: it never opens a real device.
    text = config.read_text()
    assert "support.null-audio-sink" in text
    assert "alsa" not in text


def test_new_settings_are_reloaded_between_two_shots(repo: Repo) -> None:
    result = repo.run(
        "-e", "QTILE_PRIMARY_MONITOR=HEADLESS-1",
        "-E", "QTILE_PRIMARY_MONITOR=HEADLESS-2",
        str(repo.out),
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    before = repo.out.with_name("a-before.png")
    steps = [line for line in repo.log() if line.startswith(("grim", "qtile cmd"))]
    assert steps == [
        "qtile cmd-obj -o root -f status",
        f"grim {before}",
        "qtile cmd-obj -o root -f reload_config",
        f"grim {repo.out}",
    ]
    # dotenv keeps the last value of a repeated key.
    after = (repo.root / "env-after").read_text().splitlines()
    assert after[-1] == "QTILE_PRIMARY_MONITOR=HEADLESS-2"


def test_a_command_runs_before_the_shot_and_its_failure_fails_the_run(
    repo: Repo,
) -> None:
    result = repo.run("-c", 'echo "$WAYLAND_DISPLAY $QTILE"; exit 3', str(repo.out))
    assert result.returncode == 3
    assert f"wayland-0 {repo.dir}/.venv/bin/qtile" in result.stdout


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("-n", "0", "a.png"),
        ("-t", "nord", "-m", "blue", "a.png"),
        # Without a theme the mode would be dropped without a word.
        ("-m", "light", "a.png"),
        ("-z", "a.png"),
        ("a", "b"),
    ],
)
def test_bad_arguments_print_the_usage(repo: Repo, args: tuple[str, ...]) -> None:
    result = repo.run(*args)
    assert result.returncode == 2
    assert "Usage" in result.stderr
    assert repo.log() == []


def test_a_qtile_that_does_not_start_shows_its_log(repo: Repo) -> None:
    result = repo.run(str(repo.out), env_extra={"FAKE_NO_SOCKET": "1"})
    assert result.returncode == 1
    assert "Qtile crashed" in result.stderr
    assert not repo.out.exists()
    assert list((repo.root / "tmp").iterdir()) == []


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("-t", "nope"), "no theme nope"),
        (("-t", "classic", "-m", "light"), "classic has no light mode"),
    ],
)
def test_a_theme_or_mode_that_does_not_exist_is_refused(
    repo: Repo, args: tuple[str, ...], message: str
) -> None:
    # Qtile would start with its default theme and the shot would mislead.
    result = repo.run(*args, str(repo.out))
    assert result.returncode == 1
    assert message in result.stderr
    assert repo.log() == []


def test_a_failure_after_the_start_shows_the_qtile_log(repo: Repo) -> None:
    result = repo.run("-c", "exit 3", str(repo.out))
    assert result.returncode == 3
    assert "WARNING something odd" in result.stderr


def test_a_qtile_that_ignores_the_signal_is_killed(repo: Repo) -> None:
    result = repo.run(str(repo.out), env_extra={"FAKE_IGNORES_TERM": "1"})
    assert result.returncode == 0, result.stderr
    assert not Path("/proc", (repo.root / "pid").read_text().strip()).exists()
    assert list((repo.root / "tmp").iterdir()) == []


def test_a_missing_tool_is_named(repo: Repo) -> None:
    (repo.dir / ".venv" / "bin" / "qtile").unlink()
    result = repo.run(str(repo.out))
    assert result.returncode == 1
    assert "install.sh" in result.stderr
