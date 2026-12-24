"""Contract tests for ``record.sh``.

The script runs under dash with ``PATH`` limited to a ``fakebin`` directory:
``wf-recorder``, ``slurp``, ``wl-copy``, ``xdg-user-dir``, ``notify-send`` and
``date`` are recording fakes; ``flock``, ``mkdir``, ``rm``, ``cat`` and ``sleep``
are the real programs. Nothing is recorded from, or copied to, the running session.
"""

import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RECORD_SH = ROOT / "record.sh"
SH = shutil.which("dash")

GEOMETRY = "10,20 300x400"
STAMP = "2026-12-18_10-00-00"

# Python, not sh: a background job of a script starts with SIGINT ignored, and sh
# cannot trap a signal that was ignored at start. wf-recorder sets its handler too.
WF_RECORDER = f"""#!{sys.executable}
import os, signal, sys, time
log = os.environ["FAKEBIN_LOG"]
argv = sys.argv[1:]
codec = argv[argv.index("-c") + 1]
output = argv[argv.index("-f") + 1]
def stop(*_):
    open(output, "w").write("VIDEO " + codec)
    sys.exit(0)
signal.signal(signal.SIGINT, stop)
with open(log + "/wf-recorder.args", "a") as calls:
    calls.write("|".join(argv) + chr(10))
if codec in os.environ.get("FAKE_BROKEN", "").split():
    sys.exit(255)
if os.environ.get("FAKE_DIES_RECORDING"):
    open(output, "w").write("PARTIAL")
    sys.exit(1)
time.sleep(20)
"""

FAKES = {
    "wf-recorder": WF_RECORDER,
    "slurp": """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKEBIN_LOG/slurp.args"
[ -n "${FAKE_SLURP_CANCEL:-}" ] && exit 1
while [ -e "$FAKEBIN_LOG/selecting" ]; do sleep 0.02; done
printf '%s\\n' "$FAKE_GEOMETRY"
""",
    "wl-copy": """#!/bin/sh
cat > "$FAKEBIN_LOG/wl-copy.stdin"
""",
    "xdg-user-dir": """#!/bin/sh
printf '%s\\n' "$*" > "$FAKEBIN_LOG/xdg-user-dir.args"
printf '%s\\n' "$FAKE_VIDEOS"
""",
    "notify-send": """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKEBIN_LOG/notify-send.args"
""",
    "date": """#!/bin/sh
printf '%s\\n' "$FAKE_STAMP"
""",
}


