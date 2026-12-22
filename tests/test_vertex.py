import json
import httpx

from sitara.core.settings_manager import SettingsManager
from sitara.llm.gemma_client import GemmaClient


def test_vertex_and_local_switch(tmp_path, monkeypatch):
    settings = SettingsManager(str(tmp_path / "settings.json"))
    settings.update({"llm_provider": "vertex", "vertex_api_key": "dummy-secret"})
    monkeypatch.setattr(SettingsManager, "get_instance", lambda: settings)
    assert "dummy-secret" not in json.dumps(settings.get_safe_settings())
    client = GemmaClient()
    client.client.close()

    def respond(request):
        if request.url.host == "localhost":
            assert "authorization" not in request.headers
            assert "x-goog-api-key" not in request.headers
            return httpx.Response(200, json={"choices": [{"message": {"content": "local"}}]})
        assert request.url.host == "aiplatform.googleapis.com"
        assert request.headers["x-goog-api-key"] == "dummy-secret"
        assert "dummy-secret" not in str(request.url)
        body = json.loads(request.content)
        assert body["contents"][0]["role"] == "user"
        result = {"candidates": [{"content": {"parts": [{"text": "Ready"}]}}]}
        if request.url.path.endswith(":streamGenerateContent"):
            return httpx.Response(200, text="data: " + json.dumps(result) + "\n\n")
        return httpx.Response(200, json=result)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client.client:
        messages = [{"role": "user", "content": "Hello"}]
        assert client.test_connection()["reply"] == "Ready"
        assert list(client.stream_chat(messages)) == ["Ready"]
        client.update_config("lmstudio", model="local")
        assert client.generate_chat(messages) == "local"
