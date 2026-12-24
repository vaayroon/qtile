"""Unit tests for ``src/utils/qtile_patches.py``.

Each test starts from Qtile's own method (the patches replace class
attributes, and loading ``widgets.py`` elsewhere in the suite applies them) and
``monkeypatch`` puts back whatever was there before, so no test leaks a patch.
"""

import asyncio
import inspect
import logging
import sys
from types import SimpleNamespace

import libqtile.core.manager  # noqa: F401  (as in Qtile: scratchpad imports cleanly)
import pytest

pytest.importorskip("libqtile.widget.helpers.status_notifier.statusnotifier")

from libqtile.widget.helpers.status_notifier.statusnotifier import (  # noqa: E402
    StatusNotifierHost,
    StatusNotifierItem,
)
from src.utils import qtile_patches  # noqa: E402


def _unpatched(cls, name):
    return inspect.unwrap(getattr(cls, name))


# --- tray pixmaps ------------------------------------------------------------


@pytest.fixture
def tray_item(monkeypatch):
    """An item whose class has Qtile's own ``_reorder_bytes`` again."""
    monkeypatch.setattr(
        StatusNotifierItem,
        "_reorder_bytes",
        _unpatched(StatusNotifierItem, "_reorder_bytes"),
    )
    # The bar's darkness decides it per config load; a test sets it itself.
    monkeypatch.setattr(StatusNotifierItem, "lighten_black_icons", True, raising=False)
    return object.__new__(StatusNotifierItem)


def _pixels(*argb):
    """SNI pixmap bytes: each pixel is A, R, G, B in network byte order."""
    return bytes(channel for pixel in argb for channel in pixel)


def test_transparent_white_pixel_is_drawn_transparent(tray_item):
    qtile_patches.premultiply_tray_pixmaps()

    # Cairo reads little-endian premultiplied ARGB32: B, G, R, A.
    assert tray_item._reorder_bytes(_pixels((0, 255, 255, 255))) == bytearray(
        [0, 0, 0, 0]
    )


def test_partially_transparent_pixel_is_scaled_by_its_alpha(tray_item):
    qtile_patches.premultiply_tray_pixmaps()

    assert tray_item._reorder_bytes(_pixels((128, 255, 100, 2))) == bytearray(
        [1, 50, 128, 128]
    )


def test_opaque_pixels_keep_their_colour(tray_item):
    qtile_patches.premultiply_tray_pixmaps()

    data = _pixels((255, 10, 20, 30), (255, 255, 255, 255))

    assert tray_item._reorder_bytes(data) == bytearray(
        [30, 20, 10, 255, 255, 255, 255, 255]
    )


def test_premultiplying_twice_patches_once(tray_item):
    qtile_patches.premultiply_tray_pixmaps()
    patched = StatusNotifierItem._reorder_bytes

    qtile_patches.premultiply_tray_pixmaps()

    assert StatusNotifierItem._reorder_bytes is patched
    # Applied once: a half-transparent channel is halved, not quartered.
    assert tray_item._reorder_bytes(_pixels((128, 0, 0, 255)))[0] == 128


def test_black_icon_is_drawn_white(tray_item):
    # Claude Desktop sends a pure black logo when its own theme is light.
    qtile_patches.premultiply_tray_pixmaps()
    qtile_patches.lighten_black_tray_pixmaps()

    data = _pixels((255, 0, 0, 0), (128, 0, 0, 0), (0, 0, 0, 0))

    assert tray_item._reorder_bytes(data) == bytearray(
        [255, 255, 255, 255, 128, 128, 128, 128, 0, 0, 0, 0]
    )


def test_a_light_bar_keeps_black_icons_black(tray_item):
    # Black reads well on a light bar, so the logo keeps its colour.
    qtile_patches.premultiply_tray_pixmaps()
    qtile_patches.lighten_black_tray_pixmaps()
    qtile_patches.lighten_black_icons(on=False)

    data = _pixels((255, 0, 0, 0))

    assert tray_item._reorder_bytes(data) == bytearray([0, 0, 0, 255])


