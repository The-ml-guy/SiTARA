"""Streaming Indian English ASR. Each utterance gets its own decoder state."""
import numpy as np


def load_recognizer():
    from sitara.core.paths import MODELS_DIR
    folder = MODELS_DIR / "zipformer-in"
    if not (folder / "tokens.txt").is_file():
        return None
    import sherpa_onnx
    files = {part: str(folder / f"{part}-epoch-10-avg-5-chunk-64-left-256.int8.onnx")
             for part in ("encoder", "decoder", "joiner")}
    if not all((folder / name).is_file() for name in files.values()):
        return None
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        **files, tokens=str(folder / "tokens.txt"), num_threads=3, provider="cpu")


class Utterance:
    def __init__(self, recognizer):
        self.recognizer = recognizer
        self.stream = recognizer.create_stream()

    def feed(self, samples):
        self.stream.accept_waveform(16000, samples)
        self.decode()

    def decode(self):
        while self.recognizer.is_ready(self.stream):
            self.recognizer.decode_stream(self.stream)

    def finish(self):
        self.stream.accept_waveform(16000, np.zeros(8000, dtype=np.float32))
        self.stream.input_finished()
        self.decode()
        return self.recognizer.get_result(self.stream).strip()
