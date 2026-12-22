import json
from unittest.mock import Mock, call

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sitara.api import goals
from sitara.core.orchestrator_agent import OrchestratorAgent
from sitara.core.runtime import SiTaraRuntime
from sitara.core.weather import NEEDS_CITY, weather_location
from sitara.memory.short_term_memory import ShortTermMemory
from sitara.tools import mcp_web_server as web


@pytest.mark.parametrize("request_text,expected", [
    ("what is the weather now in lucknow ?", "lucknow"),
    ("What's the weather like right now in New Delhi?", "new delhi"),
    ("weather in Lucknow right now", "lucknow"),
    ("Weather forecast for today in Lucknow", "lucknow"),
    ("Lucknow weather today", "lucknow"),
    ("How is the weather in New York, USA today?", "new york, usa"),
    ("Is it raining now in Mumbai?", "mumbai"),
    ("current weather", ""),
    ("What is the weather here?", ""),
    ("Weather now in?", NEEDS_CITY),
    ("I asked for Lucknow", None),
    ("train status in Lucknow", None),
    ("write a weather app", None),
])
def test_location(request_text, expected):
    assert weather_location(request_text, None) == expected


def test_weather_corrections_require_recent_context():
    memory = Mock()
    memory.get_messages.return_value = [
        {"role": "user", "content": "weather now in Lucknow"},
        {"role": "assistant", "content": "Currently in Chhindwara, India: 25°C"},
    ]
    for query in ["I asked for Lucknow", "No, I meant Lucknow.", "Lucknow weather",
                  "I said Lucknow, not Chhindwara", "What about Lucknow?"]:
        assert weather_location(query, memory) == "lucknow"
    assert weather_location("What about my email?", memory) is None
    memory.get_messages.return_value.append({"role": "user", "content": "i asked for lucknow"})
    assert weather_location("I asked for Lucknow", memory) == "lucknow"
    memory.get_messages.return_value.append({"role": "assistant", "content": "Another topic."})
    assert weather_location("I asked for Lucknow", memory) is None


@pytest.mark.parametrize("channel", ["stream", "goal", "voice"])
def test_two_turn_weather(channel, tmp_path, monkeypatch):
    rt = object.__new__(SiTaraRuntime)
    memory = ShortTermMemory(str(tmp_path / "memory.json"), archive_store=Mock())
    llm = Mock()
    rt.orchestrator = OrchestratorAgent(llm, memory, Mock(), Mock(), Mock(), Mock(), Mock())
    rt.maybe_speak = Mock()
    monkeypatch.setattr(SiTaraRuntime, "get_instance", lambda: rt)
    weather = Mock(side_effect=lambda city: f"Currently in {city.title()}, India: 20°C")
    monkeypatch.setattr(web, "get_weather", weather)
    app = FastAPI()
    app.include_router(goals.router)
    with TestClient(app) as client:
        for query, city in [("what is the weather now in lucknow ?", "Lucknow"),
                            ("i asked for lucknow", "Lucknow"), ("I meant Delhi.", "Delhi")]:
            if channel == "voice":
                reply = rt.handle_voice_command(query)
            else:
                response = client.post("/" + channel, json={"goal": query})
                assert response.status_code == 200
                if channel == "stream":
                    reply = json.loads(response.text.splitlines()[0].removeprefix("data: "))["content"]
                else:
                    reply = response.json()["message"]
            assert city in reply
    assert weather.call_args_list == [call("lucknow"), call("lucknow"), call("delhi")]
    assert not llm.mock_calls


def test_wrong_city_is_not_reported_as_requested_weather(monkeypatch):
    response = Mock(status_code=200)
    response.json.return_value = {
        "nearest_area": [{"areaName": [{"value": "Chhindwara"}]}],
        "current_condition": [{"temp_C": "25"}],
    }
    get = Mock(return_value=response)
    monkeypatch.setattr(web.requests, "get", get)
    result = OrchestratorAgent._check_direct_tools(None, "weather now in Lucknow")
    assert "/lucknow?" in get.call_args.args[0]
    assert result["status"] == "error"
    assert "Lucknow" in result["message"] and "25°C" not in result["message"]
