from dataclasses import dataclass, field

from ...luadata import encode_lua_data
from ..data.basedatacontroller import BaseDataController
from .baselogiccontroller import BaseLogicController

# State the game saves for a sign that was just placed
EMPTY_DIGITAL_SIGN_DATA = encode_lua_data({"text": "", "selected": 1})


@dataclass
class DigitalSignController(BaseLogicController, BaseDataController):
    """Digital Sign's Controller. "data" holds the sign's state (its text and selected style)
    serialized as Lua data, see luadata.py; BaseDigitalSignPart reads and writes it for you.
    """
    data: str = EMPTY_DIGITAL_SIGN_DATA
    active: bool = field(kw_only=True, default=True)
