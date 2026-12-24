"""The card under the island: the song, the theme and the notifications.

An internal window drawn by hand. The popups of qtile-extras would take the
keyboard focus for their buttons, which hides an open scratchpad; an internal
window never does unless it asks. The window is made once and then hidden and
shown, since Qtile reuses window ids and has crashed on that.
"""

import math
from collections.abc import Callable
from typing import Any, NamedTuple

from libqtile.log_utils import logger
from libqtile.utils import rgb

from .app_icon import app_icon
from .island_inbox import Notice
from .island_player import Player
from .shapes import rounded_rect
from .symbolic_icon import load_svg, paint_icon

WIDTH = 320
# Without notifications nor the progress of a song.
HEIGHT = 178
# The row with the bar and the times.
PROGRESS = 24
# How many notifications it lists; the rest are only counted.
ROWS = 5
# How many themes it lists at a time; the wheel moves a longer list.
THEMES = 8
# Between the bar and the card.
GAP = 6
# How much of the text colour tints a button, at rest and under the pointer,
# and draws a control that has nothing to act on.
IDLE = 0.08
LIT = 0.18
_OFF = 0.35
_PAD = 16
_ICON = 16
_ROUND = 36
_WIDE = 34
_TITLE_SIZE = 15
_TEXT_SIZE = 13
_SMALL_SIZE = 11
# The picture beside the song, its round corners and the app's icon in it.
COVER = 56
_COVER_ROUND = 10
_APP_ICON = 40
_NOTE = 24
_COVER_GAP = 12
# The bar, and what each time takes beside it.
_BAR = 4
_TIME = 44
# The heading of the list, one notification, its cross and the "N more" line.
_HEAD = 32
_ROW = 42
_CROSS = 24
_MORE = 22
# One theme, and the dot with its accent.
_THEME = 30
# Between the buttons and the themes.
_GAP = 8
_DOT = 12
_WHEEL = {4: -1, 5: 1}


class Look(NamedTuple):
    """The theme's colours and the bar's fonts."""

    surface: str
    line: str
    text: str
    detail: str
    font: str
    title_font: str
    accent: str = "#4c7bd9"
    # Where the icon of the app that plays comes from.
    icon_theme: str | None = None


class ThemeChoice(NamedTuple):
    key: str
    name: str
    accent: str
    current: bool


class Box(NamedTuple):
    x: float
    y: float
    width: float
    height: float

    def holds(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


class Button(NamedTuple):
    """``name`` is what a press reports.

    An MPRIS method, "mode", "theme:KEY", "clear" or "dismiss:KEY". The card
    keeps "theme" to itself: it folds and unfolds the list.
    """

    name: str
    icon: str
    box: Box
    label: str = ""
    enabled: bool = True


def clock(seconds: int) -> str:
    minutes, rest = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02}:{rest:02}"
    return f"{minutes}:{rest:02}"


def same_song(one: Player | None, other: Player | None) -> bool:
    """Whether both are one song; its cover and length may come later."""
    if one is None or other is None:
        return one is other
    return (one.app, one.title, one.artist) == (other.app, other.title, other.artist)