def _wait_for(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


@dataclass
class Sandbox:
    fakebin: Path
    log: Path
    home: Path
    videos: Path
    runtime: Path
    started: list[subprocess.Popen[str]] = field(default_factory=list)

    def remove_program(self, name: str) -> None:
        (self.fakebin / name).unlink()

    def start(self, *args: str, **env: str) -> subprocess.Popen[str]:
        assert SH, "dash is required to check that record.sh is POSIX sh"
        process = subprocess.Popen(
            [SH, str(RECORD_SH), *args],
            env={
                "PATH": str(self.fakebin),
                "HOME": str(self.home),
                "XDG_RUNTIME_DIR": str(self.runtime),
                "FAKEBIN_LOG": str(self.log),
                "FAKE_GEOMETRY": GEOMETRY,
                "FAKE_VIDEOS": str(self.videos),
                "FAKE_STAMP": STAMP,
                **env,
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.started.append(process)
        return process

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        process = self.start(*args, **env)
        out, err = process.communicate(timeout=15)
        return subprocess.CompletedProcess(process.args, process.returncode, out, err)

    def wait_recording(self, recorders: int = 1) -> None:
        pid_file = self.runtime / "qtile-record.pid"
        _wait_for(
            lambda: (
                len(self.lines("wf-recorder")) == recorders
                and pid_file.exists()
                and pid_file.read_text().strip() != ""
            )
        )

    def lines(self, program: str) -> list[str]:
        path = self.log / f"{program}.args"
        return path.read_text().splitlines() if path.exists() else []

    def codecs(self) -> list[str]:
        calls = [line.split("|") for line in self.lines("wf-recorder")]
        return [argv[argv.index("-c") + 1] for argv in calls]

    def copied(self) -> str | None:
        path = self.log / "wl-copy.stdin"
        return path.read_text() if path.exists() else None

    @property
    def video(self) -> Path:
        return self.videos / "Recordings" / f"recording-{STAMP}.mp4"


@pytest.fixture
def sandbox(tmp_path: Path) -> Iterator[Sandbox]:
    names = ("fakebin", "log", "home", "videos", "runtime")
    fakebin, log, home, videos, runtime = (tmp_path / name for name in names)
    for directory in (fakebin, log, home, videos, runtime):
        directory.mkdir()
    for name, body in FAKES.items():
        path = fakebin / name
        path.write_text(body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    for real in ("flock", "mkdir", "rm", "cat", "sleep"):
        found = shutil.which(real)
        assert found, real
        (fakebin / real).symlink_to(found)
    box = Sandbox(fakebin, log, home, videos, runtime)
    yield box
    for process in box.started:
        if process.poll() is None:
            process.kill()
            process.communicate()


def test_script_is_executable_posix_sh() -> None:
    assert SH, "dash is required to check that record.sh is POSIX sh"
    assert RECORD_SH.read_text().splitlines()[0] == "#!/bin/sh"
    assert RECORD_SH.stat().st_mode & stat.S_IXUSR
    subprocess.run([SH, "-n", str(RECORD_SH)], check=True, timeout=30)


def test_the_second_press_stops_and_saves_the_recording(sandbox: Sandbox) -> None:
    recording = sandbox.start()
    sandbox.wait_recording()

    second = sandbox.run()
    _out, err = recording.communicate(timeout=15)

    assert (second.returncode, recording.returncode) == (0, 0), err
    assert sandbox.lines("wf-recorder") == [
        f"-g|{GEOMETRY}|-c|h264_nvenc|-x|yuv420p|-f|{sandbox.video}"
    ]
    assert sandbox.video.read_text() == "VIDEO h264_nvenc"
    assert sandbox.copied() == str(sandbox.video)
    assert sandbox.lines("notify-send")[-1] == (
        f"-e Recording saved {sandbox.video} (path copied)"
    )
    # Transient too: the island keeps no pending notice of a good recording.
    assert all(line.startswith("-e ") for line in sandbox.lines("notify-send"))
    assert sandbox.lines("xdg-user-dir") == ["VIDEOS"]
    # The second press stops: it never opens another selection.
    assert len(sandbox.lines("slurp")) == 1


def test_a_new_recording_can_start_after_one_ends(sandbox: Sandbox) -> None:
    for count in (1, 2):
        recording = sandbox.start(FAKE_STAMP=f"{STAMP}-{count}")
        sandbox.wait_recording(count)
        sandbox.run()
        recording.communicate(timeout=15)

    assert len(list(sandbox.video.parent.glob("*.mp4"))) == 2


def test_a_press_during_the_selection_does_nothing(sandbox: Sandbox) -> None:
    selecting = sandbox.log / "selecting"
    selecting.touch()
    recording = sandbox.start()
    _wait_for(lambda: len(sandbox.lines("slurp")) == 1)

    second = sandbox.run()
    selecting.unlink()
    sandbox.wait_recording()

    assert second.returncode == 0
    assert len(sandbox.lines("slurp")) == 1
    assert recording.poll() is None
    sandbox.run()
    recording.communicate(timeout=15)
    assert recording.returncode == 0


def test_a_stale_pid_is_never_signalled(sandbox: Sandbox) -> None:
    # Left by a script that was killed: the pid may belong to anything by now.
    bystander = subprocess.Popen(["sleep", "30"])
    try:
        (sandbox.runtime / "qtile-record.pid").write_text(f"{bystander.pid}\n")

        result = sandbox.run(FAKE_SLURP_CANCEL="1")

        assert result.returncode == 0
        assert bystander.poll() is None
        assert not (sandbox.runtime / "qtile-record.pid").exists()
    finally:
        bystander.kill()
        bystander.wait()


def test_the_cpu_encoder_takes_over_when_nvenc_cannot_start(sandbox: Sandbox) -> None:
    recording = sandbox.start(FAKE_BROKEN="h264_nvenc")
    sandbox.wait_recording(2)

    sandbox.run()
    recording.communicate(timeout=15)

    assert recording.returncode == 0
    assert sandbox.codecs() == ["h264_nvenc", "libx264"]
    assert sandbox.video.read_text() == "VIDEO libx264"


def test_the_key_still_stops_a_recorder_whose_script_was_killed(
    sandbox: Sandbox,
) -> None:
    script = sandbox.start()
    sandbox.wait_recording()
    script.kill()
    script.wait(timeout=15)

    second = sandbox.run()

    assert second.returncode == 0
    _wait_for(sandbox.video.exists)
    assert len(sandbox.lines("slurp")) == 1


def test_a_failed_copy_is_not_announced_as_copied(sandbox: Sandbox) -> None:
    (sandbox.fakebin / "wl-copy").write_text("#!/bin/sh\nexit 1\n")
    recording = sandbox.start()
    sandbox.wait_recording()
    sandbox.run()
    recording.communicate(timeout=15)

    assert recording.returncode == 0
    assert sandbox.lines("notify-send")[-1] == (
        f"Recording saved {sandbox.video} (path not copied)"
    )


def test_a_recording_cut_short_is_kept(sandbox: Sandbox) -> None:
    result = sandbox.run(FAKE_DIES_RECORDING="1")

    assert result.returncode == 0, result.stderr
    assert sandbox.codecs() == ["h264_nvenc"]
    assert sandbox.video.read_text() == "PARTIAL"
    assert sandbox.copied() == str(sandbox.video)
    assert sandbox.lines("notify-send")[-1] == (
        f"Recording ended with an error, it may not play {sandbox.video} (path copied)"
    )


def test_failing_with_both_encoders_is_reported(sandbox: Sandbox) -> None:
    result = sandbox.run(FAKE_BROKEN="h264_nvenc libx264")

    message = "wf-recorder could not record the region"
    assert result.returncode == 1
    assert result.stderr == f"record: {message}\n"
    assert sandbox.lines("notify-send")[-1] == f"Recording {message}"
    assert sandbox.copied() is None


def test_cancelled_selection_records_nothing(sandbox: Sandbox) -> None:
    result = sandbox.run(FAKE_SLURP_CANCEL="1")

    assert result.returncode == 0, result.stderr
    assert sandbox.lines("wf-recorder") == []
    assert sandbox.copied() is None


def test_without_xdg_user_dir_videos_go_to_home_videos(sandbox: Sandbox) -> None:
    sandbox.remove_program("xdg-user-dir")

    result = sandbox.run(FAKE_DIES_RECORDING="1")

    assert result.returncode == 0, result.stderr
    assert len(list((sandbox.home / "Videos" / "Recordings").glob("*.mp4"))) == 1


@pytest.mark.parametrize("missing", ["wf-recorder", "slurp", "wl-copy", "flock"])
def test_missing_tool_is_reported(sandbox: Sandbox, missing: str) -> None:
    sandbox.remove_program(missing)

    result = sandbox.run()

    assert result.returncode == 1
    assert result.stderr == f"record: {missing} not found\n"
    assert sandbox.lines("notify-send") == [f"Recording {missing} not found"]
    assert sandbox.lines("slurp") == []


def test_arguments_are_rejected(sandbox: Sandbox) -> None:
    result = sandbox.run("region")

    assert result.returncode == 2
    assert result.stderr == "usage: record.sh [#RRGGBB]\n"
    assert sandbox.lines("slurp") == []


@pytest.mark.parametrize(
    ("args", "slurp"), [((), ""), (("#4C7BD9",), "-c #4C7BD9ff -s #4C7BD933")]
)
def test_the_selection_is_drawn_in_the_given_colour(
    sandbox: Sandbox, args: tuple[str, ...], slurp: str
) -> None:
    sandbox.run(*args, FAKE_SLURP_CANCEL="1")

    assert sandbox.lines("slurp") == [slurp]


def test_a_wrong_colour_is_a_usage_error(sandbox: Sandbox) -> None:
    assert sandbox.run("blue").returncode == 2
    assert sandbox.lines("slurp") == []