def test_the_lighten_switch_logs_instead_of_raising_when_qtile_moves(
    monkeypatch, caplog
):
    # A Qtile upgrade that moves the tray class must not stop the config.
    monkeypatch.setitem(
        sys.modules, "libqtile.widget.helpers.status_notifier.statusnotifier", None
    )

    with caplog.at_level(logging.WARNING, logger="libqtile"):
        qtile_patches.lighten_black_icons(on=False)

    assert any("lighten" in r.getMessage() for r in caplog.records)


def test_icon_with_any_visible_colour_is_left_alone(tray_item):
    qtile_patches.premultiply_tray_pixmaps()
    qtile_patches.lighten_black_tray_pixmaps()

    data = _pixels((255, 0, 0, 0), (255, 0, 200, 0))

    assert tray_item._reorder_bytes(data) == bytearray([0, 0, 0, 255, 0, 200, 0, 255])


def test_fully_transparent_icon_stays_transparent(tray_item):
    qtile_patches.premultiply_tray_pixmaps()
    qtile_patches.lighten_black_tray_pixmaps()

    assert tray_item._reorder_bytes(_pixels((0, 255, 255, 255))) == bytearray(4)


@pytest.mark.usefixtures("tray_item")
def test_reapplying_both_tray_patches_changes_nothing():
    # A config reload applies every patch again over the patched class.
    qtile_patches.premultiply_tray_pixmaps()
    qtile_patches.lighten_black_tray_pixmaps()
    patched = StatusNotifierItem._reorder_bytes

    qtile_patches.premultiply_tray_pixmaps()
    qtile_patches.lighten_black_tray_pixmaps()

    assert StatusNotifierItem._reorder_bytes is patched


# --- scratchpads and the password prompt -------------------------------------


@pytest.fixture
def toggler(monkeypatch):
    """A shown dropdown whose class has Qtile's own ``on_focus_change`` again."""
    from libqtile.scratchpad import WindowVisibilityToggler

    monkeypatch.setattr(
        WindowVisibilityToggler,
        "on_focus_change",
        _unpatched(WindowVisibilityToggler, "on_focus_change"),
    )
    group = SimpleNamespace(name="a", current_window=None)
    qtile = SimpleNamespace(current_group=group, current_window=None)
    item = object.__new__(WindowVisibilityToggler)
    item.window = SimpleNamespace(group=group, qtile=qtile)
    item.shown = True
    item.on_focus_lost_hide = True
    item.hidden = 0
    monkeypatch.setattr(
        WindowVisibilityToggler,
        "hide",
        lambda self: setattr(self, "hidden", self.hidden + 1),
    )
    return item


def _focus(toggler, *wm_class):
    window = SimpleNamespace(get_wm_class=lambda: list(wm_class) or None)
    toggler.window.qtile.current_window = window
    toggler.window.qtile.current_group.current_window = window
    toggler.on_focus_change()


def test_password_prompt_does_not_hide_the_scratchpad(toggler):
    qtile_patches.keep_scratchpad_under_prompt()

    _focus(toggler, "gcr-prompter")

    assert toggler.hidden == 0


@pytest.mark.parametrize("wm_class", [("firefox",), ()])
def test_any_other_window_still_hides_the_scratchpad(toggler, wm_class):
    qtile_patches.keep_scratchpad_under_prompt()

    _focus(toggler, *wm_class)

    assert toggler.hidden == 1


def test_focusing_nothing_still_hides_the_scratchpad(toggler):
    qtile_patches.keep_scratchpad_under_prompt()

    toggler.on_focus_change()

    assert toggler.hidden == 1


