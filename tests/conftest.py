"""Keep every test away from the real state directory."""

from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def _theme_state_isolation(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No test sees the developer's saved theme, personal themes or own
    wallpaper, nor writes to their wallpaper cache."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path_factory.mktemp("xdg-state")))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path_factory.mktemp("xdg-cache")))
    monkeypatch.setenv(
        "QTILE_THEMES_LOCAL_DIR", str(tmp_path_factory.mktemp("themes-local"))
    )
    # A terminal opened from Qtile inherits its .env.
    monkeypatch.delenv("QTILE_WALLPAPER", raising=False)


@pytest.fixture(autouse=True)
def _phone_state_isolation(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[None]:
    """Phone tests get their own XDG_STATE_HOME and a clean feature logger."""
    if not request.module.__name__.rsplit(".", 1)[-1].startswith("test_phone"):
        yield
        return
    from src.widgets import phone_mirror_log as plog

    state = tmp_path_factory.mktemp("state")
    mp = pytest.MonkeyPatch()
    mp.setenv("XDG_STATE_HOME", str(state))
    saved = (list(plog.logger.handlers), plog.logger.level, plog.logger.propagate)
    try:
        yield
    finally:
        for handler in list(plog.logger.handlers):
            if handler not in saved[0]:
                plog.logger.removeHandler(handler)
                handler.close()
        plog.logger.setLevel(saved[1])
        plog.logger.propagate = saved[2]
        mp.undo()


@pytest.fixture
def distinct_palette() -> dict[str, str]:
    """A personal "nord" theme with a different colour for every role.

    Loaded before settings.py, it shows which role each widget, border and
    layout takes: in the shipped palettes several roles share a value.
    """
    import os
    from dataclasses import fields
    from pathlib import Path

    from src.utils.palette import Palette

    roles = [f.name for f in fields(Palette)]
    colours = {
        role: f"#{16 + 8 * i:02x}{8 * i:02x}{255 - 8 * i:02x}"
        for i, role in enumerate(roles)
    }
    table = "\n".join(f'{role} = "{colour}"' for role, colour in colours.items())
    local = Path(os.environ["QTILE_THEMES_LOCAL_DIR"])
    (local / "nord.toml").write_text(
        f'name = "Distinct"\ndefault_mode = "dark"\n\n[dark]\n{table}\n'
    )
    return colours
