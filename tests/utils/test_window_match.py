from pathlib import Path

import pytest
from src.utils.window_match import from_process, rusty_files_extra, rusty_files_main


class Client:
    def __init__(self, pid, wm_class=None):
        self._pid = pid
        self._wm_class = wm_class

    def get_pid(self):
        return self._pid

    def get_wm_class(self):
        return self._wm_class


@pytest.fixture
def proc(tmp_path: Path) -> Path:
    (tmp_path / "42").mkdir()
    (tmp_path / "42" / "comm").write_text("rusty-teams\n")
    (tmp_path / "7").mkdir()
    (tmp_path / "7" / "comm").write_text("firefox\n")
    return tmp_path


def test_matches_a_window_whose_process_has_that_name(proc: Path) -> None:
    assert from_process("rusty-teams", proc)(Client(42)) is True


def test_does_not_match_a_window_of_another_process(proc: Path) -> None:
    assert from_process("rusty-teams", proc)(Client(7)) is False


@pytest.mark.parametrize("pid", [None, 0, 999])
def test_a_missing_or_unknown_pid_never_matches(proc: Path, pid) -> None:
    assert from_process("rusty-teams", proc)(Client(pid)) is False


def test_a_client_that_cannot_report_its_pid_never_matches(proc: Path) -> None:
    class Broken:
        def get_pid(self):
            raise RuntimeError("gone")

    assert from_process("rusty-teams", proc)(Broken()) is False


# --- the windows of Rusty Files ----------------------------------------------


@pytest.fixture
def rusty_proc(proc: Path) -> Path:
    (proc / "9").mkdir()
    (proc / "9" / "comm").write_text("rustyfiles\n")
    return proc


@pytest.mark.parametrize(
    "client",
    [
        Client(9, ["com.rustyfiles.directlook"]),  # the preview
        Client(9, ["com.rustyfiles.properties"]),  # one a later version may add
        Client(9),  # its downloads window has no app_id
    ],
)
def test_the_other_windows_of_rusty_files_match(rusty_proc: Path, client) -> None:
    assert rusty_files_extra(client, rusty_proc) is True
    assert rusty_files_main(client) is False


def test_the_main_window_of_rusty_files_is_not_an_extra_one(rusty_proc: Path) -> None:
    client = Client(9, ["com.rustyfiles.linux"])

    assert rusty_files_extra(client, rusty_proc) is False
    assert rusty_files_main(client) is True


@pytest.mark.parametrize("client", [Client(7), Client(7, ["firefox"]), Client(None)])
def test_other_apps_are_not_rusty_files(rusty_proc: Path, client) -> None:
    assert rusty_files_extra(client, rusty_proc) is False
    assert rusty_files_main(client) is False


def test_a_window_that_cannot_tell_its_class_is_not_rusty_files() -> None:
    class Broken:
        def get_wm_class(self):
            raise RuntimeError("gone")

    assert rusty_files_extra(Broken()) is False
    assert rusty_files_main(Broken()) is False