@pytest.mark.parametrize(
    ("scratchpad", "hidden"), [("com.rustyfiles.linux", 0), ("scratchpad-term", 1)]
)
def test_the_rusty_files_preview_only_keeps_its_own_scratchpad(
    toggler, scratchpad, hidden
):
    toggler.window.get_wm_class = lambda: [scratchpad]
    qtile_patches.keep_scratchpad_under_prompt()

    _focus(toggler, "com.rustyfiles.directlook")

    assert toggler.hidden == hidden


def test_keeping_the_scratchpad_twice_patches_once(toggler):
    qtile_patches.keep_scratchpad_under_prompt()
    patched = type(toggler).on_focus_change

    qtile_patches.keep_scratchpad_under_prompt()

    assert type(toggler).on_focus_change is patched


# --- tray icons after a config reload ----------------------------------------


SYMBOLIC = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><defs><style>'
    ".ColorScheme-Text { color: #fcfcfc; }</style></defs>"
    '<path class="ColorScheme-Text" fill="currentColor" d="M0 0h16v16H0z"/></svg>'
)


class _AppletItem:
    """The D-Bus side of an applet: an icon name, a picture, or both."""

    def __init__(self, name="", pixmap=(), error=None):
        self.name, self.pixmap, self.error = name, list(pixmap), error

    async def get_icon_name(self):
        if self.error is not None:
            raise self.error
        return self.name

    async def get_icon_theme_path(self):
        return ""

    async def get_icon_pixmap(self):
        return self.pixmap


@pytest.fixture
def tray(monkeypatch, tray_item):  # noqa: ARG001  (restores the pixmap methods)
    """A host that is already running, as a config reload finds it."""
    monkeypatch.setattr(
        StatusNotifierHost, "start", _unpatched(StatusNotifierHost, "start")
    )
    monkeypatch.setattr(
        StatusNotifierItem, "_get_xdg_icon", lambda self, name: (self.icon_theme, name)
    )
    host = StatusNotifierHost()
    host.started = True
    host.icon_theme = "new"
    drawn = []

    def add(applet, icon=None):
        item = StatusNotifierItem(None, "svc", icon_theme="old")
        item.item = applet
        item.icon = icon
        item.last_icon_name = applet.name
        item.images = {16: "stale"}
        item.on_icon_changed = host.item_icon_changed
        host.items.append(item)
        return item

    def start():
        return host.start(on_icon_changed=drawn.append)

    return SimpleNamespace(
        add=add, start=start, reload=lambda: asyncio.run(start()), drawn=drawn
    )


def test_a_reload_takes_open_applets_to_the_new_icon_theme(tray):
    # Qtile keeps the items across a reload, each with the theme it started with.
    qtile_patches.refresh_tray_icons_on_reload()
    item = tray.add(_AppletItem("nm-signal-75"), icon=("old", "nm-signal-75"))

    tray.reload()

    assert item.icon == ("new", "nm-signal-75")
    assert item.images == {}
    assert tray.drawn == [item]


def test_a_reload_converts_the_pictures_again(tray):
    # The black logo was drawn white for the dark bar; a light one wants it black.
    qtile_patches.lighten_black_tray_pixmaps()
    qtile_patches.refresh_tray_icons_on_reload()
    item = tray.add(_AppletItem(pixmap=[(1, 1, _pixels((255, 0, 0, 0)))]))
    item._pixmaps = {"Icon": {1: bytearray([255, 255, 255, 255])}}
    qtile_patches.lighten_black_icons(on=False)

    tray.reload()

    assert item._pixmaps["Icon"][1] == bytearray([0, 0, 0, 255])


def test_an_applet_that_fails_keeps_the_others_updating(tray, caplog):
    qtile_patches.refresh_tray_icons_on_reload()
    tray.add(_AppletItem("gone", error=RuntimeError("bus closed")))
    item = tray.add(_AppletItem("blueman"), icon=("old", "blueman"))

    with caplog.at_level(logging.WARNING, logger="libqtile"):
        tray.reload()

    assert item.icon == ("new", "blueman")
    assert any("tray icon" in r.getMessage() for r in caplog.records)


