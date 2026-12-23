"""Notifications that expired untouched, heard from the session bus."""

import asyncio

import pytest
from dbus_fast import Message, MessageType, Variant
from src.widgets.island_inbox import LIMIT, Inbox

NOTIFICATIONS = "org.freedesktop.Notifications"
EXPIRED, DISMISSED, WITHDRAWN = 1, 2, 3


class FakeBus:
    def __init__(self, refuse=False):
        self.refuse = refuse
        self.handler = None
        self.calls = []
        self.disconnected = False
        self.serial = 0
        self.next_id = 0

    def add_message_handler(self, handler):
        self.handler = handler

    def disconnect(self):
        self.disconnected = True

    async def call(self, message):
        self.calls.append(message)
        if self.refuse:
            return Message(
                message_type=MessageType.ERROR,
                error_name="org.freedesktop.DBus.Error.AccessDenied",
                reply_serial=1,
            )
        return Message(message_type=MessageType.METHOD_RETURN, reply_serial=1)

    def notify(self, title, app="Mail", replaces=0, **hints):
        """An app sends a notification and the daemon answers with its id."""
        self.serial += 1
        handled = self.handler(
            Message(
                destination=NOTIFICATIONS,
                path="/org/freedesktop/Notifications",
                interface=NOTIFICATIONS,
                member="Notify",
                sender=":1.7",
                serial=self.serial,
                signature="susssasa{sv}i",
                body=[app, replaces, "", title, "secret body", [], hints, -1],
            )
        )
        # Unhandled, dbus-fast would answer the call and the bus would drop us.
        assert handled is True
        self.next_id += 1
        self.handler(
            Message(
                message_type=MessageType.METHOD_RETURN,
                destination=":1.7",
                reply_serial=self.serial,
                signature="u",
                body=[self.next_id],
            )
        )
        return self.next_id

    def _signal(self, interface, member, signature, body):
        self.handler(
            Message(
                message_type=MessageType.SIGNAL,
                path="/x",
                interface=interface,
                member=member,
                signature=signature,
                body=body,
            )
        )

    def close(self, number, reason=EXPIRED):
        self._signal(NOTIFICATIONS, "NotificationClosed", "uu", [number, reason])

    def restart_daemon(self):
        body = [NOTIFICATIONS, ":1.6", ":1.9"]
        self._signal("org.freedesktop.DBus", "NameOwnerChanged", "sss", body)
        self.next_id = 0


async def _inbox(bus, state=None):
    changes = []

    async def connect():
        return bus

    inbox = Inbox({} if state is None else state, lambda: changes.append(1), connect)
    await inbox.start()
    return inbox, changes


def _titles(inbox):
    return [notice.title for notice in inbox.pending()]


async def test_one_that_expires_is_pending_and_the_newest_comes_first():
    bus = FakeBus()
    inbox, changes = await _inbox(bus)

    first, second = bus.notify("One"), bus.notify("Two", app="Chat")
    assert inbox.pending() == [] and changes == []
    bus.close(first)
    bus.close(second)

    assert [(n.app, n.title) for n in inbox.pending()] == [
        ("Chat", "Two"),
        ("Mail", "One"),
    ]
    assert len(changes) == 2


@pytest.mark.parametrize("reason", [DISMISSED, WITHDRAWN])
async def test_one_the_user_or_the_app_closed_is_not_pending(reason):
    bus = FakeBus()
    inbox, changes = await _inbox(bus)
    bus.close(bus.notify("Seen"), reason)
    assert inbox.pending() == [] and changes == []


@pytest.mark.parametrize(
    "hints", [{"urgency": Variant("y", 0)}, {"transient": Variant("b", True)}]
)
async def test_low_and_transient_ones_do_not_count(hints):
    bus = FakeBus()
    inbox, _ = await _inbox(bus)
    bus.close(bus.notify("Volume", **hints))
    assert inbox.pending() == []


async def test_the_body_is_not_kept():
    bus = FakeBus()
    state = {}
    inbox, _ = await _inbox(bus, state)
    bus.close(bus.notify("One"))
    bus.notify("Two")
    assert "secret" not in repr(state) + repr(inbox.pending())


async def test_an_update_takes_the_place_of_what_it_replaces():
    # mako gives a new id to an update of one that already expired.
    bus = FakeBus()
    inbox, _ = await _inbox(bus)
    old = bus.notify("1 message")
    bus.close(old)
    new = bus.notify("2 messages", replaces=old)
    assert inbox.pending() == []
    bus.close(new)
    assert _titles(inbox) == ["2 messages"]


async def test_ids_start_again_with_a_new_daemon():
    bus = FakeBus()
    inbox, _ = await _inbox(bus)
    bus.close(bus.notify("Old"))
    bus.restart_daemon()
    number = bus.notify("New", replaces=1)
    bus.close(number)
    assert _titles(inbox) == ["New", "Old"]


