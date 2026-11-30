import argparse
import asyncio
import gzip
import json
import time
from pathlib import Path

import httpx

BASE_URL = "https://api.deadlock-api.com/v1/matches/demo/live/query"
USER_AGENT = "predictlock-client/0.1"

OBJECTIVE_COLUMNS = (
    'tick, entity_index, delta_type, "m_iTeamNum", "m_iLane", "m_lifeState", "m_iHealth", "m_iMaxHealth", '
    '"CBodyComponent__m_cellX", "CBodyComponent__m_cellY", "CBodyComponent__m_vecX", "CBodyComponent__m_vecY"'
)

QUERIES = {
    "controllers": (
        'SELECT tick, entity_index, delta_type, "m_iTeamNum", "m_iConnected", "m_hHeroPawn", '
        '"m_PlayerDataGlobal__m_nHeroID", "m_PlayerDataGlobal__m_iLevel", "m_PlayerDataGlobal__m_flRespawnTime", '
        '"m_PlayerDataGlobal__m_iGoldNetWorth", "m_PlayerDataGlobal__m_iAPNetWorth", '
        '"m_PlayerDataGlobal__m_iPlayerKills", "m_PlayerDataGlobal__m_iPlayerAssists", '
        '"m_PlayerDataGlobal__m_iDeaths", "m_PlayerDataGlobal__m_iLastHits", "m_PlayerDataGlobal__m_iDenies", '
        '"m_PlayerDataGlobal__m_bAlive", "m_PlayerDataGlobal__m_iCreepGold", "m_PlayerDataGlobal__m_iCreepGoldNeutral" '
        "FROM CCitadelPlayerController"
    ),
    "game_rules": (
        'SELECT tick, delta_type, "m_pGameRules__m_flGameStartTime", "m_pGameRules__m_eGameState", '
        '"m_pGameRules__m_bGamePaused", "m_pGameRules__m_bServerPaused", "m_pGameRules__m_nTotalPausedTicks", '
        '"m_pGameRules__m_nPauseStartTick", "m_pGameRules__m_iWinningTeam", "m_pGameRules__m_iMidbossKillCount", '
        '"m_pGameRules__m_iAmberRejuvCount", "m_pGameRules__m_iSapphireRejuvCount", '
        '"m_pGameRules__m_tNextMidBossSpawnTime" FROM CCitadelGameRulesProxy'
    ),
    "teams": (
        'SELECT tick, entity_index, delta_type, "m_iTeamNum", "m_iScore", "m_flBaseObjectiveHealth", '
        '"m_nBaseGuardianLanesCleared", "m_nBossesAlive" FROM CCitadelTeam'
    ),
    "trooper_boss": f"SELECT {OBJECTIVE_COLUMNS} FROM CNPC_TrooperBoss",
    "boss_tier2": f"SELECT {OBJECTIVE_COLUMNS} FROM CNPC_Boss_Tier2",
    "barrack_boss": f"SELECT {OBJECTIVE_COLUMNS} FROM CNPC_BarrackBoss",
    "boss_tier3": f"SELECT {OBJECTIVE_COLUMNS} FROM CNPC_Boss_Tier3",
    "boss_tier3_core": (
        'SELECT tick, entity_index, delta_type, "m_iTeamNum", "m_lifeState", "m_iHealth", "m_iMaxHealth" '
        "FROM CNPC_Boss_Tier3Core"
    ),
    "mid_boss": (
        'SELECT tick, entity_index, delta_type, "m_iTeamNum", "m_lifeState", "m_iHealth", "m_iMaxHealth" '
        "FROM CNPC_MidBoss"
    ),
    "boss_killed": "SELECT * FROM BossKilledEvent",
    "rejuv_status": "SELECT * FROM RejuvStatusEvent",
    "game_over": "SELECT * FROM GameOverEvent",
    "hero_killed": "SELECT * FROM HeroKilledEvent",
    "objective_mask": "SELECT * FROM ObjectiveMaskEvent",
    "union_test": (
        "SELECT tick, 'boss_killed' AS source FROM BossKilledEvent "
        "UNION ALL SELECT tick, 'rejuv_status' AS source FROM RejuvStatusEvent"
    ),
}


async def record_stream(
    client: httpx.AsyncClient, match_id: int, name: str, query: str, out_dir: Path, stop: asyncio.Event
) -> None:
    path = out_dir / f"{name}.ndjson.gz"
    log_path = out_dir / f"{name}.log"
    attempt = 0
    with gzip.open(path, "at", encoding="utf-8") as out, log_path.open("a", encoding="utf-8") as log:
        while not stop.is_set():
            attempt += 1
            event = "message"
            log.write(f"{time.time():.3f} connect attempt {attempt}\n")
            log.flush()
            try:
                async with client.stream("GET", BASE_URL, params={"match_id": match_id, "query": query}) as response:
                    log.write(f"{time.time():.3f} status {response.status_code}\n")
                    log.flush()
                    if response.status_code != 200:
                        body = (await response.aread()).decode("utf-8", "replace")[:500]
                        log.write(f"{time.time():.3f} body {body}\n")
                        out.write(json.dumps({"t": time.time(), "e": "http_error", "status": response.status_code, "d": body}) + "\n")
                        out.flush()
                        await asyncio.sleep(30)
                        continue
                    async for line in response.aiter_lines():
                        if stop.is_set():
                            break
                        if line.startswith("event:"):
                            event = line[6:].strip()
                        elif line.startswith("data:"):
                            out.write(json.dumps({"t": time.time(), "e": event, "d": line[5:].strip()}) + "\n")
                            if event in ("status", "error"):
                                out.flush()
                            if event == "error" and "Invalid query" in line:
                                log.write(f"{time.time():.3f} invalid query, giving up\n")
                                return
                            if name == "game_over" and event not in ("status", "error"):
                                stop.set()
                    log.write(f"{time.time():.3f} stream ended\n")
            except (httpx.HTTPError, OSError) as error:
                log.write(f"{time.time():.3f} error {type(error).__name__}: {error}\n")
            log.flush()
            out.flush()
            await asyncio.sleep(5)


async def record(match_id: int, out_dir: Path, max_minutes: float, names: list[str]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    stop = asyncio.Event()
    timeout = httpx.Timeout(30.0, read=180.0)
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=timeout) as client:
        tasks = [
            asyncio.create_task(record_stream(client, match_id, name, QUERIES[name], out_dir, stop))
            for name in names
        ]
        try:
            await asyncio.wait_for(stop.wait(), timeout=max_minutes * 60)
            await asyncio.sleep(20)
        except TimeoutError:
            pass
        stop.set()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("match_id", type=int)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-minutes", type=float, default=75.0)
    parser.add_argument("--streams", nargs="*", default=list(QUERIES))
    args = parser.parse_args()
    asyncio.run(record(args.match_id, args.out, args.max_minutes, args.streams))


if __name__ == "__main__":
    main()
