from dataclasses import dataclass, field
from typing import ClassVar

from .baselogicpart import BaseLogicPart
from ..controllers.digitalsigncontroller import DigitalSignController
from ...luadata import decode_lua_data, encode_lua_data


@dataclass
class BaseDigitalSignPart(BaseLogicPart):
    """Base class for Digital Signs.

    The text and the style live in the controller's "data"; read or change them with the
    text and selected properties. The controller can be given as a DigitalSignController,
    a dict, a text or a tuple (text, selected):
        SmallDigitalSign((0, 0, 0), "DF7F01", "hello")
        MediumDigitalSign((0, 0, 0), "DF7F01", ("hello", 2))
    """
    controller: DigitalSignController = field(default_factory=DigitalSignController)
    # Characters the sign's menu accepts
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
        """Text shown on the sign."""
        return self._state().get("text", "")

    @text.setter
    def text(self, text: str):
        if len(text) > self.MAX_TEXT_LENGTH:
            raise ValueError(f"A {type(self).__name__} holds at most {self.MAX_TEXT_LENGTH} "
                             f"characters, got {len(text)}: {text!r}")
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
