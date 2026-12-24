import io
import json
import wave
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

from scripts import benchmark_e2b as bench
from scripts.benchmark_voice import prepare_audio, wav_audio


@pytest.fixture
def runner(tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "ROOT", tmp_path)
    instance = bench.Runner(1234, "studio")
    with instance.client:
        yield instance


def test_vision_requires_current_verified_capture(runner, monkeypatch):
    png = io.BytesIO()
    Image.new("RGBA", (20, 20), "red").save(png, "PNG")
    monkeypatch.setattr(bench.browser_captures, "read", {"good": png.getvalue()}.get)
    agent = Mock()
    monkeypatch.setattr(bench, "BrowserAgent", lambda *args: agent)
    monkeypatch.setattr(bench, "ToolManager", Mock)
    first = dict(status="success", capture_id="good", message="captured",
                 url="https://books.toscrape.com/catalogue/its-only-the-himalayas_981/index.html")
    expired = dict(first, capture_id="expired",
                   url="https://books.toscrape.com/catalogue/full-moon-over-noahs-ark_1/index.html")
    agent.execute_browser_task.side_effect = [first, expired, first, expired, first]
    runner.navigate(Mock())
    assert [row["ok"] for row in runner.results] == [True, False, False, False, True]
    assert [p.name for p in runner.folder.glob("*.jpg")] == ["first.jpg"]
    runner.read_frame = Mock(return_value=dict(
        text="It’s Only the Himalayas\n£45.17\n19 available", finish="stop", total_ms=9))
    runner.vision()
    assert runner.read_frame.call_count == 1
    assert [r["ok"] for r in runner.results[-3:]] == [True, False, False]
    assert not runner.summary()
    stats = json.loads((runner.folder / "summary.json").read_text())
    assert stats["vision"] == {"passed": 1, "attempted": 3, "median_pass_ms": 9}
    repeat = bench.Runner(1234, "studio")
    with repeat.client:
        assert repeat.folder != runner.folder
        repeat.read_frame = Mock()
        repeat.vision()
        repeat.read_frame.assert_not_called()


@pytest.mark.parametrize("text,finish,expected", [
    ("Order 231, blue", "stop", True),
    ("Order 1231, blue", "stop", False),
    ("Order 231, blue or red", "stop", False),
    ("Order 231, blue", "length", False),
])
def test_live_scoring(runner, text, finish, expected):
    runner.save_live({"text": text, "finish": finish}, 0)
    assert runner.results[0]["ok"] is expected


def test_wav_replay_resamples_and_keeps_full_scale_negative_sample(tmp_path):
    path = tmp_path / "test.wav"
    with wave.open(str(path), "wb") as dest:
        dest.setparams((1, 2, 8000, 0, "NONE", ""))
        dest.writeframes(np.array([0, -32768, 0, 0], dtype="<i2").tobytes())
    audio = wav_audio(path)
    assert not audio[:6400].any()
    assert audio[6400:].tolist() == [0, -16384, -32768, -16384]
    with pytest.raises(ValueError, match="No speech"):
        prepare_audio(bytes(20), 16000)
