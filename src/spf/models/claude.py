"""``claude_v1``: Claude Sonnet 5.5 forecasting from the same information as the other models.

Live only (hard rule 7): Claude may have seen historical prices in training, so
it is never backtested. The frozen prompt ``prompts/claude_v1.md`` contains only
data: the last 14 days of prices in all four zones, the weather forecast for the
target day and calendar facts. It never contains another model's forecast.

The reply is constrained by a JSON schema (structured outputs) and then
validated in code: the right local hours in the right order, finite numbers,
P10 <= P50 <= P90, values in the sanity range and a rationale of at most 80
words. One retry is made with the validation error appended; after that the
forecast fails. A refusal also fails the forecast: the API's fallback to
another model is never used, because a silent model swap would break the
frozen recipe (hard rule 4).

Every real API call, live or dry run, including failed attempts, is appended to
the spend ledger ``logs/claude_spend.jsonl`` (with a ``dry_run`` flag) and counts
against ``CLAUDE_MAX_MONTHLY_USD``: the cap is about money. The full call log
(prompt, replies, tokens) goes to ``call_log``; only live runs write it to the
live record ``logs/claude/{T}.json``. The API key is read by the SDK from the
environment and is never logged.
"""

from __future__ import annotations

import json
import math
import os
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from string import Template
from typing import Any

import numpy as np
import pandas as pd

from spf import timeutil
from spf.config import REPO_ROOT, settings, zones
from spf.data import calendar
from spf.models.base import Model, ModelInput, ModelSkipped, ZoneForecast

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
BUDGET_ENV = "CLAUDE_MAX_MONTHLY_USD"
KEY_ENV = "ANTHROPIC_API_KEY"


class InvalidReply(Exception):
    """Claude's reply failed validation; the message is shown to Claude on the retry."""


def response_schema() -> dict[str, Any]:
    """JSON schema for structured outputs. Hour counts are checked in code."""
    hour = {
        "type": "object",
        "properties": {
            "hour_local": {"type": "string"},
            "p10": {"type": "number"},
            "p50": {"type": "number"},
            "p90": {"type": "number"},
        },
        "required": ["hour_local", "p10", "p50", "p90"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "zones": {
                "type": "object",
                "properties": {zone: {"type": "array", "items": hour} for zone in zones()},
                "required": zones(),
                "additionalProperties": False,
            },
            "rationale": {"type": "string"},
        },
        "required": ["zones", "rationale"],
        "additionalProperties": False,
    }


# --- Prompt -----------------------------------------------------------------


def _hour_labels(day: date) -> list[str]:
    return [hour.hour_local for hour in timeutil.delivery_hours(day)]


def _dst_note(day: date) -> str:
    n = timeutil.hours_in_day(day)
    if n == 25:
        return (
            " Clocks go back that night, so 02:00 occurs twice: give it twice, summer time first."
        )
    if n == 23:
        return " Clocks go forward that night, so there is no 02:00."
    return ""


def _price_tables(history: pd.DataFrame, target_day: date, days: int) -> str:
    first = target_day - timedelta(days=days)
    recent = history[(history["target_day"] >= first) & (history["target_day"] < target_day)]
    tables = []
    for zone in zones():
        lines = [f"## {zone}", "", "day," + ",".join(f"{h:02d}" for h in range(24))]
        for day, rows in recent[recent["zone"] == zone].groupby("target_day", sort=True):
            values = rows.sort_values("canonical_hour")["y"].to_numpy(dtype=float)
            if len(values) != 24:
                continue
            if math.isnan(values[timeutil.DST_HOUR]):  # 23-hour day: lag-style fill
                values[timeutil.DST_HOUR] = (values[1] + values[3]) / 2
            lines.append(f"{day}," + ",".join(f"{v:.2f}" for v in values))
        tables.append("\n".join(lines))
    return "\n\n".join(tables)


def _weather_table(target: pd.DataFrame, target_day: date) -> str:
    columns: dict[str, list[float]] = {}
    for zone in zones():
        rows = target[target["zone"] == zone].sort_values("canonical_hour")
        columns[f"temp_{zone}"] = timeutil.from_canonical(target_day, rows["temp"].tolist())
        columns[f"wind_{zone}"] = timeutil.from_canonical(target_day, rows["wind"].tolist())
    shared = target[target["zone"] == zones()[0]].sort_values("canonical_hour")
    for name in ("solar_SE3", "solar_SE4", "wind_hamburg", "wind_esbjerg"):
        columns[name] = timeutil.from_canonical(target_day, shared[name].tolist())
    lines = ["hour," + ",".join(columns)]
    for i, label in enumerate(_hour_labels(target_day)):
        lines.append(label + "," + ",".join(f"{values[i]:.1f}" for values in columns.values()))
    return "\n".join(lines)


