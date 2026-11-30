import numpy as np
import pandas as pd

from predictlock.features.dataset import DATASET_COLUMNS, LABEL, WEIGHT
from predictlock.features.state import STATE_COLUMNS, TIME_COLUMN, StateField, state_column
from predictlock.teams import Team

SNAPSHOT_TIMES = (180, 360, 540, 720, 900, 1200)


def synthetic_dataset(matches: int = 400, seed: int = 0) -> pd.DataFrame:
    generator = np.random.default_rng(seed)
    rows = []
    for index in range(matches):
        strength = generator.normal(0, 1)
        hidden_king_won = bool(generator.random() < 1 / (1 + np.exp(-2 * strength)))
        for time_s in SNAPSHOT_TIMES:
            rows.append(_row(index, time_s, strength, hidden_king_won, generator))
    dataset = pd.DataFrame(rows)
    dataset[WEIGHT] = 1.0 / dataset.groupby("match_id")["match_id"].transform("size")
    return dataset[DATASET_COLUMNS]


def _row(
    index: int, time_s: int, strength: float, hidden_king_won: bool, generator: np.random.Generator
) -> dict[str, object]:
    row: dict[str, object] = {column: 0 for column in STATE_COLUMNS}
    total = 2_000 * time_s / 60
    lead = strength * total * 0.04 + generator.normal(0, total * 0.02)
    row[TIME_COLUMN] = time_s
    row[state_column(Team.HIDDEN_KING, StateField.NET_WORTH)] = int(total / 2 + lead / 2)
    row[state_column(Team.ARCHMOTHER, StateField.NET_WORTH)] = int(total / 2 - lead / 2)
    for team in Team:
        row[state_column(team, StateField.KILLS)] = int(generator.poisson(time_s / 60))
        row[state_column(team, StateField.ALIVE)] = int(generator.integers(3, 7))
    row["match_id"] = 1000 + index
    row["start_time"] = pd.Timestamp("2026-11-01", tz="UTC") + pd.Timedelta(minutes=10 * index)
    row[LABEL] = hidden_king_won
    return row
