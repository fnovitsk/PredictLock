from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

import pyarrow as pa

from predictlock.ingest.schemas import (
    GOLD_SOURCE_FIELDS,
    PLAYER_FINAL_FIELDS,
    SNAPSHOT_FIELDS,
    TABLES,
)
from predictlock.teams import BULK_TEAM_LABELS, Team, opponent

Match = dict[str, Any]
Row = dict[str, Any]


def parse_matches(matches: Iterable[Match]) -> dict[str, pa.Table]:
    rows: dict[str, list[Row]] = {name: [] for name in TABLES}
    for match in matches:
        rows["matches"].append(match_row(match))
        rows["players"].extend(player_rows(match))
        rows["player_stats"].extend(player_stats_rows(match))
        rows["deaths"].extend(death_rows(match))
        rows["items"].extend(item_rows(match))
        rows["objectives"].extend(objective_rows(match))
        rows["mid_boss"].extend(mid_boss_rows(match))
    return {name: pa.Table.from_pylist(rows[name], schema=schema) for name, schema in TABLES.items()}


def match_row(match: Match) -> Row:
    leave_times = [p["abandon_match_time_s"] for p in match["players"] if p.get("abandon_match_time_s", 0) > 0]
    return {
        "match_id": match["match_id"],
        "start_time": _start_time(match["start_time"]),
        "duration_s": match["duration_s"],
        "winning_team": BULK_TEAM_LABELS.get(match["winning_team"]),
        "match_outcome": match.get("match_outcome"),
        "match_mode": match.get("match_mode"),
        "average_badge": match.get("average_badge"),
        "not_scored": match.get("not_scored"),
        "low_pri_pool": match.get("low_pri_pool"),
        "new_player_pool": match.get("new_player_pool"),
        "leaver_count": len(leave_times),
        "first_leave_s": min(leave_times, default=None),
    }


def player_rows(match: Match) -> list[Row]:
    return [
        {
            "match_id": match["match_id"],
            "player_slot": player["player_slot"],
            "team": _team(player["team"]),
            "hero_id": player["hero_id"],
            "assigned_lane": player.get("assigned_lane"),
            "abandon_match_time_s": _positive_or_none(player.get("abandon_match_time_s")),
            **{name: player.get(name) for name in PLAYER_FINAL_FIELDS},
        }
        for player in match["players"]
    ]


def player_stats_rows(match: Match) -> list[Row]:
    return [
        {
            "match_id": match["match_id"],
            "player_slot": player["player_slot"],
            "time_stamp_s": snapshot["time_stamp_s"],
            **{name: snapshot.get(name) for name in SNAPSHOT_FIELDS + GOLD_SOURCE_FIELDS},
        }
        for player in match["players"]
        for snapshot in player.get("stats", [])
    ]


def death_rows(match: Match) -> list[Row]:
    teams = {player["player_slot"]: _team(player["team"]) for player in match["players"]}
    return [
        {
            "match_id": match["match_id"],
            "victim_slot": player["player_slot"],
            "killer_slot": death.get("killer_player_slot"),
            "by_enemy_hero": teams.get(death.get("killer_player_slot")) == opponent(teams[player["player_slot"]]),
            "game_time_s": death["game_time_s"],
            "death_duration_s": death.get("death_duration_s"),
            "time_to_kill_s": death.get("time_to_kill_s"),
            **_position("death", death.get("death_pos")),
            **_position("killer", death.get("killer_pos")),
        }
        for player in match["players"]
        for death in player.get("death_details", [])
    ]


def item_rows(match: Match) -> list[Row]:
    return [
        {
            "match_id": match["match_id"],
            "player_slot": player["player_slot"],
            "item_id": item["item_id"],
            "game_time_s": item["game_time_s"],
            "sold_time_s": _positive_or_none(item.get("sold_time_s")),
            "flags": item.get("flags"),
            "upgrade_id": item.get("upgrade_id"),
            "upgrade_info": item.get("upgrade_info"),
            "imbued_ability_id": item.get("imbued_ability_id"),
            "net_worth_at_buy": item.get("net_worth_at_buy"),
        }
        for player in match["players"]
        for item in player.get("items", [])
    ]


def objective_rows(match: Match) -> list[Row]:
    rows = []
    for objective in match.get("objectives", []):
        owner = _team(objective["team"])
        destroyed_time = _positive_or_none(objective.get("destroyed_time_s"))
        rows.append(
            {
                "match_id": match["match_id"],
                "objective": objective["team_objective"],
                "owner_team": owner,
                "destroyer_team": opponent(owner) if destroyed_time is not None else None,
                "destroyed_time_s": destroyed_time,
                "first_damage_time_s": _positive_or_none(objective.get("first_damage_time_s")),
                "creep_damage": objective.get("creep_damage"),
                "player_damage": objective.get("player_damage"),
                "player_spirit_damage": objective.get("player_spirit_damage"),
            }
        )
    return rows


def mid_boss_rows(match: Match) -> list[Row]:
    return [
        {
            "match_id": match["match_id"],
            "destroyed_time_s": boss["destroyed_time_s"],
            "team_killed": _team(boss["team_killed"]),
            "team_claimed": _team(boss["team_claimed"]),
        }
        for boss in match.get("mid_boss", [])
    ]


def _team(label: str) -> Team:
    return BULK_TEAM_LABELS[label]


def _start_time(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def _positive_or_none(value: int | None) -> int | None:
    return value if value else None


def _position(prefix: str, position: list[float] | None) -> Row:
    x, y, z = position if position else (None, None, None)
    return {f"{prefix}_x": x, f"{prefix}_y": y, f"{prefix}_z": z}
