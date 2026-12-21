from __future__ import annotations

import re

MASKED = "<masked>"
# 短い仮のキー (EMPTY など) を伏せると、同じ綴りの普通の語まで消える
_SHORTEST_KNOWN_SECRET = 12
_GAP = r"(?:\s|\\[nrt]|%20|\+|[\"'\\])"
_VALUE = r"[A-Za-z0-9._~+/=*%-]"
_LOOKS_RANDOM = rf"(?:(?={_VALUE}*[0-9_*/=]){_VALUE}{{8,}}|{_VALUE}{{20,}})"

_NAMED = re.compile(
    r"(?P<name>api[_-]?key|access[_-]?token|authorization)"
    r"(?P<sep>\\*[\"']?(?:\s|\\[nrt])*(?:[=:,]|%3D|%3A)" + _GAP + r"*)"
    r"(?P<scheme>(?:(?:bearer|basic|token)" + _GAP + r"+)?)"
    r"(?!(?:bearer|basic|token)" + _GAP + r")(?!(?:none|null|true|false)(?![A-Za-z0-9]))" + _VALUE + r"{6,}",
    re.IGNORECASE,
)
_URL_ARGUMENT = re.compile(r"(?P<name>[?&](?:key|token)=)[^&\s\"'<>\\]+", re.IGNORECASE)
_BEARER = re.compile(rf"(?P<name>(?<![A-Za-z0-9])bearer{_GAP}+){_LOOKS_RANDOM}", re.IGNORECASE)
_SK_KEY = re.compile(rf"(?<![A-Za-z0-9])sk-{_LOOKS_RANDOM}")


def mask_secrets(text: str, *, known_secret: str | None = None) -> str:
    """接続先の例外など、キーが混ざりうる文から値を伏せる。形で見分けられないキーは known_secret で渡す。"""
    if known_secret is not None and len(known_secret) >= _SHORTEST_KNOWN_SECRET:
        text = text.replace(known_secret, MASKED)
    text = _NAMED.sub(rf"\g<name>\g<sep>\g<scheme>{MASKED}", text)
    text = _URL_ARGUMENT.sub(rf"\g<name>{MASKED}", text)
    text = _BEARER.sub(rf"\g<name>{MASKED}", text)
    return _SK_KEY.sub(MASKED, text)
