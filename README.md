# PredictLock

A local web app that predicts Deadlock match outcomes and shows how win probability shifts between Hidden King and Archmother over a match. It can replay a finished match, follow a live match by ID, or follow your own current game on a second monitor. Data comes from the community [deadlock-api](https://api.deadlock-api.com/docs).

## Setup

Requires Python 3.12. From the `backend` folder:

```powershell
py -3.12 -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install -e ".[dev,notebooks]"
```

Copy `.env.example` to `.env`. `DEADLOCK_API_KEY` is optional: no endpoint the app uses requires a key.

## Checks

From the `backend` folder:

```powershell
.venv\Scripts\python -m pytest
```
```powershell
.venv\Scripts\ruff check .
```
```powershell
.venv\Scripts\ruff format --check .
```

## Ingestion

Downloads standard matches from deadlock-api into `data/` and converts them to parquet tables. From the `backend` folder:

```powershell
.venv\Scripts\python -m predictlock.ingest download --target 10000
```

The window starts at the latest big patch, or at `--since YYYY-MM-DD` (UTC). It ends 12 hours ago and is split into slices (`--slice-hours`, 1 by default). Re-running the same command resumes an interrupted download.

```powershell
.venv\Scripts\python -m predictlock.ingest status
```
```powershell
.venv\Scripts\python -m predictlock.ingest reparse
```

`status` shows the plan and row counts. `reparse` rebuilds every parquet table from the raw files in `data/raw/`.

## Model

Builds the training dataset from the parquet tables, then trains, compares and saves win-probability models in `models/`. From the `backend` folder:

```powershell
.venv\Scripts\python -m predictlock.model features
```
```powershell
.venv\Scripts\python -m predictlock.model train --kind logistic
```

`features` builds the dataset cache in `data/features/` (`--refresh` forces a rebuild). `train --kind logistic|lightgbm` trains on the oldest 70% of matches, then prints the test-set scores next to the baselines and the current model. It saves the model under a new version, but doesn't make it current.

```powershell
.venv\Scripts\python -m predictlock.model list
```
```powershell
.venv\Scripts\python -m predictlock.model promote <version>
```

`list` shows the saved versions and marks the current one with `*`. `promote` makes a version the current model, which is the one the app uses.

## Retraining

One command downloads fresh matches, retrains both models, and offers to promote the better one. From the `backend` folder:

```powershell
.venv\Scripts\python -m predictlock.retrain
```

Each run downloads into its own folder, `data/runs/<YYYYMMDD>/`, with the same `--target`, `--since` and `--slice-hours` options as `ingest download`. Re-running on the same day resumes that day's download. The command trains the logistic and LightGBM models and prints their scores next to the baselines and the current model. It promotes the one with the lower test log loss only after you answer `y`. `--yes` promotes without asking.

## Notebooks

Exploration notebooks live in `notebooks/` and use a kernel named `predictlock`. Register it once, inside the venv only, from the `backend` folder:

```powershell
.venv\Scripts\python -m ipykernel install --sys-prefix --name predictlock --display-name "PredictLock (3.12)"
```

Then, from the project root:

```powershell
backend\.venv\Scripts\jupyter lab notebooks
```
