"""The card that opens under the island."""

from types import SimpleNamespace

import cairocffi
import pytest
from src.utils.themes import contrast, load_themes, theme_dirs
from src.widgets.island_card import (
    GAP,
    HEIGHT,
    IDLE,
    LIT,
    PROGRESS,
    ROWS,
    THEMES,
    WIDTH,
    Card,
    Look,
    ThemeChoice,
    clock,
)
from src.widgets.island_inbox import Notice
from src.widgets.island_player import Player

SONG = Player("Song", "Artist", True)


class FakeLayout:
    def __init__(self, text):
        self.text = text
        self.width = 10 * len(text)
        self.height = 16

    def draw(self, _x, _y):
        pass

    def finalize(self):
        pass


class FakeDrawer:
    def __init__(self, width, height):
        # Tall enough for every list: the real one is made again at each height.
        surface = cairocffi.ImageSurface(cairocffi.FORMAT_ARGB32, width, 4 * height)
        self.ctx = cairocffi.Context(surface)
        self.texts = []
        self.draws = 0
        self.finalized = False

    def textlayout(self, text, *_args, **_kw):
        self.texts.append(text)
        return FakeLayout(text)

    def clear(self, _colour):
        self.texts.clear()

    def draw(self):
        self.draws += 1

    def finalize(self):
        self.finalized = True


class FakeWindow:
    def __init__(self, width, height):
        self.visible = True
        self.killed = False
        self.place_args = None
        self.drawer = FakeDrawer(width, height)

    def create_drawer(self, _width, _height):
        return self.drawer

    def place(self, *args, **kwargs):
        self.place_args = (args, kwargs)

    def hide(self):
        self.visible = False

    def unhide(self):
        self.visible = True

    def kill(self):
        self.killed = True


class FakeQtile:
    def __init__(self):
        self.windows = []
        self.core = SimpleNamespace(create_internal=self._create)

    def _create(self, _x, _y, width, height):
        self.windows.append(FakeWindow(width, height))
        return self.windows[-1]


LOOK = Look(
    surface="#112233",
    line="#223344",
    text="#ffffff",
    detail="#aaaaaa",
    font="Inter",
    title_font="Inter Semi Bold",
)
SCREEN = SimpleNamespace(x=1920, y=0, width=1920, height=1080)


NORD = ThemeChoice("nord", "Nord", "#4c7bd9", True)
TAHOE = ThemeChoice("tahoe", "Tahoe", "#0088ff", False)


def _card(mode="dark", modes=("dark", "light"), themes=(NORD, TAHOE)):
    pressed = []
    qtile = FakeQtile()
    card = Card(qtile, LOOK, pressed.append, mode, modes, lambda: list(themes))
    return SimpleNamespace(card=card, qtile=qtile, pressed=pressed)


def _open(rig, player=SONG, centre=2880, top=36, notices=()):
    rig.card.open(SCREEN, centre, top, player, list(notices))
    return rig.qtile.windows[0]


def _click(rig, name, button=1):
    box = next(b.box for b in rig.card.buttons() if b.name == name)
    window = rig.qtile.windows[0]
    window.process_button_click(
        int(box.x + box.width / 2), int(box.y + box.height / 2), button
    )