def test_an_applet_that_never_answers_does_not_hold_the_others(
    tray, caplog, monkeypatch
):
    class Hung(_AppletItem):
        async def get_icon_name(self):
            await asyncio.sleep(3600)

    monkeypatch.setattr(qtile_patches, "TRAY_ICON_TIMEOUT", 0.05)
    qtile_patches.refresh_tray_icons_on_reload()
    tray.add(Hung("hung"))
    item = tray.add(_AppletItem("blueman"), icon=("old", "blueman"))

    with caplog.at_level(logging.WARNING, logger="libqtile"):
        asyncio.run(asyncio.wait_for(tray.start(), 2))

    assert item.icon == ("new", "blueman")
    assert any("tray icon" in r.getMessage() for r in caplog.records)


def test_an_icon_the_new_theme_lacks_falls_back_to_qtiles(tray, monkeypatch):
    monkeypatch.setattr(StatusNotifierItem, "_get_xdg_icon", lambda _s, _n: None)
    qtile_patches.refresh_tray_icons_on_reload()
    item = tray.add(_AppletItem("only-in-the-old-theme"), icon=("old", "x"))

    tray.reload()

    assert item.icon.name == "fallback_icon"


@pytest.mark.usefixtures("tray")
def test_refreshing_on_reload_twice_patches_once():
    qtile_patches.refresh_tray_icons_on_reload()
    patched = StatusNotifierHost.start

    qtile_patches.refresh_tray_icons_on_reload()

    assert StatusNotifierHost.start is patched


@pytest.fixture
def xdg_item(monkeypatch, tmp_path, tray_item):
    """An item whose icon lookup finds ``SYMBOLIC`` in the given icon theme."""
    from libqtile.images import Img

    def in_theme(theme, name="app-symbolic.svg", svg=SYMBOLIC):
        path = tmp_path / theme / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(svg)
        monkeypatch.setattr(
            StatusNotifierItem, "_get_xdg_icon", lambda _s, _n: Img.from_path(str(path))
        )
        qtile_patches.recolour_symbolic_tray_icons()
        return tray_item._get_xdg_icon("app-symbolic").backend.bytes_img.decode()

    monkeypatch.setattr(StatusNotifierItem, "symbolic_colour", "#112233", raising=False)
    return in_theme


def test_a_symbolic_icon_of_the_app_takes_the_colour_of_the_bar(xdg_item):
    # Rusty Teams ships its own tray icon in white, for a dark panel.
    svg = xdg_item("hicolor")

    assert ".ColorScheme-Text { color: #112233; }" in svg


def test_an_icon_of_the_icon_theme_keeps_its_colour(xdg_item):
    # The theme already has one variant per bar shade.
    assert xdg_item("MacTahoe-light") == SYMBOLIC


def test_an_app_icon_without_the_text_class_keeps_its_colours(xdg_item):
    svg = '<svg xmlns="http://www.w3.org/2000/svg"><path fill="#fcfcfc"/></svg>'

    assert xdg_item("hicolor", svg=svg) == svg


def test_a_symbolic_icon_keeps_its_colour_until_one_is_set(xdg_item, monkeypatch):
    monkeypatch.setattr(StatusNotifierItem, "symbolic_colour", None)

    assert xdg_item("hicolor") == SYMBOLIC


def test_the_symbolic_colour_logs_instead_of_raising_when_qtile_moves(
    monkeypatch, caplog
):
    monkeypatch.setitem(
        sys.modules, "libqtile.widget.helpers.status_notifier.statusnotifier", None
    )

    with caplog.at_level(logging.WARNING, logger="libqtile"):
        qtile_patches.colour_symbolic_icons("#112233")

    assert any("symbolic" in r.getMessage() for r in caplog.records)


