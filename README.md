# Football Match Intelligence v1.0

A Python dashboard for exploring historical football matches with StatsBomb Open Data. Start with the 2022 FIFA World Cup final, compare how the teams created chances, then look at individual shots and passes on the pitch.

## Run on Windows

This project uses the existing 64-bit Python 3.13.2 virtual environment in the parent directory. The dependency pins were checked with pip's Windows wheel resolver before installation.

Run the following setup in PowerShell if you need to install the dependencies. The pip cache and temporary installation files are directed to D:.

```powershell
Set-Location 'D:\plan2029\Football_Intelligence\football-match-intelligence'
New-Item -ItemType Directory -Force .\.local\tmp, .\.local\matplotlib | Out-Null
$env:TEMP = (Resolve-Path .\.local\tmp).Path
$env:TMP = $env:TEMP
..\football_env\Scripts\python.exe -m pip install --only-binary=:all: --cache-dir 'D:\Python_Cache' -r .\requirements.txt
```

Launch the dashboard from PowerShell.

```powershell
Set-Location 'D:\plan2029\Football_Intelligence\football-match-intelligence'
New-Item -ItemType Directory -Force .\.local\matplotlib | Out-Null
$env:MPLCONFIGDIR = (Resolve-Path .\.local\matplotlib).Path
..\football_env\Scripts\python.exe -m streamlit run .\app.py --server.address 127.0.0.1 --server.port 8501
```

Open `http://127.0.0.1:8501`. Press `Ctrl+C` in PowerShell to stop the server. An internet connection is needed to fetch competitions, seasons, and matches that have not been cached locally.

## What you can explore

Choose a competition, season and match from the sidebar. The scorecard stays in view across the analysis sections.

| View | What it shows |
| --- | --- |
| **Overview** | Official score, paired KPIs, cumulative xG, an interactive metric comparison, and a team statistics table |
| **Shooting** | Each team's shot map, shot outcomes, xG coverage and the shot log |
| **Passing** | Team pass map with completion percentage and a pass-outcome filter |
| **Players** | Player-level shooting, passing and defensive event counts, plus an individual pass map |
| **Export** | UTF-8 CSVs for team totals, player totals, shots and passes, each with a match ID and source field |

## Architecture

```text
StatsBomb public JSON
  → utils/data_loader.py     Timed downloads, caching, and schema normalization
  → utils/analytics.py       Period filtering, match clock, and statistical aggregation
  → utils/visualizations.py  Plotly charts and mplsoccer / Matplotlib pitches
  → app.py                   Match selection, analysis views, and CSV downloads
```

- The loader fetches public JSON with an explicit timeout and uses the `statsbombpy` event flattener. It keeps a small in-memory cache of recent selections and stores raw downloads in the ignored `.local/statsbomb/` directory. Files are fresh for six hours. An expired file can still be used with a visible warning if the source fails.
- The analytics engine takes a DataFrame and team names. It has no dependency on Streamlit or the network, so the same code drives the dashboard and can be tested independently.
- Pandas handles the tabular data and NumPy represents missing numeric values. Plotly supports hover, zoom, and legend toggles. mplsoccer draws StatsBomb's 120 × 80 coordinate system, and the maps use a consistent left-to-right attacking orientation.
- The UI renders the active view on demand. The data downloads and font cache stay on the project drive. No paid API or credentials are required.

## Metric definitions

