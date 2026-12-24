"""What plays, from every MPRIS player on the session bus."""

import asyncio

import pytest
from dbus_fast import Message, MessageType, Variant
from src.widgets.island_player import Player, PlayerWatcher

DBUS = "org.freedesktop.DBus"
PLAYER = "org.mpris.MediaPlayer2.Player"
PREFIX = "org.mpris.MediaPlayer2."


def _props(status="Playing", title="Nightcall", artist=("Kavinsky",)):
    return {
        "PlaybackStatus": Variant("s", status),
        "Metadata": Variant(
            "a{sv}",
            {
                "xesam:title": Variant("s", title),
                "xesam:artist": Variant("as", list(artist)),
            },
        ),
    }


class FakeBus:
    """Answers what the watcher asks; ``players`` is {name: (owner, properties)}."""

    def __init__(self, players=None):
        self.players = players or {}
        self.handler = None
        self.calls = []
        self.disconnected = False
        # Runs once a player was asked, before its answer is read.
        self.before_reply = None
        # The answer to a question for the position; None refuses it.
        self.position = Variant("x", 102_000_000)

    def add_message_handler(self, handler):
        self.handler = handler

    def disconnect(self):
        self.disconnected = True

    async def call(self, message):
        self.calls.append(message)

        def reply(signature="", body=(), sender=DBUS, kind=MessageType.METHOD_RETURN):
            return Message(
                message_type=kind,
                reply_serial=1,
                sender=sender,
                signature=signature,
                body=list(body),
                error_name="x.Error" if kind is MessageType.ERROR else None,
            )

        if message.member == "ListNames":
            return reply("as", [["org.other", *self.players]])
        if message.member == "GetNameOwner":
            return reply("s", [self.players[message.body[0]][0]])
        if message.member == "Get":
            if self.position is None:
                return reply(kind=MessageType.ERROR)
            return reply("v", [self.position], sender=message.destination)
        if message.member == "GetAll":
            owner, properties = next(
                p for p in self.players.values() if p[0] == message.destination
            )
            if self.before_reply is not None:
                self.before_reply()
            if properties is None:
                return reply(kind=MessageType.ERROR)
            return reply("a{sv}", [properties], sender=owner)
        return reply()

    def signal(self, member, signature, body, *, sender, interface):
        self.handler(
            Message(
                message_type=MessageType.SIGNAL,
                path="/org/mpris/MediaPlayer2",
                interface=interface,
                member=member,
                sender=sender,
                signature=signature,
                body=body,
            )
        )

    def change(self, sender, changed, invalidated=()):
        self.signal(
            "PropertiesChanged",
            "sa{sv}as",
            [PLAYER, changed, list(invalidated)],
            sender=sender,
            interface="org.freedesktop.DBus.Properties",
        )

    def owner_changed(self, name, old, new):
        self.signal(
            "NameOwnerChanged", "sss", [name, old, new], sender=DBUS, interface=DBUS
        )


async def _started(bus):
    changes = []

    async def connect():
        return bus

    watcher = PlayerWatcher(lambda: changes.append(watcher.current()), connect)
    await watcher.start()
    return watcher, changes


async def _settle():
    for _ in range(5):
        await asyncio.sleep(0)


async def test_a_song_already_playing_is_found_at_start():
    # Every theme change reloads Qtile, and a player only signals changes.
    watcher, changes = await _started(FakeBus({PREFIX + "vlc": (":1.5", _props())}))

    assert watcher.current() == Player("Nightcall", "Kavinsky", True, "vlc")
    assert changes[-1] == watcher.current()


async def test_nothing_on_the_bus_is_no_player():
    watcher, _ = await _started(FakeBus())

    assert watcher.current() is None


async def test_the_playerctld_proxy_is_not_a_player():
    # It repeats another player's state under its own name.
    bus = FakeBus({PREFIX + "playerctld": (":1.4", _props())})
    watcher, _ = await _started(bus)

    assert watcher.current() is None


async def test_changes_are_merged_into_the_state():
    bus = FakeBus({PREFIX + "vlc": (":1.5", _props())})
    watcher, changes = await _started(bus)

    bus.change(":1.5", {"PlaybackStatus": Variant("s", "Paused")})

    assert watcher.current() == Player("Nightcall", "Kavinsky", False, "vlc")
    assert changes[-1] == watcher.current()


