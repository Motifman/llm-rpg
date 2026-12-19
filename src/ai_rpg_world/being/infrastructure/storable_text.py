from __future__ import annotations


def is_storable(text: str) -> bool:
    # JSON の \ud800 のような片割れの文字は str にはなるが、UTF-8 で保存できない
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


__all__ = ["is_storable"]
