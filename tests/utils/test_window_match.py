from pathlib import Path

import pytest
from src.utils.window_match import from_process


class Client:
    def __init__(self, pid):
        self._pid = pid

    def get_pid(self):
        return self._pid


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
