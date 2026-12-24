"""The island: a pill on the primary bar with the song that plays."""

from concurrent.futures import Future
from types import SimpleNamespace

import cairocffi
import pytest
from libqtile.images import Img
from src.utils.themes import contrast, detail_colour, load_themes, theme_dirs
from src.widgets import island as island_module
from src.widgets.island import Island, share_width, toggle_island
from src.widgets.island_inbox import Notice
from src.widgets.island_player import Player
from src.widgets.island_volume import Volume


class FakeLayout:
    """10 px a character; a set width cuts it."""

    def __init__(self, text, colour, font):
        self.text, self.colour, self.font = text, colour, font
        self.width = 10 * len(text)
        self.height = 16
        self.drawn = None
        self.finalized = False

    def draw(self, x, y):
        self.drawn = (x, y)

    def finalize(self):
        self.finalized = True


class FakeDrawer:
    def __init__(self):
        surface = cairocffi.ImageSurface(cairocffi.FORMAT_ARGB32, 400, 32)
        self.ctx = cairocffi.Context(surface)
        self.surface = surface
        self.layouts = []

    def textlayout(self, text, colour, font, _size, _shadow, **_kw):
        layout = FakeLayout(text, colour, font)
        self.layouts.append(layout)
        return layout

    def clear(self, _colour):
        for layout in self.layouts:
            layout.drawn = None

    def draw(self, **_kw):
        pass


class FakeBar:
    height = 32
    background = "#000000"

    def __init__(self):
        self.draws = 0

    def draw(self):
        self.draws += 1


RED = b"""<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8">
<path fill="#ff0000" d="M0 0h8v8H0z"/></svg>"""


@pytest.fixture
def island(monkeypatch):
    def app_icon(app, theme, size):
        icon = Img(RED) if app == "brave" and theme == "Icons" else None
        if icon is not None:
            icon.resize(height=size)
        return icon

    monkeypatch.setattr(island_module, "app_icon", app_icon)
    widget = Island(
        surface="#112233", text="#ffffff", detail="#aaaaaa", icon_theme="Icons"
    )
    widget.drawer = FakeDrawer()
    widget.bar = FakeBar()
    widget.offsetx = widget.offsety = 0
    widget.timers = []
    widget.timeout_add = lambda delay, call: (
        widget.timers.append(SimpleNamespace(delay=delay, call=call, cancelled=False))
        or SimpleNamespace(
            cancel=lambda t=widget.timers[-1]: setattr(t, "cancelled", 1)
        )
    )
    return widget


class FakeInbox:
    def __init__(self, count):
        self.notices = [Notice(key, "Mail", f"Title {key}") for key in range(count)]
        self.log = []

    def pending(self):
        return self.notices

    def dismiss(self, key):
        self.log.append(key)

    def clear(self):
        self.log.append("clear")

    def stop(self):
        self.log.append("stop")


def _receive(island, count):
    island.inbox = FakeInbox(count)
    island.refresh_notices()


def _play(island, player):
    island.watcher.current = lambda: player
    island.refresh()


def _drawn(island):
    island.draw()
    drawn = [layout for layout in island.drawer.layouts if layout.drawn]
    # Left to right.
    return [layout.text for layout in sorted(drawn, key=lambda t: t.drawn[0])]


def test_the_pill_names_the_song_and_the_artist(island):
    _play(island, Player("Song", "Artist", True))

    assert _drawn(island) == ["Song", "Artist"]
    assert island.bar.draws == 1


def test_the_bars_own_padding_leaves_the_text_inside_the_pill(island):
    # settings.widget_defaults sets padding 0 on every widget.
    island._user_config["padding"] = 0
    _play(island, Player("Song", "Artist", True))
    island.draw()

    x, _y = next(t.drawn for t in island.drawer.layouts if t.drawn)
    assert x == island.margin + 12 + 18 + island.gap


@pytest.mark.parametrize("player", [None, Player("Song", "Artist", False)])
def test_without_music_the_pill_is_only_a_dot(island, player):
    _play(island, Player("Song", "Artist", True))
    wide = island.calculate_length()
    _play(island, player)

    assert _drawn(island) == []
    assert 0 < island.calculate_length() < wide


def test_a_long_song_stops_at_the_maximum_width(island):
    _play(island, Player("S" * 90, "A" * 90, True))

    assert island.calculate_length() == island.max_width + 2 * island.margin