def _calendar_table(target_day: date, days: int) -> str:
    lines = ["date,weekday,holiday,bridge_day,day_before_holiday"]
    for offset in range(days, -1, -1):
        day = target_day - timedelta(days=offset)
        flags = (
            calendar.is_holiday(day),
            calendar.is_bridge_day(day),
            calendar.is_day_before_holiday(day),
        )
        label = f"{day}" + (" (target day)" if offset == 0 else "")
        lines.append(
            f"{label},{WEEKDAYS[day.weekday()]}," + ",".join("yes" if f else "no" for f in flags)
        )
    return "\n".join(lines)


def render_prompt(template: str, data: ModelInput, history_days: int) -> str:
    """Fill the frozen prompt template with data only."""
    target = data.target_rows
    source = str(target["weather_source"].iloc[0])
    run = target["weather_run_init_utc"].iloc[0]
    description = (
        "ECMWF IFS forecast"
        + (f", run of {run:%Y-%m-%d %H:%M} UTC" if pd.notna(run) else f" ({source})")
        + ". For each zone and local hour: temperature in °C (population-weighted over the"
        " zone's main cities) and a wind index in m/s (mean wind speed at 100 m over the"
        " zone's main wind areas). Solar radiation in W/m² for SE3 and SE4, and wind speed"
        " at 100 m in Hamburg (Germany) and Esbjerg (Denmark)."
    )
    labels = _hour_labels(data.target_day)
    return Template(template).substitute(
        target_day=data.target_day.isoformat(),
        target_weekday=WEEKDAYS[data.target_day.weekday()],
        issue_time=f"{data.issue_time_utc:%Y-%m-%d %H:%M}",
        n_hours=len(labels),
        hour_labels=", ".join(labels),
        dst_note=_dst_note(data.target_day),
        history_days=history_days,
        price_tables=_price_tables(data.history, data.target_day, history_days),
        weather_description=description,
        weather_table=_weather_table(target, data.target_day),
        calendar_table=_calendar_table(data.target_day, history_days),
    )


# --- Reply ------------------------------------------------------------------


def validate_reply(
    reply: dict[str, Any], target_day: date, config: dict[str, Any]
) -> dict[str, ZoneForecast]:
    """Check Claude's JSON and convert it to canonical-hour forecasts; raises ``InvalidReply``."""
    low, high = config["sanity_range_eur_mwh"]
    labels = _hour_labels(target_day)
    words = len(str(reply.get("rationale", "")).split())
    if words > config["max_rationale_words"]:
        raise InvalidReply(
            f"the rationale has {words} words; the limit is {config['max_rationale_words']}"
        )
    forecasts = {}
    for zone in zones():
        hours = reply["zones"][zone]
        if [h["hour_local"] for h in hours] != labels:
            raise InvalidReply(
                f"{zone}: expected {len(labels)} hours in this order: {', '.join(labels)}"
            )
        quantiles = {name: [float(h[name]) for h in hours] for name in ("p10", "p50", "p90")}
        values = np.array(list(quantiles.values()))
        if not np.isfinite(values).all():
            raise InvalidReply(f"{zone}: all values must be finite numbers")
        if (values < low).any() or (values > high).any():
            raise InvalidReply(f"{zone}: values must lie between {low} and {high} EUR/MWh")
        if any(not (a <= b <= c) for a, b, c in zip(*quantiles.values(), strict=True)):
            raise InvalidReply(f"{zone}: every hour needs p10 <= p50 <= p90")
        forecasts[zone] = ZoneForecast(
            p50=tuple(timeutil.to_canonical(target_day, quantiles["p50"])),
            p10=tuple(timeutil.to_canonical(target_day, quantiles["p10"])),
            p90=tuple(timeutil.to_canonical(target_day, quantiles["p90"])),
        )
    return forecasts


# --- Budget -----------------------------------------------------------------


def record_spend(spend_path: Path, entry: dict[str, Any]) -> None:
    """Append one real API call to the spend ledger (``logs/claude_spend.jsonl``).

    Every call counts, live or dry run: the budget is about money. The
    ``dry_run`` flag keeps test calls apart from the live record.
    """
    spend_path.parent.mkdir(parents=True, exist_ok=True)
    with spend_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def month_spend(spend_path: Path, month: str) -> float:
    """USD spent on Claude API calls (live and dry runs) during ``month`` (YYYY-MM)."""
    if not spend_path.exists():
        return 0.0
    total = 0.0
    for line in spend_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if str(entry.get("called_at_utc", "")).startswith(month):
            total += float(entry.get("cost_usd", 0.0))
    return total


