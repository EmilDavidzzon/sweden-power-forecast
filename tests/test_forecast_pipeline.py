"""End-to-end forecast dry runs on recorded data, and the ledger chain."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from spf import ledger, timeutil, verify
from spf.config import zones
from spf.models import registry
from spf.models.base import ZoneForecast
from spf.pipeline import forecast

from .conftest import Offline

pytestmark = pytest.mark.usefixtures("small_gbm")


def dry_run(data_root: Path, out: Path, target: date, monkeypatch) -> forecast.ForecastRun:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ENTSOE_API_TOKEN", raising=False)
    now = datetime.combine(target, datetime.min.time(), UTC) + timedelta(days=2)  # long after
    return forecast.run_forecast(
        Offline(),
        now,
        target_day=target,
        dry_run=True,
        root=data_root,
        out_root=out,
        history_start=target - timedelta(days=40),
    )


@pytest.mark.parametrize("target", [date(2026, 12, 2), date(2026, 10, 25), date(2026, 3, 29)])
def test_dry_run_writes_a_file_for_every_model(data_root, tmp_path, target, monkeypatch) -> None:
    out = tmp_path / "out"
    run = dry_run(data_root, out, target, monkeypatch)
    assert run.issue_time == datetime.combine(
        target - timedelta(days=1), datetime.min.time(), UTC
    ) + timedelta(hours=8)
    assert run.on_time
    expected = {
        "naive_d7",
        "naive_sd",
        "lear_v1",
        "gbm_v1",
        "gbm_adaptive_v1",
        "claude_v1",
        "ensemble_v1",
    }
    assert set(run.statuses) == expected
    assert run.statuses["naive_d7"] == "ok"
    assert run.statuses["claude_v1"] == "skipped_no_key"
    assert run.statuses["lear_v1"] == "missing_source"  # one month of data covers no window
    folder = out / "forecasts" / target.isoformat()
    assert (folder / "inputs.parquet").exists()
    naive = json.loads((folder / "naive_d7.json").read_text())
    assert naive["status"] == "ok" and naive["on_time"] is True
    assert naive["inputs"]["weather_source"] == "single_run"
    hours = naive["zones"]["SE3"]
    assert len(hours) == timeutil.hours_in_day(target)
    assert hours[0]["hour_start_utc"] == f"{timeutil.local_midnight_utc(target):%Y-%m-%dT%H:%M:%SZ}"
    assert hours[0]["p10"] is None  # no intervals
    ensemble = json.loads((folder / "ensemble_v1.json").read_text())
    assert ensemble["status"] == "missing_source" and ensemble["zones"] == {}
    assert ledger.verify(out / "ledger" / "forecasts.csv", out, out / "forecasts") == []


def test_second_run_does_nothing(data_root, tmp_path, monkeypatch) -> None:
    out = tmp_path / "out"
    dry_run(data_root, out, date(2026, 12, 2), monkeypatch)
    again = dry_run(data_root, out, date(2026, 12, 2), monkeypatch)
    assert again.statuses == {}
    assert "every model already has a forecast file" in again.notes


def test_tampering_breaks_the_ledger(data_root, tmp_path, monkeypatch) -> None:
    out = tmp_path / "out"
    dry_run(data_root, out, date(2026, 12, 2), monkeypatch)
    ledger_path, forecasts = out / "ledger" / "forecasts.csv", out / "forecasts"
    path = forecasts / "2026-12-02" / "naive_d7.json"
    document = json.loads(path.read_text())
    document["zones"]["SE3"][0]["p50"] += 1
    path.write_text(json.dumps(document))
    problems = ledger.verify(ledger_path, out, forecasts)
    assert any("naive_d7.json was modified" in p for p in problems)


def test_deleted_file_and_unlisted_file_are_caught(data_root, tmp_path, monkeypatch) -> None:
    out = tmp_path / "out"
    dry_run(data_root, out, date(2026, 12, 2), monkeypatch)
    folder = out / "forecasts" / "2026-12-02"
    (folder / "naive_sd.json").unlink()
    (folder / "backfilled.json").write_text("{}")
    problems = ledger.verify(out / "ledger" / "forecasts.csv", out, out / "forecasts")
    assert any("naive_sd.json is missing" in p for p in problems)
    assert any("backfilled.json is not in the ledger" in p for p in problems)


def test_ledger_chain() -> None:
    first = ledger.chain(ledger.GENESIS, "a" * 64, "forecasts/x.json")
    assert first == ledger.chain(ledger.GENESIS, "a" * 64, "forecasts/x.json")
    assert first != ledger.chain(ledger.GENESIS, "b" * 64, "forecasts/x.json")


def test_disabled_external_feed_is_never_fetched(data_root, tmp_path, monkeypatch) -> None:
    client = Offline()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    now = datetime(2026, 12, 4, tzinfo=UTC)
    run = forecast.run_forecast(
        client,
        now,
        date(2026, 12, 2),
        dry_run=True,
        root=data_root,
        out_root=tmp_path / "out",
        history_start=date(2026, 11, 1),
    )
    assert "external_unagi" not in run.statuses
    assert not any("unagieel" in url for url in client.urls)
    assert not (data_root / "data" / "raw" / "external_unagi").exists()


def test_prices_come_only_from_elprisetjustnu(data_root, tmp_path, monkeypatch) -> None:
    """ENTSO-E prices are never a model input, even with a token and a price day missing."""
    monkeypatch.setenv("ENTSOE_API_TOKEN", "test-token-not-real")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    missing = date(2026, 11, 30)
    for path in (data_root / "data" / "raw" / "elprisetjustnu").rglob(
        f"{missing.isoformat()}_*.json.gz"
    ):
        path.unlink()
    client = Offline()
    run = forecast.run_forecast(
        client,
        datetime(2026, 12, 4, tzinfo=UTC),
        date(2026, 12, 2),
        dry_run=True,
        only={"naive_d7"},
        root=data_root,
        out_root=tmp_path / "out",
        history_start=date(2026, 11, 1),
    )
    assert any("elprisetjustnu" in url for url in client.urls)  # the missing day was asked for
    assert not any("entsoe" in url for url in client.urls)
    assert f"prices missing: {missing} SE3" in run.notes


# --- Retries: first write wins, failures are written only on the last attempt ---

TARGET = date(2026, 12, 2)  # D = 2026-12-01, gate closure 11:00 UTC


class Flat:
    """A stand-in model with a fixed forecast."""

    def predict(self, data: object) -> dict[str, ZoneForecast]:
        return {zone: ZoneForecast(p50=(50.0,) * 24) for zone in zones()}


def flaky(monkeypatch, failures: dict[str, int], flat: tuple[str, ...] = ()) -> None:
    """Models in ``failures`` fail that many times (an API blip), then work."""
    original = registry.build_model

    def build(entry, **kwargs):
        if failures.get(entry.model_id, 0) > 0:
            failures[entry.model_id] -= 1
            raise RuntimeError("API blip")
        return Flat() if entry.model_id in flat else original(entry, **kwargs)

    monkeypatch.setattr(registry, "build_model", build)


def attempt(data_root: Path, out: Path, at: str, models: set[str], monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    hour, minute = map(int, at.split(":"))
    return forecast.run_forecast(
        Offline(),
        datetime(2026, 12, 1, hour, minute, tzinfo=UTC),
        target_day=TARGET,
        dry_run=True,
        only=models,
        root=data_root,
        out_root=out,
        history_start=date(2026, 10, 23),
    )


def test_a_failed_model_is_retried_and_an_ok_one_is_never_rerun(
    data_root, tmp_path, monkeypatch
) -> None:
    out, models = tmp_path / "out", {"naive_d7", "naive_sd"}
    folder = out / "forecasts" / TARGET.isoformat()
    flaky(monkeypatch, {"naive_sd": 1})
    first = attempt(data_root, out, "06:42", models, monkeypatch)
    assert first.statuses == {"naive_d7": "ok", "naive_sd": "failed"}
    assert first.deferred == ["naive_sd"] and not first.final_attempt
    assert not (folder / "naive_sd.json").exists()  # nothing blocks the next attempt
    assert any("naive_sd: failed, not written" in note for note in first.notes)
    run_log = (out / "logs" / "runs").glob("*.jsonl")
    logged = json.loads(next(run_log).read_text().splitlines()[-1])
    assert logged["deferred"] == ["naive_sd"] and "RuntimeError: API blip" in logged["notes"][-1]
    written = (folder / "naive_d7.json").read_bytes()

    second = attempt(data_root, out, "07:54", models, monkeypatch)
    assert second.statuses == {"naive_sd": "ok"}  # naive_d7 is not run again
    assert (folder / "naive_d7.json").read_bytes() == written
    assert json.loads((folder / "naive_sd.json").read_text())["issued_at_utc"].startswith(
        "2026-12-01T07:54"
    )
    assert ledger.verify(out / "ledger" / "forecasts.csv", out, out / "forecasts") == []


def test_only_the_last_attempt_writes_a_failure(data_root, tmp_path, monkeypatch) -> None:
    out, models = tmp_path / "out", {"naive_sd"}
    path = out / "forecasts" / TARGET.isoformat() / "naive_sd.json"
    flaky(monkeypatch, {"naive_sd": 9})
    assert attempt(data_root, out, "07:54", models, monkeypatch).deferred == ["naive_sd"]
    assert not path.exists()
    last = attempt(data_root, out, "08:48", models, monkeypatch)
    assert last.final_attempt and last.deferred == []
    document = json.loads(path.read_text())
    assert document["status"] == "failed" and document["error"] == "RuntimeError: API blip"
    assert document["on_time"] is True
    after = attempt(data_root, out, "09:30", models, monkeypatch)
    assert after.statuses == {}  # first write wins, failures included


def test_the_ensemble_uses_members_written_by_an_earlier_attempt(
    data_root, tmp_path, monkeypatch
) -> None:
    out, models = tmp_path / "out", {"lear_v1", "gbm_v1", "ensemble_v1"}
    folder = out / "forecasts" / TARGET.isoformat()
    flaky(monkeypatch, {"gbm_v1": 1}, flat=("lear_v1",))
    first = attempt(data_root, out, "06:42", models, monkeypatch)
    assert first.statuses == {"lear_v1": "ok", "gbm_v1": "failed", "ensemble_v1": "missing_source"}
    assert first.deferred == ["gbm_v1", "ensemble_v1"]
    second = attempt(data_root, out, "07:54", models, monkeypatch)
    assert second.statuses == {"gbm_v1": "ok", "ensemble_v1": "ok"}
    lear, gbm, mean = (
        json.loads((folder / f"{m}.json").read_text())["zones"]["SE3"]
        for m in ("lear_v1", "gbm_v1", "ensemble_v1")
    )
    for a, b, combined in zip(lear, gbm, mean, strict=True):
        assert combined["p50"] == pytest.approx((a["p50"] + b["p50"]) / 2, abs=1e-3)


def test_forecast_files_record_the_trigger(data_root, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.setenv("GITHUB_ACTOR", "EmilDavidzzon")
    monkeypatch.setenv("SPF_TRIGGER_SOURCE", "cf-cron")
    monkeypatch.setenv("SPF_TRIGGER_SLOT", "2026-12-01T06:50:00Z")
    out = tmp_path / "out"
    attempt(data_root, out, "06:51", {"naive_d7"}, monkeypatch)
    document = json.loads((out / "forecasts" / TARGET.isoformat() / "naive_d7.json").read_text())
    assert document["trigger"] == {
        "event": "workflow_dispatch",
        "actor": "EmilDavidzzon",
        "source": "cf-cron",
        "slot": "2026-12-01T06:50:00Z",
    }
    assert verify.schema_problems(out) == []


def test_local_runs_record_an_empty_trigger(monkeypatch) -> None:
    for name in ("GITHUB_EVENT_NAME", "GITHUB_ACTOR", "SPF_TRIGGER_SOURCE", "SPF_TRIGGER_SLOT"):
        monkeypatch.delenv(name, raising=False)
    assert forecast.trigger() == {"event": None, "actor": None, "source": None, "slot": None}
