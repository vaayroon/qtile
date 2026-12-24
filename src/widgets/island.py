"""The island: a pill in the middle of the primary monitor's bar.

It has the icon of the app that plays, from any MPRIS player, names each new
song for three seconds, and shrinks to a dot when nothing plays. A bell counts
the notifications that expired untouched. A volume change or a new theme takes
its place for two seconds. A click opens a card with the controls, the theme
buttons and those notifications. It lives in the bar, so it follows
``QTILE_PRIMARY_MONITOR`` and takes the colours of the theme like every other
widget.
"""

from collections.abc import Callable
from typing import Any, NamedTuple

from libqtile import bar
from libqtile.command.base import expose_command
from libqtile.log_utils import logger
from libqtile.utils import rgb
from libqtile.widget import base

from .app_icon import app_icon
from .cover import load_cover
from .island_card import COVER, Card, Look, same_song
from .island_inbox import Inbox, Notice
from .island_player import Player, PlayerWatcher
from .island_volume import Volume, VolumeWatcher
from .shapes import rounded_rect
from .symbolic_icon import load_svg, paint_icon

# Heights of the three bars that mark a playing song.
_WAVE = (7, 12, 9)
_WAVE_BAR = 3
_WAVE_GAP = 2
_WAVE_WIDTH = len(_WAVE) * (_WAVE_BAR + _WAVE_GAP) - _WAVE_GAP
_DOT = 6
# What the title keeps when neither text fits.
_TITLE_SHARE = 0.6
_ICON = 16
# App icons have a margin of their own.
_APP_ICON = 18
_TRACK = (110, 5)
_LEVEL_TEXTS = ("100%", "Muted")


class Peek(NamedTuple):
    """Something that takes the pill for a moment."""

    icon: str
    text: str
    # How full the track is, from 0 to 1; None draws no track.
    level: float | None = None


class Part(NamedTuple):
    """A piece of the pill: its width and what paints it at an x."""

    width: int
    paint: Callable[[float], None]


def volume_icon(volume: Volume) -> str:
    if volume.muted or volume.percent <= 0:
        return "audio-volume-muted"
    if volume.percent < 34:
        return "audio-volume-low"
    return "audio-volume-medium" if volume.percent < 67 else "audio-volume-high"


def share_width(title: int, artist: int, room: int) -> tuple[int, int]:
    """Widths for both texts in ``room``; a short one leaves its rest."""
    if title + artist <= room:
        return title, artist
    title_part = round(room * _TITLE_SHARE)
    if title <= title_part:
        return title, room - title
    if artist <= room - title_part:
        return room - artist, artist
    return title_part, room - title_part


