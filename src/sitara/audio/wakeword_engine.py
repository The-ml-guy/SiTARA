import os
import time
import logging
import threading
from typing import Callable, Optional
import numpy as np

logger = logging.getLogger("WakeWordEngine")

_POST_SPEAK_COOLDOWN = 0.6  # Seconds to wait after speaking before resuming (reduced from 1.2s for responsiveness)


class WakeWordEngine:
    """
    OpenWakeWord-based background microphone listener for custom wakewords (e.g. 'Hey Tara').
    """

    def __init__(
        self,
        callback: Optional[Callable[[], None]] = None,
        model_path: Optional[str] = None,
        threshold: float = 0.30,
        min_retrigger_interval: float = 3.5,
        device_index: Optional[int] = None,
    ):
        self.callback = callback
        # Check configured model path from settings if available
        try:
            from sitara.core.settings_manager import SettingsManager
            cfg = SettingsManager.get_instance().settings
            self.threshold = float(cfg.get("wakeword_sensitivity", threshold))
            if not model_path and cfg.get("wakeword_model_path"):
                configured_model = str(cfg.get("wakeword_model_path")).strip()
                if configured_model and os.path.isfile(configured_model):
                    model_path = os.path.abspath(configured_model)
        except Exception:
            self.threshold = threshold
        self.min_retrigger_interval = min_retrigger_interval
        self.is_loaded = False
        self.is_listening = False
        self._listening_lock = threading.Lock()  # Guards is_listening state changes
        self.thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._callback_pending = threading.Event()
        self._last_trigger_time: float = 0.0
        self.target_phrases = ["hey tara", "okay tara", "hello tara"]

        # Locate model
        self.model_path = model_path or self._find_default_model()
        self._load_model()
        self.device_index = device_index

    def _find_default_model(self) -> str:
        from sitara.core.paths import AUDIO_MODELS_DIR
        candidates = [
            str(AUDIO_MODELS_DIR / "hey_tara.onnx"),
            str(AUDIO_MODELS_DIR / "hey_tara.tflite"),
            os.path.join(os.getcwd(), "models", "audio", "hey_tara.onnx"),
            os.path.join(os.getcwd(), "hey_tara.onnx"),
        ]
        for c in candidates:
            abs_c = os.path.abspath(c)
            if os.path.isfile(abs_c):
                return abs_c
        return "alexa"  # Fallback to built-in openwakeword model if custom not found

    def _load_model(self):
        try:
            from openwakeword.model import Model

            logger.info(f"Loading openWakeWord model from '{self.model_path}'...")
            is_onnx = self.model_path.endswith(".onnx")
            kwargs = {"inference_framework": "onnx"} if is_onnx else {}

            # Verify external ONNX data weights file if present
            if is_onnx:
                data_path = f"{self.model_path}.data"
                if os.path.isfile(data_path):
                    logger.info(f"Found ONNX external weights file: {data_path}")

            self.model = Model(wakeword_models=[self.model_path], **kwargs)
            self.is_loaded = True
            logger.info(f"openWakeWord model loaded successfully: {self.model_path} (models: {list(self.model.models.keys())})")
        except Exception as e:
            logger.error(f"Failed to load openWakeWord model: {e}")
            self.model = None
            self.is_loaded = False

    def reload_model(self, new_model_path: Optional[str] = None) -> bool:
        """Reloads the wake word model, optionally switching to a new model path."""
        was_listening = self.is_listening
        if was_listening:
            self.pause_listening()

        if new_model_path and os.path.isfile(new_model_path):
            self.model_path = os.path.abspath(new_model_path)
        else:
            self.model_path = self._find_default_model()

        self._load_model()

        if was_listening and self.is_loaded:
            self.resume_listening(cooldown=0.2)

        return self.is_loaded

    def start_listening(self):
        """Starts background microphone thread."""
        if not self.is_loaded:
            logger.warning("Wake word model not loaded. Cannot start background listening.")
            return False
        if self.is_listening:
            logger.info("Wake word engine already listening.")
            return True

        self.is_listening = True
        self._stop_event.clear()
        self.thread = threading.Thread(target=self._listen_loop, daemon=True, name="WakeWordThread")
        self.thread.start()
        logger.info("Wake word listening started.")
        return True

    def stop_listening(self):
        """Stops background microphone thread."""
        self.is_listening = False
        self._stop_event.set()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2.0)
        logger.info("Wake word listening stopped.")

    def pause_listening(self):
        """Temporarily pauses wake word detection (e.g. while agent speaks or records user)."""
        with self._listening_lock:
            self.is_listening = False

    def resume_listening(self, cooldown: float = _POST_SPEAK_COOLDOWN):
        """Resumes listening after optional cooldown delay to let speaker echoes fade."""
        if not self._stop_event.is_set():
            if cooldown > 0:
                t = threading.Thread(target=self._delayed_resume, args=(cooldown,), daemon=True)
                t.start()
            else:
                self._do_resume()

    def _delayed_resume(self, delay: float):
        time.sleep(delay)
        self._do_resume()

    def _do_resume(self):
        if not self._stop_event.is_set():
            self._flush_model_buffer()
            with self._listening_lock:
                self.is_listening = True
            logger.debug("Wake word detection resumed.")

    def _flush_model_buffer(self):
        """Feeds silence so the internal rolling score decays back to zero."""
        try:
            if self.model:
                silence = np.zeros(1280, dtype=np.int16)
                for _ in range(15):  # ~1.2s silence (increased from 8 for better score decay after TTS)
                    self.model.predict(silence)
        except Exception as e:
            logger.debug(f"Buffer flush exception: {e}")

    def _listen_loop(self):
        try:
            import sounddevice as sd
        except ImportError:
            logger.error("sounddevice is required for WakeWordEngine.")
            self.is_listening = False
            return

        FORMAT = "int16"
        CHANNELS = 1
        RATE = 16000
        CHUNK = 1280
        _last_score_log_time = 0.0  # For periodic score debugging

        while not self._stop_event.is_set():
            try:
                with sd.InputStream(device=self.device_index, samplerate=RATE, channels=CHANNELS, dtype=FORMAT, blocksize=CHUNK) as stream:
                    logger.info(f"Wake word stream opened on device={self.device_index}, threshold={self.threshold}")
                    while not self._stop_event.is_set():
                        if not self.is_listening:
                            if self._callback_pending.is_set():
                                break
                            time.sleep(0.05)
                            continue

                        audio_chunk, overflowed = stream.read(CHUNK)
                        if overflowed:
                            continue

                        audio_data = audio_chunk.flatten()
                        audio_amp = np.abs(audio_data).mean()
                        prediction = self.model.predict(audio_data)

                        # Periodic score logging every 5 seconds for debugging
                        now_log = time.monotonic()
                        if now_log - _last_score_log_time >= 5.0:
                            scores_str = ", ".join(f"{k}={v:.3f}" for k, v in prediction.items())
                            logger.debug(f"[WakeWord] amp={audio_amp:.0f} scores: {scores_str}")
                            _last_score_log_time = now_log

                        for mdl, score in prediction.items():
                            # Near-threshold logging for debugging missed detections
                            if 0.15 <= score < self.threshold:
                                logger.debug(f"[WakeWord] Near-miss: '{mdl}' score={score:.3f} (threshold={self.threshold}), amp={audio_amp:.0f}")

                            if score >= self.threshold:
                                now = time.monotonic()
                                elapsed = now - self._last_trigger_time

                                if elapsed < self.min_retrigger_interval:
                                    logger.debug(
                                        f"Suppressed re-trigger (score={score:.3f}, elapsed={elapsed:.1f}s)"
                                    )
                                    self._flush_model_buffer()
                                    break

                                logger.info(f"🎤 Wake word detected! '{mdl}' (score: {score:.3f}, amp: {audio_amp:.0f})")
                                self._last_trigger_time = now
                                self.pause_listening()
                                self._callback_pending.set()
                                break

                        time.sleep(0.01)

                if self._callback_pending.is_set():
                    try:
                        if self.callback:
                            self.callback()
                    except Exception as e:
                        logger.exception(f"Error in wake word callback: {e}")
                    finally:
                        self._callback_pending.clear()
                        self.resume_listening(cooldown=_POST_SPEAK_COOLDOWN)

            except Exception as e:
                logger.error(f"Wake word listening stream error: {e}")
                if self.device_index is not None:
                    logger.info("Resetting wake word device_index to None (default audio input device) for retry.")
                    self.device_index = None
                time.sleep(1.0)
