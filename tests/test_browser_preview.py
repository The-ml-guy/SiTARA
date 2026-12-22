from io import BytesIO
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from sitara.api.goals import router
from sitara.core import browser_captures as captures
from sitara.core.orchestrator_agent import OrchestratorAgent
from sitara.tools.browser_tools import BrowserTools


def test_capture_access_and_expiry(monkeypatch):
    monkeypatch.setattr(captures, "_images", captures.OrderedDict())
    app = FastAPI()
    app.include_router(router)
    image = Image.new("RGB", (10, 10), "white")
    buf = BytesIO()
    image.save(buf, format="PNG")
    assert not captures.nonblank(buf.getvalue())
    image.putpixel((0, 0), (1, 2, 3))
    buf = BytesIO()
    image.save(buf, format="PNG")
    png = buf.getvalue()
    assert captures.nonblank(png)
    with patch.object(captures, "monotonic", return_value=10):
        key = captures.store(png)
        path = "/browser-capture/" + key
        assert captures.latest() == key
        assert TestClient(app).get(path).status_code == 403
        local = TestClient(app, client=("127.0.0.1", 9999))
        response = local.get(path)
        assert response.content == png and response.headers["content-type"] == "image/png"
    with patch.object(captures, "monotonic", return_value=611):
        assert local.get(path).status_code == 404
        assert captures.latest() is None


def test_direct_screenshot():
    with patch.object(BrowserTools, "browser_navigate") as nav, patch.object(BrowserTools, "browser_screenshot") as shot:
        nav.return_value = {"status": "error"}
        run = OrchestratorAgent._check_direct_tools
        assert run(None, "screenshot https://example.com")["status"] == "error"
        shot.assert_not_called()
        nav.return_value = {"status": "success"}
        run(None, "take a screenshot of https://example.com")
        shot.assert_called_once_with()