| Measure | Calculation |
| --- | --- |
| Official match score | `home_score` and `away_score` come directly from StatsBomb's match metadata. They include own goals. Shootout goals are shown separately when the data supports a result. |
| Shot-derived goals | Count `Shot` events with outcome `Goal` in periods 1–4. An `Own Goal For` event contributes to the official score but is not a shot-derived goal. |
| Expected goals (xG) | Sum StatsBomb's per-shot goal probabilities. A 0.20 xG shot represents a model estimate of a 20% goal chance. Missing values are excluded from the sum, with coverage shown. A team with shots but no xG values displays an unavailable total. A team with no shots has 0 xG. |
| Shots on target | Count shots recorded as `Goal`, `Saved` or `Saved To Post`. |
| Cumulative xG | Sort valid shots by elapsed time and event index, then take a running sum by team. The chart joins period clocks with observed stoppage time and omits halftime breaks. Hover labels show the source's match minute. |
| Pass completion | `100 × completed passes ÷ recorded pass attempts`. A missing StatsBomb pass outcome indicates a completed pass. Named outcomes, including `Unknown` or `Pass Offside`, remain attempts outside the numerator. Restarts are included. Zero attempts produce an unavailable percentage. |
| Key passes | Count each pass with a StatsBomb shot-assist or goal-assist flag once. |
| Pressures, recoveries and fouls | Count StatsBomb `Pressure`, `Ball Recovery` and `Foul Committed` event rows. |

Periods 1–4 cover regulation and extra time, including penalties taken during play. Period 5 contains the penalty shootout and is excluded from team totals, player totals, charts and CSVs. The pass and shot maps skip events with missing or invalid coordinates. Those events still contribute to applicable totals. Player views cover named event participants and group by StatsBomb player ID where available.

## Tests and reference fixtures

```powershell
Set-Location 'D:\plan2029\Football_Intelligence\football-match-intelligence'
New-Item -ItemType Directory -Force .\.local\matplotlib | Out-Null
$env:MPLCONFIGDIR = (Resolve-Path .\.local\matplotlib).Path
..\football_env\Scripts\python.exe -m pytest -q --basetemp .\.local\pytest
$env:RUN_STATSBOMB_INTEGRATION = '1'
..\football_env\Scripts\python.exe -m pytest -q --basetemp .\.local\pytest
Remove-Item Env:\RUN_STATSBOMB_INTEGRATION
```

The offline suite covers shootout filtering, own goals, pass outcomes, missing values, player IDs, cache fallback, and extra-time chronology. The opt-in suite checks real fixtures against totals obtained from raw StatsBomb files. It also exercises the dashboard navigation, charts, player selection, and CSV payloads through Streamlit's app testing framework.

| Fixture | Match ID | Official score | Shot-derived goals | xG (home / away) |
| --- | --- | --- | --- | --- |
| Argentina vs France, 2022 World Cup final | 3869685 | 3–3 after extra time, 4–2 shootout | 3–3 | 2.758 / 2.273 |
| Canada vs Morocco, 2022 World Cup group stage | 3857276 | 1–2 | 0–2 | 1.096 / 0.426 |

## Interview walkthrough

1. Open the 2022 final and explain why the scorecard has both the official 3–3 and the 4–2 shootout. Then show that the main xG total includes penalties taken during play and excludes period 5.
2. Switch to Canada–Morocco and compare the official 1–2 with the shot-derived 0–2. Explain how an own goal affects the match result without creating a shot or xG value.
3. Open a player's pass map. Explain why you aggregate by player ID, how the pass completion denominator is defined, and how a pass with missing coordinates is handled.
4. Explain why loading and analytics live in separate modules. The same pure analytics function can be tested on small edge cases and on real matches, and the caching layer keeps repeated selections fast.

## Data attribution

Data and per-shot xG are provided by **StatsBomb Open Data**. Share the source code and attributed analysis or screenshots in your portfolio. Keep cached data and event CSVs for local research use. The dashboard defaults to loopback access to support that workflow. For publishing analysis, keep the source credit and the official StatsBomb mark visible. The agreement restricts redistribution of the underlying data and commercial exploitation. [StatsBomb Open Data terms](https://github.com/hudl/open-data#terms--conditions) · [Public Data User Agreement](https://github.com/hudl/open-data/blob/master/LICENSE.pdf) · [Event specification](https://github.com/hudl/open-data/blob/master/doc/StatsBomb%20Open%20Data%20Specification%20v1.1.pdf)

<img src="assets/statsbomb.png" width="180" alt="StatsBomb">
