# Football Match Intelligence v1.0

A Streamlit dashboard for analysing historical football matches with StatsBomb Open Data. It opens on the 2022 FIFA World Cup final, where you can follow the cumulative expected goals (xG), inspect shots on the pitch, and explore Lionel Messi’s passing.

## Features

Select a competition, season, and fixture from the sidebar.

| View | What it shows |
| --- | --- |
| Overview | Official score and shootout result, team metrics, interactive comparisons, and a cumulative xG timeline |
| Shooting | Side-by-side shot maps, shot outcomes, xG coverage, and a shot log |
| Passing | Team pass maps, completion rates, and an outcome filter |
| Players | Individual shooting, passing, and defensive statistics, plus player pass maps |
| Export | Team, player, shot, and pass CSVs with the match ID and data source |

## Quick start

Use Python 3.13. The project was verified on Windows with Python 3.13.2. The first load of a fixture requires internet access. StatsBomb’s public files require no API credentials.

```powershell
git clone https://github.com/joyel10-arch/Football_Intelligence.git
Set-Location Football_Intelligence
py -3.13 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
& $python -m streamlit run app.py
```

Open [http://127.0.0.1:8501](http://127.0.0.1:8501). Press `Ctrl+C` to stop the server.

<details>
<summary>Run with the existing Windows workspace environment</summary>

```powershell
Set-Location 'D:\plan2029\Football_Intelligence\football-match-intelligence'
New-Item -ItemType Directory -Force .\.local\matplotlib | Out-Null
$env:MPLCONFIGDIR = (Resolve-Path .\.local\matplotlib).Path
$python = '..\football_env\Scripts\python.exe'
& $python -m streamlit run .\app.py --server.address 127.0.0.1 --server.port 8501
```

If dependencies need to be installed, use the same interpreter and keep the pip cache and temporary files on D:.

```powershell
New-Item -ItemType Directory -Force .\.local\tmp | Out-Null
$env:TEMP = (Resolve-Path .\.local\tmp).Path
$env:TMP = $env:TEMP
& $python -m pip install --only-binary=:all: --cache-dir 'D:\Python_Cache' -r .\requirements.txt
```

</details>

## Verified match examples

| 2022 FIFA World Cup fixture | Match ID | Official result | Goals from shots | xG |
| --- | --- | --- | --- | --- |
| Argentina vs France, final | `3869685` | 3–3 after extra time. Argentina won the shootout 4–2. | 3–3 | 2.76–2.27 |
| Canada vs Morocco, group stage | `3857276` | 1–2 | 0–2 | 1.10–0.43 |

Canada’s goal came from a Morocco own goal. The official result includes it, and Canada still has zero goals from shot events.

## Architecture

| Component | Responsibility |
| --- | --- |
| [Data loading](utils/data_loader.py) | Fetches public JSON with a timeout, flattens events with `statsbombpy`, and caches recent requests. |
| [Analytics](utils/analytics.py) | Uses Pandas and NumPy to filter events, reconstruct elapsed match time, and aggregate team and player metrics. It can be tested independently of Streamlit. |
| [Visualisations](utils/visualizations.py) | Builds interactive Plotly charts and Matplotlib pitches with mplsoccer using StatsBomb’s 120 × 80 coordinates. |
| [Streamlit app](app.py) | Manages fixture selection, serves the active dashboard view, and generates CSV downloads. |

The disk cache lives in `.local/statsbomb/`. Files are considered fresh for six hours. If a refresh fails, the app can show the cached data with a warning.

## Metric definitions

| Measure | Calculation |
| --- | --- |
| Official score | Reads `home_score` and `away_score` from match metadata, including own goals. The scorecard displays a recorded shootout result separately. |
| Shot-derived goals | Count `Shot` events with outcome `Goal` during regulation and extra time. |
| Expected goals (xG) | Sum the available StatsBomb per-shot goal probabilities. The app shows xG coverage and marks the total as unavailable when shots exist without xG values. Zero shots produce 0 xG. |
| Shots on target | Count shots recorded as `Goal`, `Saved` or `Saved To Post`. |
| Cumulative xG | Take a running sum of shot xG by team, ordered by elapsed time and event index. The elapsed clock includes observed stoppage time and omits breaks. |
| Pass completion | `100 × completed passes ÷ recorded pass attempts`. StatsBomb encodes a completed pass with a missing outcome. The denominator includes restarts and named outcomes. Zero attempts produce an unavailable percentage. |
| Key passes | Count each pass with a StatsBomb shot-assist or goal-assist flag once. |
| Pressures, recoveries and fouls | Count StatsBomb `Pressure`, `Ball Recovery` and `Foul Committed` event rows. |

Analytics and exports use periods 1–4, including penalties taken during play. The shootout is period 5. Events with missing or invalid coordinates still count toward the relevant totals, and the maps display the events they can place. Player views group named participants by StatsBomb player ID where available.

## Testing

Run the tests from the repository root using the interpreter from Quick start.

```powershell
New-Item -ItemType Directory -Force .\.local | Out-Null
& $python -m pytest -q --basetemp .\.local\pytest

$env:RUN_STATSBOMB_INTEGRATION = '1'
& $python -m pytest -q --basetemp .\.local\pytest
Remove-Item Env:\RUN_STATSBOMB_INTEGRATION
```

The default run exercises ten offline tests for analytics and cache behaviour. The opt-in run includes two real-match checks and a Streamlit smoke test for navigation, charts, player selection, and CSV contents. All 13 tests passed when v1.0 was verified. [Test suite](tests/)

## Data attribution

Match data and per-shot xG are provided by **StatsBomb Open Data**. Keep cached data and event CSVs for local research. Published analysis should credit StatsBomb and display the official mark. The agreement restricts redistribution of the underlying data and commercial exploitation. [Terms](https://github.com/hudl/open-data#terms--conditions) · [Data agreement](https://github.com/hudl/open-data/blob/master/LICENSE.pdf) · [Event specification](https://github.com/hudl/open-data/blob/master/doc/StatsBomb%20Open%20Data%20Specification%20v1.1.pdf)

<img src="assets/statsbomb.png" width="180" alt="StatsBomb">
