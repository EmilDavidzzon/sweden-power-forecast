"""End-to-end forecast dry runs on recorded data, and the ledger chain."""

import argparse
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from spf import cli, ledger, processor, timeutil, verify
from spf.config import zones
from spf.data.store import RawResponse, load_raw, raw_path, save_raw
from spf.models import registry
from spf.models.base import ZoneForecast
from spf.pipeline import forecast
from spf.sources import openmeteo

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


def attempt(data_root: Path, out: Path, at: str, models: set[str], monkeypatch, client=None):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    hour, minute = map(int, at.split(":"))
    return forecast.run_forecast(
        client or Offline(),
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


def test_forecast_files_record_the_processor(data_root, tmp_path, monkeypatch) -> None:
    out = tmp_path / "out"
    attempt(data_root, out, "06:51", {"naive_d7"}, monkeypatch)
    path = out / "forecasts" / TARGET.isoformat() / "naive_d7.json"
    document = json.loads(path.read_text())
    assert document["processor"] == processor.describe()
    assert document["processor"]["machine"]
    assert verify.schema_problems(out) == []


def test_an_unknown_processor_does_not_stop_the_forecast(monkeypatch) -> None:
    def unreadable(*args, **kwargs):
        raise OSError

    monkeypatch.setattr(processor.subprocess, "run", unreadable)
    monkeypatch.setattr(processor.Path, "read_text", unreadable)
    assert processor.describe()["model"] is None


def test_local_runs_record_an_empty_trigger(monkeypatch) -> None:
    for name in ("GITHUB_EVENT_NAME", "GITHUB_ACTOR", "SPF_TRIGGER_SOURCE", "SPF_TRIGGER_SLOT"):
        monkeypatch.delenv(name, raising=False)
    assert forecast.trigger() == {"event": None, "actor": None, "source": None, "slot": None}


# --- Too early: GitHub starting a run many hours late must not issue tomorrow's forecast ---

STOCKHOLM = timeutil.MARKET_TZ


@pytest.fixture
def launched(monkeypatch) -> None:
    """Every active model is live on TARGET, so a live run on D issues forecasts."""
    entries = [replace(e, effective_from=TARGET) for e in registry.load_registry()]
    monkeypatch.setattr(registry, "load_registry", lambda: entries)


def live_run(data_root: Path, out: Path, now: datetime, monkeypatch, client=None):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return forecast.run_forecast(
        client or Offline(),
        now,
        root=data_root,
        out_root=out,
        history_start=date(2026, 10, 23),
    )


def files(root: Path) -> set[Path]:
    return {path for path in root.rglob("*") if path.is_file()}


@pytest.mark.usefixtures("launched")
@pytest.mark.parametrize(
    "now",
    [
        datetime(2026, 11, 30, 23, 35, tzinfo=UTC),  # the incident: 00:35 in Stockholm
        datetime(2026, 12, 1, 0, 30, tzinfo=STOCKHOLM),
        datetime(2026, 7, 1, 0, 30, tzinfo=STOCKHOLM),  # summer: 22:30 UTC the day before
        datetime(2026, 12, 1, 0, 46, tzinfo=UTC),
        datetime(2026, 12, 1, 6, 29, 59, tzinfo=UTC),
    ],
)
def test_a_live_run_before_0630_utc_issues_nothing(data_root, tmp_path, now, monkeypatch) -> None:
    out, client, before = tmp_path / "out", Offline(), files(data_root)
    run = live_run(data_root, out, now, monkeypatch, client)
    assert run.target_day == now.astimezone(STOCKHOLM).date() + timedelta(days=1)
    assert run.too_early and run.notes[0].startswith("too early")
    assert run.statuses == {} and client.urls == []
    assert files(data_root) == before and not out.exists()  # nothing to commit, no log line


@pytest.mark.usefixtures("launched")
def test_a_live_run_from_0630_utc_issues_forecasts(data_root, tmp_path, monkeypatch) -> None:
    out = tmp_path / "out"
    now = datetime(2026, 12, 1, 6, 30, tzinfo=UTC)
    run = live_run(data_root, out, now, monkeypatch)
    assert run.target_day == TARGET and not run.too_early and run.on_time
    assert run.statuses["naive_d7"] == run.statuses["gbm_v1"] == "ok"
    assert (out / "forecasts" / TARGET.isoformat() / "gbm_v1.json").exists()


@pytest.mark.usefixtures("launched")
def test_the_hourly_runs_after_the_morning_change_nothing(data_root, tmp_path, monkeypatch) -> None:
    """GitHub's schedule starts a run every hour: no file, no download and no model call."""
    out = tmp_path / "out"
    live_run(data_root, out, datetime(2026, 12, 1, 8, 50, tzinfo=UTC), monkeypatch)
    folder = out / "forecasts" / TARGET.isoformat()
    assert len(list(folder.glob("*.json"))) == 7  # a forecast or a recorded failure for each
    before = {path: path.read_bytes() for path in files(data_root) | files(out)}
    monkeypatch.setattr(forecast, "run_model", lambda *args: pytest.fail("a model was run"))
    client, notes = Offline(), []
    for hours in range(21):  # 09:37 UTC to 05:37 UTC the next morning
        now = datetime(2026, 12, 1, 9, 37, tzinfo=UTC) + timedelta(hours=hours)
        run = live_run(data_root, out, now, monkeypatch, client)
        assert run.statuses == {}
        notes += run.notes
    assert {path: path.read_bytes() for path in files(data_root) | files(out)} == before
    assert client.urls == []
    assert notes[:14] == ["every model already has a forecast file"] * 14  # until 22:37 UTC
    assert len(notes) == 21 and all(note.startswith("too early") for note in notes[14:])


def test_a_late_run_before_stockholm_midnight_is_not_too_early() -> None:
    """At 22:46 UTC in winter T is still tomorrow: late, which the gate does not touch."""
    now = datetime(2026, 12, 1, 22, 46, tzinfo=UTC)
    target = timeutil.target_day(now)
    assert target == TARGET and now >= forecast.earliest_issue_utc(target)


def test_dry_runs_are_never_too_early(data_root, tmp_path, monkeypatch) -> None:
    run = attempt(data_root, tmp_path / "out", "00:30", {"naive_d7"}, monkeypatch)
    assert not run.too_early and run.statuses == {"naive_d7": "ok"}


def test_the_command_exits_cleanly_when_too_early(tmp_path, monkeypatch, capsys) -> None:
    early = forecast.ForecastRun(
        TARGET, datetime(2026, 11, 30, 23, 35, tzinfo=UTC), False, tmp_path, too_early=True
    )
    monkeypatch.setattr(forecast, "run_forecast", lambda *args, **kwargs: early)
    args = argparse.Namespace(date=None, dry_run=False, models=None, out=None)
    assert cli._cmd_forecast(args) == 0
    assert capsys.readouterr().out == "forecast: 2026-12-02 too early, nothing issued\n"


# --- Weather: models that use it wait for D's 00 UTC run until the last attempt ---

RUN = datetime(2026, 12, 1, tzinfo=UTC)  # the 00 UTC run of D
MODELS = {"naive_d7", "gbm_v1", "lear_v1", "ensemble_v1", "claude_v1"}
WEATHER_MODELS = MODELS - {"naive_d7"}


def run_path(data_root: Path, run: datetime = RUN) -> Path:
    return raw_path(openmeteo.SOURCE_SINGLE_RUNS, openmeteo.single_run_key(run), data_root)


def take_away_run(data_root: Path) -> RawResponse:
    """Remove D's 00 UTC run from the recorded data and return it."""
    recorded = load_raw(run_path(data_root))
    run_path(data_root).unlink()
    return recorded


def built(monkeypatch) -> list[str]:
    """The models that were really run; LEAR is a stand-in (it needs a longer history)."""
    flaky(monkeypatch, {}, flat=("lear_v1",))
    inner, names = registry.build_model, []

    def build(entry, **kwargs):
        names.append(entry.model_id)
        return inner(entry, **kwargs)

    monkeypatch.setattr(registry, "build_model", build)
    return names


def documents(out: Path) -> dict[str, dict]:
    folder = out / "forecasts" / TARGET.isoformat()
    return {path.stem: json.loads(path.read_text()) for path in folder.glob("*.json")}


def test_weather_models_wait_for_the_run(data_root, tmp_path, monkeypatch) -> None:
    out, client, names = tmp_path / "out", Offline(), built(monkeypatch)
    recorded = take_away_run(data_root)
    first = attempt(data_root, out, "06:50", MODELS, monkeypatch, client)
    assert first.statuses == {"naive_d7": "ok"} | dict.fromkeys(WEATHER_MODELS, "missing_source")
    assert set(first.deferred) == WEATHER_MODELS and names == ["naive_d7"]  # deferred, not run
    assert set(documents(out)) == {"naive_d7"}
    assert "ECMWF run 2026-12-01 00Z not available" in first.notes
    weather_urls = [url for url in client.urls if "open-meteo" in url]
    assert weather_urls == [openmeteo.SINGLE_RUNS_URL]  # no fallback was even asked for

    before = files(out / "forecasts")
    again = attempt(data_root, out, "07:50", MODELS, monkeypatch)
    assert set(again.deferred) == WEATHER_MODELS and names == ["naive_d7"]
    assert files(out / "forecasts") == before  # not even an input snapshot

    save_raw(run_path(data_root), recorded)
    last = attempt(data_root, out, "08:50", MODELS, monkeypatch)
    assert last.statuses["gbm_v1"] == last.statuses["ensemble_v1"] == "ok"
    inputs = documents(out)["gbm_v1"]["inputs"]
    assert inputs["weather_source"] == "single_run"
    assert inputs["weather_run_init_utc"] == "2026-12-01T00:00Z"
    assert inputs["weather_fallback"] is False
    assert ledger.verify(out / "ledger" / "forecasts.csv", out, out / "forecasts") == []


def test_an_older_run_is_used_only_on_the_last_attempt(data_root, tmp_path, monkeypatch) -> None:
    """2026-12-11: the run of the day before D was stored and silently used."""
    out = tmp_path / "out"
    built(monkeypatch)
    recorded = take_away_run(data_root)
    older = RUN - timedelta(days=1)
    url = recorded.url.replace("2026-12-01T00", "2026-11-30T00")
    assert url != recorded.url
    save_raw(run_path(data_root, older), replace(recorded, url=url))
    assert set(attempt(data_root, out, "06:50", MODELS, monkeypatch).deferred) == WEATHER_MODELS
    last = attempt(data_root, out, "08:50", MODELS, monkeypatch)
    assert last.statuses["gbm_v1"] == "ok" and "weather fallback: single_run" in last.notes
    inputs = documents(out)["gbm_v1"]["inputs"]
    assert inputs["weather_run_init_utc"] == "2026-11-30T00:00Z"
    assert inputs["weather_fallback"] is True
    # a naive model uses no weather, so it never used a fallback either
    assert documents(out)["naive_d7"]["inputs"]["weather_fallback"] is False


def test_the_last_attempt_falls_back_to_the_forecast_api(data_root, tmp_path, monkeypatch) -> None:
    """The response arrives after the run started: the issue time moves to it, so it is usable."""
    out = tmp_path / "out"
    built(monkeypatch)
    recorded = take_away_run(data_root)
    fetched = datetime(2026, 12, 1, 8, 50, 4, tzinfo=UTC)
    response = replace(recorded, source=openmeteo.SOURCE_FORECAST_API, fetched_at_utc=fetched)
    monkeypatch.setattr(openmeteo, "fetch_latest", lambda *args: response)
    run = attempt(data_root, out, "08:50", MODELS, monkeypatch)
    assert run.issue_time == fetched and run.on_time
    for model_id in ("gbm_v1", "lear_v1", "ensemble_v1"):
        document = documents(out)[model_id]
        assert document["status"] == "ok" and document["issued_at_utc"] == "2026-12-01T08:50:04Z"
        assert document["inputs"]["weather_source"] == "forecast_api"
        assert document["inputs"]["weather_fallback"] is True
    assert verify.schema_problems(out) == []


def test_a_fallback_fetched_after_gate_closure_makes_the_forecast_late(
    data_root, tmp_path, monkeypatch
) -> None:
    recorded = take_away_run(data_root)
    response = replace(recorded, fetched_at_utc=timeutil.gate_closure_utc(TARGET))
    monkeypatch.setattr(openmeteo, "fetch_latest", lambda *args: response)
    run = attempt(data_root, tmp_path / "out", "10:59", {"naive_d7"}, monkeypatch)
    assert not run.on_time and documents(tmp_path / "out")["naive_d7"]["on_time"] is False


def test_the_last_attempt_falls_back_to_previous_runs(data_root, tmp_path, monkeypatch) -> None:
    out = tmp_path / "out"
    built(monkeypatch)
    recorded = take_away_run(data_root)
    suffix = openmeteo.PREVIOUS_DAY2_SUFFIX
    body = [
        item
        | {
            part: {("time" if k == "time" else k + suffix): v for k, v in item[part].items()}
            for part in ("hourly", "hourly_units")
        }
        for item in recorded.body
    ]
    response = replace(recorded, source=openmeteo.SOURCE_PREVIOUS_RUNS, body=body)
    monkeypatch.setattr(openmeteo, "fetch_previous_runs", lambda *args: response)
    run = attempt(data_root, out, "08:50", MODELS, monkeypatch)
    assert run.statuses["gbm_v1"] == "ok"
    inputs = documents(out)["gbm_v1"]["inputs"]
    assert inputs["weather_source"] == "previous_runs_day2" and inputs["weather_fallback"] is True


class WeatherDown(Offline):
    """Every Open-Meteo request times out, after the client's own retries."""

    def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        if "open-meteo" in url:
            raise httpx.ConnectTimeout("timed out")
        return super().get(url, params)


@pytest.mark.parametrize("client", [Offline(), WeatherDown()])
def test_without_any_weather_the_last_attempt_records_it_as_missing(
    data_root, tmp_path, client, monkeypatch
) -> None:
    """2026-12-12: weather was missing and the models forecast without it, status ok."""
    out, names = tmp_path / "out", built(monkeypatch)
    take_away_run(data_root)
    run = attempt(data_root, out, "08:50", MODELS, monkeypatch, client)
    assert run.statuses == {"naive_d7": "ok"} | dict.fromkeys(WEATHER_MODELS, "missing_source")
    assert run.deferred == [] and names == ["naive_d7"]
    for model_id in WEATHER_MODELS:
        document = documents(out)[model_id]
        assert document["status"] == "missing_source" and document["zones"] == {}
        assert "no fallback weather either" in document["error"]
    assert verify.schema_problems(out) == []


def test_weather_free_models_are_exactly_the_naive_ones() -> None:
    active = [e for e in registry.load_registry() if e.status == "active"]
    assert {e.model_id for e in active if not forecast.uses_weather(e)} == {"naive_d7", "naive_sd"}
