"""claude_v1 with a mocked client: no real API calls in tests."""

import json
import re
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from spf import timeutil
from spf.config import zones
from spf.models import registry
from spf.models.base import ModelInput, ModelSkipped
from spf.models.claude import ClaudeForecaster, month_spend, record_spend, response_schema

from .synthetic import simulated_table

NORMAL_DAY = date(2026, 12, 2)
AUTUMN_DAY = date(2026, 10, 25)  # 25 hours
SPRING_DAY = date(2026, 3, 29)  # 23 hours


@pytest.fixture(scope="module")
def tables():
    return {
        NORMAL_DAY: simulated_table(date(2026, 11, 10), 30, seed=4),
        AUTUMN_DAY: simulated_table(date(2026, 10, 1), 30, seed=5),
        SPRING_DAY: simulated_table(date(2026, 3, 5), 30, seed=6),
    }


def model_input(tables, day: date) -> ModelInput:
    table = tables[day]
    issue = datetime(day.year, day.month, day.day, tzinfo=UTC) - timeutil.timedelta(hours=16)
    history = table[table["y_available_at_utc"] <= issue]
    return ModelInput(day, issue, table[table["target_day"] == day], history)


def reply_json(day: date, p50: float = 50.0, labels=None, rationale="Windy and mild.") -> str:
    labels = labels or [h.hour_local for h in timeutil.delivery_hours(day)]
    hours = [
        {"hour_local": label, "p10": p50 - 10, "p50": p50, "p90": p50 + 10} for label in labels
    ]
    return json.dumps({"zones": {zone: hours for zone in zones()}, "rationale": rationale})


def response(text: str, stop_reason: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=text),
        ],
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=12_000, output_tokens=3_000),
        _request_id="req_test",
    )


class FakeClient:
    def __init__(self, *replies: SimpleNamespace) -> None:
        self.replies = list(replies)
        self.calls: list[dict] = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.replies.pop(0)


@pytest.fixture
def make_model(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-real-key")
    monkeypatch.delenv("CLAUDE_MAX_MONTHLY_USD", raising=False)
    entry = next(e for e in registry.load_registry() if e.model_id == "claude_v1")

    def make(client: FakeClient, dry_run: bool = False) -> ClaudeForecaster:
        return ClaudeForecaster(
            "claude_v1",
            entry.config(),
            tmp_path / "spend.jsonl",
            dry_run=dry_run,
            client_factory=lambda: client,
        )

    return make


def test_valid_reply(tables, make_model) -> None:
    client = FakeClient(response(reply_json(NORMAL_DAY, 61.0)))
    model = make_model(client)
    forecasts = model.predict(model_input(tables, NORMAL_DAY))
    assert forecasts["SE3"].p50 == (61.0,) * 24
    assert forecasts["SE3"].p10 == (51.0,) * 24
    assert model.call_log["cost_usd"] == pytest.approx(12_000 * 2e-6 + 3_000 * 10e-6)
    assert model.call_log["rationale"] == "Windy and mild."
    request = client.calls[0]
    assert request["model"] == "claude-sonnet-5-5"
    assert request["thinking"] == {"type": "adaptive"}
    assert request["output_config"]["effort"] == "high"
    assert request["output_config"]["format"] == {
        "type": "json_schema",
        "schema": response_schema(),
    }
    assert "temperature" not in request and "tool_choice" not in request


def test_prompt_holds_data_only(tables, make_model) -> None:
    model = make_model(FakeClient(response(reply_json(NORMAL_DAY))))
    model.predict(model_input(tables, NORMAL_DAY))
    prompt = model.call_log["prompt"]
    assert "2026-12-02" in prompt and "Wednesday" in prompt
    assert len(re.findall(r"\n2026-12-01,-?\d", prompt)) == 4  # price rows, all four zones
    assert "2026-11-18," in prompt and "2026-11-17," not in prompt  # T-14 to T-1
    for other_model in (
        "naive_d7",
        "naive_sd",
        "lear_v1",
        "gbm_v1",
        "gbm_adaptive_v1",
        "ensemble_v1",
    ):
        assert other_model not in prompt
    assert "$" not in prompt  # every template field was filled


def test_invalid_reply_is_retried_once_with_the_error(tables, make_model) -> None:
    wrong_hours = reply_json(NORMAL_DAY, labels=[f"{h:02d}:00" for h in range(23)])
    client = FakeClient(response("not json at all"), response(reply_json(NORMAL_DAY)))
    model = make_model(client)
    model.predict(model_input(tables, NORMAL_DAY))
    assert len(model.call_log["attempts"]) == 2
    assert "Correction" in client.calls[1]["messages"][0]["content"]

    failing = make_model(FakeClient(response(wrong_hours), response(wrong_hours)))
    with pytest.raises(RuntimeError, match="expected 24 hours"):
        failing.predict(model_input(tables, NORMAL_DAY))
    assert len(failing.call_log["attempts"]) == 2
    assert failing.call_log["cost_usd"] == pytest.approx(2 * 0.054)  # failed calls still cost


def test_refusal_fails_without_retry_or_fallback(tables, make_model) -> None:
    client = FakeClient(response("", stop_reason="refusal"), response(reply_json(NORMAL_DAY)))
    model = make_model(client)
    with pytest.raises(RuntimeError, match="refusal"):
        model.predict(model_input(tables, NORMAL_DAY))
    assert len(client.calls) == 1
    assert "fallbacks" not in client.calls[0]


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        (lambda r: r["zones"]["SE1"][3].update(p10=99.0), "p10 <= p50 <= p90"),
        (lambda r: r["zones"]["SE4"][0].update(p50=float(6000), p90=float(6010)), "between"),
        (lambda r: r.update(rationale="word " * 81), "81 words"),
    ],
)
def test_validation_rules(tables, make_model, bad, message) -> None:
    reply = json.loads(reply_json(NORMAL_DAY))
    bad(reply)
    text = json.dumps(reply)
    model = make_model(FakeClient(response(text), response(text)))
    with pytest.raises(RuntimeError, match=message):
        model.predict(model_input(tables, NORMAL_DAY))


