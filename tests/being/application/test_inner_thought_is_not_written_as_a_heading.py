"""行動に添える心の声を、見出しの形で書かないことを保証する。"""

from pathlib import Path


def test_source_does_not_use_section_heading_style_for_inner_thought() -> None:
    """行動内の心の声は section 見出し風の「【心の声】」ではなく表示層の「心の声:」へ集約する。"""
    source_root = Path("src")
    offenders = [str(path) for path in source_root.rglob("*.py") if "【心の声】" in path.read_text(encoding="utf-8")]
    assert offenders == []