def test_the_same_song_does_not_draw_again(island):
    _play(island, Player("Song", "Artist", True))
    _play(island, Player("Song", "Artist", True))

    assert island.bar.draws == 1


@pytest.mark.parametrize(
    ("title", "artist", "room", "expected"),
    [
        (100, 50, 200, (100, 50)),
        # Both too long: the title keeps the larger part.
        (300, 300, 200, (120, 80)),
        # A short one leaves its room to the other.
        (300, 30, 200, (170, 30)),
        (50, 300, 200, (50, 150)),
        (300, 0, 200, (200, 0)),
    ],
)
def test_share_width(title, artist, room, expected):
    assert share_width(title, artist, room) == expected


@pytest.mark.parametrize(
    ("volume", "text", "icon"),
    [
        (Volume(80, False), "80%", "audio-volume-high"),
        (Volume(50, False), "50%", "audio-volume-medium"),
        (Volume(5, False), "5%", "audio-volume-low"),
        (Volume(0, False), "0%", "audio-volume-muted"),
        (Volume(80, True), "Muted", "audio-volume-muted"),
        # Above 100% the text tells; the track is full.
        (Volume(130, False), "130%", "audio-volume-high"),
    ],
)
def test_a_volume_change_takes_the_pill(island, volume, text, icon):
    _play(island, Player("Song", "Artist", True))

    island.show_volume(volume)

    assert _drawn(island) == [text]
    assert island.peek.icon == icon
    assert 0 <= island.peek.level <= 1


def test_the_song_is_back_after_two_seconds(island):
    _play(island, Player("Song", "Artist", True))
    island.show_volume(Volume(50, False))
    timer = island.timers[-1]
    assert timer.delay == 2

    timer.call()

    assert _drawn(island) == ["Song", "Artist"]


def test_another_change_starts_the_two_seconds_again(island):
    island.show_volume(Volume(50, False))
    island.show_volume(Volume(52, False))

    assert [bool(t.cancelled) for t in island.timers] == [True, False]


def test_the_volume_pill_keeps_its_width(island):
    # Or it would shake while the volume key is held.
    widths = set()
    for volume in (Volume(5, False), Volume(100, False), Volume(100, True)):
        island.show_volume(volume)
        widths.add(island.calculate_length())

    assert len(widths) == 1


def test_a_new_song_waits_for_the_volume_to_go(island):
    island.show_volume(Volume(50, False))
    _play(island, Player("Song", "Artist", True))
    assert _drawn(island) == ["50%"]

    island.timers[0].call()
    assert _drawn(island) == ["Song", "Artist"]


def test_a_resized_monitor_keeps_the_song(island):
    # Qtile configures the bar again, and the widget gets a new drawer; a text
    # made for the old one would be painted there.
    _play(island, Player("Song", "Artist", True))
    _drawn(island)

    island.drawer = FakeDrawer()

    assert _drawn(island) == ["Song", "Artist"]


def test_old_texts_are_freed(island):
    _play(island, Player("Song", "Artist", True))
    _drawn(island)
    old = list(island.drawer.layouts)
    _play(island, Player("Other", "Artist", True))
    _drawn(island)

    assert all(layout.finalized for layout in old)


def test_a_closed_bar_lets_go_of_the_players(island, monkeypatch):
    from libqtile.widget import base

    monkeypatch.setattr(base._Widget, "finalize", lambda _self: None)
    stopped = []
    island.watcher.stop = lambda: stopped.append("players")
    island.volume.stop = lambda: stopped.append("volume")
    island.card = FakeCard()
    island.inbox = FakeInbox(0)

    island.finalize()

    assert stopped == ["players", "volume"]
    assert island.inbox.log == ["stop"]
    assert "kill" in island.card.log


def test_the_texts_read_well_on_the_pill_in_every_theme():
    for theme in load_themes(theme_dirs()[0]).values():
        for mode, palette in theme.palettes.items():
            detail = detail_colour(palette)
            where = f"{theme.key} {mode}"
            assert contrast(palette.text, palette.surface) >= 4.5, where
            assert contrast(detail, palette.surface) >= 4.5, where
            # Classic's grey is too dim on its surface; the others keep theirs.
            expected = palette.text if theme.key == "classic" else palette.muted
            assert detail == expected, where


# --- the song's name, for a moment --------------------------------------------


def _pixel(island, x):
    island.drawer.surface.flush()
    data = island.drawer.surface.get_data()
    start = 16 * island.drawer.surface.get_stride() + 4 * int(x)
    blue, green, red, _alpha = bytes(data[start : start + 4])
    return red, green, blue


