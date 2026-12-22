"""What plays now, from every MPRIS player on the session bus.

Qtile's own ``Mpris2`` widget waits for a player to signal a change, so after
a config reload (which every theme change does) it stays empty until the next
song. This watcher asks each player for its state when it starts and when a
player appears, and follows the changes from there.
"""

import asyncio
import re
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from dbus_fast import Message, MessageType
from dbus_fast.aio import MessageBus
from libqtile.log_utils import logger

DBUS = "org.freedesktop.DBus"
PROPERTIES = "org.freedesktop.DBus.Properties"
PLAYER = "org.mpris.MediaPlayer2.Player"
PATH = "/org/mpris/MediaPlayer2"
PREFIX = "org.mpris.MediaPlayer2."
# Mirrors whichever player was used last, so it would count twice.
PROXY = PREFIX + "playerctld"
# A player that hangs must not hold back the others.
CALL_TIMEOUT = 5

_RULES = (
    f"type='signal',sender='{DBUS}',interface='{DBUS}',"
    f"member='NameOwnerChanged',arg0namespace='{PREFIX[:-1]}'",
    f"type='signal',interface='{PROPERTIES}',member='PropertiesChanged',"
    f"path='{PATH}',arg0='{PLAYER}'",
)


class Player(NamedTuple):
    title: str
    artist: str
    playing: bool


@dataclass
class _State:
    name: str
    properties: dict[str, Any] = field(default_factory=dict)
    # When it last started to play, as a count; the highest one wins.
    started: int = 0

    @property
    def status(self) -> str:
        return str(self.properties.get("PlaybackStatus", "Stopped"))


def _text(value: Any) -> str:
    """One line of text from a string or a list of them."""
    if isinstance(value, list):
        value = ", ".join(str(item) for item in value if item)
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _player(state: _State) -> Player:
    metadata = {
        key: getattr(value, "value", value)
        for key, value in (state.properties.get("Metadata") or {}).items()
    }
    # org.mpris.MediaPlayer2.brave.instance42 -> Brave
    app = state.name.removeprefix(PREFIX).split(".")[0].capitalize()
    return Player(
        _text(metadata.get("xesam:title")) or app,
        _text(metadata.get("xesam:artist")),
        state.status == "Playing",
    )


async def _session_bus() -> Any:
    return await MessageBus().connect()


class PlayerWatcher:
    """Follows the players; calls ``on_change`` when ``current`` may differ."""

    def __init__(
        self,
        on_change: Callable[[], None],
        connect: Callable[[], Awaitable[Any]] = _session_bus,
    ) -> None:
        self._on_change = on_change
        self._connect = connect
        self._bus: Any = None
        self._stopped = False
        # By the player's unique bus name, which is what signals carry.
        self._states: dict[str, _State] = {}
        self._count = 0
        self._tasks: set[asyncio.Task[None]] = set()

    def current(self) -> Player | None:
        """The player that started last, a playing one first."""
        states = [s for s in self._states.values() if s.status != "Stopped"]
        if not states:
            return None
        return _player(max(states, key=lambda s: (s.status == "Playing", s.started)))

    async def start(self) -> None:
        try:
            bus = await self._connect()
        except Exception as error:
            logger.warning("island: no session bus, so no music: %s", error)
            return
        if self._stopped:
            bus.disconnect()
            return
        self._bus = bus
        bus.add_message_handler(self._on_message)
        for rule in _RULES:
            await self._call(DBUS, "/org/freedesktop/DBus", DBUS, "AddMatch", rule)
        reply = await self._call(DBUS, "/org/freedesktop/DBus", DBUS, "ListNames")
        names = reply.body[0] if reply is not None else []
        await asyncio.gather(*(self._read(name) for name in names if _is_player(name)))

    def stop(self) -> None:
        self._stopped = True
        for task in self._tasks:
            task.cancel()
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = None

    async def _call(
        self, destination: str, path: str, interface: str, member: str, *args: str
    ) -> Message | None:
        """The reply, or None when the call failed."""
        if self._bus is None:
            return None
        message = Message(
            destination=destination,
            path=path,
            interface=interface,
            member=member,
            signature="s" * len(args),
            body=list(args),
        )
        try:
            reply = await asyncio.wait_for(self._bus.call(message), CALL_TIMEOUT)
        except Exception as error:
            logger.warning("island: %s to %s failed: %r", member, destination, error)
            return None
        if reply.message_type is not MessageType.METHOD_RETURN:
            logger.info("island: %s refused %s", destination, member)
            return None
        return reply  # type: ignore[no-any-return]

    async def _read(self, name: str) -> None:
        """Ask a player for its whole state."""
        reply = await self._call(name, PATH, PROPERTIES, "GetAll", PLAYER)
        if reply is None or self._stopped:
            return
        self._states.setdefault(reply.sender, _State(name))
        self._merge(reply.sender, reply.body[0])

    def _merge(self, owner: str, changed: dict[str, Any]) -> None:
        state = self._states[owner]
        known = {
            k: v for k, v in changed.items() if k in ("PlaybackStatus", "Metadata")
        }
        if not known:
            return
        before = state.status
        state.properties.update({k: getattr(v, "value", v) for k, v in known.items()})
        if state.status == "Playing" and before != "Playing":
            self._count += 1
            state.started = self._count
        self._on_change()

    def _on_message(self, message: Message) -> None:
        if message.message_type is not MessageType.SIGNAL:
            return
        if message.member == "NameOwnerChanged":
            name, old, new = message.body
            if not _is_player(name):
                return
            if old and self._states.pop(old, None) is not None:
                self._on_change()
            if new:
                self._spawn(self._read(name))
        elif message.member == "PropertiesChanged":
            state = self._states.get(message.sender)
            interface, changed, invalidated = message.body
            if state is None or interface != PLAYER:
                return
            self._merge(message.sender, changed)
            if "Metadata" in invalidated or "PlaybackStatus" in invalidated:
                self._spawn(self._read(state.name))

    def _spawn(self, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        # The loop only keeps a weak reference to a task.
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


def _is_player(name: str) -> bool:
    return name.startswith(PREFIX) and name != PROXY