def monthly_budget() -> float:
    value = os.environ.get(BUDGET_ENV)
    return float(value) if value else float(settings()["claude"]["default_max_monthly_usd"])


# --- Model ------------------------------------------------------------------


class ClaudeForecaster(Model):
    """Claude as a forecaster. ``client_factory`` returns an ``anthropic.Anthropic``-like client."""

    has_intervals = True

    def __init__(
        self,
        model_id: str,
        config: dict[str, Any],
        spend_path: Path,
        dry_run: bool = False,
        client_factory=None,
    ) -> None:
        super().__init__(model_id, config)
        self.spend_path = spend_path
        self.dry_run = dry_run
        self.client_factory = client_factory
        self.call_log: dict[str, Any] | None = None

    def _client(self):
        if self.client_factory is not None:
            return self.client_factory()
        import anthropic

        return anthropic.Anthropic(timeout=self.config["request_timeout_seconds"])

    def cost_usd(self, input_tokens: int, output_tokens: int) -> float:
        price = self.config["price_per_mtok_usd"]
        return (input_tokens * price["input"] + output_tokens * price["output"]) / 1_000_000

    def predict(self, data: ModelInput) -> dict[str, ZoneForecast]:
        if not os.environ.get(KEY_ENV):
            raise ModelSkipped("skipped_no_key", f"{KEY_ENV} is not set")
        month = f"{datetime.now(UTC):%Y-%m}"
        spent, budget = month_spend(self.spend_path, month), monthly_budget()
        if spent >= budget:
            raise ModelSkipped(
                "skipped_budget", f"spent {spent:.2f} of {budget:.2f} USD in {month}"
            )

        template = (REPO_ROOT / self.config["prompt_path"]).read_text(encoding="utf-8")
        prompt = render_prompt(template, data, self.config["history_days"])
        self.call_log = {
            "target_date": data.target_day.isoformat(),
            "model_id": self.model_id,
            "model": self.config["model"],
            "issued_at_utc": f"{data.issue_time_utc:%Y-%m-%dT%H:%M:%SZ}",
            "prompt": prompt,
            "dry_run": self.dry_run,
            "attempts": [],
            "cost_usd": 0.0,
            "rationale": None,
        }
        client = self._client()
        message = prompt
        for attempt in (1, 2):
            reply_text, record = self._call(client, message)
            self.call_log["attempts"].append(record)
            self.call_log["cost_usd"] += record["cost_usd"]
            record_spend(
                self.spend_path,
                {
                    "called_at_utc": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
                    "target_date": data.target_day.isoformat(),
                    "model_id": self.model_id,
                    "model": self.config["model"],
                    "dry_run": self.dry_run,
                    "request_id": record["request_id"],
                    "input_tokens": record["input_tokens"],
                    "output_tokens": record["output_tokens"],
                    "cost_usd": round(record["cost_usd"], 6),
                },
            )
            try:
                if record["stop_reason"] != "end_turn":
                    raise InvalidReply(f"stop_reason {record['stop_reason']}")
                reply = json.loads(reply_text)
                forecasts = validate_reply(reply, data.target_day, self.config)
            except (InvalidReply, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                record["validation_error"] = str(exc)
                if attempt == 2 or record["stop_reason"] == "refusal":
                    raise RuntimeError(f"claude_v1 reply invalid: {exc}") from None
                message = (
                    prompt
                    + "\n\n# Correction\n\nA previous answer to this task was rejected: "
                    + f"{exc}. Answer again, following the instructions exactly."
                )
                continue
            self.call_log["rationale"] = reply["rationale"]
            return forecasts
        raise AssertionError("unreachable")

    def _call(self, client, message: str) -> tuple[str, dict[str, Any]]:
        started = time.monotonic()
        response = client.messages.create(
            model=self.config["model"],
            max_tokens=self.config["max_tokens"],
            thinking={"type": "adaptive"},
            output_config={
                "effort": self.config["effort"],
                "format": {"type": "json_schema", "schema": response_schema()},
            },
            messages=[{"role": "user", "content": message}],
        )
        usage = response.usage
        text = next((block.text for block in response.content if block.type == "text"), "")
        record = {
            "request_id": getattr(response, "_request_id", None),
            "stop_reason": response.stop_reason,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cost_usd": self.cost_usd(usage.input_tokens, usage.output_tokens),
            "latency_seconds": round(time.monotonic() - started, 2),
            "response_text": text,
            "validation_error": None,
        }
        return text, record