def test_it_opens_centred_under_the_pill_above_the_windows():
    window = _open(_card())

    args, kwargs = window.place_args
    assert args[:3] == (2880 - WIDTH // 2, 36 + GAP, WIDTH)
    assert kwargs["above"] is True
    assert window.visible


@pytest.mark.parametrize("centre", [1930, 3830])
def test_it_stays_on_the_monitor(centre):
    window = _open(_card(), centre=centre)

    x = window.place_args[0][0]
    assert SCREEN.x <= x and x + WIDTH <= SCREEN.x + SCREEN.width


def test_it_names_the_song():
    window = _open(_card())
    assert {"Song", "Artist"} <= set(window.drawer.texts)


def test_a_new_song_redraws_an_open_card_only():
    rig = _card()
    window = _open(rig)
    rig.card.update(Player("Other", "Artist", True), [])
    assert "Other" in window.drawer.texts

    rig.card.close()
    draws = window.drawer.draws
    rig.card.update(SONG, [])
    assert window.drawer.draws == draws


def test_it_opens_again_in_the_same_window():
    # Qtile reuses window ids, which has crashed it: one window is enough.
    rig = _card()
    window = _open(rig)
    rig.card.close()
    assert not window.visible and not rig.card.is_open
    _open(rig)

    assert len(rig.qtile.windows) == 1
    assert window.visible and rig.card.is_open


@pytest.mark.parametrize("name", ["Previous", "PlayPause", "Next", "mode"])
def test_each_button_reports_itself(name):
    rig = _card()
    _open(rig)
    _click(rig, name)
    assert rig.pressed == [name]


def test_other_clicks_do_nothing():
    rig = _card()
    window = _open(rig)
    window.process_button_click(2, 2, 1)
    _click(rig, "Next", button=3)
    assert rig.pressed == []


def test_a_hidden_card_takes_no_click():
    # Qtile may still call it when the pointer has not moved since it closed.
    rig = _card()
    _open(rig)
    rig.card.close()
    _click(rig, "mode")
    assert rig.pressed == []


def test_the_play_button_shows_what_it_does():
    rig = _card()
    _open(rig)
    icons = {b.name: b.icon for b in rig.card.buttons()}
    assert icons["PlayPause"] == "media-playback-pause"
    rig.card.update(SONG._replace(playing=False), [])
    icons = {b.name: b.icon for b in rig.card.buttons()}
    assert icons["PlayPause"] == "media-playback-start"


def test_without_a_player_only_the_theme_buttons_work():
    rig = _card()
    window = _open(rig, player=None)
    assert "Nothing playing" in window.drawer.texts

    for name in ("Previous", "PlayPause", "Next"):
        _click(rig, name)
    assert rig.pressed == []
    _click(rig, "mode")
    assert rig.pressed == ["mode"]


@pytest.mark.parametrize(("mode", "label"), [("dark", "Light"), ("light", "Dark")])
def test_the_mode_button_names_the_other_mode(mode, label):
    window = _open(_card(mode=mode))
    assert label in window.drawer.texts


def test_a_theme_with_one_mode_has_no_mode_button():
    rig = _card(modes=("dark",))
    _open(rig)
    assert "mode" not in [b.name for b in rig.card.buttons()]
    _click(rig, "theme")
    assert "Tahoe" in rig.qtile.windows[0].drawer.texts


def test_the_pointer_lights_one_button_and_leaves_it():
    rig = _card()
    window = _open(rig)
    box = next(b.box for b in rig.card.buttons() if b.name == "Next")
    draws = window.drawer.draws

    window.process_pointer_motion(int(box.x + 5), int(box.y + 5))
    window.process_pointer_motion(int(box.x + 6), int(box.y + 5))
    assert rig.card.hovered == "Next"
    assert window.drawer.draws == draws + 1
    window.process_pointer_leave(0, 0)
    assert rig.card.hovered is None


def test_kill_frees_the_window_once_and_is_fine_without_one():
    rig = _card()
    rig.card.kill()
    window = _open(rig)
    rig.card.kill()
    rig.card.kill()
    assert window.killed and window.drawer.finalized
    assert not rig.card.is_open


def _blend(colour, base, alpha):
    pairs = zip(bytes.fromhex(colour[1:7]), bytes.fromhex(base[1:7]), strict=True)
    return "#" + "".join(f"{round(c * alpha + b * (1 - alpha)):02x}" for c, b in pairs)


def test_the_buttons_show_and_read_in_every_theme():
    # Tinted with the text colour: `line` is the card's own colour in Classic.
    for theme in load_themes(*theme_dirs()).values():
        for mode, palette in theme.palettes.items():
            for tint in (IDLE, LIT):
                button = _blend(palette.text, palette.surface, tint)
                assert button != palette.surface
                assert contrast(palette.text, button) >= 4.5, (theme.key, mode)


# --- the progress of the song ------------------------------------------------

LONG = SONG._replace(length=258)


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(0, "0:00"), (9, "0:09"), (102, "1:42"), (3600, "1:00:00"), (3725, "1:02:05")],
)
def test_clock(seconds, text):
    assert clock(seconds) == text


def test_the_progress_shows_the_times():
    rig = _card()
    window = _open(rig, LONG)
    # Until the player answers, only the length is known.
    assert "4:18" in window.drawer.texts
    assert _height(window) == HEIGHT + PROGRESS

    rig.card.set_position(102)
    assert {"1:42", "4:18"} <= set(window.drawer.texts)
    assert _height(window) == HEIGHT + PROGRESS


def test_a_song_without_a_length_has_no_progress():
    rig = _card()
    window = _open(rig, SONG)
    rig.card.set_position(102)
    assert "1:42" not in window.drawer.texts
    assert _height(window) == HEIGHT


def test_the_position_never_passes_the_end():
    rig = _card()
    window = _open(rig, LONG)
    rig.card.set_position(9999)
    assert window.drawer.texts.count("4:18") == 2