async def test_a_signal_from_something_else_changes_nothing():
    bus = FakeBus({PREFIX + "vlc": (":1.5", _props())})
    watcher, changes = await _started(bus)
    count = len(changes)

    bus.change(":1.99", _props(title="Other"))
    bus.change(":1.5", {"Volume": Variant("d", 0.5)})

    assert watcher.current().title == "Nightcall"
    assert len(changes) == count


async def test_invalidated_metadata_is_read_again():
    bus = FakeBus({PREFIX + "vlc": (":1.5", _props())})
    watcher, _ = await _started(bus)

    bus.players[PREFIX + "vlc"] = (":1.5", _props(title="Odd Look"))
    bus.change(":1.5", {}, invalidated=["Metadata"])
    await _settle()

    assert watcher.current().title == "Odd Look"


async def test_the_player_that_plays_wins_over_a_paused_one():
    bus = FakeBus(
        {
            PREFIX + "vlc": (":1.5", _props()),
            PREFIX + "brave.instance1": (":1.6", _props("Paused", "Video")),
        }
    )
    watcher, _ = await _started(bus)

    bus.change(":1.6", {"Metadata": _props(title="Video 2")["Metadata"]})
    assert watcher.current().title == "Nightcall"

    # Of two that play, the one that started last.
    bus.change(":1.6", {"PlaybackStatus": Variant("s", "Playing")})
    assert watcher.current().title == "Video 2"


async def test_players_come_and_go():
    bus = FakeBus()
    watcher, _ = await _started(bus)

    bus.players[PREFIX + "vlc"] = (":1.5", _props())
    bus.owner_changed(PREFIX + "vlc", "", ":1.5")
    await _settle()
    assert watcher.current().title == "Nightcall"

    bus.owner_changed("org.other", ":1.5", "")
    assert watcher.current() is not None
    bus.owner_changed(PREFIX + "vlc", ":1.5", "")
    assert watcher.current() is None


async def test_a_stopped_player_is_no_player():
    bus = FakeBus({PREFIX + "vlc": (":1.5", _props("Stopped"))})
    watcher, _ = await _started(bus)

    assert watcher.current() is None


@pytest.mark.parametrize(
    ("properties", "expected"),
    [
        (_props(artist=("A", "B")), Player("Nightcall", "A, B", True, "brave")),
        (_props(title="Two\nlines"), Player("Two lines", "Kavinsky", True, "brave")),
        # Without a title, the player's name says what makes the sound.
        (_props(title="", artist=()), Player("Brave", "", True, "brave")),
        (
            {"PlaybackStatus": Variant("s", "Playing")},
            Player("Brave", "", True, "brave"),
        ),
        # Some players send the artist as plain text.
        (
            {
                "PlaybackStatus": Variant("s", "Playing"),
                "Metadata": Variant(
                    "a{sv}",
                    {
                        "xesam:title": Variant("s", "T"),
                        "xesam:artist": Variant("s", "A"),
                    },
                ),
            },
            Player("T", "A", True, "brave"),
        ),
    ],
)
async def test_odd_metadata(properties, expected):
    bus = FakeBus({PREFIX + "brave.instance42": (":1.5", properties)})
    watcher, _ = await _started(bus)

    assert watcher.current() == expected


async def test_a_player_that_answers_with_an_error_is_left_out():
    bus = FakeBus(
        {PREFIX + "broken": (":1.4", None), PREFIX + "vlc": (":1.5", _props())}
    )
    watcher, _ = await _started(bus)

    assert watcher.current().title == "Nightcall"


async def test_a_player_that_was_not_ready_is_found_by_its_next_signal():
    bus = FakeBus({PREFIX + "slow": (":1.4", None)})
    watcher, _ = await _started(bus)
    assert watcher.current() is None

    bus.players[PREFIX + "slow"] = (":1.4", _props())
    bus.change(":1.4", {"PlaybackStatus": Variant("s", "Playing")})
    await _settle()

    assert watcher.current() == Player("Nightcall", "Kavinsky", True, "slow")