def _name_ends(island):
    timer = next(t for t in reversed(island.timers) if t.delay == 3)
    assert not timer.cancelled
    timer.call()


def test_after_three_seconds_only_the_app_icon_and_the_wave_stay(island):
    _play(island, Player("Song", "Artist", True, "brave"))
    wide = island.calculate_length()

    _name_ends(island)

    assert _drawn(island) == []
    assert island.calculate_length() < wide
    assert _pixel(island, island.margin + 12 + 9) == (255, 0, 0)


def test_an_app_without_an_icon_gets_a_note(island, monkeypatch):
    painted = []
    monkeypatch.setattr(
        island_module, "paint_icon", lambda _ctx, svg, *_a: painted.append(svg)
    )
    _play(island, Player("Song", "Artist", True, "unknown"))
    _name_ends(island)

    island.draw()

    assert painted == [island_module.load_svg("emblem-music")]


def test_the_next_song_is_named_again(island):
    _play(island, Player("Song", "Artist", True))
    _name_ends(island)

    _play(island, Player("Other", "Artist", True))
    assert _drawn(island) == ["Other", "Artist"]
    _name_ends(island)
    # Two songs may share a title.
    _play(island, Player("Other", "Someone", True))
    assert _drawn(island) == ["Other", "Someone"]


def test_a_song_that_goes_on_after_a_pause_is_not_named_again(island):
    _play(island, Player("Song", "Artist", True))
    _name_ends(island)
    _play(island, Player("Song", "Artist", False))
    _play(island, Player("Song", "Artist", True))

    assert _drawn(island) == []
    assert island.calculate_length() > island.idle_width


def test_an_artist_that_arrives_late_does_not_start_the_time_again(island):
    # Browsers send the title first.
    _play(island, Player("Song", "", True))
    _play(island, Player("Song", "Artist", True))
    assert _drawn(island) == ["Song", "Artist"]
    assert len(island.timers) == 1

    _name_ends(island)
    _play(island, Player("Song", "", True))
    _play(island, Player("Song", "Artist", True))
    assert _drawn(island) == []


def test_a_quick_skip_starts_the_time_again(island):
    _play(island, Player("Song", "Artist", True))
    _play(island, Player("Other", "Artist", True))

    assert [bool(t.cancelled) for t in island.timers] == [True, False]


def test_a_reload_does_not_name_the_song_again(island, monkeypatch):
    # Every theme change reloads: a new widget, the same Qtile object.
    monkeypatch.setattr(island_module.base._Widget, "_configure", lambda *_a: None)
    monkeypatch.setattr(island_module, "Card", lambda *_a: FakeCard())
    qtile = SimpleNamespace()
    before = Island()
    before.bar, before.timeout_add = FakeBar(), lambda *_a: None
    before._configure(qtile, before.bar)
    _play(before, Player("Song", "Artist", True))

    island._configure(qtile, island.bar)
    island.inbox = None
    _play(island, Player("Song", "Artist", True))

    assert _drawn(island) == []
    assert island.timers == []


# --- the card and the theme --------------------------------------------------


class FakeCard:
    def __init__(self):
        self.is_open = False
        self.log = []

    def open(self, _screen, centre, top, player, notices):
        self.notices = notices
        self.is_open = True
        self.log.append(("open", centre, top, player))

    def update(self, player, notices):
        self.notices = notices
        self.log.append(("update", player))

    def set_position(self, seconds):
        self.log.append(("position", seconds))

    def set_cover(self, player, picture):
        self.log.append(("cover", player, picture))

    def close(self):
        self.is_open = False

    def kill(self):
        self.log.append("kill")


@pytest.fixture
def carded(island):
    island.card = FakeCard()
    island.inbox = FakeInbox(0)
    island.offsetx = 900
    island.bar.window = SimpleNamespace(x=1920, y=0, height=32)
    island.bar.screen = SimpleNamespace()
    island.set_theme = ["theme.py", "set"]
    island.toggle_mode = ["theme.py", "mode", "toggle"]
    spawned = []
    island.qtile = SimpleNamespace(spawn=spawned.append)
    island.spawned = spawned
    return island


def test_a_click_on_the_pill_opens_and_closes_the_card(carded):
    paused = Player("Song", "Artist", False)
    carded.watcher.current = lambda: paused

    carded.mouse_callbacks["Button1"]()
    # Under the pill's centre; a paused song is there to go on with.
    assert carded.card.log == [("open", 1920 + 900 + 40, 32, paused)]
    carded.mouse_callbacks["Button1"]()
    assert not carded.card.is_open


