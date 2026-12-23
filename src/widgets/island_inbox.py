"""Notifications that went away before anybody touched them.

The notification daemon (mako) stays in charge of showing them. The island
listens to the session bus as a monitor, which sees what apps send and why each
notification closed, and keeps the ones that expired. mako's own history does
not tell those from the ones the user dismissed.
"""

from collections.abc import Awaitable, Callable
from typing import Any, NamedTuple

from dbus_fast import Message, MessageType
from dbus_fast.aio import MessageBus
from libqtile.log_utils import logger

from .island_player import DBUS, one_line

NOTIFICATIONS = "org.freedesktop.Notifications"
_RULES = [
    f"type='method_call',interface='{NOTIFICATIONS}',member='Notify'",
    # The answer to Notify has the notification's id.
    f"type='method_return',sender='{NOTIFICATIONS}'",
    f"type='signal',interface='{NOTIFICATIONS}',member='NotificationClosed'",
    f"type='signal',sender='{DBUS}',member='NameOwnerChanged',arg0='{NOTIFICATIONS}'",
]
# NotificationClosed's reasons, by the freedesktop spec: 1 is "expired", 2 is
# "dismissed by the user" and 3 "closed by the app".
_EXPIRED = 1
_LOW = 0
_NOTIFY_SIGNATURE = "susssasa{sv}i"
# The oldest go when there are more, pending or waiting for an answer.
LIMIT = 50


class Notice(NamedTuple):
    """``key`` is ours: the daemon's ids start again when it restarts."""

    key: int
    app: str
    title: str


def _counts(hints: dict[str, Any]) -> bool:
    """Whether missing it matters; "transient" asks not to be kept."""
    values = {name: getattr(hint, "value", hint) for name, hint in hints.items()}
    return values.get("urgency") != _LOW and not values.get("transient")


async def _session_bus() -> Any:
    return await MessageBus().connect()


class Inbox:
    """The pending notifications; calls ``on_change`` when the list changes.

    ``state`` is a dictionary the caller keeps, so the list outlives the widget
    when the config is reloaded.
    """

    def __init__(
        self,
        state: dict[str, Any],
        on_change: Callable[[], None],
        connect: Callable[[], Awaitable[Any]] = _session_bus,
    ) -> None:
        self._on_change = on_change
        self._connect = connect
        self._bus: Any = None
        self._stopped = False
        # On the screen now: {daemon id: (app, title)}.
        self._showing: dict[int, tuple[str, str]] = state.setdefault("showing", {})
        # Oldest first: [key, daemon id or None, app, title].
        self._pending: list[list[Any]] = state.setdefault("pending", [])
        # Sent and not answered yet: {(sender, serial): (app, title)}.
        self._sent: dict[tuple[str | None, int], tuple[str, str]] = {}

    def pending(self) -> list[Notice]:
        """Newest first."""
        return [
            Notice(key, app, title) for key, _id, app, title in reversed(self._pending)
        ]

    def dismiss(self, key: int) -> None:
        self._keep(lambda entry: entry[0] != key)

    def clear(self) -> None:
        self._keep(lambda _entry: False)

    async def start(self) -> None:
        try:
            bus = await self._connect()
        except Exception as error:
            logger.warning("island: no session bus, so no notifications: %s", error)
            return
        if self._stopped:
            bus.disconnect()
            return
        self._bus = bus
        # Before the call: the bus may send what it hears right after it.
        bus.add_message_handler(self._on_message)
        try:
            reply = await bus.call(
                Message(
                    destination=DBUS,
                    path="/org/freedesktop/DBus",
                    interface=f"{DBUS}.Monitoring",
                    member="BecomeMonitor",
                    signature="asu",
                    body=[_RULES, 0],
                )
            )
            refused = reply.message_type is not MessageType.METHOD_RETURN
            problem = reply.error_name if refused else None
        except Exception as error:
            problem = repr(error)
        if problem and not self._stopped:
            logger.warning("island: cannot listen to notifications: %s", problem)
            self.stop()

    def stop(self) -> None:
        self._stopped = True
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = None

    # --- what the bus says ------------------------------------------------

    def _on_message(self, message: Message) -> bool:
        """True for calls: they are for the daemon, and a monitor that answers
        one is thrown off the bus."""
        if message.message_type is MessageType.METHOD_CALL:
            try:
                self._on_notify(message)
            except Exception:
                # Let out, dbus-fast would answer the call with it.
                logger.exception("island: cannot take a notification")
            return True
        if message.message_type is MessageType.METHOD_RETURN:
            sent = self._sent.pop((message.destination, message.reply_serial), None)
            if sent is not None:
                self._showing[message.body[0]] = sent
        elif message.member == "NotificationClosed":
            self._on_closed(*message.body)
        elif message.member == "NameOwnerChanged":
            # Another daemon: its ids have nothing to do with the old ones.
            if message.body[0] == NOTIFICATIONS:
                self._showing.clear()
                self._sent.clear()
                for entry in self._pending:
                    entry[1] = None
        return False

    def _on_notify(self, message: Message) -> None:
        if message.member != "Notify" or message.signature != _NOTIFY_SIGNATURE:
            return
        app, replaces, _icon, title, _body, _actions, hints, _timeout = message.body
        if replaces:
            self._showing.pop(replaces, None)
            self._keep(lambda entry: entry[1] != replaces)
        if _counts(hints):
            app = one_line(app) or "Unknown app"
            self._sent[message.sender, message.serial] = (app, one_line(title) or app)
            if len(self._sent) > LIMIT:
                # Never answered: no daemon, or no reply asked for.
                del self._sent[next(iter(self._sent))]

    def _on_closed(self, number: int, reason: int) -> None:
        notice = self._showing.pop(number, None)
        if notice is None or reason != _EXPIRED:
            return
        key = self._pending[-1][0] + 1 if self._pending else 0
        self._pending.append([key, number, *notice])
        del self._pending[:-LIMIT]
        self._on_change()

    def _keep(self, wanted: Callable[[list[Any]], bool]) -> None:
        kept = [entry for entry in self._pending if wanted(entry)]
        if len(kept) != len(self._pending):
            # In place: the caller holds this list.
            self._pending[:] = kept
            self._on_change()