async def test_a_player_is_asked_until_it_gives_its_song():
    bus = FakeBus({PREFIX + "slow": (":1.4", None)})
    watcher, _ = await _started(bus)
    bus.change(":1.4", {"PlaybackStatus": Variant("s", "Playing")})
    await _settle()
    # Only the status is known: the second read failed too.
    assert watcher.current().title == "Slow"

    bus.players[PREFIX + "slow"] = (":1.4", _props())
    bus.change(":1.4", {"PlaybackStatus": Variant("s", "Playing")})
    await _settle()

    assert watcher.current() == Player("Nightcall", "Kavinsky", True, "slow")


async def test_a_burst_of_signals_asks_once_and_a_known_player_is_left_alone():
    bus = FakeBus({PREFIX + "slow": (":1.4", None)})
    watcher, _ = await _started(bus)
    bus.players[PREFIX + "slow"] = (":1.4", _props())
    bus.calls.clear()

    def reads():
        return len([m for m in bus.calls if m.member == "GetAll"])

    for _ in range(5):
        bus.change(":1.4", {"PlaybackStatus": Variant("s", "Playing")})
    await _settle()
    assert reads() == 1
    assert watcher.current().title == "Nightcall"

    bus.change(":1.4", {"PlaybackStatus": Variant("s", "Paused")})
    await _settle()
    assert reads() == 1


def _playing(bus, owner=":1.4"):
    bus.change(owner, {"PlaybackStatus": Variant("s", "Playing")})


async def test_a_signal_during_a_read_that_fails_asks_again():
    bus = FakeBus({PREFIX + "slow": (":1.4", None)})
    watcher, _ = await _started(bus)

    def ready():
        bus.before_reply = None
        bus.players[PREFIX + "slow"] = (":1.4", _props())
        _playing(bus)

    bus.before_reply = ready
    _playing(bus)
    await _settle()

    assert watcher.current() == Player("Nightcall", "Kavinsky", True, "slow")


async def test_a_player_that_keeps_changing_is_read_in_the_end():
    bus = FakeBus({PREFIX + "slow": (":1.4", None)})
    watcher, _ = await _started(bus)
    bus.players[PREFIX + "slow"] = (":1.4", _props())
    left = [1, 2, 3]

    def change():
        if left:
            left.pop()
            _playing(bus)

    bus.before_reply = change
    _playing(bus)
    await _settle()
    await _settle()

    assert watcher.current() == Player("Nightcall", "Kavinsky", True, "slow")


async def test_a_slow_player_does_not_hold_up_another():
    bus = FakeBus({PREFIX + "a": (":1.4", None), PREFIX + "b": (":1.5", None)})
    watcher, _ = await _started(bus)
    bus.players[PREFIX + "b"] = (":1.5", _props())
    _playing(bus, ":1.4")
    _playing(bus, ":1.5")
    await _settle()

    assert watcher.current() == Player("Nightcall", "Kavinsky", True, "b")


async def test_a_change_during_the_first_read_is_not_lost():
    bus = FakeBus({PREFIX + "vlc": (":1.5", _props())})

    def next_song():
        bus.before_reply = None
        bus.players[PREFIX + "vlc"] = (":1.5", _props(title="Odd Look"))
        bus.change(":1.5", {"Metadata": _props(title="Odd Look")["Metadata"]})

    bus.before_reply = next_song
    watcher, _ = await _started(bus)

    assert watcher.current().title == "Odd Look"


async def test_a_player_that_closes_while_it_is_read_does_not_stay():
    bus = FakeBus({PREFIX + "vlc": (":1.5", _props())})
    bus.before_reply = lambda: bus.owner_changed(PREFIX + "vlc", ":1.5", "")
    watcher, _ = await _started(bus)

    assert watcher.current() is None


async def test_a_player_with_two_names_stays_until_it_drops_both():
    # VLC takes a second name of its own, vlc.instance1234.
    bus = FakeBus(
        {
            PREFIX + "vlc": (":1.5", _props()),
            PREFIX + "vlc.instance1": (":1.5", _props()),
        }
    )
    watcher, _ = await _started(bus)

    bus.owner_changed(PREFIX + "vlc.instance1", ":1.5", "")
    assert watcher.current() is not None
    bus.owner_changed(PREFIX + "vlc", ":1.5", "")
    assert watcher.current() is None


