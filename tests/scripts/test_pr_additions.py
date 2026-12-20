"""scripts/pr_additions.py が、PR の足したものを挙げ、本文に理由が無ければ止めることを保証する。"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from scripts.pr_additions import additions_between, problems_in, section_to_fill

_REPO_ROOT = Path(__file__).resolve().parents[2]
_MODULE = "src/ai_rpg_world/game_world/domain/sample.py"
_SHARED = "data/scenarios/common/ja_default.yaml"
_BEFORE = """
class Notice:
    text: str

def told(heard):
    if heard.named:
        return 1
"""


class _Repository:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.git("init", "-q", "-b", "main")
        self.commit({_MODULE: _BEFORE, _SHARED: "waking: 目が覚めた。\n"})
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def git(self, *arguments: str) -> None:
        identity = ("-c", "user.name=t", "-c", "user.email=t@example.com")
        subprocess.run(["git", "-C", str(self.root), *identity, *arguments], check=True, capture_output=True)

    def commit(self, files: dict[str, str | None]) -> None:
        for path, content in files.items():
            target = self.root / path
            if content is None:
                target.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def additions(self) -> list[str]:
        return additions_between(self.root, "origin/main")


@pytest.fixture
def repository(tmp_path: Path) -> _Repository:
    return _Repository(tmp_path)


def _filled(items: list[str]) -> str:
    return "\n".join(
        f"{line} 理由" if line.startswith("  - ") else line for line in section_to_fill(items).splitlines()
    )


class TestWhatCountsAsAnAddition:
    """additions_between が、base から分かれたあとに足したものだけを挙げる挙動を保証する。"""

    def test_lists_types_fields_branches_handlers_and_shared_texts(self, repository: _Repository) -> None:
        """新しい型、前からある型の新しい欄、新しい条件、新しい except、コードと common/ の新しい日本語の文が、1 つずつ挙がる。"""
        repository.commit(
            {
                _MODULE: """
class Notice:
    text: str
    gathering: Gathering

class Gathering:
    missing: People
    none_missing: str

def told(heard):
    if heard.named:
        return 1
    if heard.is_missing:
        return "姿は無かった"
    try:
        pass
    except KeyError:
        pass
""",
                _SHARED: "waking: 目が覚めた。\n# 倒れた人の文\nfell: 倒れた。\n",
            }
        )

        assert repository.additions() == [
            "型 Gathering(missing, none_missing)",
            "欄 Notice.gathering: Gathering",
            "分岐 told: heard.is_missing",
            "例外 told: except KeyError",
            "文 fell: 倒れた。",
            "文 姿は無かった",
        ]

    def test_lists_methods_and_arguments_added_to_what_already_existed(self, repository: _Repository) -> None:
        """前からある型に足した公開メソッドは同じ名前を 1 項目にまとめ、前からある関数に足した引数と一緒に挙がる。#2620 の lets_body_rest と pass_time(travelled) と同じ形。"""
        exertions = "class UsesBody:\n    pass\nclass DoesNotUseBody:\n    pass\n"
        rests = "    def lets_body_rest(self):\n        return True\n    def _hidden(self):\n        pass\n"
        vitals = "class PersonVitals:\n    def pass_time(self, now{}):\n        pass\n"
        repository.commit({_MODULE: exertions + vitals.format("")})
        repository.git("update-ref", "refs/remotes/origin/main", "HEAD")
        repository.commit({_MODULE: exertions.replace("    pass\n", rests) + vitals.format(", *, travelled")})

        assert repository.additions() == [
            "メソッド lets_body_rest (DoesNotUseBody, UsesBody)",
            "引数 PersonVitals.pass_time(travelled)",
        ]

    def test_a_text_with_values_is_listed_as_one_text(self, repository: _Repository) -> None:
        """値を差し込む文は、断片ではなく、差し込む所を {…} にした 1 つの文として挙がる。"""
        repository.commit({_MODULE: _BEFORE + "\ndef seen(who, spot):\n    return f'{who}が{spot}にいる'\n"})

        assert repository.additions() == ["文 {…}が{…}にいる"]

    def test_moving_code_to_another_file_adds_nothing(self, repository: _Repository) -> None:
        """型と関数を別のファイルへ移しただけなら、何も挙がらない。"""
        repository.commit({_MODULE: None, "src/ai_rpg_world/game_world/domain/moved.py": _BEFORE})

        assert repository.additions() == []

    @pytest.mark.parametrize("path", ["tests/test_sample.py", "src/ai_rpg_world/infrastructure/sample.py"])
    def test_files_outside_the_watched_packages_are_ignored(self, repository: _Repository, path: str) -> None:
        """試験と、game_world・being・play_session・experiment の外のコードに型を足しても、何も挙がらない。"""
        repository.commit({path: "class Added:\n    value: int\n"})

        assert repository.additions() == []

    def test_docstrings_comments_and_domain_exceptions_are_ignored(self, repository: _Repository) -> None:
        """ドックストリング、欄の下の説明、コメント、例外の型を足しても、何も挙がらない。"""
        described = _BEFORE.replace("text: str", 'text: str\n    """欄の説明。"""')
        repository.commit(
            {_MODULE: f'"""説明。"""\n{described}\n# 覚え書き\nclass NoticeException(Exception):\n    pass\n'}
        )

        assert repository.additions() == []

    def test_what_main_removed_after_the_fork_is_ignored(self, repository: _Repository) -> None:
        """分かれたあとに main が消した型は、枝に残っていても、この PR の足したものに入らない。"""
        repository.git("switch", "-q", "-c", "topic")
        repository.commit({"README.md": "x"})
        repository.git("switch", "-q", "main")
        repository.commit({_MODULE: "x = 1\n"})
        repository.git("update-ref", "refs/remotes/origin/main", "HEAD")
        repository.git("switch", "-q", "topic")

        assert repository.additions() == []


