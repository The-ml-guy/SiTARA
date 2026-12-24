"""Measure local speech-end to final transcript latency without accessing a microphone."""

import argparse
import os
import statistics
import sys
import time
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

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


def prepare_audio(pcm, rate):
    data = np.frombuffer(pcm, dtype="<i2")
    if not len(data):
        raise ValueError("Empty audio sample")
    positions = np.arange(0, len(data), rate / 16000)
    samples = np.interp(positions, np.arange(len(data)), data).astype(np.int16)
    speech = np.flatnonzero(np.abs(samples.astype(np.int32)) > 160)
    if not len(speech):
        raise ValueError("No speech above the benchmark threshold")
    end = speech[-1] + 1
    return np.pad(samples[:end], (6400, 0))


def wav_audio(path):
    with wave.open(str(path), "rb") as source:
        if source.getnchannels() != 1 or source.getsampwidth() != 2:
            raise ValueError(f"{path} must be mono 16-bit PCM")
        return prepare_audio(source.readframes(source.getnframes()), source.getframerate())


def command_audio(voice, text):
    pcm = b"".join(c.audio_int16_bytes for c in voice.synthesize(text))
    return prepare_audio(pcm, voice.config.sample_rate)


def main():
    os.environ["HF_HUB_OFFLINE"] = "1"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wav", type=Path, nargs="+", help="Replay existing mono 16-bit WAV files")
    args = parser.parse_args()
    if args.wav:
        commands = [path.name for path in args.wav]
        samples = [wav_audio(path) for path in args.wav]
    else:
        tts = TTSEngine()
        if not tts.use_piper:
            raise SystemExit("Install the local Piper voice or provide --wav files.")
        commands = ["Open Notepad.", "Switch to Calculator.", "Stop.", "List open windows.",
                    "Press page down."]
        samples = [command_audio(tts.voice, text) for text in commands]

    stt = STTEngine(device_index=0)
    if stt.model is None:
        raise SystemExit("Standard mode requires a cached faster-whisper model.")
    failed = False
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
            ms = round(elapsed * 1000)
            if text.strip() and stream.index >= len(pcm) and elapsed >= 0:
                times.append(ms)
            else:
                failed = True
            print(f"{mode} {ms} ms | {expected} -> {text!r}", flush=True)
        median = f"{statistics.median(times)} ms" if times else "unavailable"
        print(f"{mode} median {median} ({len(times)}/{len(samples)} completed replays)")
    if failed:
        raise SystemExit("Empty transcript or capture stopped before speech ended.")


if __name__ == "__main__":
    main()