async def test_a_command_goes_to_the_player_in_the_pill():
    bus = FakeBus(
        {
            PREFIX + "vlc": (":1.5", _props()),
            PREFIX + "other": (":1.6", _props(status="Paused")),
        }
    )
    watcher, _ = await _started(bus)

    watcher.control("Next")
    await _settle()

    sent = [m for m in bus.calls if m.member == "Next"]
    assert [(m.destination, m.interface) for m in sent] == [
        (":1.5", "org.mpris.MediaPlayer2.Player")
    ]


async def test_a_command_without_a_player_is_dropped():
    bus = FakeBus({})
    watcher, _ = await _started(bus)
    watcher.control("Next")
    await _settle()
    assert "Next" not in [m.member for m in bus.calls]


async def test_stop_leaves_the_bus():
    bus = FakeBus()
    watcher, _ = await _started(bus)

    watcher.stop()

    assert bus.disconnected


async def test_stop_while_connecting_leaves_no_connection():
    # Two quick reloads: the first bar goes before its connection is made.
    bus = FakeBus()
    ready = asyncio.Event()

    async def connect():
        await ready.wait()
        return bus

    watcher = PlayerWatcher(lambda: None, connect)
    task = asyncio.create_task(watcher.start())
    await _settle()
    watcher.stop()
    ready.set()
    await task

    assert bus.disconnected
    assert bus.calls == []


async def test_without_a_session_bus_there_is_no_music(caplog):
    async def connect():
        raise OSError("no bus")

    watcher = PlayerWatcher(lambda: None, connect)
    with caplog.at_level("WARNING", logger="libqtile"):
        await watcher.start()

    assert watcher.current() is None
    assert "no bus" in caplog.text


# --- length and position -----------------------------------------------------


async def _with(metadata, status="Playing"):
    properties = _props(status)
    properties["Metadata"].value.update(metadata)
    bus = FakeBus({PREFIX + "fake": (":1.5", properties)})
    watcher, _ = await _started(bus)
    return bus, watcher


async def _ask(watcher):
    answers = []
    watcher.ask_position(answers.append)
    for _ in range(5):
        await asyncio.sleep(0)
    return answers


@pytest.mark.parametrize(
    ("length", "seconds"),
    [
        (Variant("x", 258_000_000), 258),
        (Variant("t", 258_900_000), 258),
        # Some players send it as text or as a float.
        (Variant("s", "258000000"), 258),
        (Variant("d", 258e6), 258),
        (Variant("x", 0), 0),
        (Variant("x", -1), 0),
        # A live stream: the largest number there is.
        (Variant("x", 2**63 - 1), 0),
        (Variant("s", "soon"), 0),
        (Variant("d", float("nan")), 0),
    ],
)
async def test_the_length_is_in_seconds_and_0_when_unknown(length, seconds):
    _, watcher = await _with({"mpris:length": length})
    assert watcher.current().length == seconds


async def test_a_song_without_a_length_has_0():
    _, watcher = await _with({})
    assert watcher.current().length == 0


async def test_the_position_is_only_asked_for_on_request():
    bus, watcher = await _with({})
    assert "Get" not in [call.member for call in bus.calls]

    assert await _ask(watcher) == [102]
    asked = [call for call in bus.calls if call.member == "Get"]
    assert [(call.destination, call.body) for call in asked] == [
        (":1.5", [PLAYER, "Position"])
    ]


@pytest.mark.parametrize("answer", [None, Variant("s", "later")])
async def test_a_player_that_does_not_tell_the_position(answer):
    bus, watcher = await _with({})
    bus.position = answer
    assert await _ask(watcher) == [None]


async def test_without_a_player_there_is_no_position():
    watcher, _ = await _started(FakeBus())
    assert await _ask(watcher) == [None]


@pytest.mark.parametrize(
    ("url", "path"),
    [("file:///tmp/a.png", "/tmp/a.png"), ("https://example.com/a.png", "")],
)
async def test_the_cover_is_a_local_file_or_nothing(url, path):
    _, watcher = await _with({"mpris:artUrl": Variant("s", url)})
    assert watcher.current().cover == path