class TestProblemsInTheBody:
    """problems_in が、本文の「足したもの」と今の差分の食い違いだけを挙げる挙動を保証する。"""

    _ITEMS = ("型 Gathering(missing)", "分岐 told: heard.kind == 'x'")

    def test_a_fully_answered_section_has_no_problem(self) -> None:
        """全部の項目が本文にあり、どの問いにも答えがあれば、何も挙がらない。改行が CRLF でも同じ。"""
        body = f"## なぜ\n\n{_filled(list(self._ITEMS))}\n\n## 試験\n"

        assert problems_in(body, list(self._ITEMS)) == []
        assert problems_in(body.replace("\n", "\r\n"), list(self._ITEMS)) == []

    def test_the_unfilled_form_is_refused_for_every_question(self) -> None:
        """ひな形を貼っただけの本文は、型の 4 つの問いと分岐の 2 つの問いが、すべて空として挙がる。"""
        problems = problems_in(section_to_fill(list(self._ITEMS)), list(self._ITEMS))

        assert len(problems) == 6
        assert all(problem.startswith("答えが空") for problem in problems)

    def test_an_item_missing_from_the_body_is_named(self) -> None:
        """本文を書いたあとに足した項目は、本文に無いものとして名前が挙がる。"""
        body = _filled([self._ITEMS[0]])

        assert problems_in(body, list(self._ITEMS)) == [f"本文に無い: `{self._ITEMS[1]}`"]

    def test_an_item_no_longer_in_the_diff_is_named(self) -> None:
        """差分から消えた項目が本文に残っていれば、今の差分に無いものとして名前が挙がる。"""
        body = _filled(list(self._ITEMS))

        (problem,) = problems_in(body, [self._ITEMS[0]])

        assert problem.startswith("今の差分に無い") and self._ITEMS[1] in problem

    def test_items_written_outside_the_section_do_not_count(self) -> None:
        """「足したもの」の外や HTML のコメントの中に書いた項目は、書いたことにならない。"""
        answered = _filled([self._ITEMS[0]]).replace("## 足したもの", "## なぜ")
        commented = f"<!--\n{_filled([self._ITEMS[0]])}\n-->"

        assert problems_in(answered, [self._ITEMS[0]]) == [f"本文に無い: `{self._ITEMS[0]}`"]
        assert problems_in(commented, [self._ITEMS[0]]) == [f"本文に無い: `{self._ITEMS[0]}`"]

    def test_the_choice_of_quotes_does_not_matter(self) -> None:
        """Python の版で引用符の選び方が違っても、同じ項目と見る。"""
        body = _filled([self._ITEMS[1]]).replace("'x'", '"x"')

        assert problems_in(body, [self._ITEMS[1]]) == []

    def test_nothing_is_asked_when_nothing_was_added(self) -> None:
        """足したものが無い PR は、欄が無くても何も挙がらない。"""
        assert problems_in("## なぜ\n", []) == []


