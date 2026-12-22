"""The island: a pill in the middle of the primary monitor's bar.

It names the song that plays, from any MPRIS player, and shrinks to a dot when
nothing does. It lives in the bar, so it follows ``QTILE_PRIMARY_MONITOR`` and
takes the colours of the theme like every other widget.
"""

from typing import Any

from libqtile import bar
from libqtile.utils import rgb
from libqtile.widget import base

from .island_player import Player, PlayerWatcher
from .shapes import rounded_rect

# Heights of the three bars that mark a playing song.
_WAVE = (7, 12, 9)
_WAVE_BAR = 3
_WAVE_GAP = 2
_WAVE_WIDTH = len(_WAVE) * (_WAVE_BAR + _WAVE_GAP) - _WAVE_GAP
_DOT = 6
# What the title keeps when neither text fits.
_TITLE_SHARE = 0.6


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
    """The song that plays, in a pill."""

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
    ]

    def __init__(self, **config: Any) -> None:
        base._Widget.__init__(self, bar.CALCULATED, **config)
        self.add_defaults(Island.defaults)
        self.watcher = PlayerWatcher(self.refresh)
        self.player: Player | None = None

    async def _config_async(self) -> None:
        await self.watcher.start()

    def finalize(self) -> None:
        self.watcher.stop()
        base._Widget.finalize(self)

    def refresh(self) -> None:
        """Take the current song; redraw the bar when the pill changes."""
        player = self.watcher.current()
        if player is not None and not player.playing:
            player = None
        if player != self.player:
            self.player = player
            # The whole bar: the pill's width moves its neighbours.
            self.bar.draw()

    def _layouts(self) -> list[tuple[Any, int]]:
        """Each text with the width it gets."""
        if self.player is None:
            return []
        title = self._layout(self.player.title, self.text, self.title_font)
        artist = self._layout(self.player.artist, self.detail, self.font)
        room = self.max_width - 2 * self.inset - _WAVE_WIDTH - self.gap
        if self.player.artist:
            room -= self.gap
        widths = share_width(title.width, artist.width, room)
        return [
            (layout, width)
            for layout, width in zip((title, artist), widths, strict=True)
            if width
        ]

    def _layout(self, text: str, colour: str, font: str) -> Any:
        return self.drawer.textlayout(
            text, colour, font, self.fontsize, None, wrap=False
        )

    def _pill_width(self, layouts: list[tuple[Any, int]]) -> int:
        if not layouts:
            return int(self.idle_width)
        texts = sum(width + self.gap for _, width in layouts)
        return int(texts + _WAVE_WIDTH + 2 * self.inset)

    def calculate_length(self) -> int:
        layouts = self._layouts()
        length = self._pill_width(layouts) + 2 * self.margin
        for layout, _ in layouts:
            layout.finalize()
        return int(length)

    def draw(self) -> None:
        self.drawer.clear(self.background or self.bar.background)
        ctx = self.drawer.ctx
        layouts = self._layouts()
        width = self._pill_width(layouts)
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

        x = self.margin + self.inset
        for layout, text_width in layouts:
            layout.width = text_width
            layout.draw(x, (self.bar.height - layout.height) / 2)
            layout.finalize()
            x += text_width + self.gap
        if layouts:
            self._draw_wave(x)
        else:
            self._draw_dot(self.margin + width / 2)
        self.drawer.draw(offsetx=self.offsetx, offsety=self.offsety, width=self.length)

    def _draw_wave(self, x: float) -> None:
        ctx = self.drawer.ctx
        ctx.set_source_rgba(*rgb(self.accent))
        for height in _WAVE:
            top = (self.bar.height - height) / 2
            rounded_rect(ctx, x, top, _WAVE_BAR, height, _WAVE_BAR / 2)
            ctx.fill()
            x += _WAVE_BAR + _WAVE_GAP

    def _draw_dot(self, centre: float) -> None:
        ctx = self.drawer.ctx
        ctx.set_source_rgba(*rgb(self.accent))
        top = (self.bar.height - _DOT) / 2
        rounded_rect(ctx, centre - _DOT / 2, top, _DOT, _DOT, _DOT / 2)
        ctx.fill()
