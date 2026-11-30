from dataclasses import dataclass

import pandas as pd

TRAIN_SHARE = 0.70
CALIBRATION_SHARE = 0.15


@dataclass(frozen=True)
class Split:
    train: pd.DataFrame
    calibration: pd.DataFrame
    test: pd.DataFrame

    def boundaries(self) -> dict[str, str]:
        return {
            "train_start": _first_start(self.train),
            "calibration_start": _first_start(self.calibration),
            "test_start": _first_start(self.test),
            "test_end": self.test["start_time"].max().isoformat(),
        }

    def match_counts(self) -> dict[str, int]:
        return {
            "train": self.train["match_id"].nunique(),
            "calibration": self.calibration["match_id"].nunique(),
            "test": self.test["match_id"].nunique(),
        }


def time_split(dataset: pd.DataFrame, train: float = TRAIN_SHARE, calibration: float = CALIBRATION_SHARE) -> Split:
    if train <= 0 or calibration <= 0 or train + calibration >= 1:
        raise ValueError(f"shares must be positive and leave room for a test set: {train}, {calibration}")
    ordered = _matches_by_start(dataset)
    train_end = round(len(ordered) * train)
    calibration_end = train_end + round(len(ordered) * calibration)
    return Split(
        train=_rows_of(dataset, ordered[:train_end]),
        calibration=_rows_of(dataset, ordered[train_end:calibration_end]),
        test=_rows_of(dataset, ordered[calibration_end:]),
    )


def _matches_by_start(dataset: pd.DataFrame) -> list[int]:
    starts = dataset.groupby("match_id")["start_time"].first().reset_index()
    return starts.sort_values(["start_time", "match_id"])["match_id"].tolist()


def _rows_of(dataset: pd.DataFrame, match_ids: list[int]) -> pd.DataFrame:
    return dataset[dataset["match_id"].isin(match_ids)].reset_index(drop=True)


def _first_start(rows: pd.DataFrame) -> str:
    return rows["start_time"].min().isoformat()
