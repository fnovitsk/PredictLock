import pyarrow as pa

SNAPSHOT_FIELDS = (
    "net_worth",
    "gold_player",
    "gold_player_orbs",
    "gold_lane_creep_orbs",
    "gold_neutral_creep_orbs",
    "gold_boss",
    "gold_boss_orb",
    "gold_treasure",
    "gold_denied",
    "gold_death_loss",
    "gold_lane_creep",
    "gold_neutral_creep",
    "kills",
    "deaths",
    "assists",
    "creep_kills",
    "neutral_kills",
    "possible_creeps",
    "creep_damage",
    "player_damage",
    "neutral_damage",
    "boss_damage",
    "denies",
    "player_healing",
    "ability_points",
    "self_healing",
    "player_damage_taken",
    "max_health",
    "weapon_power",
    "tech_power",
    "shots_hit",
    "shots_missed",
    "damage_absorbed",
    "absorption_provided",
    "hero_bullets_hit",
    "hero_bullets_hit_crit",
    "heal_prevented",
    "heal_lost",
    "damage_mitigated",
    "level",
    "player_barriering",
    "teammate_healing",
    "teammate_barriering",
    "self_damage",
    "bullet_kills",
    "melee_kills",
    "ability_kills",
    "headshot_kills",
)
GOLD_SOURCES = (
    "players",
    "lane_creeps",
    "neutrals",
    "bosses",
    "treasure",
    "assists",
    "denies",
    "team_bonus",
    "ability_assassinate",
    "item_trophy_collector",
    "item_cultist_sacrifice",
    "breakable",
    "item_goose_egg",
)
GOLD_SOURCE_MEASURES = ("kills", "damage", "gold", "gold_orbs")
GOLD_SOURCE_FIELDS = tuple(
    f"gold_source_{source}_{measure}" for source in GOLD_SOURCES for measure in GOLD_SOURCE_MEASURES
)
PLAYER_FINAL_FIELDS = (
    "kills",
    "deaths",
    "assists",
    "net_worth",
    "last_hits",
    "denies",
    "ability_points",
    "player_level",
)

MATCHES = pa.schema(
    [
        ("match_id", pa.int64()),
        ("start_time", pa.timestamp("s", tz="UTC")),
        ("duration_s", pa.int32()),
        ("winning_team", pa.string()),
        ("match_outcome", pa.string()),
        ("match_mode", pa.string()),
        ("average_badge", pa.int16()),
        ("not_scored", pa.bool_()),
        ("low_pri_pool", pa.bool_()),
        ("new_player_pool", pa.bool_()),
        ("leaver_count", pa.int8()),
        ("first_leave_s", pa.int32()),
    ]
)

PLAYERS = pa.schema(
    [
        ("match_id", pa.int64()),
        ("player_slot", pa.int8()),
        ("team", pa.string()),
        ("hero_id", pa.int32()),
        ("assigned_lane", pa.int8()),
        ("abandon_match_time_s", pa.int32()),
        *((name, pa.int32()) for name in PLAYER_FINAL_FIELDS),
    ]
)

PLAYER_STATS = pa.schema(
    [
        ("match_id", pa.int64()),
        ("player_slot", pa.int8()),
        ("time_stamp_s", pa.int32()),
        *((name, pa.int64()) for name in SNAPSHOT_FIELDS + GOLD_SOURCE_FIELDS),
    ]
)

DEATHS = pa.schema(
    [
        ("match_id", pa.int64()),
        ("victim_slot", pa.int8()),
        ("killer_slot", pa.int8()),
        ("by_enemy_hero", pa.bool_()),
        ("game_time_s", pa.int32()),
        ("death_duration_s", pa.int32()),
        ("time_to_kill_s", pa.float64()),
        ("death_x", pa.float64()),
        ("death_y", pa.float64()),
        ("death_z", pa.float64()),
        ("killer_x", pa.float64()),
        ("killer_y", pa.float64()),
        ("killer_z", pa.float64()),
    ]
)

ITEMS = pa.schema(
    [
        ("match_id", pa.int64()),
        ("player_slot", pa.int8()),
        ("item_id", pa.int64()),
        ("game_time_s", pa.int32()),
        ("sold_time_s", pa.int32()),
        ("flags", pa.int32()),
        ("upgrade_id", pa.int64()),
        ("upgrade_info", pa.int64()),
        ("imbued_ability_id", pa.int64()),
        ("net_worth_at_buy", pa.int32()),
    ]
)

OBJECTIVES = pa.schema(
    [
        ("match_id", pa.int64()),
        ("objective", pa.string()),
        ("owner_team", pa.string()),
        ("destroyer_team", pa.string()),
        ("destroyed_time_s", pa.int32()),
        ("first_damage_time_s", pa.int32()),
        ("creep_damage", pa.int64()),
        ("player_damage", pa.int64()),
        ("player_spirit_damage", pa.int64()),
    ]
)

MID_BOSS = pa.schema(
    [
        ("match_id", pa.int64()),
        ("destroyed_time_s", pa.int32()),
        ("team_killed", pa.string()),
        ("team_claimed", pa.string()),
    ]
)

TABLES: dict[str, pa.Schema] = {
    "matches": MATCHES,
    "players": PLAYERS,
    "player_stats": PLAYER_STATS,
    "deaths": DEATHS,
    "items": ITEMS,
    "objectives": OBJECTIVES,
    "mid_boss": MID_BOSS,
}