def test_the_key_opens_and_closes_the_card_too(carded):
    carded.watcher.current = lambda: None
    qtile = SimpleNamespace(widgets_map={"clock": object(), "island": carded})
    toggle_island(qtile)
    assert carded.card.is_open
    toggle_island(qtile)
    assert not carded.card.is_open


def test_the_key_does_nothing_without_the_island():
    toggle_island(SimpleNamespace(widgets_map={"clock": object()}))


def test_the_card_follows_the_player_when_the_pill_does_not_change(carded):
    _play(carded, Player("Song", "Artist", False))
    assert carded.card.log == [("update", Player("Song", "Artist", False))]


@pytest.mark.parametrize(
    ("name", "command"),
    [
        ("theme:nord", ["theme.py", "set", "nord"]),
        ("mode", ["theme.py", "mode", "toggle"]),
    ],
)
def test_a_theme_button_runs_its_command_and_closes_the_card(carded, name, command):
    carded.card.is_open = True
    carded.press(name)
    assert carded.spawned == [command]
    assert not carded.card.is_open


def test_a_music_button_goes_to_the_player_and_keeps_the_card(carded):
    sent = []
    carded.watcher.control = sent.append
    carded.card.is_open = True
    carded.press("PlayPause")
    assert sent == ["PlayPause"]
    assert carded.card.is_open


def test_a_new_theme_is_named_once_after_the_reload(island):
    island.theme, island.mode = "Nord", "dark"
    island.qtile = SimpleNamespace()
    # Startup: there was no theme before.
    island.announce_theme()
    assert island.peek is None
    # A reload with the same one.
    island.announce_theme()
    assert island.peek is None

    island.theme, island.mode = "Tahoe", "light"
    island.announce_theme()
    assert _drawn(island) == ["Tahoe · Light"]
    assert island.peek.icon == "preferences-color"


# --- the position of the song, for the card ----------------------------------

LONG = Player("Song", "Artist", True, "brave", 258)


@pytest.fixture
def asked(carded):
    """The questions for the position, each one a function to answer with."""
    questions = []
    carded.watcher.ask_position = questions.append
    return questions


def test_a_closed_card_never_asks_for_the_position(carded, asked):
    _play(carded, LONG)
    _play(carded, LONG._replace(title="Other"))
    assert asked == []


def test_an_open_card_asks_each_second_while_it_plays(carded, asked):
    carded.watcher.current = lambda: LONG
    carded.toggle_card()
    assert len(asked) == 1
    asked[0](102)
    assert carded.card.log[-1] == ("position", 102)

    (tick,) = [t for t in carded.timers if t.delay == 1 and not t.cancelled]
    tick.call()
    assert len(asked) == 2
    carded.toggle_card()
    # The answer came after the card closed.
    asked[1](103)
    assert carded.card.log[-1] == ("position", 102)


def test_closing_the_card_stops_the_questions(carded, asked):
    carded.watcher.current = lambda: LONG
    carded.toggle_card()
    asked[0](102)
    carded.toggle_card()
    for tick in [t for t in carded.timers if t.delay == 1 and not t.cancelled]:
        tick.call()
    assert len(asked) == 1


def test_a_paused_song_is_asked_once(carded, asked):
    carded.watcher.current = lambda: LONG._replace(playing=False)
    carded.toggle_card()
    asked[0](102)
    assert len(asked) == 1
    assert 1 not in [t.delay for t in carded.timers]


@pytest.mark.parametrize("player", [None, LONG._replace(length=0)])
def test_nothing_to_measure_asks_nothing(carded, asked, player):
    carded.watcher.current = lambda: player
    carded.toggle_card()
    assert asked == []


def test_a_player_that_does_not_answer_is_left_alone(carded, asked):
    carded.watcher.current = lambda: LONG
    carded.toggle_card()
    asked[0](None)
    assert 1 not in [t.delay for t in carded.timers]


def test_a_player_that_answered_once_is_asked_again_after_a_failure(carded, asked):
    carded.watcher.current = lambda: LONG
    carded.toggle_card()
    for seconds in (102, None, None):
        carded.timers.clear()
        asked[-1](seconds)
        (tick,) = [t for t in carded.timers if t.delay == 1]
        tick.call()
    assert len(asked) == 4
    asked[-1](105)
    assert carded.card.log[-1] == ("position", 105)