def test_the_same_second_does_not_draw_again():
    rig = _card()
    window = _open(rig, LONG)
    rig.card.set_position(102)
    draws = window.drawer.draws
    rig.card.set_position(102)
    assert window.drawer.draws == draws
    rig.card.close()
    rig.card.set_position(103)
    assert window.drawer.draws == draws


def test_another_song_forgets_the_position_and_fits_the_card():
    rig = _card()
    window = _open(rig, LONG)
    rig.card.set_position(102)
    rig.card.update(LONG._replace(title="Other"), [])
    assert "1:42" not in window.drawer.texts
    rig.card.update(SONG, [])
    assert _height(window) == window.drawer.height == HEIGHT


def test_a_pause_keeps_the_position():
    rig = _card()
    window = _open(rig, LONG)
    rig.card.set_position(102)
    rig.card.update(LONG._replace(playing=False), [])
    assert "1:42" in window.drawer.texts


@pytest.mark.parametrize("unfolded", [False, True])
@pytest.mark.parametrize("player", [None, SONG, LONG])
def test_no_button_overlaps_another_or_leaves_the_card(player, unfolded):
    rig = _card()
    window = _open(rig, player, notices=_notices(2))
    if unfolded:
        _click(rig, "theme")
    boxes = [b.box for b in rig.card.buttons()]
    for i, box in enumerate(boxes):
        assert box.y + box.height <= _height(window)
        for other in boxes[i + 1 :]:
            assert (
                box.x + box.width <= other.x
                or other.x + other.width <= box.x
                or box.y + box.height <= other.y
                or other.y + other.height <= box.y
            )


# --- the list of themes ------------------------------------------------------


def _names(rig):
    return [b.name for b in rig.card.buttons() if b.name.startswith("theme:")]


def test_the_theme_button_unfolds_and_folds_the_list():
    rig = _card()
    window = _open(rig)
    assert "Theme" in window.drawer.texts and "Nord" not in window.drawer.texts

    _click(rig, "theme")
    assert {"Nord", "Tahoe"} <= set(window.drawer.texts)
    assert _height(window) == window.drawer.height > HEIGHT
    _click(rig, "theme")
    assert "Nord" not in window.drawer.texts
    assert _height(window) == HEIGHT
    assert rig.pressed == []


def test_a_theme_reports_its_key():
    rig = _card()
    _open(rig)
    _click(rig, "theme")
    _click(rig, "theme:tahoe")
    assert rig.pressed == ["theme:tahoe"]


def test_the_current_theme_only_folds_the_list():
    rig = _card()
    _open(rig)
    _click(rig, "theme")
    _click(rig, "theme:nord")
    assert rig.pressed == []
    assert _names(rig) == []


def test_the_card_opens_with_the_list_folded_and_reads_it_each_time():
    themes = [NORD]
    rig = _card()
    rig.card._themes_of = lambda: list(themes)
    _open(rig)
    _click(rig, "theme")
    assert _names(rig) == ["theme:nord"]
    rig.card.close()
    themes.append(TAHOE)
    _open(rig)
    assert _names(rig) == []
    _click(rig, "theme")
    assert _names(rig) == ["theme:nord", "theme:tahoe"]


def test_each_theme_shows_its_accent():
    rig = _card(themes=(NORD, TAHOE._replace(accent="#00ff00")))
    window = _open(rig)
    _click(rig, "theme")
    box = next(b.box for b in rig.card.buttons() if b.name == "theme:tahoe")
    middle = int(box.y + box.height / 2)
    row = [_is_green(window, x, middle) for x in range(int(box.x), int(box.x) + 30)]
    assert any(row)


def test_the_wheel_moves_a_long_list():
    themes = [ThemeChoice(f"t{i}", f"Theme {i}", "#ffffff", False) for i in range(11)]
    rig = _card(themes=themes)
    window = _open(rig)
    _click(rig, "theme")
    assert _names(rig) == [f"theme:t{i}" for i in range(THEMES)]
    tall = _height(window)

    for _ in range(9):
        _click(rig, "theme:t5", button=5)
    # It stops at the last one.
    assert _names(rig) == [f"theme:t{i}" for i in range(3, 11)]
    assert _height(window) == tall
    for _ in range(9):
        _click(rig, "theme:t5", button=4)
    assert _names(rig)[0] == "theme:t0"
    assert rig.pressed == []


def test_a_long_list_opens_at_the_current_theme():
    themes = [ThemeChoice(f"t{i}", f"Theme {i}", "#ffffff", i == 10) for i in range(11)]
    rig = _card(themes=themes)
    _open(rig)
    _click(rig, "theme")
    assert "theme:t10" in _names(rig)


