"""The card under the island: the song, its controls and the theme buttons.

An internal window drawn by hand. The popups of qtile-extras would take the
keyboard focus for their buttons, which hides an open scratchpad; an internal
window never does unless it asks. The window is made once and then hidden and
shown, since Qtile reuses window ids and has crashed on that.
"""

from collections.abc import Callable
from typing import Any, NamedTuple

from libqtile.log_utils import logger
from libqtile.utils import rgb

from .island_player import Player
from .shapes import rounded_rect
from .symbolic_icon import load_svg, paint_icon

WIDTH = 320
HEIGHT = 178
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


class Look(NamedTuple):
    """The theme's colours and the bar's fonts."""

    surface: str
    line: str
    text: str
    detail: str
    font: str
    title_font: str


class Box(NamedTuple):
    x: float
    y: float
    width: float
    height: float

    def holds(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


class Button(NamedTuple):
    """``name`` is what a press reports: an MPRIS method, "mode" or "theme"."""

    name: str
    icon: str
    box: Box
    label: str = ""
    enabled: bool = True


class Card:
    def __init__(
        self,
        qtile: Any,
        look: Look,
        on_press: Callable[[str], None],
        mode: str,
        modes: tuple[str, ...],
    ) -> None:
        self._qtile = qtile
        self._look = look
        self._on_press = on_press
        self._mode = mode
        self._modes = modes
        self._player: Player | None = None
        self._window: Any = None
        self._drawer: Any = None
        self.is_open = False
        self.hovered: str | None = None

    # --- open and close ---------------------------------------------------

    def open(self, screen: Any, centre: float, top: int, player: Player | None) -> None:
        """Show the card ``GAP`` under ``top``, around ``centre``."""
        rightmost = screen.x + screen.width - WIDTH
        x = max(screen.x, min(int(centre - WIDTH / 2), rightmost))
        y = top + GAP
        if self._window is None:
            self._create(x, y)
        self._player = player
        self.hovered = None
        self.is_open = True
        self._window.place(x, y, WIDTH, HEIGHT, 0, None, above=True)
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

    def update(self, player: Player | None) -> None:
        if self.is_open and player != self._player:
            self._player = player
            self._draw()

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
        target = self._at(x, y) if self.is_open and button == 1 else None
        if target is not None:
            self._on_press(target.name)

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
        left = (WIDTH - _ROUND) / 2 - step
        buttons = [
            Button(
                name,
                icon,
                Box(left + i * step, 66, _ROUND, _ROUND),
                enabled=player is not None,
            )
            for i, (name, icon) in enumerate(controls)
        ]
        choices = [("theme", "preferences-color", "Next theme")]
        if len(self._modes) > 1:
            other = "Light" if self._mode == "dark" else "Dark"
            choices.insert(0, ("mode", "dark-mode", other))
        gap = 8
        width = (WIDTH - 2 * _PAD - gap * (len(choices) - 1)) / len(choices)
        top = HEIGHT - _PAD - _WIDE
        for i, (name, icon, label) in enumerate(choices):
            box = Box(_PAD + i * (width + gap), top, width, _WIDE)
            buttons.append(Button(name, icon, box, label))
        return buttons

    # --- drawing ----------------------------------------------------------

    def _draw(self) -> None:
        if not self.is_open:
            return
        look, ctx = self._look, self._drawer.ctx
        # The corners outside the rounded card stay see-through.
        self._drawer.clear("#00000000")
        rounded_rect(ctx, 0.5, 0.5, WIDTH - 1, HEIGHT - 1, 16)
        ctx.set_source_rgba(*rgb(look.surface))
        ctx.fill_preserve()
        ctx.set_source_rgba(*rgb(look.line))
        ctx.set_line_width(1)
        ctx.stroke()
        player = self._player
        title = player.title if player is not None else "Nothing playing"
        self._line(title, look.text, look.title_font, _TITLE_SIZE, 14)
        if player is not None and player.artist:
            self._line(player.artist, look.detail, look.font, _TEXT_SIZE, 37)
        for button in self.buttons():
            self._draw_button(button)
        self._drawer.draw()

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
            red, green, blue = rgb(look.text)[:3]
            ctx.set_source_rgba(red, green, blue, LIT if lit else IDLE)
            rounded_rect(ctx, *box, box.height / 2)
            ctx.fill()
        width: float = _ICON
        layout = None
        if button.label:
            layout = self._text(button.label, look.text, look.font, _TEXT_SIZE)
            width += 8 + layout.width
        x = box.x + (box.width - width) / 2
        self._icon(button, x, box.y + (box.height - _ICON) / 2)
        if layout is not None:
            layout.draw(x + _ICON + 8, box.y + (box.height - layout.height) / 2)
            layout.finalize()

    def _icon(self, button: Button, x: float, y: float) -> None:
        try:
            svg = load_svg(button.icon)
        except OSError as error:
            logger.warning("island: %s", error)
            return
        ctx = self._drawer.ctx
        if button.enabled:
            paint_icon(ctx, svg, self._look.text, x, y, _ICON)
            return
        ctx.push_group()
        paint_icon(ctx, svg, self._look.text, x, y, _ICON)
        ctx.pop_group_to_source()
        ctx.paint_with_alpha(_OFF)