def test_dst_days(tables, make_model) -> None:
    autumn = make_model(FakeClient(response(reply_json(AUTUMN_DAY))))
    forecast = autumn.predict(model_input(tables, AUTUMN_DAY))
    assert "02:00 occurs twice" in autumn.call_log["prompt"]
    assert len(forecast["SE3"].p50) == 24  # canonical; 25 hours restored when written
    spring = make_model(FakeClient(response(reply_json(SPRING_DAY))))
    spring.predict(model_input(tables, SPRING_DAY))
    assert "there is no 02:00" in spring.call_log["prompt"]


def test_skipped_without_key(tables, make_model, monkeypatch) -> None:
    client = FakeClient()
    model = make_model(client)
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(ModelSkipped) as info:
        model.predict(model_input(tables, NORMAL_DAY))
    assert info.value.status == "skipped_no_key"
    assert client.calls == []


def test_skipped_over_budget(tables, make_model, tmp_path, monkeypatch) -> None:
    month = f"{datetime.now(UTC):%Y-%m}"
    record_spend(
        tmp_path / "spend.jsonl",
        {"called_at_utc": f"{month}-01T07:00:00Z", "dry_run": True, "cost_usd": 15.0},
    )
    assert month_spend(tmp_path / "spend.jsonl", month) == 15.0
    monkeypatch.setenv("CLAUDE_MAX_MONTHLY_USD", "15")
    client = FakeClient()
    with pytest.raises(ModelSkipped) as info:
        make_model(client).predict(model_input(tables, NORMAL_DAY))
    assert info.value.status == "skipped_budget"
    assert client.calls == []


def test_every_real_call_counts_toward_the_budget(tables, make_model, tmp_path) -> None:
    """Dry runs spend real money too: each attempt is in the spend ledger, flagged."""
    client = FakeClient(response("not json"), response(reply_json(NORMAL_DAY)))
    model = make_model(client, dry_run=True)
    model.predict(model_input(tables, NORMAL_DAY))
    lines = [json.loads(line) for line in (tmp_path / "spend.jsonl").read_text().splitlines()]
    assert len(lines) == 2  # the rejected attempt was paid for as well
    assert all(line["dry_run"] is True and line["request_id"] == "req_test" for line in lines)
    assert model.call_log["dry_run"] is True
    month = f"{datetime.now(UTC):%Y-%m}"
    assert month_spend(tmp_path / "spend.jsonl", month) == pytest.approx(2 * 0.054)
    assert month_spend(tmp_path / "spend.jsonl", "1999-01") == 0.0
