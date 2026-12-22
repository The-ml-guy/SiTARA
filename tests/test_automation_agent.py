from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import json

import httpx

from google.oauth2.credentials import Credentials
from automation_agent import llm_client as llm
from automation_agent.budget import Budget, BudgetExceeded
from automation_agent.config import INPUT_RATE, MODEL
from automation_agent.main import test_budget as verify_budget


def test_reservations(tmp_path):
    verify_budget()
    ledger = Budget(tmp_path / "budget.db", 3 * INPUT_RATE)

    def charge(_):
        try:
            ledger.reserve(1, 0)
            return 1
        except BudgetExceeded:
            return 0

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(charge, range(10))) == 3


def test_sdk_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "unused-test-key")
    ledger = Budget(tmp_path / "usage.db")
    calls = []

    def send(self, request, **kwargs):
        assert request.url.host == "aiplatform.googleapis.com"
        assert "/locations/global/" in request.url.path
        assert MODEL in request.url.path
        assert "x-goog-api-key" not in request.headers and "key" not in request.url.params
        if request.url.path.endswith(":countTokens"):
            return httpx.Response(200, json={"totalTokens": 30}, request=request)
        calls.append(json.loads(request.content))
        if len(calls) < 3:
            return httpx.Response(503, json={"error":{"message":"retry","code":503}}, request=request)
        return httpx.Response(200, request=request, json={
            "candidates":[{"content":{"role":"model","parts":[{"text":"OK"}]}}],
            "usageMetadata":{"promptTokenCount":30, "totalTokenCount":35,
                             "thoughtsTokenCount":2, "candidatesTokenCount":3}})

    with patch.object(llm, "Budget", return_value=ledger), patch.object(llm.google.auth, "default",
            return_value=(Credentials("test-token"), "fake-project")), patch.object(httpx.Client, "send", send), patch.object(llm.time, "sleep"):
        assert llm.ask("Describe", b"png") == "OK"
    assert len(calls) == 3

    for call in calls:
        assert call["generationConfig"]["thinkingConfig"]["thinking_level"] == "MINIMAL"
        assert call["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/png"
    assert ledger.today()["attempts"] == 3
    assert ledger.today()["unresolved"] == 2
    assert ledger.today()["output_tokens"] == 5


def test_nse():
    import pandas as pd
    from automation_agent.stock_check import check_stock
    with patch("yfinance.Ticker") as ticker:
        ticker.return_value.history.return_value = pd.DataFrame(
            {"Close":[12.3], "Volume":[90]}, index=pd.to_datetime(["2026-01-01"]))
        ticker.return_value.get_info.return_value = {"marketCap":100}
        for symbol in ("TATAGOLD.NS", "LTF.NS", "MAHABANK.NS", "UNIONBANK.NS"):
            assert check_stock(symbol)["volume"] == 90
            ticker.assert_called_with(symbol)