def test_the_notifications_go_under_the_themes():
    rig = _card()
    _open(rig, notices=_notices(1))
    _click(rig, "theme")
    tops = {b.name: b.box.y for b in rig.card.buttons()}
    assert tops["theme:tahoe"] < tops["clear"] < tops["dismiss:0"]


# --- the cover ---------------------------------------------------------------

COVERED = LONG._replace(cover="/tmp/a.png")


def _picture():
    picture = cairocffi.ImageSurface(cairocffi.FORMAT_ARGB32, 56, 56)
    ctx = cairocffi.Context(picture)
    ctx.set_source_rgb(0, 1, 0)
    ctx.paint()
    return picture


def _is_green(window, x=44, y=44):
    surface = window.drawer.ctx.get_target()
    offset = y * surface.get_stride() + x * 4
    return bytes(surface.get_data())[offset : offset + 3] == b"\x00\xff\x00"


def test_the_cover_takes_the_place_of_the_icon():
    rig = _card()
    window = _open(rig, COVERED)
    assert not _is_green(window)
    rig.card.set_cover(COVERED, _picture())
    assert _is_green(window)
    # Its corners are round.
    assert not _is_green(window, 16, 16)


def test_a_cover_that_cannot_be_read_leaves_the_icon():
    rig = _card()
    window = _open(rig, COVERED)
    rig.card.set_cover(COVERED, None)
    assert not _is_green(window)


def test_a_late_cover_of_another_song_is_dropped():
    rig = _card()
    window = _open(rig, COVERED)
    rig.card.update(COVERED._replace(title="Other", cover="/tmp/b.png"), [])
    rig.card.set_cover(COVERED, _picture())
    assert not _is_green(window)


def test_another_song_never_shows_the_old_cover():
    # Some players write every cover to the same file.
    rig = _card()
    window = _open(rig, COVERED)
    rig.card.set_cover(COVERED, _picture())
    rig.card.update(COVERED._replace(title="Other"), [])
    assert not _is_green(window)


def test_the_cover_stays_through_a_pause_and_a_close():
    rig = _card()
    window = _open(rig, COVERED)
    rig.card.set_cover(COVERED, _picture())
    paused = COVERED._replace(playing=False)
    rig.card.update(paused, [])
    assert _is_green(window)
    rig.card.close()
    rig.card.set_cover(paused, None)
    _open(rig, paused)
    assert _is_green(window)


def test_a_cover_that_arrives_after_the_song_keeps_the_position():
    # Browsers send it a moment later.
    rig = _card()
    window = _open(rig, LONG)
    rig.card.set_position(102)
    rig.card.update(COVERED, [])
    assert "1:42" in window.drawer.texts


# --- notifications -----------------------------------------------------------


def _notices(count):
    return [Notice(key, f"App {key}", f"Title {key}") for key in range(count)]


def _height(window):
    return window.place_args[0][3]


def test_without_notifications_the_card_is_as_before():
    rig = _card()
    window = _open(rig)
    assert _height(window) == HEIGHT
    assert "Notifications" not in window.drawer.texts


def test_the_card_grows_with_the_list_and_names_app_and_title():
    rig = _card()
    window = _open(rig, notices=_notices(2))
    assert _height(window) == window.drawer.height > HEIGHT
    assert {"App 0", "Title 0", "App 1", "Title 1"} <= set(window.drawer.texts)
    # Every button is inside the window.
    for button in rig.card.buttons():
        assert button.box.y + button.box.height <= _height(window)


def test_a_long_list_shows_the_first_rows_and_counts_the_rest():
    window = _open(_card(), notices=_notices(ROWS + 3))
    texts = window.drawer.texts
    assert f"Title {ROWS - 1}" in texts and f"Title {ROWS}" not in texts
    assert "3 more" in texts


def test_a_cross_reports_its_notification_and_clear_all_itself():
    rig = _card()
    _open(rig, notices=_notices(3))
    _click(rig, "dismiss:1")
    _click(rig, "clear")
    assert rig.pressed == ["dismiss:1", "clear"]


def test_an_open_card_shrinks_when_the_list_does():
    rig = _card()
    window = _open(rig, notices=_notices(2))
    tall = _height(window)
    rig.card.update(SONG, _notices(1))
    assert HEIGHT < _height(window) < tall
    rig.card.update(SONG, [])
    assert _height(window) == window.drawer.height == HEIGHT
    # It stays where it was.
    assert window.place_args[0][:2] == (2880 - WIDTH // 2, 36 + GAP)
