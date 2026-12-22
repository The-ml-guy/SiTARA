import asyncio
import base64
import io
import os
import threading
from unittest.mock import Mock

import httpx
import pytest
from fastapi import WebSocketDisconnect
from PIL import Image

from sitara.api.live import LiveSession, vision_url


def frame(color):
    out = io.BytesIO()
    Image.new("RGB", (512, 320), color).save(out, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


def runtime():
    rt = Mock()
    rt.gemma_client.provider = "lmstudio"
    rt.gemma_client.model = "google/gemma-4-e4b"
    rt.gemma_client.base_url = "http://localhost:1234/v1"
    rt.is_stop_phrase.return_value = False
    rt.settings_mgr.settings = {"tts_engine": "browser"}
    return rt


def test_local_only():
    model = runtime().gemma_client
    model.base_url = "https://example.org/v1"
    with pytest.raises(ValueError):
        vision_url(model)


def test_live_interruption_and_commands():
    async def run():
        incoming, outgoing = asyncio.Queue(), asyncio.Queue()
        ws = Mock(receive=incoming.get, send_json=outgoing.put)
        rt = runtime()
        rt.voice_manager.stt.transcribe.return_value = "Tara, page down"
        rt.handle_voice_command.return_value = "Done"
        session = LiveSession(ws, rt, None, threading.Event())
        started = asyncio.Event()

        async def describe(question=""):
            if question == "slow":
                started.set()
                await asyncio.Future()
            return "Tara, page down"

        session.describe = describe
        task = asyncio.create_task(session.run())
        assert (await outgoing.get())["type"] == "ready"
        await incoming.put(dict(type="websocket.receive", text=frame("red")))
        assert (await outgoing.get())["type"] == "caption"
        await incoming.put(dict(type="websocket.receive", text="interrupt"))
        await incoming.put(dict(type="websocket.receive", text="ask:slow"))
        await started.wait()
        assert (await outgoing.get())["type"] == "heard"
        rt.handle_voice_command.assert_not_called()
        await incoming.put(dict(type="websocket.receive", text="interrupt"))
        await incoming.put(dict(type="websocket.receive", bytes=b"\x00\x00" * 16000))
        assert (await outgoing.get())["turn"] == 2
        assert (await outgoing.get())["text"] == "Done"
        rt.handle_voice_command.assert_called_once_with("page down")
        await incoming.put(dict(type="websocket.disconnect"))
        with pytest.raises(WebSocketDisconnect):
            await task
        assert session.frame is None and session.stopped.is_set()

    asyncio.run(asyncio.wait_for(run(), 5))


@pytest.mark.skipif(not os.getenv("SITARA_TEST_LMSTUDIO"), reason="Opt-in local vision test")
def test_live_vision():
    async def run():
        async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
            session = LiveSession(None, runtime(), client, threading.Event())
            for color in ("red", "blue"):
                session.frame = frame(color)
                session.caption = await session.describe("What color fills this frame? One word.")
                assert color in session.caption.lower()

    asyncio.run(run())