class TestHook:
    """.claude/settings.json に書いた hook のコマンドが、gh pr create を止めるか通すかを、終了コードで答える挙動を保証する。"""

    @staticmethod
    def _run(command: str, cwd: Path, project: Path = _REPO_ROOT) -> subprocess.CompletedProcess[str]:
        settings = json.loads((_REPO_ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
        (hook,) = settings["hooks"]["PreToolUse"][0]["hooks"]
        return subprocess.run(
            ["sh", "-c", hook["command"]],
            input=json.dumps({"cwd": str(cwd), "tool_input": {"command": command}}),
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)},
            capture_output=True,
            text=True,
        )

    @staticmethod
    def _add_a_type(repository: _Repository) -> None:
        repository.commit({_MODULE: _BEFORE + "\nclass Gathering:\n    missing: str\n"})

    def test_blocks_and_shows_the_form_when_the_body_says_nothing(self, repository: _Repository) -> None:
        """型を足したのに本文に理由が無ければ、終了コード 2 で止め、足りない項目とひな形を stderr に出す。"""
        self._add_a_type(repository)

        result = self._run("gh pr create --title t --body b", repository.root)

        assert result.returncode == 2
        assert "本文に無い: `型 Gathering(missing)`" in result.stderr
        assert "試した書き方と、書けなかった理由" in result.stderr

    def test_passes_when_the_body_file_answers_everything(self, repository: _Repository) -> None:
        """--body-file の本文が全部に答えていれば通す。cd のあとに書いても、移った先の差分と本文を見る。"""
        self._add_a_type(repository)
        (repository.root / "body.md").write_text(_filled(repository.additions()), encoding="utf-8")

        answered = self._run(f"cd {repository.root} && gh pr create --title t --body-file body.md", _REPO_ROOT)
        unanswered = self._run(f"cd {repository.root} && gh pr create --title t --body b", _REPO_ROOT)

        assert (answered.returncode, answered.stderr) == (0, "")
        assert unanswered.returncode == 2

    _UNREADABLE = (
        "--body \"$(cat <<'EOF'\n## なぜ\n足した。\nEOF\n)\"",
        "--body \"$(cat <<'EOF'\n5\" の板と don't\nEOF\n)\"",
        '--body "$BODY"',
        '--body-file "$PWD/body.md"',
        "--body-file ~/body.md",
        "--body-file -",
        """--body "$(printf "it's")" """,
        "--fill",
        "--body-file new.md",
    )

    @pytest.mark.parametrize("arguments", _UNREADABLE)
    def test_blocks_a_body_it_cannot_read_and_asks_for_a_file(self, repository: _Repository, arguments: str) -> None:
        """足したものがあるのに、コマンドの置き換え、変数、標準入力などで本文を読めないときは、「本文に無い」ではなく、ファイルで渡すよう言って止め、ひな形も見せる。"""
        self._add_a_type(repository)

        result = self._run(f"gh pr create --title t {arguments}", repository.root)

        assert result.returncode == 2
        assert "hook が本文を読めないので、ファイルに書いて --body-file に絶対パスで渡してください" in result.stderr
        assert "`型 Gathering(missing)`" in result.stderr
        assert "本文に無い" not in result.stderr

    @pytest.mark.parametrize("arguments", _UNREADABLE)
    def test_passes_an_unreadable_body_when_nothing_was_added(self, repository: _Repository, arguments: str) -> None:
        """足したものが無ければ、本文を読めなくても通す。"""
        repository.commit({"README.md": "x"})

        assert self._run(f"gh pr create --title t {arguments}", repository.root).returncode == 0

    @pytest.mark.parametrize("text", ["run gh pr create by hand", "it's done. then run gh pr create by hand"])
    def test_a_note_mentioning_the_command_is_not_blocked(self, repository: _Repository, text: str) -> None:
        """ヒアドキュメントで書く文の中に gh pr create とあるだけのコマンドは、PR を作らないので通す。"""
        self._add_a_type(repository)

        result = self._run(f"cat > note.md <<'EOF'\n{text}\nEOF\n", repository.root)

        assert (result.returncode, result.stderr) == (0, "")

    def test_a_command_after_writing_the_body_is_still_seen(self, repository: _Repository) -> None:
        """本文をヒアドキュメントで書いてから同じコマンドで gh pr create をすると、本文のファイルはまだ無いので止める。"""
        self._add_a_type(repository)

        result = self._run(
            "cat > body.md <<EOF\nit's done\nEOF\ngh pr create --title t --body-file body.md", repository.root
        )

        assert result.returncode == 2
        assert "hook が本文を読めない" in result.stderr

    @pytest.mark.parametrize("arguments", ["--repo other/repository", "--head another-branch"])
    def test_leaves_another_repository_or_branch_to_ci(self, repository: _Repository, arguments: str) -> None:
        """別のリポジトリや枝を指した PR は、今いる枝の差分では判断できないので通す。"""
        self._add_a_type(repository)

        assert self._run(f"gh pr create --title t --body b {arguments}", repository.root).returncode == 0

    def test_passes_without_a_section_when_nothing_was_added(self, repository: _Repository) -> None:
        """足したものが無ければ、本文に欄が無くても通す。"""
        repository.commit({"README.md": "x"})

        assert self._run("gh pr create --title t --body b", repository.root).returncode == 0

    def test_compares_with_the_base_given_to_the_command(self, repository: _Repository) -> None:
        """積み上げた PR は --base の枝と比べるので、下の PR が足した型は挙がらない。"""
        self._add_a_type(repository)
        repository.git("update-ref", "refs/remotes/origin/lower", "HEAD")
        repository.commit({"README.md": "x"})

        assert self._run("gh pr create --base lower --title t --body b", repository.root).returncode == 0

    def test_a_broken_or_missing_script_does_not_block(self, repository: _Repository, tmp_path: Path) -> None:
        """差を取れないときや、古い枝でスクリプトが無いときは、止める終了コード 2 を返さない。CI が同じ検査をする。"""
        outside_git = self._run("gh pr create --body b", Path("/"))
        without_script = self._run("gh pr create --body b", repository.root, project=tmp_path / "old")

        assert outside_git.returncode == 1
        assert without_script.returncode == 0
