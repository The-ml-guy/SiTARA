"""Measure local speech-end to final transcript latency without accessing a microphone."""

import os
import statistics
import sys
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ["HF_HUB_OFFLINE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sitara.audio.stt_engine import STTEngine
from sitara.audio.tts_engine import TTSEngine


class Replay:
    """Pace synthetic microphone reads at 16 kHz, including silence after the command."""

    def __init__(self, pcm):
        self.pcm = pcm
        self.index = 0

    def __enter__(self):
        self.start = time.perf_counter()
        return self

    def __exit__(self, *args):
        pass

    def read(self, size):
        samples = self.pcm[self.index:self.index + size]
        self.index += size
        time.sleep(max(0, self.start + self.index / 16000 - time.perf_counter()))
        return np.pad(samples, (0, size - len(samples)))[:, None], False


def command_audio(voice, text):
    pcm = b"".join(c.audio_int16_bytes for c in voice.synthesize(text))
    data = np.frombuffer(pcm, dtype=np.int16)
    positions = np.arange(0, len(data), voice.config.sample_rate / 16000)
    samples = np.interp(positions, np.arange(len(data)), data).astype(np.int16)
    end = np.flatnonzero(np.abs(samples) > 160)[-1] + 1
    return np.pad(samples[:end], (6400, 0))


def main():
    tts = TTSEngine()
    stt = STTEngine(device_index=0)
    if not tts.use_piper or not stt.is_loaded:
        raise SystemExit("Install the local Piper voice and cache faster-whisper first.")
    commands = ["Open Notepad.", "Switch to Calculator.", "Stop.", "List open windows.",
                "Press page down."]
    samples = [command_audio(tts.voice, text) for text in commands]
    for mode, fast in [("Standard", False), ("Fast", True)]:
        model = "parakeet-tdt-v2" if fast and stt.parakeet is not None else stt.model_size
        print(f"{mode} model {model}")
        stt.transcribe(samples[0].astype(np.float32) / 32768, fast=fast)
        times = []
        for expected, pcm in zip(commands, samples):
            stream = Replay(pcm)
            with patch("sounddevice.InputStream", return_value=stream):
                text = stt.listen_and_transcribe(fast=fast)
                elapsed = time.perf_counter() - stream.start - len(pcm) / 16000
            times.append(round(elapsed * 1000))
            print(f"{mode} {times[-1]} ms | {expected} -> {text!r}", flush=True)
        print(f"{mode} median {statistics.median(times)} ms")


if __name__ == "__main__":
    main()
