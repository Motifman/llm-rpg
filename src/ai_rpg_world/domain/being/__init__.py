"""Being のうち、まだ ``ai_rpg_world.being`` へ移していない部品 (#1469)。

Being 集約、人柄 (``Persona``)、``BeingId``、所属 (``BeingAttachment``) は ``ai_rpg_world.being.domain`` にある。ここに
残るのは snapshot・codec・リポジトリのインタフェースと、移した先の例外を見せるだけのモジュールで、移し替えの PR ごとに減らす。
"""
