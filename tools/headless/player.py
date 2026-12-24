"""A fake MPRIS player for tools/headless-shot.sh: ``player.py TITLE ARTIST``.

Prints "ready" once it is on the bus. Next and Previous change the title, so a
screenshot shows that the command arrived. While it plays, the position moves
on from 1:42. HEADLESS_LENGTH is the song's length in seconds (0: none)
and HEADLESS_COVER its cover, a file or a URL.
"""

import asyncio
import os
import sys
import time
from pathlib import Path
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
        # Seconds played when it last started or stopped, and when that was.
        self.played = 102.0
        self.since = time.monotonic()

    @dbus_property(access=READ)
    def PlaybackStatus(self) -> DBusStr:
        return self.status

    @dbus_property(access=READ)
    def Metadata(self) -> Metadata:
        title = self.title if self.track == 1 else f"{self.title} {self.track}"
        metadata = {
            "mpris:trackid": Variant("o", f"/track/{abs(self.track)}"),
            "xesam:title": Variant("s", title),
            "xesam:artist": Variant("as", [self.artist]),
        }
        length = int(os.environ.get("HEADLESS_LENGTH", "258"))
        if length:
            metadata["mpris:length"] = Variant("x", length * 1_000_000)
        cover = os.environ.get("HEADLESS_COVER", "")
        if cover:
            url = Path(cover).as_uri() if cover.startswith("/") else cover
            metadata["mpris:artUrl"] = Variant("s", url)
        return metadata

    @dbus_property(access=READ)
    def Position(self) -> DBusInt64:
        return int(self._seconds() * 1_000_000)

    def _seconds(self) -> float:
        if self.status != "Playing":
            return self.played
        return self.played + time.monotonic() - self.since

    @dbus_property(access=READ)
    def CanControl(self) -> DBusBool:
        return True

    @dbus_method()
    def PlayPause(self) -> None:
        self.played = self._seconds()
        self.since = time.monotonic()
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
