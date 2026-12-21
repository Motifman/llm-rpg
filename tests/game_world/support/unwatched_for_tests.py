"""倒れた・死んだ・襲ったことを誰に届けるかを見ない試験のための、起きた場所。"""

from __future__ import annotations

from ai_rpg_world.game_world.domain.perception.people_present import PeopleWhoWereThere
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot

UNWATCHED = WhereItHappened(location=NotAtSpot(), present=PeopleWhoWereThere())
