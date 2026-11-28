"""Fetch and normalize public StatsBomb files with a local fallback cache."""

import json
import logging
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from uuid import uuid4

import pandas as pd
import streamlit as st
from statsbombpy.helpers import flatten_event

DATA_URL = "https://raw.githubusercontent.com/hudl/open-data/master/data"
CACHE_DIR = Path(__file__).resolve().parents[1] / ".local" / "statsbomb"
FRESH_SECONDS = 6 * 60 * 60
LOGGER = logging.getLogger(__name__)


class DataLoadError(RuntimeError):
    """Public data could not be loaded or parsed."""


def _parse_rows(text: str) -> list[dict]:
    rows = json.loads(text)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Expected a list of records")
    return rows


def _read_cache(path: Path) -> tuple[list[dict], float] | None:
    try:
        modified = path.stat().st_mtime
        return _parse_rows(path.read_text(encoding="utf-8")), modified
    except (OSError, ValueError):
        return None


def _write_cache(path: Path, text: str) -> None:
    temp_path = path.with_name(f".{path.stem}-{uuid4().hex}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with temp_path.open("x", encoding="utf-8") as handle:
            handle.write(text)
        temp_path.replace(path)
    except OSError as error:
        LOGGER.warning("Could not save %s to the local cache (%s)", path.name, error)
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            LOGGER.warning("Could not remove temporary cache file %s", temp_path)


def _load_rows(relative: str) -> tuple[list[dict], bool]:
    path = CACHE_DIR / relative
    saved = _read_cache(path)
    if saved is not None and time.time() - saved[1] < FRESH_SECONDS:
        return saved[0], False

    try:
        with urlopen(f"{DATA_URL}/{relative}", timeout=12) as response:
            text = response.read().decode("utf-8")
        rows = _parse_rows(text)
    except (OSError, ValueError) as error:
        if saved is not None:
            return saved[0], True
        if isinstance(error, HTTPError) and error.code == 404:
            message = "This file is unavailable in StatsBomb Open Data."
        elif isinstance(error, (URLError, OSError)):
            message = "Could not reach StatsBomb Open Data. Check your connection and retry."
        else:
            message = "StatsBomb Open Data returned an unreadable file. Please retry."
        raise DataLoadError(message) from error

    _write_cache(path, text)
    return rows, False


@st.cache_data(ttl=300, max_entries=1, show_spinner=False)
def load_competitions() -> tuple[pd.DataFrame, bool]:
    rows, stale = _load_rows("competitions.json")
    fields = [
        "competition_id", "competition_name", "country_name",
        "competition_gender", "season_id", "season_name",
    ]
    frame = pd.DataFrame(rows).reindex(columns=fields)
    return frame.dropna(subset=["competition_id", "competition_name", "season_id", "season_name"]), stale


@st.cache_data(ttl=300, max_entries=20, show_spinner=False)
def load_matches(competition_id: int, season_id: int) -> tuple[pd.DataFrame, bool]:
    rows, stale = _load_rows(f"matches/{int(competition_id)}/{int(season_id)}.json")
    names = {
        "home_team.home_team_name": "home_team",
        "away_team.away_team_name": "away_team",
        "competition_stage.name": "stage",
        "stadium.name": "stadium",
    }
    fields = [
        "match_id", "match_date", "home_team", "away_team",
        "home_score", "away_score", "stage", "stadium",
    ]
    matches = pd.json_normalize(rows)
    if "match_status" in matches:
        matches = matches.loc[matches["match_status"].eq("available")]
    matches = matches.rename(columns=names).reindex(columns=fields)
    matches = matches.dropna(subset=["match_id", "home_team", "away_team"])
    matches = matches.sort_values(["match_date", "match_id"], ascending=False)
    return matches.drop_duplicates("match_id"), stale


@st.cache_data(ttl=300, max_entries=20, show_spinner=False)
def load_events(match_id: int) -> tuple[pd.DataFrame, bool]:
    rows, stale = _load_rows(f"events/{int(match_id)}.json")
    # Use the StatsBomb client flattener with our timed, public-only transport.
    flattened = []
    for row in rows:
        event_type = row.get("type")
        if isinstance(event_type, dict) and isinstance(event_type.get("name"), str):
            flattened.append(flatten_event(row, flatten_attrs=True))
    if rows and not flattened:
        raise DataLoadError("This file contains no recognizable StatsBomb events.")
    return pd.DataFrame(flattened), stale
