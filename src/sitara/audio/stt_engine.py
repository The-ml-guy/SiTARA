import os
import re
import time
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from typing import Callable, Optional

logger = logging.getLogger("STTEngine")


class STTEngine:
    """
    Parakeet for English commands and faster-whisper for multilingual dictation.
    Runs locally on CPU int8 to preserve VRAM for local LLMs/Ollama/LM Studio.
    """

    def __init__(
        self,
        model_size: str = "small",
        device: str = "cpu",
        compute_type: str = "int8",
        device_index: Optional[int] = None,
        lazy_load: bool = False,
    ):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.rate = 16000
        self.channels = 1
        self.model = None
        self.parakeet = None
        self.is_loaded = False
        self._load_thread: Optional[threading.Thread] = None

        if lazy_load:
            self._load_thread = threading.Thread(target=self._load_model, daemon=True)
            self._load_thread.start()
        else:
            self._load_model()

        self.device_index = device_index if device_index is not None else self._find_active_mic()

    def _find_active_mic(self) -> Optional[int]:
        """Auto-detects the hardware microphone, preferring the OS system default input device."""
        try:
            from sitara.audio.mic_utils import ensure_mic_unmuted_and_boosted
            ensure_mic_unmuted_and_boosted()
        except Exception:
            pass

        def _test_device_works(dev_id) -> bool:
            """Verifies a device can actually open a 16kHz mono input stream."""
            try:
                import sounddevice as sd
                with sd.InputStream(device=dev_id, samplerate=16000, channels=1, dtype="int16") as s:
                    s.read(256)
                return True
            except Exception:
                return False

        try:
            import sounddevice as sd

            # 1. Use the OS-level system default input device (NOT PortAudio's None which
            #    resolves to the MME Sound Mapper — a virtual device that often produces dead audio)
            sys_default = sd.default.device
            try:
                default_input_idx = int(sys_default[0])  # _InputOutputPair, list, or tuple
            except (TypeError, IndexError, ValueError):
                default_input_idx = int(sys_default) if sys_default is not None else -1
            if default_input_idx is not None and default_input_idx >= 0:
                dev_info = sd.query_devices(default_input_idx)
                if dev_info.get("max_input_channels", 0) > 0 and _test_device_works(default_input_idx):
                    logger.info(f"Using OS default input device #{default_input_idx}: '{dev_info.get('name')}'")
                    return default_input_idx

            # 2. Fallback: scan all non-WDM-KS devices and pick the first working one
            logger.warning("OS default input device not usable. Scanning all devices...")
            hostapis = sd.query_hostapis()
            devices = sd.query_devices()

            for idx, d in enumerate(devices):
                if d.get("max_input_channels", 0) <= 0:
                    continue
                api_info = hostapis[d.get("hostapi", 0)]
                api_name = api_info.get("name", "").lower()
                if "wdm" in api_name or "kernel streaming" in api_name:
                    continue

                if any(k in d.get("name", "").lower() for k in ["mic", "array", "input"]):
                    if _test_device_works(idx):
                        logger.info(f"Auto-selected input device #{idx}: '{d.get('name')}' ({api_name})")
                        return idx

            logger.warning("No candidate mic found. Falling back to PortAudio default (None).")
            return None

        except Exception as e:
            logger.debug(f"Mic auto-detect: {e}")
        return None

    def _load_model(self):
        try:
            import sherpa_onnx
            from sitara.core.paths import MODELS_DIR
            folder = MODELS_DIR / "parakeet"
            files = {part: str(folder / f"{part}.int8.onnx")
                     for part in ("encoder", "decoder", "joiner")}
            if all(os.path.isfile(path) for path in files.values()) and (folder / "tokens.txt").is_file():
                self.parakeet = sherpa_onnx.OfflineRecognizer.from_transducer(
                    **files, tokens=str(folder / "tokens.txt"), model_type="nemo_transducer", num_threads=4, provider="cpu")
                self.is_loaded = True
        except Exception as exc:
            logger.warning("Parakeet unavailable, using Whisper: %s", exc)
        try:
            from faster_whisper import WhisperModel

            logger.info(f"Loading faster-whisper model '{self.model_size}' on {self.device} ({self.compute_type})...")
            self.model = WhisperModel(self.model_size, device=self.device, compute_type=self.compute_type)
            self.is_loaded = True
            logger.info("faster-whisper model loaded successfully.")
        except Exception as e:
            logger.warning(f"Failed loading '{self.model_size}', trying cached English models: {e}")
            try:
                from faster_whisper import WhisperModel

                for fallback in ("base.en", "tiny.en"):
                    try:
                        self.model = WhisperModel(fallback, device=self.device, compute_type=self.compute_type,
                                                  local_files_only=True)
                    except Exception:
                        continue
                    self.model_size = fallback
                    self.is_loaded = True
                    logger.info("Loaded English fallback %s", fallback)
                    return
                logger.error("No cached English fallback available")
            except Exception as e2:
                logger.error(f"Failed to load fallback faster-whisper model: {e2}")
                self.model = None
                self.is_loaded = self.parakeet is not None

    def record_audio(self, output_filename: Optional[str] = None, record_seconds: float = 5.0) -> str:
        """Records fixed duration audio to a wav file."""
        import sounddevice as sd
        import soundfile as sf

        if not output_filename:
            from sitara.core.paths import CACHE_DIR
            temp_dir = CACHE_DIR / "audio"
            temp_dir.mkdir(parents=True, exist_ok=True)
            output_filename = str(temp_dir / f"temp_rec_{int(time.time()*1000)}.wav")

        os.makedirs(os.path.dirname(output_filename), exist_ok=True)
        logger.info(f"Recording audio for {record_seconds:.1f}s...")
        recording = sd.rec(
            int(record_seconds * self.rate),
            samplerate=self.rate,
            channels=self.channels,
            dtype="int16",
            device=self.device_index,
        )
        sd.wait()
        sf.write(output_filename, recording, self.rate)
        logger.info(f"Saved recording to {output_filename}")
        return output_filename

    def record_until_silence(
        self,
        output_filename: Optional[str] = None,
        max_seconds: float = 9.0,
        silence_threshold: float = 0,
        silence_duration: float = 1.8,
        initial_timeout: Optional[float] = None,
        on_speech_started: Optional[Callable] = None,
    ) -> Optional[str]:
        """
        Records microphone audio until a period of silence is detected or max_seconds reached.
        If initial_timeout is set and no speech occurs within that window, aborts early returning None.
        """
        import soundfile as sf

        audio_data = self._capture(
            max_seconds, silence_threshold, silence_duration, initial_timeout, on_speech_started
        )
        if audio_data is None:
            return None
        if not output_filename:
            from sitara.core.paths import CACHE_DIR
            temp_dir = CACHE_DIR / "audio"
            temp_dir.mkdir(parents=True, exist_ok=True)
            output_filename = str(temp_dir / f"temp_rec_{int(time.time()*1000)}.wav")

        os.makedirs(os.path.dirname(output_filename), exist_ok=True)
        sf.write(output_filename, audio_data, self.rate)
        return output_filename

    def _capture(
        self, max_seconds, silence_threshold, silence_duration, initial_timeout,
        on_speech_started, *, fast=False, cancel=None, on_pause=None,
    ) -> Optional[np.ndarray]:
        """Capture mono PCM. Retain a short lead-in instead of decoding the entire wait."""
        import sounddevice as sd

        chunk_size = 512 if fast else 1024
        chunks = []
        silence_chunks_limit = int((silence_duration * self.rate) / chunk_size)
        silent_chunks = 0
        started_speaking = False
        speech_notified = False

        # Adaptive threshold: if not explicitly set, calibrate from ambient noise
        auto_calibrate = (silence_threshold == 0)
        if auto_calibrate:
            silence_threshold = 80.0  # Safe default, will be refined from ambient noise

        logger.info(f"Listening (auto silence detection, threshold={silence_threshold:.0f}, timeout={initial_timeout})...")
        try:
            stream = sd.InputStream(device=self.device_index, samplerate=self.rate, channels=self.channels, dtype="int16")
        except Exception as err:
            logger.warning(f"InputStream failed on device={self.device_index}: {err}. Falling back to default device (None).")
            self.device_index = None
            stream = sd.InputStream(device=None, samplerate=self.rate, channels=self.channels, dtype="int16")

        with stream:
            total_chunks = int((max_seconds * self.rate) / chunk_size)
            initial_limit_chunks = int((initial_timeout * self.rate) / chunk_size) if initial_timeout else None
            calibration_amplitudes = []
            calibration_chunks = int((0.3 * self.rate) / chunk_size)  # First 0.3s for ambient calibration

            for chunk_idx in range(total_chunks):
                if cancel is not None and cancel.is_set():
                    return None
                data, _ = stream.read(chunk_size)
                chunks.append(data)
                amplitude = np.abs(data.astype(np.float32)).mean()
                if not started_speaking and len(chunks) > self.rate * 0.4 / chunk_size:
                    chunks.pop(0)

                # Auto-calibrate threshold from ambient noise in the first 0.3 seconds
                if auto_calibrate and chunk_idx < calibration_chunks and not started_speaking:
                    calibration_amplitudes.append(amplitude)
                    # Don't calibrate a command spoken immediately as background noise.
                    if fast and amplitude > max(160, silence_threshold):
                        auto_calibrate = False
                    elif chunk_idx < calibration_chunks - 1:
                        continue
                    else:
                        ambient = np.mean(calibration_amplitudes)
                        silence_threshold = max(ambient * 2.8, 30.0)  # At least 30 minimum threshold
                        logger.info(f"Ambient noise calibrated: {ambient:.1f} → silence_threshold={silence_threshold:.0f}")
                        continue

                if amplitude > silence_threshold:
                    if silent_chunks and on_pause:
                        on_pause(None)
                    if not started_speaking:
                        started_speaking = True
                        if on_speech_started and not speech_notified:
                            speech_notified = True
                            try:
                                on_speech_started()
                            except Exception:
                                pass
                    silent_chunks = 0
                else:
                    if started_speaking:
                        silent_chunks += 1
                        if on_pause and silent_chunks == 5:
                            on_pause(np.concatenate(chunks, axis=0).reshape(-1))
                        if silent_chunks >= silence_chunks_limit:
                            logger.info("Silence detected after speech, finished recording.")
                            break
                    elif initial_limit_chunks and chunk_idx >= initial_limit_chunks:
                        logger.info(f"Initial silence timeout reached ({initial_timeout}s). No speech detected.")
                        return None

        if not started_speaking:
            return None

        return np.concatenate(chunks, axis=0).reshape(-1)

    def clean_transcription(self, text: str, *, keep_wake=False) -> str:
        """Removes wake word artifacts and Whisper silence hallucinations."""
        import re
        if not text:
            return ""
        cleaned = text.strip()

        # 1. Filter out notorious Whisper silence/noise hallucinations
        hallucinations = [
            "thank you for watching", "thanks for watching", "subtitles by", "amara.org",
            "please subscribe", "subscribe to my channel", "thank you.", "thank you",
            "[blank_audio]", "[applause]", "[laughter]", "[music]", "bye!", "bye."
        ]
        for h in hallucinations:
            if h in cleaned.lower():
                cleaned = re.sub(re.escape(h), '', cleaned, flags=re.IGNORECASE).strip()

        if keep_wake:
            return cleaned
        # 2. Remove leading "Hey Tara", "Tara", "Hey Sitara", "Sitara", "Sarah", etc.
        cleaned = re.sub(r"^(?:hey\s+)?(?:si[\s\-]?)?tara[\s,.:!?-]+", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"^(?:hey\s+)?sitara[\s,.:!?-]+", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"^(?:hey\s+)?(?:sarah|sara|terra|tiara)[\s,.:!?-]+", "", cleaned, flags=re.IGNORECASE).strip()
        return cleaned

    def transcribe(self, audio_file: str | np.ndarray, *, fast=False, keep_wake=False) -> str:
        """Decode a file or normalized 16 kHz mono samples."""
        if fast and self.parakeet is not None and isinstance(audio_file, np.ndarray):
            try:
                stream = self.parakeet.create_stream()
                stream.accept_waveform(self.rate, audio_file.reshape(-1))
                self.parakeet.decode_stream(stream)
                return self.clean_transcription(stream.result.text, keep_wake=keep_wake)
            except Exception:
                logger.exception("Parakeet failed, using Whisper")
        if not self.is_loaded:
            if self._load_thread and self._load_thread.is_alive():
                logger.info("Faster-whisper model is loading in background, waiting...")
                self._load_thread.join(timeout=35)

        if not self.is_loaded or not self.model:
            logger.error("STTEngine not loaded. Cannot transcribe.")
            return ""
        if not isinstance(audio_file, np.ndarray) and (not audio_file or not os.path.exists(audio_file)):
            return ""

        try:
            multilingual = not self.model_size.endswith(".en")
            segments, info = self.model.transcribe(
                audio_file,
                beam_size=3 if fast else 5,
                **({"temperature": 0.0, "best_of": 1} if fast else {}),
                language=None if multilingual else "en",
                task="transcribe",
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=650, speech_pad_ms=300),
                initial_prompt=("Indian English and Hinglish. SiTara, Flipkart, Lucknow, Mumbai, Delhi."
                                if multilingual else "Indian English. SiTara, Flipkart, Lucknow, Mumbai, Delhi.")
            )
            text = " ".join([segment.text for segment in segments]).strip()
            logger.info(f"Transcribed audio: '{text}' (lang={info.language}, prob={info.language_probability:.2f})")
            return self.clean_transcription(text, keep_wake=keep_wake)
        except Exception as e:
            logger.exception(f"Error transcribing audio: {e}")
            return ""

    def listen_and_transcribe(
        self,
        record_seconds: Optional[float] = None,
        initial_timeout: Optional[float] = None,
        on_speech_started: Optional[Callable] = None,
        *,
        fast: bool = False,
        cancel: Optional[threading.Event] = None,
        on_transcribing: Optional[Callable] = None,
    ) -> str:
        """Records from microphone and returns transcribed text."""
        def cancelled():
            return cancel is not None and cancel.is_set()

        def decode(samples):
            if cancelled():
                return ""
            return self.transcribe(samples.reshape(-1).astype(np.float32) / 32768.0, fast=fast)

        # Start decoding after 160 ms of quiet, but keep the mic open for the full
        # pause. Resumed speech invalidates the draft. Only the final text may run.
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="VoiceDecode") as worker:
            draft = None

            def pause(samples):
                nonlocal draft
                if draft is not None:
                    draft.cancel()
                draft = worker.submit(decode, samples) if samples is not None else None

            if record_seconds:
                import sounddevice as sd

                samples = sd.rec(int(record_seconds * self.rate), samplerate=self.rate,
                                 channels=1, dtype="int16", device=self.device_index)
                sd.wait()
            else:
                samples = self._capture(
                    15.0, 0, (0.48 if self.parakeet else 0.64) if fast else 1.8, initial_timeout, on_speech_started,
                    fast=fast, cancel=cancel, on_pause=pause if fast else None,
                )
            if samples is None or cancelled():
                return ""
            if on_transcribing:
                on_transcribing()
            text = (draft or worker.submit(decode, samples)).result()
            return "" if cancelled() else text