def test_a_new_song_is_asked_at_once_and_the_old_answer_dropped(carded, asked):
    _play(carded, LONG)
    carded.toggle_card()
    _play(carded, LONG._replace(title="Other"))
    assert len(asked) == 2
    asked[0](102)
    assert ("position", 102) not in carded.card.log
    asked[1](3)
    assert carded.card.log[-1] == ("position", 3)


def test_a_signal_that_changes_nothing_does_not_ask_again(carded, asked):
    _play(carded, LONG)
    carded.toggle_card()
    carded.refresh()
    assert len(asked) == 1


# --- the cover of the song, for the card -------------------------------------

COVERED = LONG._replace(length=0, cover="/tmp/a.png")


@pytest.fixture
def loads(carded):
    """The covers being read, as (path, future)."""
    pending = []

    def run_in_executor(_load, path, _size):
        future = Future()
        pending.append((path, future))
        return future

    carded.qtile.run_in_executor = run_in_executor
    return pending


def test_a_closed_card_reads_no_cover(carded, loads):
    _play(carded, COVERED)
    assert loads == []


def test_an_open_card_gets_the_cover_once_read(carded, loads):
    _play(carded, COVERED)
    carded.toggle_card()
    ((path, future),) = loads
    assert path == "/tmp/a.png"
    future.set_result("picture")
    assert carded.card.log[-1] == ("cover", COVERED, "picture")


def test_a_song_without_a_cover_reads_nothing(carded, loads):
    _play(carded, COVERED._replace(cover=""))
    carded.toggle_card()
    assert loads == []


def test_each_new_song_is_read_and_a_pause_is_not(carded, loads):
    _play(carded, COVERED)
    carded.toggle_card()
    _play(carded, COVERED._replace(playing=False))
    assert len(loads) == 1
    # Some players write every cover to the same file.
    _play(carded, COVERED._replace(title="Other"))
    assert len(loads) == 2


def test_the_last_cover_of_a_song_wins_though_an_older_one_ends_later(carded, loads):
    # A new title can come with the cover of the last song, corrected later.
    _play(carded, COVERED)
    carded.toggle_card()
    right = COVERED._replace(cover="/tmp/b.png")
    _play(carded, right)
    loads[1][1].set_result("right")
    loads[0][1].set_result("stale")
    assert [e for e in carded.card.log if e[0] == "cover"] == [
        ("cover", right, "right")
    ]


def test_a_cover_read_when_the_event_loop_stops_is_ignored(carded, loads):
    _play(carded, COVERED)
    carded.toggle_card()
    loads[0][1].cancel()
    loads[0][1].set_running_or_notify_cancel()
    assert carded.card.log[-1][0] != "cover"


# --- pending notifications ---------------------------------------------------


def test_the_bell_takes_the_place_of_the_dot(island):
    _receive(island, 3)
    assert _drawn(island) == ["3"]
    _receive(island, 0)
    assert _drawn(island) == []


def test_the_bell_goes_after_the_icon_too(island):
    _play(island, Player("Song", "Artist", True, "brave"))
    _name_ends(island)
    alone = island.calculate_length()
    _receive(island, 3)
    assert _drawn(island) == ["3"]
    assert island.calculate_length() > alone


def test_the_bell_goes_after_the_song(island):
    _play(island, Player("Song", "Artist", True))
    alone = island.calculate_length()
    _receive(island, 12)
    assert _drawn(island) == ["Song", "Artist", "12"]
    assert island.calculate_length() > alone


def test_a_long_song_leaves_room_for_the_bell(island):
    _play(island, Player("T" * 80, "A" * 80, True))
    _receive(island, 3)
    assert island.calculate_length() <= island.max_width + 2 * island.margin


def test_a_volume_change_hides_the_bell_for_a_moment(island):
    _receive(island, 3)
    island.show_volume(Volume(50, False))
    assert _drawn(island) == ["50%"]


def test_the_card_gets_the_list(carded):
    carded.watcher.current = lambda: None
    _receive(carded, 2)
    assert len(carded.card.notices) == 2
    carded.inbox.notices.pop()
    carded.refresh()
    assert len(carded.card.notices) == 1
    carded.card.notices = None
    carded.toggle_card()
    assert len(carded.card.notices) == 1


def test_the_card_acts_on_the_list_and_stays_open(carded):
    carded.card.is_open = True
    carded.press("dismiss:7")
    carded.press("clear")
    assert carded.inbox.log == [7, "clear"]
    assert carded.card.is_open
