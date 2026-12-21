from __future__ import annotations

import re
from urllib.parse import quote

MASKED = "<masked>"
# 短い仮のキー (EMPTY など) を伏せると、同じ綴りの普通の語まで消える
_SHORTEST_KNOWN_SECRET = 12

# どの繰り返しも回数を限る。限らないと、似た綴りが続く長い文で、時間が長さの 2 乗になる
_SPACE = r"(?:\s|\\{1,8}[nrt]|\+|%(?:25){0,4}(?:20|0A|0D|09))"
_SPACES = rf"{_SPACE}{{0,40}}"
_QUOTE = r"(?:\\{0,8}[\"'`]|%(?:25){0,4}(?:22|27))"
_OPENING = rf"(?:{_SPACE}|b?{_QUOTE}|[\[({{]|[A-Za-z_]{{1,30}}\(|<(?!masked>)|%(?:25){{0,4}}(?:5B|28|7B))"
_OPENINGS = rf"{_OPENING}{{0,40}}"
_CLOSINGS = rf"(?:{_QUOTE}|[\])}}]|%(?:25){{0,4}}(?:5D|29|7D)){{0,8}}"
_EQUALS = r"(?:=|%(?:25){0,4}3D)"
_COLON = r"(?:[:,]|%(?:25){0,4}(?:3A|2C))"

_VALUE = r"[A-Za-z0-9._~+/=*%-]"
_VALUE_ENDS = rf"[.]{{0,3}}(?!{_VALUE})"
# エラーの理由に出る語 (authentication、RateLimitError、invalid_request_error)
_WORD = r"(?-i:(?:[A-Z]?[a-z]{1,19}(?:[A-Z][a-z]{1,19}){0,4}|[A-Z]{1,19}))"
_ORDINARY = rf"{_WORD}(?:[_./-]{_WORD}){{0,7}}{_VALUE_ENDS}"
_LOOKS_RANDOM = rf"(?!{_ORDINARY}){_VALUE}{{8,}}"
_LONG_WITH_DIGIT = rf"(?!{_ORDINARY}|%)(?={_VALUE}{{0,200}}[0-9]){_VALUE}{{16,}}"
_STATE = (
    r"(?:none|null|true|false|missing|invalid|incorrect|required|expired|revoked|rejected|denied|disabled|unknown)"
    rf"{_VALUE_ENDS}"
)
_TOKEN_NUMBER = rf"(?<=token=)[0-9]+{_VALUE_ENDS}"

_NAME = (
    r"(?:api[ _-]?key|access[ _-]?key|(?:access[ _-]?)?token|authorization"
    r"|secret(?:[ _-]?key)?|password|passwd|passphrase)"
)
_SCHEME = rf"(?:bearer|basic|token|api[_-]?key|digest){_SPACE}{{1,40}}"
_BEFORE_VALUE = rf"{_OPENINGS}(?:{_SCHEME}{_OPENINGS})?"


def _after(before: str, value: str) -> re.Pattern[str]:
    return re.compile(rf"(?P<kept>{before})(?!{_SCHEME}|{_OPENING}){value}", re.IGNORECASE)


_PATTERNS = (
    # 等号のあとは値とみて、状態を言う語と数だけを残す。ほかの所では、語に見えるものを残す
    _after(rf"{_NAME}{_CLOSINGS}{_SPACES}{_EQUALS}{_BEFORE_VALUE}", rf"(?!{_STATE}|{_TOKEN_NUMBER}){_VALUE}{{6,}}"),
    _after(rf"{_NAME}{_CLOSINGS}(?:{_SPACE}provided)?{_SPACES}{_COLON}{_BEFORE_VALUE}", _LOOKS_RANDOM),
    _after(rf"{_NAME}{_OPENING}{{1,40}}", _LONG_WITH_DIGIT),
    _after(rf"(?<![A-Za-z0-9])bearer(?:{_EQUALS}|{_COLON}|{_OPENING}){{1,40}}", _LOOKS_RANDOM),
    _after(rf"(?:[?&]|%(?:25){{0,4}}(?:3F|26))(?:key|token){_EQUALS}", r"[^&\s\"'<>\\]+"),
    _after(r"://", r"[^\s/?#\"'<>\\@]+(?=@)"),
    _after(r"(?<![A-Za-z0-9])(?=sk-)", _LOOKS_RANDOM),
)


def mask_secrets(text: str, *, known_secret: str | None = None) -> str:
    """接続先の例外など、キーが混ざりうる文から値を伏せる。形で見分けられないキーは known_secret で渡す。"""
    if known_secret is not None and len(known_secret) >= _SHORTEST_KNOWN_SECRET:
        text = text.replace(known_secret, MASKED).replace(quote(known_secret, safe=""), MASKED)
    for pattern in _PATTERNS:
        text = pattern.sub(rf"\g<kept>{MASKED}", text)
    return text
