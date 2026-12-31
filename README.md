# PredictLock

**[Open the live demo](https://fnovitsk.github.io/PredictLock/)**: six real matches in the full dashboard, with nothing to install.

A local web app that predicts Deadlock match outcomes and shows how win probability shifts between Hidden King and Archmother over a match. It can replay a finished match, follow a live match by ID, or follow your own current game on a second monitor. Data comes from the community [deadlock-api](https://api.deadlock-api.com/docs).

![Replay dashboard for match 143507762](docs/screenshots/replay-dashboard.jpg)

## Quick start

The app needs a trained model, and the model needs match data, so the first run takes these steps. Each one is described in full further down.

1. Install the backend and frontend (see **Setup**).
2. Download matches. 10,000 matches take about 75 minutes; a smaller `--target` is quicker but gives a weaker model. From `backend`:
   ```powershell
   .venv\Scripts\python -m predictlock.ingest download --target 10000
   ```
3. Build the dataset, train the logistic model, and make it current. `list` shows the version name to promote:
   ```powershell
   .venv\Scripts\python -m predictlock.model features
   ```
   ```powershell
   .venv\Scripts\python -m predictlock.model train --kind logistic
   ```
   ```powershell
   .venv\Scripts\python -m predictlock.model list
   ```
   ```powershell
   .venv\Scripts\python -m predictlock.model promote <version>
   ```
4. Start the server from `backend`:
   ```powershell
   .venv\Scripts\python -m predictlock.server
   ```
5. In a second terminal, start the frontend from `frontend`:
   ```powershell
   npm run dev
   ```
6. Open `http://localhost:5173` and enter a match ID.

## Using the app

Type a match ID into **Match ID** and press **Open**. A finished match opens as a replay. If the match is still being played, the app follows it live instead. You can also link straight to a match with `?match=<id>`. To follow your own game, type the match ID the game shows during the match.

The first time a finished match is opened, it's downloaded from deadlock-api, which takes a few seconds. After that it loads from the cache in `data/replay/`. Full data for a finished match can take from a few minutes to several hours to appear after the match ends.

### Header
Both teams' heroes with each player's kills, deaths, assists and souls, the match length, the winner and the team kill score. Click a portrait to hide or show that player's line in the player stats chart.

### Win probability and biggest swings

![Win probability chart with a hover tooltip and the biggest swings list](docs/screenshots/probability-tooltip.jpg)

The main chart shows Hidden King's chance to win over the match. It's shaded orange while Hidden King is favored and blue while Archmother is.

- **Hover** anywhere on the chart to see the time, the favored team's percentage, how much it moved in the last 30 seconds, and the kills and objectives near that moment.
- **Markers:** objectives and Mid Boss kills appear along the top and bottom on the side of the team that took them, and kills appear in the strip under the chart. The **Objectives**, **Mid Boss**, **Kills** and **Swings** buttons turn each kind on and off.
- **Biggest swings:** the five largest moves in win probability, numbered on the chart and listed on the right with their likely cause.

### Souls lead
Under the main chart, on the same time axis: the difference in total souls between the teams, orange when Hidden King is ahead and blue when Archmother is.

### Player stats

![Player stats chart showing every player's souls over time](docs/screenshots/player-stats.jpg)

One line per player in that hero's color. **Stat** picks souls, kills, level, damage or healing. **Show** picks all players, one team or none, and the header portraits hide or show single players.

### Scoreboard

![Scoreboard with abilities, stats and items for every player](docs/screenshots/scoreboard.jpg)

Each player's ability upgrades, kills, deaths and assists, souls, level, last hits, denies, damage, objective damage, healing and items. The slider at the bottom shows the scoreboard at any moment of the match instead of at the end. (Player names are blurred in this screenshot.)

### Live matches
A live match uses the same dashboard and updates every few seconds as data arrives. The header shows how long ago the latest data came in. deadlock-api lets each IP start following only 6 new live matches an hour, and a match's first minutes can show "waiting for the broadcast relay" before data starts.

## Setup

Requires Python 3.12. From the `backend` folder:

```powershell
py -3.12 -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install -e ".[dev,notebooks]"
```

Copy `.env.example` to `.env`. `DEADLOCK_API_KEY` is optional: no endpoint the app uses requires a key.

The frontend needs Node.js 22.12 or newer. From the `frontend` folder:

```powershell
npm install
```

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

From the `frontend` folder:

```powershell
npm run lint
```
```powershell
npm run format:check
```
```powershell
npm run build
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

## Server

Serves the replay timeline to the frontend. It needs a promoted model (see **Model**). From the `backend` folder:

```powershell
.venv\Scripts\python -m predictlock.server
```

It listens on `http://127.0.0.1:8000` (`--host` and `--port` change that) and loads the current model once at startup, so restart it after a `promote`. `--data-dir` and `--models-dir` work as in the other commands.

- `GET /api/matches/{match_id}/timeline` returns a finished match's `p_hidden_king_win` curve with its objective and mid boss markers. The match is fetched from deadlock-api the first time and cached in `data/replay/`. A match that isn't available yet gives 404, a Street Brawl match 422, no promoted model 503, and a deadlock-api failure 502. The body's `detail` holds an `error` code and a `message`.
- `GET /api/model` returns the current model's version and test scores.

## Frontend

A React, Vite and TypeScript app. Start the server first, then, from the `frontend` folder:

```powershell
npm run dev
```

Open `http://localhost:5173`. The dev server passes `/api` requests to the backend at `127.0.0.1:8000`.

## Demo site

The [live demo](https://fnovitsk.github.io/PredictLock/) is the same dashboard built without a backend. It reads static files from `frontend/demo/`, shows hero names instead of player names, and has no match lookup or live mode. A push to `main` that changes `frontend/` deploys it to GitHub Pages.

To refresh its data, for example after promoting a new model, run this from the `backend` folder:

```powershell
.venv\Scripts\python -m predictlock.demo 143507762 143449810 140885801 139895750 140242907 143787450
```

The matches on the landing page are listed in `frontend/src/demo/featured.ts`. To run the demo locally, from the `frontend` folder:

```powershell
npm run dev:demo
```

## Notebooks

Exploration notebooks live in `notebooks/` and use a kernel named `predictlock`. Register it once, inside the venv only, from the `backend` folder:

```powershell
.venv\Scripts\python -m ipykernel install --sys-prefix --name predictlock --display-name "PredictLock (3.12)"
```

Then, from the project root:

```powershell
backend\.venv\Scripts\jupyter lab notebooks
```
