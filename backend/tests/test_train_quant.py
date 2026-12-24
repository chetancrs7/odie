"""Tests that train the quant model on the small fixture CSV."""

import json
import shutil
from pathlib import Path

import httpx
import numpy as np
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import TeamForm
from app.services.quant_features import FEATURE_NAMES, compute_training_features
from app.services.quant_model import QuantInput, QuantModel
from scripts import download_football_data
from scripts.train_quant import (
    TrainingError,
    TrainingResult,
    load_matches,
    split_rows,
    train_and_save,
    upsert_team_form,
)

SAMPLE_CSV = Path(__file__).parent / "fixtures" / "sample_matches.csv"


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("data")
    shutil.copy(SAMPLE_CSV, directory / "2324_E0.csv")
    return directory


@pytest.fixture(scope="module")
def trained(data_dir: Path, tmp_path_factory: pytest.TempPathFactory) -> TrainingResult:
    return train_and_save(data_dir, tmp_path_factory.mktemp("model"), seed=42)


def test_train_on_fixture_produces_model(trained: TrainingResult) -> None:
    assert trained.model_path.name == "quant_v1.json"
    assert trained.meta_path.name == "quant_v1.meta.json"
    metadata = json.loads(trained.meta_path.read_text())
    assert metadata["feature_names"] == list(FEATURE_NAMES)
    assert metadata["class_labels"] == ["H", "D", "A"]
    assert metadata["version"] == "1"
    assert len(metadata["data_hash"]) == 64
    assert metadata["calibration"]["method"] == "sigmoid"
    assert {"trained_at_iso", "hyperparams", "feature_order"} <= metadata.keys()

    match = QuantInput(
        "Fixture A", "Fixture B", 0, "2023-11-04T15:00:00Z", None, None, (0.6, 0.25, 0.2), None
    )
    assert not QuantModel(str(trained.model_path)).predict(match).is_fallback


def test_metrics_present_in_metadata(trained: TrainingResult) -> None:
    metrics = json.loads(trained.meta_path.read_text())["metrics"]
    for scores in (metrics, metrics["raw"], metrics["bookmaker"]):
        for name in ("log_loss", "brier", "accuracy"):
            assert isinstance(scores[name], float)
        assert scores["log_loss"] > 0
        assert 0 <= scores["brier"] <= 2
        assert 0 <= scores["accuracy"] <= 1
    assert metrics["n_train"] + metrics["n_calibration"] + metrics["n_val"] == 20
    assert sum(row["count"] for row in metrics["reliability"]) == metrics["n_val"]


def test_training_is_deterministic(trained: TrainingResult, data_dir: Path, tmp_path: Path) -> None:
    again = train_and_save(data_dir, tmp_path, seed=42)
    features, _ = compute_training_features(trained.matches)
    np.testing.assert_allclose(
        again.model.predict_proba(features), trained.model.predict_proba(features)
    )
    assert again.model.metadata["data_hash"] == trained.model.metadata["data_hash"]


def test_artifact_loadable_without_pickle(trained: TrainingResult) -> None:
    for path in (trained.model_path, trained.meta_path):
        assert isinstance(json.loads(path.read_bytes()), dict)
    # The reloaded files must give the same answers as the model in memory.
    reloaded = QuantModel(str(trained.model_path))
    reloaded.load()
    features, _ = compute_training_features(trained.matches)
    np.testing.assert_array_equal(
        reloaded.predict_proba(features), trained.model.predict_proba(features)
    )


def test_validation_season_is_only_for_metrics(data_dir: Path, tmp_path: Path) -> None:
    lines = SAMPLE_CSV.read_text().replace("/2023,", "/2024,").splitlines()
    # A partial season: the last fixture has no result yet.
    lines[-1] = "28/10/2024,Fixture D,Fixture C" + "," * 12
    shutil.copy(data_dir / "2324_E0.csv", tmp_path)
    (tmp_path / "2425_E0.csv").write_text("\n".join(lines))

    matches, _ = load_matches(tmp_path)
    assert len(matches) == 39
    fit, calibration, val = split_rows(matches, "2324", "2425", seed=42)
    assert [len(fit), len(calibration), len(val)] == [16, 4, 19]
    assert set(matches["season"].iloc[val]) == {"2425"}
    # Calibration uses the end of the training season.
    assert matches["date"].iloc[fit].max() <= matches["date"].iloc[calibration].min()


def test_missing_data_is_reported(tmp_path: Path) -> None:
    with pytest.raises(TrainingError, match="download-data"):
        train_and_save(tmp_path, tmp_path)


@respx.mock
def test_download_retries_caches_and_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("QUANT_SKIP_NETWORK", raising=False)
    monkeypatch.setattr(download_football_data, "RETRY_DELAY_SECONDS", 0)
    monkeypatch.setattr(download_football_data, "SEASONS", ("2324",))
    base = "https://www.football-data.co.uk/mmz4281/2324"
    csv = httpx.Response(200, content=SAMPLE_CSV.read_bytes())
    respx.get(f"{base}/E0.csv").mock(side_effect=[httpx.Response(503), csv])
    respx.get(f"{base}/SP1.csv").mock(side_effect=httpx.ConnectError("offline"))
    respx.get(f"{base}/I1.csv").mock(return_value=httpx.Response(200, text="<html></html>"))
    for division in ("D1", "F1"):
        respx.get(f"{base}/{division}.csv").mock(return_value=csv)

    first = download_football_data.download_all(tmp_path)
    assert first == {"downloaded": 3, "cached": 0, "failed": 2}
    assert not (tmp_path / "2324_I1.csv").exists()

    monkeypatch.setenv("QUANT_SKIP_NETWORK", "1")
    calls = respx.calls.call_count
    second = download_football_data.download_all(tmp_path)
    assert second == {"downloaded": 0, "cached": 3, "failed": 2}
    assert respx.calls.call_count == calls


@pytest.mark.db
def test_upsert_team_form(db_session: Session, trained: TrainingResult) -> None:
    assert upsert_team_form(db_session, trained.matches) == 4
    # A second run updates the same rows.
    assert upsert_team_form(db_session, trained.matches) == 4
    rows = db_session.scalars(
        select(TeamForm).where(TeamForm.team_name.startswith("Fixture "))
    ).all()
    assert len(rows) == 4
    team_a = next(row for row in rows if row.team_name == "Fixture A")
    # Last five: draw, win, draw, win, win.
    assert float(team_a.last_5_points_avg) == pytest.approx(2.2)
    assert team_a.rest_days == 14
