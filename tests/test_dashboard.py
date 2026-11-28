"""Opt-in application smoke test with two real World Cup matches."""

import os
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from streamlit.delta_generator import DeltaGenerator
from streamlit.testing.v1 import AppTest


@pytest.mark.skipif(
    os.environ.get("RUN_STATSBOMB_INTEGRATION") != "1",
    reason="Set RUN_STATSBOMB_INTEGRATION=1 to use public StatsBomb data",
)
def test_dashboard_views_and_exports(monkeypatch):
    exports = {}
    download_button = DeltaGenerator.download_button

    def capture_download(self, label, data, **options):
        exports[options["file_name"]] = data
        return download_button(self, label, data, **options)

    monkeypatch.setattr(DeltaGenerator, "download_button", capture_download)
    app = Path(__file__).resolve().parents[1] / "app.py"
    dashboard = AppTest.from_file(str(app), default_timeout=40).run()

    def check_view(heading):
        assert not dashboard.exception and not dashboard.error
        assert heading in [element.value for element in dashboard.subheader]

    def switch_to(view):
        dashboard.segmented_control(key="section").select(view).run()

    check_view("Team performance")
    assert dashboard.sidebar.selectbox(key="match-43-106").value == 3869685
    assert len(dashboard.get("plotly_chart")) == 2
    assert any("Shootout 4–2" in element.proto.body for element in dashboard.get("html"))
    dashboard.selectbox(key="comparison-metric").select("pass_completion").run()
    check_view("Team comparison")

    switch_to("Shooting")
    check_view("Shot maps")
    assert len(dashboard.get("image")) == 2

    switch_to("Passing")
    dashboard.selectbox(key="pass-team").select("France").run()
    dashboard.selectbox(key="team-outcome").select("Completed").run()
    check_view("Team pass map")
    assert len(dashboard.get("image")) == 1

    switch_to("Players")
    names = dashboard.selectbox(key="player-Argentina")
    messi = next(index for index, name in enumerate(names.options) if "Messi" in name)
    names.select_index(messi).run()
    check_view("Player pass map")
    assert len(dashboard.get("image")) == 1

    switch_to("Export")
    check_view("Download match data")
    assert len(dashboard.get("download_button")) == 4
    shots = pd.read_csv(BytesIO(exports["match_3869685_shots.csv"]))
    assert len(shots) == 30
    assert shots["period"].isin([1, 2, 3, 4]).all()
    assert shots["data_source"].unique().tolist() == ["StatsBomb Open Data"]

    dashboard.sidebar.selectbox(key="match-43-106").select(3857276).run()
    check_view("Download match data")
    totals = pd.read_csv(BytesIO(exports["match_3857276_teams.csv"])).set_index("team")
    assert totals.loc["Canada", ["official_goals", "shot_goals"]].tolist() == [1, 0]
