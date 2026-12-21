"""隔壁が降りて、しばらくして自分で上がる。誰が降ろしたかは残らない。

## なぜ妨害が要るか

run 011 のクルーには、**インポスターを疑う理由が生まれなかった**。仕事は
各自の持ち場で完結し、誰かが居ないことに意味が無い。モリはクゼを正しく
名指したが、根拠は「近くに居た」だけだった。

妨害は「誰かが世界に手を加えた」という**否定しようのない事実**を置く。
犯人は分からないが、起きたことは全員が知る。そこから初めて「あのとき誰が
どこに居たか」が意味を持つ。

## この妨害の形

手元の制御端末を操作すると、観測室から医務室・通信室へ出る二つの隔壁が
同時に降りる。観測室は一時的に孤立するが、しばらくすると自分で上がる。

- **誰が降ろしたかは伝わらない。** 扉が降りた事実と、盤を操作した行為は
  別のイベントで、前者に行為者が乗らない
- **降りた事実は両側の部屋に伝わる。** さらにその隣にも「遠くで何かが動く
  音がした」として届く
- **放っておいても直る。** クルーが対処しなくても負けない (妨害B)。
  無視すると負ける妨害A は別に作る

## engine には妨害という概念が無い

書いたのはシナリオ JSON だけで、engine のコードは 1 行も足していない。
使ったのは資源の再生 (survival_island_v2 の流木・椰子) と同じ仕組みで、
engine が知っているのは「記録した手番から N 経過したか」だけ。

    流木の山: 採ると last_harvest_tick を記録 → 16 手番後にまた採れる
    隔壁:     降ろすと sealed_at_tick を記録 → 4 手番後にまた上がる
"""

from __future__ import annotations

from pathlib import Path

_DRILL = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"


class TestTheDeclaredSoundStaysTrue:
    """扉の音の通りが、宣言と食い違わない。"""

    def test_the_sealable_door_declares_no_sound_override(self) -> None:
        """降ろせる扉には ``sound_permeability`` の上書きを書かない。

        ``Passage.with_state`` は状態が変わると上書きを捨て、kind と state の
        既定値に戻す。上書きを宣言した扉を一度開閉すると、**作家が書いた値が
        黙って失われて二度と戻らない** (#967)。

        直すのは #967 の仕事で、この妨害はそれに依存しない。**宣言しなければ
        失うものが無い**ので、ここでは書かないことを仕様として固定する。
        """
        import json

        data = json.loads(_DRILL.read_text(encoding="utf-8"))
        door = next(conn for conn in data["connections"] if conn["id"] == "observatory_to_medbay")

        assert door["passage"]["kind"] == "DOOR"
        assert "sound_permeability" not in door["passage"]
        assert "traversable" not in door["passage"]
