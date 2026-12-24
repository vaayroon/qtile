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

from .cover import local_path

DBUS = "org.freedesktop.DBus"
PROPERTIES = "org.freedesktop.DBus.Properties"
PLAYER = "org.mpris.MediaPlayer2.Player"
PATH = "/org/mpris/MediaPlayer2"
PREFIX = "org.mpris.MediaPlayer2."
# Mirrors whichever player was used last, so it would count twice.
PROXY = PREFIX + "playerctld"
# A player that hangs must not hold back the others.
CALL_TIMEOUT = 5
# Longer than this is not a song: live streams send the largest number.
_LONGEST = 100 * 3600
# Tries to read a player that keeps changing meanwhile.
_READS = 3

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
    # Its name on the bus: "brave" for org.mpris.MediaPlayer2.brave.instance42.
    app: str = ""
    # In seconds; 0 when the player does not tell.
    length: int = 0
    # The path of its cover; empty without one on this computer.
    cover: str = ""


@dataclass
class _State:
    name: str
    properties: dict[str, Any] = field(default_factory=dict)
    # When it last started to play, as a count; the highest one wins.
    started: int = 0
    # Signals merged so far: a reply asked for before one is out of date.
    changes: int = 0
    # Whether the player ever gave its whole state.
    complete: bool = False

    @property
    def status(self) -> str:
        return str(self.properties.get("PlaybackStatus", "Stopped"))


def one_line(value: Any) -> str:
    """One line of text from a string or a list of them."""
    if isinstance(value, list):
        value = ", ".join(str(item) for item in value if item)
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _seconds(value: Any) -> int | None:
    """Seconds from MPRIS microseconds, or None when it is not a number."""
    try:
        return int(float(value) / 1_000_000)
    except TypeError, ValueError, OverflowError:
        return None


def _length(value: Any) -> int:
    seconds = _seconds(value) or 0
    return seconds if 0 < seconds <= _LONGEST else 0


def _player(state: _State) -> Player:
    metadata = {
        key: getattr(value, "value", value)
        for key, value in (state.properties.get("Metadata") or {}).items()
    }
    app = state.name.removeprefix(PREFIX).split(".")[0]
    return Player(
        one_line(metadata.get("xesam:title")) or app.capitalize(),
        one_line(metadata.get("xesam:artist")),
        state.status == "Playing",
        app,
        _length(metadata.get("mpris:length")),
        local_path(metadata.get("mpris:artUrl")),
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
        # The unique bus name behind each player's name. Signals carry the
        # unique one, and a player may own several names (VLC does).
        self._owners: dict[str, str] = {}
        # By unique bus name.
        self._states: dict[str, _State] = {}
        # Players ``_read_missing`` is reading now, and whether one sent another
        # signal meanwhile.
        self._asking: dict[str, bool] = {}
        self._count = 0
        self._tasks: set[asyncio.Task[None]] = set()

    def current(self) -> Player | None:
        """The player that started last, a playing one first."""
        state = self._current_state()
        return _player(state) if state is not None else None

    def _current_state(self) -> _State | None:
        states = [s for s in self._states.values() if s.status != "Stopped"]
        return max(
            states, key=lambda s: (s.status == "Playing", s.started), default=None
        )

    def _current_owner(self) -> str | None:
        state = self._current_state()
        return next((o for o, known in self._states.items() if known is state), None)

    def control(self, member: str) -> None:
        """Send PlayPause, Next or Previous to the player ``current`` names."""
        owner = self._current_owner()
        if owner is not None:
            self._spawn(self._command(owner, member))

    def ask_position(self, answer: Callable[[int | None], None]) -> None:
        """Give ``answer`` the seconds played of ``current``, or None.

        Players never announce it, so somebody has to ask.
        """
        self._spawn(self._position(self._current_owner(), answer))

    async def _position(
        self, owner: str | None, answer: Callable[[int | None], None]
    ) -> None:
        reply = None
        if owner is not None:
            reply = await self._call(owner, PATH, PROPERTIES, "Get", PLAYER, "Position")
        value = reply.body[0] if reply is not None else None
        answer(_seconds(getattr(value, "value", value)))

    async def _command(self, owner: str, member: str) -> None:
        await self._call(owner, PATH, PLAYER, member)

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
        await asyncio.gather(*(self._find(name) for name in names if _is_player(name)))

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

    async def _find(self, name: str) -> None:
        """Follow a player that was there before the watcher."""
        reply = await self._call(
            DBUS, "/org/freedesktop/DBus", DBUS, "GetNameOwner", name
        )
        if reply is not None:
            self._owners[name] = reply.body[0]
            await self._read(reply.body[0])

    async def _read(self, owner: str) -> None:
        """Ask a player for its whole state.

        One that fails to answer is asked again at its next signal.
        """
        for _ in range(_READS):
            changes = self._changes(owner)
            reply = await self._call(owner, PATH, PROPERTIES, "GetAll", PLAYER)
            if reply is None or owner not in self._owners.values():
                return
            if changes == self._changes(owner):
                self._merge(owner, reply.body[0])
                if owner in self._states:
                    self._states[owner].complete = True
                return
            # A signal arrived meanwhile, so this answer may be older than it.

    def _read_missing(self, owner: str) -> None:
        """Read a player not fully known yet, once for a burst of signals."""
        if owner in self._asking:
            self._asking[owner] = True
            return
        self._asking[owner] = True

        async def ask() -> None:
            try:
                # Again only for a signal that came during a read that failed.
                while self._asking[owner] and not self._is_complete(owner):
                    self._asking[owner] = False
                    await self._read(owner)
            finally:
                del self._asking[owner]

        self._spawn(ask())

    def _is_complete(self, owner: str) -> bool:
        state = self._states.get(owner)
        return state is not None and state.complete

    def _changes(self, owner: str) -> int:
        state = self._states.get(owner)
        return state.changes if state is not None else 0

    def _merge(self, owner: str, changed: dict[str, Any]) -> None:
        known = {
            k: v for k, v in changed.items() if k in ("PlaybackStatus", "Metadata")
        }
        if not known:
            return
        state = self._states.get(owner)
        if state is None:
            name = next(name for name, own in self._owners.items() if own == owner)
            state = self._states[owner] = _State(name)
        before = state.status
        state.changes += 1
        state.properties.update({k: getattr(v, "value", v) for k, v in known.items()})
        if state.status == "Playing" and before != "Playing":
            self._count += 1
            state.started = self._count
        self._on_change()

    def _on_message(self, message: Message) -> None:
        if message.message_type is not MessageType.SIGNAL:
            return
        if message.member == "NameOwnerChanged":
            name, _old, new = message.body
            if _is_player(name):
                self._name_moved(name, new)
        elif message.member == "PropertiesChanged":
            interface, changed, invalidated = message.body
            owner = message.sender
            if interface != PLAYER or owner not in self._owners.values():
                return
            self._merge(owner, changed)
            if {"Metadata", "PlaybackStatus"} & set(invalidated):
                self._spawn(self._read(owner))
            elif not self._is_complete(owner):
                self._read_missing(owner)

    def _name_moved(self, name: str, new: str) -> None:
        old = self._owners.pop(name, None)
        if new:
            self._owners[name] = new
            self._spawn(self._read(new))
        if old is None or old in self._owners.values():
            return
        if self._states.pop(old, None) is not None:
            self._on_change()

    def _spawn(self, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        # The loop only keeps a weak reference to a task.
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


def _is_player(name: str) -> bool:
    return name.startswith(PREFIX) and name != PROXY
