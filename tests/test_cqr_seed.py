"""The conformal calibration seed (prepared, not enabled)."""

import json
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd

from spf import timeutil
from spf.config import zones
from spf.data import processed
from spf.models import registry
from spf.models.base import ZoneForecast
from spf.pipeline import cqr_seed

LAUNCH = date(2026, 12, 3)


class FixedModel:
    has_intervals = True

    def predict(self, data):
        values = np.full(24, 50.0)
        return {
            z: ZoneForecast(p50=tuple(values), p10=tuple(values - 5), p90=tuple(values + 5))
            for z in zones()
        }


def test_seed_issue_time_is_the_first_live_attempt() -> None:
    assert cqr_seed.seed_issue_time(date(2027, 1, 10)) == datetime(2027, 1, 9, 6, 42, tzinfo=UTC)


def test_generate_writes_labelled_seeds_for_56_days(data_root, monkeypatch) -> None:
    processed.rebuild_prices(data_root)
    processed.rebuild_weather(data_root)
    monkeypatch.setattr(registry, "build_model", lambda entry, **kwargs: FixedModel())
    paths = cqr_seed.generate(LAUNCH, root=data_root, history_start=date(2026, 10, 1))
    assert len(paths) == 56 * 2
    first = json.loads((data_root / cqr_seed.SEED_DIR / "2026-10-08" / "gbm_v1.json").read_text())
    assert first["never_scored"] is True and first["purpose"].startswith("cqr_seed")
    assert first["issued_at_utc"] == "2026-10-07T06:42:00Z"
    autumn = json.loads((data_root / cqr_seed.SEED_DIR / "2026-10-25" / "gbm_v1.json").read_text())
    assert len(autumn["zones"]["SE3"]) == 25  # local hours, DST included
    assert not (data_root / cqr_seed.SEED_DIR / str(LAUNCH)).exists()  # nothing from launch on


def write(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document))


def document(day: date, **extra) -> dict:
    hours = [
        {"hour_start_utc": "x", "hour_local": "00:00", "p10": 40.0, "p50": 50.0, "p90": 60.0}
    ] * 24
    return {"model_id": "gbm_v1", "target_date": day.isoformat(), "zones": {"SE3": hours}, **extra}


def truth_rows(days):
    rows = []
    for day in days:
        for hour in timeutil.delivery_hours(day):
            rows.append(
                {
                    "zone": "SE3",
                    "delivery_day": day,
                    "hour_start_utc": pd.Timestamp(hour.start_utc),
                    "eur_mwh": 55.0,
                    "available_at_utc": pd.Timestamp(timeutil.results_available_utc(day)),
                }
            )
    return pd.DataFrame(rows)


def test_calibration_window_switches_from_seed_to_live(tmp_path) -> None:
    target = LAUNCH + timedelta(days=3)  # three live days in the window
    days = [target - timedelta(days=k) for k in range(56, 0, -1)]
    for day in days:
        if day < LAUNCH:
            write(tmp_path / cqr_seed.SEED_DIR / day.isoformat() / "gbm_v1.json", document(day))
    write(
        tmp_path / "forecasts" / "2026-12-03" / "gbm_v1.json",
        document(LAUNCH, status="ok", on_time=True),
    )
    write(
        tmp_path / "forecasts" / "2026-12-04" / "gbm_v1.json",
        document(date(2026, 12, 4), status="ok", on_time=False),
    )
    write(
        tmp_path / "forecasts" / "2026-12-05" / "gbm_v1.json",
        document(date(2026, 12, 5), status="failed", on_time=True),
    )
    history = cqr_seed.calibration_history("gbm_v1", target, LAUNCH, truth_rows(days), tmp_path)
    by_source = history.groupby("source")["target_day"].nunique().to_dict()
    assert by_source == {"seed": 53, "live": 1}  # the late and the failed live days are left out
    assert history["y"].notna().all()  # every day's truth was public at the issue time


def test_truth_not_yet_public_is_left_out(tmp_path) -> None:
    target = LAUNCH
    day = target - timedelta(days=1)
    write(tmp_path / cqr_seed.SEED_DIR / day.isoformat() / "gbm_v1.json", document(day))
    truth = truth_rows([day])
    truth["available_at_utc"] = pd.Timestamp(datetime(2030, 1, 1, tzinfo=UTC))
    history = cqr_seed.calibration_history("gbm_v1", target, LAUNCH, truth, tmp_path)
    assert history["y"].isna().all()
