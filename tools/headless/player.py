"""A fake MPRIS player for tools/headless-shot.sh: ``player.py TITLE ARTIST``.

Prints "ready" once it is on the bus. Next and Previous change the title, so a
screenshot shows that the command arrived.
"""

import asyncio
import os
import sys
from typing import Annotated

from dbus_fast import Variant
from dbus_fast.aio import MessageBus
from dbus_fast.annotations import DBusBool, DBusInt64, DBusSignature, DBusStr
from dbus_fast.constants import PropertyAccess
from dbus_fast.service import ServiceInterface, dbus_method, dbus_property

READ = PropertyAccess.READ
PATH = "/org/mpris/MediaPlayer2"
Metadata = Annotated[dict[str, Variant], DBusSignature("a{sv}")]


class Root(ServiceInterface):
    def __init__(self) -> None:
        super().__init__("org.mpris.MediaPlayer2")

    @dbus_property(access=READ)
    def Identity(self) -> DBusStr:
        return "Fake player"


class Player(ServiceInterface):
    def __init__(self, title: str, artist: str) -> None:
        super().__init__("org.mpris.MediaPlayer2.Player")
        self.title = title
        self.artist = artist
        self.track = 1
        self.status = "Playing"

    @dbus_property(access=READ)
    def PlaybackStatus(self) -> DBusStr:
        return self.status

    @dbus_property(access=READ)
    def Metadata(self) -> Metadata:
        title = self.title if self.track == 1 else f"{self.title} {self.track}"
        return {
            "mpris:trackid": Variant("o", f"/track/{abs(self.track)}"),
            "mpris:length": Variant("x", 258_000_000),
            "xesam:title": Variant("s", title),
            "xesam:artist": Variant("as", [self.artist]),
        }

    @dbus_property(access=READ)
    def Position(self) -> DBusInt64:
        return 102_000_000

    @dbus_property(access=READ)
    def CanControl(self) -> DBusBool:
        return True

    @dbus_method()
    def PlayPause(self) -> None:
        self.status = "Paused" if self.status == "Playing" else "Playing"
        self.emit_properties_changed({"PlaybackStatus": self.status})

    @dbus_method()
    def Next(self) -> None:
        self._go(1)

    @dbus_method()
    def Previous(self) -> None:
        self._go(-1)

    def _go(self, step: int) -> None:
        self.track += step
        self.emit_properties_changed({"Metadata": self.Metadata})


async def main(title: str, artist: str) -> None:
    bus = await MessageBus().connect()
    bus.export(PATH, Root())
    bus.export(PATH, Player(title, artist))
    # The island finds the app's icon by this name.
    app = os.environ.get("HEADLESS_PLAYER", "fake")
    await bus.request_name(f"org.mpris.MediaPlayer2.{app}")
    print("ready", flush=True)
    await bus.wait_for_disconnect()


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:3]))