class Island(base._Widget):
    """What plays, or a volume change, in a pill."""

    defaults = [
        ("surface", "#23272f", "Pill colour."),
        ("line", "#373a3f", "Pill outline."),
        ("text", "#ffffff", "Title colour."),
        ("detail", "#a0a0a0", "Artist colour."),
        ("accent", "#4c7bd9", "Colour of the dot and the wave."),
        ("font", "Inter Medium", "Artist font."),
        ("title_font", "Inter Semibold", "Title font."),
        ("fontsize", 13, "Font size."),
        ("pill_height", 24, "Height of the pill."),
        ("idle_width", 56, "Width of the pill without music."),
        ("max_width", 340, "Width of the pill at most."),
        ("inset", 12, "Space inside each end of the pill."),
        ("gap", 8, "Space between the parts of the pill."),
        ("margin", 12, "Space on each side of the pill."),
        ("theme", "", "The theme's name, shown when it changes."),
        ("mode", "", "Its mode, dark or light."),
        ("modes", (), "The modes it has; with one there is no mode button."),
        ("themes", list, "Gives the themes to choose from, as ThemeChoice."),
        ("set_theme", [], "Command that switches to the theme named after it."),
        ("toggle_mode", [], "Command that switches between light and dark."),
        ("icon_theme", None, "Icon theme for the icon of the app that plays."),
        ("song_time", 3, "Seconds the name of a new song stays."),
        ("peek_time", 2, "Seconds a volume change stays."),
    ]

    def __init__(self, **config: Any) -> None:
        base._Widget.__init__(self, bar.CALCULATED, **config)
        self.add_defaults(Island.defaults)
        self.watcher = PlayerWatcher(self.refresh)
        self.volume = VolumeWatcher(self.show_volume)
        self.card: Card | None = None
        self.inbox: Inbox | None = None
        self.player: Player | None = None
        self.peek: Peek | None = None
        self._peek_timer: Any = None
        # The song named last: its title and artist.
        self.song: dict[str, str] = {}
        self._song_timer: Any = None
        # The song the open card shows, and a count that dates each question
        # for its position: an answer to an older one is dropped.
        self._followed: Player | None = None
        self._question = 0
        self._cover_read = 0
        self._position_timer: Any = None
        # Built when first measured or drawn, and again after each change.
        self._parts: list[Part] | None = None
        self._parts_drawer: Any = None
        self._texts: list[Any] = []

        self.add_callbacks({"Button1": self.toggle_card})

    def _configure(self, qtile: Any, bar: Any) -> None:
        base._Widget._configure(self, qtile, bar)
        if self.card is None:
            look = Look(
                self.surface,
                self.line,
                self.text,
                self.detail,
                self.font,
                self.title_font,
                self.accent,
                self.icon_theme,
            )
            self.card = Card(
                qtile, look, self.press, self.mode, self.modes, self.themes
            )
            # The state is on the Qtile object, the only thing a reload keeps.
            if not hasattr(qtile, "island_inbox"):
                qtile.island_inbox = {}
            if not hasattr(qtile, "island_song"):
                qtile.island_song = {}
            self.song = qtile.island_song
            self.inbox = Inbox(qtile.island_inbox, self.refresh_notices)
        else:
            # The monitor changed under it.
            self.card.close()

    async def _config_async(self) -> None:
        self.announce_theme()
        self.volume.start()
        if self.inbox is not None:
            await self.inbox.start()
        await self.watcher.start()

    def finalize(self) -> None:
        self.watcher.stop()
        self.volume.stop()
        if self.inbox is not None:
            self.inbox.stop()
        if self.card is not None:
            self.card.kill()
        self._drop_parts()
        base._Widget.finalize(self)

    def refresh(self) -> None:
        """Take the current song; redraw the bar when the pill changes."""
        player = self.watcher.current()
        if self.card is not None:
            self.card.update(player, self._notices())
            if self.card.is_open and player != self._followed:
                self._show_cover(player, self._followed)
                self._follow(player)
        if player is not None and not player.playing:
            player = None
        if player != self.player:
            self.player = player
            if player is not None and self._is_new(player):
                self._name_song()
            self._changed()

    def _is_new(self, player: Player) -> bool:
        """Whether this song was not named yet; from now on it was."""
        same = player.title == self.song.get("title")
        before = self.song.get("artist", "") if same else ""
        # Browsers send the title first, and the artist a moment later.
        self.song.update(title=player.title, artist=player.artist or before)
        return not same or bool(before) and self.song["artist"] != before

    def _name_song(self) -> None:
        if self._song_timer is not None:
            self._song_timer.cancel()
        self._song_timer = self.timeout_add(self.song_time, self._end_song)

    def _end_song(self) -> None:
        self._song_timer = None
        self._changed()

    def _notices(self) -> list[Notice]:
        return self.inbox.pending() if self.inbox is not None else []

    def refresh_notices(self) -> None:
        """Take the pending notifications to the pill and to an open card."""
        if self.card is not None:
            self.card.update(self.watcher.current(), self._notices())
        self._changed()

    @expose_command()
    def toggle_card(self) -> None:
        """Open the card under the pill, or close it."""
        if self.card is None:
            return
        if self.card.is_open:
            self.card.close()
            return
        player = self.watcher.current()
        window = self.bar.window
        self.card.open(
            self.bar.screen,
            window.x + self.offsetx + self.length / 2,
            window.y + window.height,
            player,
            self._notices(),
        )
        self._show_cover(player, None)
        self._follow(player)

    def _show_cover(self, player: Player | None, before: Player | None) -> None:
        """Read the cover of a song the card did not have before."""
        # Some players write each cover to the same file, so the path is not enough.
        if (
            player is not None
            and before is not None
            and same_song(before, player)
            and before.cover == player.cover
        ):
            return
        # A song can correct its cover while the first one is still being read.
        self._cover_read += 1
        read = self._cover_read
        if player is None or not player.cover:
            return

        def done(future: Any) -> None:
            if future.cancelled() or read != self._cover_read:
                return
            if self.card is not None:
                self.card.set_cover(player, future.result())

        # Decoded in a thread, so a large one does not stop the desktop.
        future = self.qtile.run_in_executor(load_cover, player.cover, COVER)
        future.add_done_callback(done)

    def _follow(self, player: Player | None, *, told: bool = False) -> None:
        """Keep the position of the song on the card, while it is open.

        Players never announce the position. It is asked for once, and again
        each second while the song plays. ``told`` is whether the player has
        answered before, so one failure does not stop the bar.
        """
        self._followed = player
        self._question += 1
        if self._position_timer is not None:
            self._position_timer.cancel()
            self._position_timer = None
        if player is None or not player.length:
            return
        question = self._question

        def answer(seconds: int | None) -> None:
            card = self.card
            if question != self._question or card is None or not card.is_open:
                return
            # One that never told would not a second later either.
            if seconds is None and not told:
                return
            if seconds is not None:
                card.set_position(seconds)
            if player.playing:
                self._position_timer = self.timeout_add(1, again)

        def again() -> None:
            self._position_timer = None
            if self.card is not None and self.card.is_open:
                self._follow(player, told=True)

        self.watcher.ask_position(answer)

    def press(self, name: str) -> None:
        """A button of the card."""
        if self.inbox is not None and name == "clear":
            self.inbox.clear()
            return
        if self.inbox is not None and name.startswith("dismiss:"):
            self.inbox.dismiss(int(name.removeprefix("dismiss:")))
            return
        if name.startswith("theme:"):
            command = [*self.set_theme, name.removeprefix("theme:")]
        elif name == "mode":
            command = self.toggle_mode
        else:
            self.watcher.control(name)
            return
        # The switch reloads Qtile, so the card would go anyway; closed now, a
        # second click cannot start another one.
        if self.card is not None:
            self.card.close()
        self.qtile.spawn(command)

    def announce_theme(self) -> None:
        """Name the theme when it is not the one from before the reload."""
        now = f"{self.theme} · {self.mode.capitalize()}"
        # On the Qtile object, the only thing a reload keeps.
        before = getattr(self.qtile, "island_theme", now)
        self.qtile.island_theme = now
        if self.theme and before != now:
            self.show(Peek("preferences-color", now))

    def show_volume(self, volume: Volume) -> None:
        text = "Muted" if volume.muted else f"{volume.percent}%"
        level = 0.0 if volume.muted else min(volume.percent / 100, 1.0)
        self.show(Peek(volume_icon(volume), text, level))

    def show(self, peek: Peek) -> None:
        """Give the pill to ``peek`` for ``peek_time`` seconds."""
        if self._peek_timer is not None:
            self._peek_timer.cancel()
        self._peek_timer = self.timeout_add(self.peek_time, self._end_peek)
        self.peek = peek
        self._changed()

    def _end_peek(self) -> None:
        self._peek_timer = None
        self.peek = None
        self._changed()

    def _changed(self) -> None:
        self._drop_parts()
        # The whole bar: the pill's width moves its neighbours.
        self.bar.draw()

    def _drop_parts(self) -> None:
        for text in self._texts:
            text.finalize()
        self._texts = []
        self._parts = None

    # --- what the pill holds ----------------------------------------------

    def parts(self) -> list[Part]:
        if self._parts_drawer is not self.drawer:
            # A resized monitor brings a new drawer, and texts belong to one.
            self._drop_parts()
            self._parts_drawer = self.drawer
        if self._parts is None:
            if self.peek is not None:
                self._parts = self._peek_parts(self.peek)
            else:
                bell = self._bell_parts(len(self._notices()))
                self._parts = self._song_parts(self.player, bell) + bell
        return self._parts

    def _bell_parts(self, count: int) -> list[Part]:
        if not count:
            return []
        number = self._text(str(count), self.text, self.title_font)
        return [
            Part(_ICON, lambda x: self._paint_icon("notification", x)),
            self._text_part(number, number.width),
        ]

    def _song_parts(self, player: Player | None, after: list[Part]) -> list[Part]:
        """The app that plays, and the song while it is new.

        The names leave room for the parts that come after them.
        """
        if player is None:
            return []
        icon = Part(_APP_ICON, lambda x: self._paint_app(player.app, x))
        wave = Part(_WAVE_WIDTH, self._paint_wave)
        if self._song_timer is None:
            return [icon, wave]
        title = self._text(player.title, self.text, self.title_font)
        room = self.max_width - 2 * self.inset
        room -= sum(part.width + self.gap for part in (icon, wave))
        room -= sum(part.width + self.gap for part in after)
        if not player.artist:
            return [icon, self._text_part(title, min(title.width, room)), wave]
        artist = self._text(player.artist, self.detail, self.font)
        widths = share_width(title.width, artist.width, room - self.gap)
        return [
            icon,
            self._text_part(title, widths[0]),
            self._text_part(artist, widths[1]),
            wave,
        ]

    def _peek_parts(self, peek: Peek) -> list[Part]:
        parts = [Part(_ICON, lambda x: self._paint_icon(peek.icon, x))]
        text = self._text(peek.text, self.text, self.title_font)
        width = text.width
        if peek.level is not None:
            level = peek.level
            parts.append(Part(_TRACK[0], lambda x: self._paint_track(level, x)))
            # The widest text, so the pill keeps still while the volume moves.
            widest = [self._text(t, self.text, self.title_font) for t in _LEVEL_TEXTS]
            width = max(width, *(t.width for t in widest))
        return [*parts, self._text_part(text, width)]

    def _text(self, text: str, colour: str, font: str) -> Any:
        layout = self.drawer.textlayout(
            text, colour, font, self.fontsize, None, wrap=False
        )
        self._texts.append(layout)
        return layout

    def _text_part(self, layout: Any, width: int) -> Part:
        def paint(x: float) -> None:
            if layout.width > width:
                layout.width = width
            layout.draw(x, (self.bar.height - layout.height) / 2)

        return Part(width, paint)

    # --- drawing ----------------------------------------------------------

    def _pill_width(self) -> int:
        parts = self.parts()
        if not parts:
            return int(self.idle_width)
        gaps = self.gap * (len(parts) - 1)
        return int(sum(part.width for part in parts) + gaps + 2 * self.inset)

    def calculate_length(self) -> int:
        return int(self._pill_width() + 2 * self.margin)

    def draw(self) -> None:
        self.drawer.clear(self.background or self.bar.background)
        width = self._pill_width()
        self._paint_pill(width)
        x = self.margin + self.inset
        for part in self.parts():
            part.paint(x)
            x += part.width + self.gap
        if not self.parts():
            self._paint_dot(self.margin + width / 2)
        self.drawer.draw(offsetx=self.offsetx, offsety=self.offsety, width=self.length)

    def _paint_pill(self, width: int) -> None:
        ctx = self.drawer.ctx
        top = (self.bar.height - self.pill_height) / 2
        # Half a pixel in, so the 1px outline is sharp.
        rounded_rect(
            ctx,
            self.margin + 0.5,
            top + 0.5,
            width - 1,
            self.pill_height - 1,
            self.pill_height / 2,
        )
        ctx.set_source_rgba(*rgb(self.surface))
        ctx.fill_preserve()
        ctx.set_source_rgba(*rgb(self.line))
        ctx.set_line_width(1)
        ctx.stroke()

    def _fill(self, colour: str, x: float, width: float, height: float) -> None:
        """A bar with round ends, centred on the pill's height."""
        ctx = self.drawer.ctx
        ctx.set_source_rgba(*rgb(colour))
        top = (self.bar.height - height) / 2
        rounded_rect(ctx, x, top, width, height, min(width, height) / 2)
        ctx.fill()

    def _paint_wave(self, x: float) -> None:
        for height in _WAVE:
            self._fill(self.accent, x, _WAVE_BAR, height)
            x += _WAVE_BAR + _WAVE_GAP

    def _paint_dot(self, centre: float) -> None:
        self._fill(self.accent, centre - _DOT / 2, _DOT, _DOT)

    def _paint_track(self, level: float, x: float) -> None:
        width, height = _TRACK
        self._fill(self.line, x, width, height)
        if level > 0:
            self._fill(self.accent, x, max(width * level, height), height)

    def _paint_icon(self, name: str, x: float) -> None:
        try:
            svg = load_svg(name)
        except OSError as error:
            logger.warning("island: %s", error)
            return
        top = (self.bar.height - _ICON) / 2
        paint_icon(self.drawer.ctx, svg, self.text, x, top, _ICON)

    def _paint_app(self, app: str, x: float) -> None:
        icon = app_icon(app, self.icon_theme, _APP_ICON)
        if icon is None:
            self._paint_icon("emblem-music", x + (_APP_ICON - _ICON) / 2)
            return
        ctx = self.drawer.ctx
        ctx.save()
        ctx.translate(x, (self.bar.height - _APP_ICON) / 2)
        ctx.set_source(icon.pattern)
        ctx.paint()
        ctx.restore()


def toggle_island(qtile: Any) -> None:
    """Open or close the card from a key; nothing when the island is off."""
    for widget in qtile.widgets_map.values():
        if isinstance(widget, Island):
            widget.toggle_card()
            return
