"""Tests for loading the quant model, predicting and falling back."""

import io
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from botocore.exceptions import EndpointConnectionError

from app.services.quant_features import FEATURE_NAMES, IMPLIED_BASELINE
from app.services.quant_model import (
    OUTCOMES,
    QuantInput,
    QuantModel,
    QuantModelError,
    QuantResult,
    apply_calibration,
)

FIXTURES = Path(__file__).parent / "fixtures"
MODEL_PATH = FIXTURES / "sample_quant_model.json"

FORM = {"form_5": 2.2, "goals_for_5": 1.8, "goals_against_5": 0.8, "rest_days": 7}
MATCH = QuantInput(
    home_team="Fixture A",
    away_team="Fixture B",
    league_code=0,
    kickoff_iso="2023-11-04T15:00:00Z",
    home_form=FORM,
    away_form=None,
    odds_implied=(0.55, 0.30, 0.20),
    best_odds=(1.85, 3.40, 5.10),
)


class FakeS3:
    """Keeps objects in memory."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.reads = 0

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:
        self.objects[Bucket, Key] = Body

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        self.reads += 1
        return {"Body": io.BytesIO(self.objects[Bucket, Key])}


class UnreachableS3:
    def __init__(self) -> None:
        self.calls = 0

    def get_object(self, **_: str) -> None:
        self.calls += 1
        raise EndpointConnectionError(endpoint_url="http://localhost:4566")


def probabilities(result: QuantResult) -> list[float]:
    return [result.home_prob, result.draw_prob, result.away_prob]


def test_predict_returns_quant_result() -> None:
    model = QuantModel(str(MODEL_PATH))
    assert not model.is_loaded()
    result = model.predict(MATCH)
    assert model.is_loaded()
    assert not result.is_fallback
    assert result.model_version == "1"
    assert sum(probabilities(result)) == pytest.approx(1, abs=2e-4)
    assert all(0 <= value <= 1 for value in probabilities(result))


def test_predict_fallback_when_missing() -> None:
    result = QuantModel(model_path="/nonexistent").predict(MATCH)
    assert result.is_fallback
    assert result.model_version is None
    assert probabilities(result) == pytest.approx([0.5238, 0.2857, 0.1905])


@pytest.mark.parametrize("odds", [None, (0.5, float("nan"), 0.2), (0.0, 0.0, 0.0), (0.5, 0.5)])
def test_predict_fallback_uses_neutral_when_no_odds(odds: Any) -> None:
    result = QuantModel(model_path="/nonexistent").predict(replace(MATCH, odds_implied=odds))
    assert result.is_fallback
    assert probabilities(result) == list(IMPLIED_BASELINE.values())


@pytest.mark.parametrize("content", ["", "{}", "not json", '{"learner": {}}'])
def test_predict_fallback_when_corrupt(tmp_path: Path, content: str) -> None:
    model_path = tmp_path / "quant_v1.json"
    model_path.write_text(content)
    meta = MODEL_PATH.with_suffix(".meta.json").read_text()
    (tmp_path / "quant_v1.meta.json").write_text(meta)
    model = QuantModel(str(model_path))
    assert model.predict(MATCH).is_fallback
    with pytest.raises(QuantModelError):
        model.load()


@pytest.mark.parametrize(
    "change",
    [
        {"class_labels": ["A", "D", "H"]},
        {"feature_names": list(reversed(FEATURE_NAMES))},
        {"calibration": {"method": "isotonic"}},
    ],
)
def test_predict_fallback_when_metadata_does_not_fit(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    meta = json.loads(MODEL_PATH.with_suffix(".meta.json").read_text())
    meta_path = tmp_path / "meta.json"
    meta_path.write_text(json.dumps(meta | change))
    assert QuantModel(str(MODEL_PATH), str(meta_path)).predict(MATCH).is_fallback


def test_predict_survives_unusable_input() -> None:
    broken = replace(MATCH, home_form={"form_5": "x"}, odds_implied=("a", "b", "c"))  # type: ignore[arg-type]
    result = QuantModel(str(MODEL_PATH)).predict(broken)
    assert result.is_fallback
    assert probabilities(result) == list(IMPLIED_BASELINE.values())


def test_class_order_fixed() -> None:
    model = QuantModel(str(MODEL_PATH))
    home_favored, away_favored = (
        model.predict(replace(MATCH, odds_implied=odds, home_form=None))
        for odds in ((0.75, 0.18, 0.12), (0.12, 0.18, 0.75))
    )
    for result in (home_favored, away_favored):
        assert result.favorite in OUTCOMES
        assert result.favorite == OUTCOMES[int(np.argmax(probabilities(result)))]
        assert result.confidence == max(probabilities(result))
    # Swapped classes would reverse both of these.
    assert home_favored.home_prob > away_favored.home_prob
    assert home_favored.away_prob < away_favored.away_prob


def test_features_used_dict_has_all_14_keys() -> None:
    for model in (QuantModel(str(MODEL_PATH)), QuantModel("/nonexistent")):
        assert model.predict(MATCH).features_used.keys() == set(FEATURE_NAMES)


def test_apply_calibration() -> None:
    raw = np.array([[0.5, 0.3, 0.2]])
    neutral = {"method": "sigmoid", "classes": {label: {"a": 0, "b": 0} for label in "HDA"}}
    assert apply_calibration(raw, neutral)[0].tolist() == pytest.approx([1 / 3] * 3)
    assert apply_calibration(raw, {"method": "none"}) is raw


def test_s3_round_trip() -> None:
    s3 = FakeS3()
    local = QuantModel(str(MODEL_PATH))
    local.load()
    local.upload_to_s3(s3, "bucket", "models/m.json", "models/m.meta.json")

    remote = QuantModel("/nonexistent", None, s3, "bucket", "models/m.json")
    assert remote.predict(MATCH) == local.predict(MATCH)
    assert not remote.predict(MATCH).is_fallback
    # Two objects, once.
    assert s3.reads == 2


def test_unreachable_s3_is_tried_once() -> None:
    s3 = UnreachableS3()
    model = QuantModel(None, None, s3, "bucket", "models/m.json")
    assert model.predict(MATCH).is_fallback
    assert model.predict(MATCH).is_fallback
    assert s3.calls == 1
