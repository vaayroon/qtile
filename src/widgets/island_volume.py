"""Volume and mute changes of the default output, whoever makes them.

The volume keys, the tray and pavucontrol all change it through the sound
server, so the island listens there (libpulse, which PipeWire also speaks).
"""

import asyncio
import time
from collections.abc import Callable
from contextlib import aclosing
from typing import Any, NamedTuple

from libqtile.log_utils import logger

# Seconds between tries to reach the sound server, which may restart.
RETRY = 10
# A connection that lasted this many seconds worked: losing it is news again.
_STEADY = 60


class Volume(NamedTuple):
    percent: int
    muted: bool


def _connection() -> Any:
    # Here and not at the top: without the library or libpulse the bar must
    # still load.
    from pulsectl_asyncio import PulseAsync

    return PulseAsync("qtile-island")


async def _read(pulse: Any) -> tuple[str, Volume] | None:
    """The default output's name and volume, or None without one."""
    name = (await pulse.server_info()).default_sink_name
    for sink in await pulse.sink_list():
        if sink.name == name:
            percent = round(sink.volume.value_flat * 100)
            return name, Volume(percent, bool(sink.mute))
    return None


class VolumeWatcher:
    """Calls ``on_change`` when the default output's volume or mute changes.

    Not for the volume it finds when it connects, nor when another output
    becomes the default one.
    """

    def __init__(
        self,
        on_change: Callable[[Volume], None],
        connect: Callable[[], Any] = _connection,
        retry: float = RETRY,
    ) -> None:
        self._on_change = on_change
        self._connect = connect
        self._retry = retry
        self.task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self.task = asyncio.create_task(self._run())

    def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()

    async def _run(self) -> None:
        warned = False
        while True:
            tried = time.monotonic()
            try:
                async with self._connect() as pulse:
                    await self._follow(pulse)
            except (ImportError, OSError) as error:
                if not isinstance(error, ConnectionError):
                    logger.warning("island: no volume, run ./install.sh: %s", error)
                    return
                failure: Exception = error
            except Exception as error:
                failure = error
            else:
                failure = ConnectionError("the subscription ended")
            if time.monotonic() - tried > _STEADY:
                warned = False
            if not warned:
                logger.warning("island: lost the sound server, retrying: %r", failure)
                warned = True
            await asyncio.sleep(self._retry)

    async def _follow(self, pulse: Any) -> None:
        last = await _read(pulse)
        async with aclosing(pulse.subscribe_events("sink", "server")) as events:
            async for _event in events:
                now = await _read(pulse)
                if now is not None and last is not None:
                    same_output = now[0] == last[0]
                    if same_output and now[1] != last[1]:
                        self._on_change(now[1])
                last = now
