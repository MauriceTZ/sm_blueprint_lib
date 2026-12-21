from dataclasses import dataclass, field
from typing import ClassVar

from .baselogicpart import BaseLogicPart
from ..controllers.digitalsigncontroller import DigitalSignController
from ...luadata import decode_lua_data, encode_lua_data


@dataclass
class BaseDigitalSignPart(BaseLogicPart):
    r"""Base class for Digital Signs.

    The text and the style live in the controller's "data"; read or change them with the
    text and selected properties. The controller can be given as a DigitalSignController,
    a dict, a text or a tuple (text, selected):
        SmallDigitalSign((0, 0, 0), "DF7F01", "hello")
        MediumDigitalSign((0, 0, 0), "DF7F01", ("hello", 2))
        MediumDigitalSign((0, 0, 0), "DF7F01", "hola\\nmundo")  # two lines, as the game saves them

    A sign can take a logic input (e.g. connect(switch, sign)). With no input it always shows
    its text; with one, it shows the text while the input is on and stays blank otherwise.
    """
    controller: DigitalSignController = field(default_factory=DigitalSignController)
    # Characters the sign's menu accepts. Longer text can still be set, see text.
    MAX_TEXT_LENGTH: ClassVar[int] = 6

    def __post_init__(self):
        state = None
        if isinstance(self.controller, str):
            state = (self.controller,)
        elif isinstance(self.controller, tuple):
            state = self.controller
        if state is not None:
            self.controller = DigitalSignController()
        elif not isinstance(self.controller, DigitalSignController):
            self.controller = DigitalSignController(**self.controller)
        super().__post_init__()
        if state is not None:
            self.text = state[0]
            if len(state) > 1:
                self.selected = state[1]

    @property
    def text(self) -> str:
        r"""Text shown on the sign, stored exactly as given. What the game does with it:

        Length: the sign's menu accepts up to MAX_TEXT_LENGTH characters, but longer text is
        kept. Text that doesn't fit at the normal size is shown with a smaller font, and from
        about twice MAX_TEXT_LENGTH it goes past the sign's edges (it is not cut or wrapped).
        The menu shows it cut to MAX_TEXT_LENGTH; the full text stays unless it is edited there.

        Line breaks, two ways (as written in Python):
            "hola\\nmundo"  backslash + n (two characters), what the game saves when you type
                            \n in the menu. The menu shows it, and it counts towards the limit.
                            The font size is picked as if the text were a single line.
            "hola\nmundo"   a real newline (one character): also shown as a line break, but
                            the menu only shows the text before the first one. The font size
                            is picked from the widest line, so many lines can go past the top
                            and bottom of the sign.

        Characters (seen in game with demo_digital_signs.py --chars): the sign's font draws
        printable ASCII and Latin-1 (U+0020-007E, U+00A0-00FF), Latin Extended-A, Greek and
        Cyrillic letters, general punctuation (– — ‘ ’ “ ” • … ‰ ‹ › ‼), currency and
        letterlike symbols (€ ₽ ₹ ₿ ™ № ℃), superscripts, subscripts and fractions (⁴ ₂ ⅓).
        Arrows, math operators (− ≤ ≥ ≠ √ ∞), box drawing, block elements, geometric shapes,
        other symbols (★ ♥ ✓), Japanese, Chinese, Korean and other scripts, and emoji show as
        a box; characters above U+FFFF (most emoji) as two boxes. Control characters show as
        a box too, except: U+0000 ends the text (nothing after it is shown), tab, U+000B and
        U+000C show as a space, and U+000D is a line break like U+000A. Color tags such as
        #FF0000 are shown as they are.
        """
        return self._state().get("text", "")

    @text.setter
    def text(self, text: str):
        self._update_state(text=text)

    @property
    def selected(self) -> int:
        """Style picked in the sign's menu, from 1 to 8: the screen's background and text color.
        With style 1 the text takes the part's paint color (the default orange gives cyan text).
        """
        return self._state().get("selected", 1)

    @selected.setter
    def selected(self, selected: int):
        if selected not in range(1, 9):
            raise ValueError(f"selected goes from 1 to 8, got {selected!r}")
        self._update_state(selected=int(selected))

    def _state(self) -> dict:
        state = decode_lua_data(self.controller.data)
        return state if isinstance(state, dict) else {}

    def _update_state(self, **changes):
        # Keeps any other key the game may have saved
        state = self._state()
        state.update(changes)
        self.controller.data = encode_lua_data(state)
