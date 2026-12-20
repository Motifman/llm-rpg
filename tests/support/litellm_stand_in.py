"""別の Python で run を回す試験のために、litellm を空のモジュールに差し替える。"""

from __future__ import annotations

import sys
import types


# litellm の読み込みだけで数秒かかり、読み込みのたびに外へ通信もする。スタブの run は litellm を呼ばない。
def put_litellm_stand_in() -> None:
    litellm = types.ModuleType("litellm")
    for name in ("AuthenticationError", "InternalServerError", "RateLimitError", "ServiceUnavailableError"):
        setattr(litellm, name, type(name, (Exception,), {}))
    sys.modules["litellm"] = litellm