# --- internal window kill ----------------------------------------------------


class _View:
    """The C view of an internal window: ``kill`` frees it."""

    def __init__(self):
        self.killed = 0

    def kill(self, _ptr):
        self.killed += 1


@pytest.fixture
def internal_class(monkeypatch):
    """Qtile's Wayland ``Internal`` with its own ``kill`` again."""
    from libqtile.backend.wayland.window import Internal

    monkeypatch.setattr(Internal, "kill", _unpatched(Internal, "kill"))
    return Internal


def _internal(cls, qtile, wid):
    # The real constructor needs a live compositor; kill only reads these.
    window = object.__new__(cls)
    window.qtile = qtile
    window._wid = wid
    window._ptr = _View()
    window._killed = False
    qtile.windows_map[wid] = window
    return window


class _Qtile:
    def __init__(self):
        self.windows_map = {}


def test_first_kill_removes_its_own_entry(internal_class):
    qtile_patches.guard_internal_kill()
    qtile = _Qtile()
    menu = _internal(internal_class, qtile, 7)

    menu.kill()

    assert 7 not in qtile.windows_map
    assert menu._ptr.killed == 1


def test_second_kill_keeps_the_window_that_reused_the_id(internal_class):
    qtile_patches.guard_internal_kill()
    qtile = _Qtile()
    menu = _internal(internal_class, qtile, 7)
    menu.kill()
    # new_wid() returns the highest id in use plus one: 7 again.
    dialog = object()
    qtile.windows_map[7] = dialog

    menu.kill()

    assert qtile.windows_map[7] is dialog
    assert menu._ptr.killed == 1


def test_guarding_twice_patches_once(internal_class):
    qtile_patches.guard_internal_kill()
    guarded = internal_class.kill

    qtile_patches.guard_internal_kill()

    assert internal_class.kill is guarded
    # Still a command: Qtile exposes methods marked by expose_command.
    assert getattr(guarded, "_cmd", False)


# --- applying them at config load --------------------------------------------


class _Logger:
    def __init__(self):
        self.errors = []

    def exception(self, msg, *args):
        self.errors.append(msg % args)


@pytest.mark.usefixtures("tray_item")
def test_apply_all_applies_every_patch(internal_class, toggler):
    applied = qtile_patches.apply_all()

    assert applied == [
        "premultiply_tray_pixmaps",
        "lighten_black_tray_pixmaps",
        "recolour_symbolic_tray_icons",
        "refresh_tray_icons_on_reload",
        "guard_internal_kill",
        "keep_scratchpad_under_prompt",
    ]
    assert getattr(StatusNotifierItem._reorder_bytes, "_premultiplied", False)
    assert getattr(StatusNotifierItem._reorder_bytes, "_lightened", False)
    assert getattr(type(toggler).on_focus_change, "_keeps_under_prompt", False)
    assert getattr(internal_class.kill, "_guarded", False)


@pytest.mark.usefixtures("tray_item", "toggler")
def test_a_failing_patch_is_logged_and_the_others_still_apply(
    internal_class, monkeypatch
):
    # A Qtile upgrade that renames a patched method must not stop the config
    # from loading: under Wayland that would leave no session to log in to.
    def broken():
        raise AttributeError("Qtile changed")

    log = _Logger()
    monkeypatch.setattr(qtile_patches, "premultiply_tray_pixmaps", broken)
    monkeypatch.setattr(qtile_patches, "logger", log)

    applied = qtile_patches.apply_all()

    assert applied == [
        "lighten_black_tray_pixmaps",
        "recolour_symbolic_tray_icons",
        "refresh_tray_icons_on_reload",
        "guard_internal_kill",
        "keep_scratchpad_under_prompt",
    ]
    assert getattr(internal_class.kill, "_guarded", False)
    assert len(log.errors) == 1
    assert "premultiply_tray_pixmaps" in log.errors[0]