def _call(signature, body):
    return Message(
        destination=NOTIFICATIONS,
        path="/org/freedesktop/Notifications",
        interface=NOTIFICATIONS,
        member="Notify",
        sender=":1.8",
        serial=99,
        signature=signature,
        body=body,
    )


async def test_a_malformed_call_does_not_end_the_listening():
    # An exception here would make dbus-fast answer, and the bus drop us.
    bus = FakeBus()
    inbox, _ = await _inbox(bus)
    assert bus.handler(_call("s", ["only one"])) is True
    bus.close(bus.notify("Fine"))
    assert _titles(inbox) == ["Fine"]


async def test_a_failed_redraw_does_not_end_the_listening(caplog):
    def broken():
        raise RuntimeError("cannot draw")

    bus = FakeBus()
    state = {"pending": [[0, 7, "Mail", "Old"]]}

    async def connect():
        return bus

    inbox = Inbox(state, broken, connect)
    await inbox.start()
    # Replacing a pending one redraws the pill.
    with caplog.at_level("ERROR", logger="libqtile"):
        bus.notify("New", replaces=7)
    assert "cannot draw" in caplog.text


async def test_calls_nobody_answers_are_forgotten():
    # No daemon, or a sender that asked for no reply.
    bus = FakeBus()
    inbox, _ = await _inbox(bus)
    for serial in range(LIMIT + 5):
        message = _call("susssasa{sv}i", ["App", 0, "", "Lost", "", [], {}, -1])
        message.serial = serial + 1000
        assert bus.handler(message) is True
    assert len(inbox._sent) == LIMIT


async def test_the_call_that_starts_the_daemon_is_followed():
    # The bus starts it on demand: call, new owner, and only then the answer.
    bus = FakeBus()
    inbox, _ = await _inbox(bus)
    message = _call("susssasa{sv}i", ["Mail", 0, "", "First", "", [], {}, -1])
    bus.handler(message)
    bus.restart_daemon()
    answer = Message(
        message_type=MessageType.METHOD_RETURN,
        destination=message.sender,
        reply_serial=message.serial,
        signature="u",
        body=[1],
    )
    bus.handler(answer)
    bus.close(1)
    assert _titles(inbox) == ["First"]


async def test_dismiss_one_and_clear_all():
    bus = FakeBus()
    inbox, changes = await _inbox(bus)
    for title in ("One", "Two", "Three"):
        bus.close(bus.notify(title))
    changes.clear()

    inbox.dismiss(inbox.pending()[1].key)
    assert _titles(inbox) == ["Three", "One"]
    inbox.clear()
    assert inbox.pending() == []
    assert len(changes) == 2


async def test_the_list_survives_a_reload_of_the_config():
    # A theme change reloads Qtile: the widget is new, the state is not.
    state = {}
    bus = FakeBus()
    before, _ = await _inbox(bus, state)
    bus.close(bus.notify("Expired before"))
    showing = bus.notify("Showing meanwhile")
    before.stop()
    assert bus.disconnected

    bus = FakeBus()
    after, _ = await _inbox(bus, state)
    bus.close(showing)
    assert _titles(after) == ["Showing meanwhile", "Expired before"]
    keys = [notice.key for notice in after.pending()]
    assert len(set(keys)) == 2


async def test_only_the_last_ones_are_kept():
    bus = FakeBus()
    inbox, _ = await _inbox(bus)
    for number in range(LIMIT + 5):
        bus.close(bus.notify(str(number)))
    assert len(inbox.pending()) == LIMIT
    assert _titles(inbox)[0] == str(LIMIT + 4)


async def test_a_title_is_one_line_and_never_empty():
    bus = FakeBus()
    inbox, _ = await _inbox(bus)
    bus.close(bus.notify("two\nlines"))
    bus.close(bus.notify(" ", app="Mail"))
    assert _titles(inbox) == ["Mail", "two lines"]


async def test_a_bus_that_refuses_only_costs_the_bell(caplog):
    bus = FakeBus(refuse=True)
    with caplog.at_level("WARNING", logger="libqtile"):
        inbox, _ = await _inbox(bus)
    assert inbox.pending() == []
    assert bus.disconnected
    assert "notifications" in caplog.text


async def test_no_session_bus_is_not_an_error(caplog):
    async def connect():
        raise ConnectionError("no bus")

    with caplog.at_level("WARNING", logger="libqtile"):
        inbox = Inbox({}, lambda: None, connect)
        await inbox.start()
    assert "notifications" in caplog.text
    inbox.stop()


async def test_stopped_while_connecting_it_lets_go_of_the_bus():
    bus = FakeBus()
    ready = asyncio.Event()

    async def connect():
        await ready.wait()
        return bus

    inbox = Inbox({}, lambda: None, connect)
    start = asyncio.create_task(inbox.start())
    await asyncio.sleep(0)
    inbox.stop()
    ready.set()
    await start
    assert bus.disconnected