class Card:
    def __init__(
        self,
        qtile: Any,
        look: Look,
        on_press: Callable[[str], None],
        mode: str,
        modes: tuple[str, ...],
        themes: Callable[[], list[ThemeChoice]] = list,
    ) -> None:
        self._qtile = qtile
        self._look = look
        self._on_press = on_press
        self._mode = mode
        self._modes = modes
        self._themes_of = themes
        # The unfolded list, and the first one in view.
        self._themes: list[ThemeChoice] = []
        self._first = 0
        self._player: Player | None = None
        # Seconds played, once the player told.
        self._position: int | None = None
        # The cover, once it is read.
        self._cover: Any = None
        self._notices: list[Notice] = []
        self._place = (0, 0)
        self._window: Any = None
        self._drawer: Any = None
        self.is_open = False
        self.hovered: str | None = None

    # --- open and close ---------------------------------------------------

    def open(
        self,
        screen: Any,
        centre: float,
        top: int,
        player: Player | None,
        notices: list[Notice],
    ) -> None:
        """Show the card ``GAP`` under ``top``, around ``centre``."""
        rightmost = screen.x + screen.width - WIDTH
        x = max(screen.x, min(int(centre - WIDTH / 2), rightmost))
        y = top + GAP
        if self._window is None:
            self._create(x, y)
        self._themes = []
        self._take(player)
        # It moved on while the card was closed.
        self._position = None
        self._notices = notices
        self._place = (x, y)
        self.hovered = None
        self.is_open = True
        self._fit()
        self._window.unhide()
        self._draw()

    def close(self) -> None:
        if self.is_open:
            self.is_open = False
            self._window.hide()

    def kill(self) -> None:
        self.is_open = False
        if self._window is not None:
            self._window.kill()
            self._drawer.finalize()
            self._window = self._drawer = None

    def update(self, player: Player | None, notices: list[Notice]) -> None:
        if not self.is_open or (player, notices) == (self._player, self._notices):
            return
        height = self._height()
        self._take(player)
        self._notices = notices
        if self._height() != height:
            self._fit()
        self._draw()

    def _take(self, player: Player | None) -> None:
        if not same_song(player, self._player):
            self._position = None
            self._cover = None
        self._player = player

    def set_cover(self, player: Player, cover: Any) -> None:
        """Show the cover read for ``player``, unless its song is over."""
        if self.is_open and same_song(player, self._player):
            self._cover = cover
            self._draw()

    def set_position(self, seconds: int) -> None:
        """Move the bar to the seconds played of the song."""
        if self.is_open and seconds != self._position:
            self._position = seconds
            self._draw()

    def _length(self) -> int:
        return self._player.length if self._player is not None else 0

    def _song_height(self) -> int:
        """The card without the lists."""
        return HEIGHT + (PROGRESS if self._length() else 0)

    def _base(self) -> int:
        """Where the notifications start."""
        rows = min(len(self._themes), THEMES)
        return self._song_height() + (rows * _THEME + _GAP if rows else 0)

    def _height(self) -> int:
        count = len(self._notices)
        if not count:
            return self._base()
        more = _MORE if count > ROWS else 0
        return self._base() + _HEAD + min(count, ROWS) * _ROW + more

    def _fit(self) -> None:
        height = self._height()
        self._window.place(*self._place, WIDTH, height, 0, None, above=True)
        self._drawer.height = height

    def _create(self, x: int, y: int) -> None:
        window = self._qtile.core.create_internal(x, y, WIDTH, HEIGHT)
        window.process_button_click = self._click
        window.process_pointer_motion = self._motion
        window.process_pointer_leave = lambda _x, _y: self._hover(None)
        window.process_window_expose = self._draw
        self._window = window
        self._drawer = window.create_drawer(WIDTH, HEIGHT)

    # --- pointer ----------------------------------------------------------

    def _at(self, x: float, y: float) -> Button | None:
        for button in self.buttons():
            if button.enabled and button.box.holds(x, y):
                return button
        return None

    def _click(self, x: int, y: int, button: int) -> None:
        # Qtile keeps calling a hidden window until the pointer moves.
        if not self.is_open:
            return
        if button in _WHEEL:
            self._scroll(_WHEEL[button])
            return
        target = self._at(x, y) if button == 1 else None
        if target is None:
            return
        current = [f"theme:{theme.key}" for theme in self._themes if theme.current]
        if target.name == "theme" or target.name in current:
            self._fold()
        else:
            self._on_press(target.name)

    def _fold(self) -> None:
        """Unfold the list of themes, read again each time, or fold it."""
        self._themes = [] if self._themes else self._themes_of()
        self._first = 0
        for i, theme in enumerate(self._themes):
            if theme.current:
                self._scroll_to(i - THEMES + 1)
        self._fit()
        self._draw()

    def _scroll_to(self, first: int) -> None:
        self._first = max(0, min(first, len(self._themes) - THEMES))

    def _scroll(self, step: int) -> None:
        before = self._first
        self._scroll_to(before + step)
        if self._first != before:
            self._draw()

    def _motion(self, x: int, y: int) -> None:
        target = self._at(x, y)
        self._hover(target.name if target is not None else None)

    def _hover(self, name: str | None) -> None:
        if self.is_open and name != self.hovered:
            self.hovered = name
            self._draw()

    # --- content ----------------------------------------------------------

    def buttons(self) -> list[Button]:
        player = self._player
        playing = player is not None and player.playing
        controls = [
            ("Previous", "media-skip-backward"),
            ("PlayPause", f"media-playback-{'pause' if playing else 'start'}"),
            ("Next", "media-skip-forward"),
        ]
        step = _ROUND + 12
        # Against the buttons below when there is a song above.
        above_choices = self._song_height() - _PAD - _WIDE - 10 - _ROUND
        top = above_choices if player is not None else 66
        left = (WIDTH - _ROUND) / 2 - step
        buttons = [
            Button(
                name,
                icon,
                Box(left + i * step, top, _ROUND, _ROUND),
                enabled=player is not None,
            )
            for i, (name, icon) in enumerate(controls)
        ]
        choices = [("theme", "preferences-color", "Theme")]
        if len(self._modes) > 1:
            other = "Light" if self._mode == "dark" else "Dark"
            choices.insert(0, ("mode", "dark-mode", other))
        gap = 8
        width = (WIDTH - 2 * _PAD - gap * (len(choices) - 1)) / len(choices)
        top = self._song_height() - _PAD - _WIDE
        for i, (name, icon, label) in enumerate(choices):
            box = Box(_PAD + i * (width + gap), top, width, _WIDE)
            buttons.append(Button(name, icon, box, label))
        return buttons + self._theme_buttons() + self._list_buttons()

    def _shown_themes(self) -> list[ThemeChoice]:
        return self._themes[self._first : self._first + THEMES]

    def _themes_top(self) -> float:
        return self._song_height() - _PAD + _GAP

    def _theme_buttons(self) -> list[Button]:
        top = self._themes_top()
        width = WIDTH - 2 * _PAD
        return [
            Button(f"theme:{t.key}", "", Box(_PAD, top + i * _THEME, width, _THEME))
            for i, t in enumerate(self._shown_themes())
        ]

    def _list_buttons(self) -> list[Button]:
        if not self._notices:
            return []
        width = 76
        base = self._base()
        box = Box(WIDTH - _PAD - width, base - 2, width, 24)
        buttons = [Button("clear", "", box, "Clear all")]
        for i, notice in enumerate(self._notices[:ROWS]):
            top = base + _HEAD + i * _ROW + (_ROW - _CROSS) / 2 - 4
            box = Box(WIDTH - _PAD - _CROSS, top, _CROSS, _CROSS)
            buttons.append(Button(f"dismiss:{notice.key}", "window-close", box))
        return buttons

    # --- drawing ----------------------------------------------------------

    def _draw(self) -> None:
        if not self.is_open:
            return
        look, ctx = self._look, self._drawer.ctx
        # The corners outside the rounded card stay see-through.
        self._drawer.clear("#00000000")
        rounded_rect(ctx, 0.5, 0.5, WIDTH - 1, self._height() - 1, 16)
        ctx.set_source_rgba(*rgb(look.surface))
        ctx.fill_preserve()
        ctx.set_source_rgba(*rgb(look.line))
        ctx.set_line_width(1)
        ctx.stroke()
        if self._player is None:
            self._line("Nothing playing", look.text, look.title_font, _TITLE_SIZE, 14)
        else:
            self._draw_song(self._player)
        self._draw_list()
        for button in self.buttons():
            self._draw_button(button)
        # Over the tint of the one under the pointer.
        self._draw_themes()
        self._drawer.draw()

    def _draw_song(self, player: Player) -> None:
        look = self._look
        self._draw_cover(player)
        left = _PAD + COVER + _COVER_GAP
        room = WIDTH - _PAD - left
        # Alone, the title goes halfway up the picture.
        top = _PAD + (7 if player.artist else 18)
        self._left(
            player.title, look.text, look.title_font, _TITLE_SIZE, top, room, left
        )
        if player.artist:
            top += 23
            self._left(
                player.artist, look.detail, look.font, _TEXT_SIZE, top, room, left
            )
        if player.length:
            self._draw_progress(player.length)

    def _draw_cover(self, player: Player) -> None:
        """The cover, else the icon of the app on a tile, else a note."""
        ctx = self._drawer.ctx
        if self._cover is not None:
            ctx.set_source_surface(self._cover, _PAD, _PAD)
            rounded_rect(ctx, _PAD, _PAD, COVER, COVER, _COVER_ROUND)
            ctx.fill()
            return
        self._tint(IDLE)
        rounded_rect(ctx, _PAD, _PAD, COVER, COVER, _COVER_ROUND)
        ctx.fill()
        icon = app_icon(player.app, self._look.icon_theme, _APP_ICON)
        if icon is None:
            place = _PAD + (COVER - _NOTE) / 2
            self._symbol("emblem-music", place, place, _NOTE)
            return
        ctx.save()
        ctx.translate(*[_PAD + (COVER - _APP_ICON) / 2] * 2)
        ctx.set_source(icon.pattern)
        ctx.paint()
        ctx.restore()

    def _draw_progress(self, length: int) -> None:
        """The bar between the time played and the length."""
        look, ctx = self._look, self._drawer.ctx
        top = _PAD + COVER + 11
        played = None if self._position is None else min(self._position, length)
        for text, right in (
            (clock(played) if played is not None else "-:--", False),
            (clock(length), True),
        ):
            layout = self._text(text, look.detail, look.font, _SMALL_SIZE)
            x = WIDTH - _PAD - layout.width if right else _PAD
            layout.draw(x, top + (_BAR - layout.height) / 2)
            layout.finalize()
        left, width = _PAD + _TIME, WIDTH - 2 * (_PAD + _TIME)
        self._tint(LIT)
        rounded_rect(ctx, left, top, width, _BAR, _BAR / 2)
        ctx.fill()
        if played:
            ctx.set_source_rgba(*rgb(look.accent))
            rounded_rect(
                ctx, left, top, max(width * played / length, _BAR), _BAR, _BAR / 2
            )
            ctx.fill()

    def _tint(self, alpha: float) -> None:
        red, green, blue = rgb(self._look.text)[:3]
        self._drawer.ctx.set_source_rgba(red, green, blue, alpha)

    def _draw_themes(self) -> None:
        """Each theme with a dot of its accent, and a tick on the current one."""
        look, ctx = self._look, self._drawer.ctx
        for theme, button in zip(
            self._shown_themes(), self._theme_buttons(), strict=True
        ):
            box = button.box
            middle = box.y + box.height / 2
            ctx.arc(box.x + 16, middle, _DOT / 2, 0, 2 * math.pi)
            ctx.set_source_rgba(*rgb(theme.accent))
            ctx.fill()
            layout = self._text(theme.name, look.text, look.font, _TEXT_SIZE)
            layout.width = min(layout.width, box.width - 72)
            layout.draw(box.x + 32, middle - layout.height / 2)
            layout.finalize()
            if theme.current:
                x = box.x + box.width - 24
                self._stroke((x, middle), (x + 4, middle + 4), (x + 11, middle - 4))
        hidden = len(self._themes) - THEMES
        if hidden > 0:
            # Where the part in view is, on the right edge.
            top = self._themes_top()
            height = THEMES * _THEME
            size = height * THEMES / len(self._themes)
            self._tint(_OFF)
            y = top + (height - size) * self._first / hidden
            rounded_rect(ctx, WIDTH - _PAD + 5, y, 3, size, 1.5)
            ctx.fill()

    def _stroke(self, *points: tuple[float, float]) -> None:
        """A line through the points, in the text colour."""
        ctx = self._drawer.ctx
        self._tint(1)
        ctx.set_line_width(1.5)
        ctx.move_to(*points[0])
        for point in points[1:]:
            ctx.line_to(*point)
        ctx.stroke()

    def _draw_list(self) -> None:
        if not self._notices:
            return
        look, base = self._look, self._base()
        # Clear of the cross on the right.
        room = WIDTH - 2 * _PAD - _CROSS - 8
        self._left(
            "Notifications", look.text, look.title_font, _TEXT_SIZE, base + 1, room
        )
        for i, notice in enumerate(self._notices[:ROWS]):
            top = base + _HEAD + i * _ROW
            self._left(notice.title, look.text, look.font, _TEXT_SIZE, top, room)
            self._left(notice.app, look.detail, look.font, _SMALL_SIZE, top + 17, room)
        more = len(self._notices) - ROWS
        if more > 0:
            top = base + _HEAD + ROWS * _ROW - 2
            self._left(f"{more} more", look.detail, look.font, _SMALL_SIZE, top, room)

    def _left(
        self,
        text: str,
        colour: str,
        font: str,
        size: int,
        y: float,
        room: float,
        x: float = _PAD,
    ) -> None:
        """A line from ``x``, cut with an ellipsis when it is over ``room``."""
        layout = self._text(text, colour, font, size)
        layout.width = min(layout.width, room)
        layout.draw(x, y)
        layout.finalize()

    def _text(self, text: str, colour: str, font: str, size: int) -> Any:
        return self._drawer.textlayout(text, colour, font, size, None, wrap=False)

    def _line(self, text: str, colour: str, font: str, size: int, y: float) -> None:
        """A centred line, cut with an ellipsis when it is too long."""
        layout = self._text(text, colour, font, size)
        layout.width = min(layout.width, WIDTH - 2 * _PAD)
        layout.draw((WIDTH - layout.width) / 2, y)
        layout.finalize()

    def _draw_button(self, button: Button) -> None:
        look, ctx, box = self._look, self._drawer.ctx, button.box
        lit = button.name == self.hovered
        if lit or button.label:
            self._tint(LIT if lit else IDLE)
            rounded_rect(ctx, *box, box.height / 2)
            ctx.fill()
        width: float = _ICON if button.icon else 0
        gap = 8 if button.icon and button.label else 0
        layout = None
        if button.label:
            layout = self._text(button.label, look.text, look.font, _TEXT_SIZE)
            width += gap + layout.width
        arrow = button.name == "theme"
        if arrow:
            width += 16
        x = box.x + (box.width - width) / 2
        if button.icon:
            self._icon(button, x, box.y + (box.height - _ICON) / 2)
            x += _ICON + gap
        if layout is not None:
            layout.draw(x, box.y + (box.height - layout.height) / 2)
            x += layout.width + 8
            layout.finalize()
        if arrow:
            middle = box.y + box.height / 2
            # Down when folded, up when unfolded.
            tip = -2 if self._themes else 2
            self._stroke(
                (x, middle - tip), (x + 4, middle + tip), (x + 8, middle - tip)
            )

    def _icon(self, button: Button, x: float, y: float) -> None:
        if button.enabled:
            self._symbol(button.icon, x, y, _ICON)
            return
        ctx = self._drawer.ctx
        ctx.push_group()
        self._symbol(button.icon, x, y, _ICON)
        ctx.pop_group_to_source()
        ctx.paint_with_alpha(_OFF)

    def _symbol(self, name: str, x: float, y: float, size: int) -> None:
        try:
            svg = load_svg(name)
        except OSError as error:
            logger.warning("island: %s", error)
            return
        paint_icon(self._drawer.ctx, svg, self._look.text, x, y, size)
