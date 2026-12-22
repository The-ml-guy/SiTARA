import os
import wave
import uuid
import logging
import threading
from typing import Optional

logger = logging.getLogger("TTSEngine")


class TTSEngine:
    """
    Text-To-Speech Engine using Piper Neural TTS with fallback to Windows SAPI5 (pyttsx3).
    """

    def __init__(self, model_name: str = "en_US-hfc_female-medium", lazy_load: bool = False):
        self.model_name = model_name
        self.model_path = self._find_model_path(f"{model_name}.onnx")
        self.config_path = self._find_model_path(f"{model_name}.onnx.json")

        self.voice = None
        self.use_piper = False
        self.pyttsx3_engine = None
        self._play_lock = threading.Lock()
        self._cancel = threading.Event()
        self._load_thread: Optional[threading.Thread] = None

        if lazy_load:
            self._load_thread = threading.Thread(target=self._init_engines, daemon=True, name="TTSLoader")
            self._load_thread.start()
        else:
            self._init_engines()

    def _init_engines(self):
        self._load_piper()
        if not self.use_piper:
            self._load_pyttsx3()

    def _find_model_path(self, filename: str) -> str:
        from sitara.core.paths import AUDIO_MODELS_DIR
        candidates = [
            str(AUDIO_MODELS_DIR / filename),
            os.path.join(os.getcwd(), "models", "audio", filename),
            os.path.join(os.getcwd(), "audio_models", filename),
            os.path.join(os.getcwd(), filename),
        ]
        for c in candidates:
            abs_c = os.path.abspath(c)
            if os.path.isfile(abs_c):
                return abs_c
        return str(AUDIO_MODELS_DIR / filename)

    def _load_piper(self):
        if os.path.exists(self.model_path) and os.path.exists(self.config_path):
            try:
                from piper import PiperVoice

                logger.info(f"Loading Piper voice from {self.model_path}...")
                self.voice = PiperVoice.load(self.model_path, config_path=self.config_path)
                # Initialize phonemization and inference without playing any audio.
                next(iter(self.voice.synthesize("Ready.")), None)
                self.use_piper = True
                logger.info("Piper neural TTS loaded successfully.")
            except Exception as e:
                logger.warning(f"Failed loading PiperVoice: {e}")
                self.use_piper = False
        else:
            logger.warning(f"Piper model not found at {self.model_path}")
            self.use_piper = False

    def _load_pyttsx3(self):
        try:
            import pyttsx3

            logger.info("Initializing pyttsx3 SAPI5 fallback engine...")
            self.pyttsx3_engine = pyttsx3.init()
            voices = self.pyttsx3_engine.getProperty("voices")
            # Select female voice if available
            for v in voices:
                if any(x in v.name.lower() for x in ["zira", "female", "hazel", "eva"]):
                    self.pyttsx3_engine.setProperty("voice", v.id)
                    break
            self.pyttsx3_engine.setProperty("rate", 185)
            logger.info("pyttsx3 initialized successfully.")
        except Exception as e:
            logger.error(f"Failed to initialize pyttsx3: {e}")
            self.pyttsx3_engine = None

    def synthesize_to_file(self, text: str, output_wav: Optional[str] = None) -> Optional[str]:
        """Synthesizes text into a wav file."""
        if not text or not text.strip():
            return None

        if not output_wav:
            from sitara.core.paths import CACHE_DIR
            temp_dir = CACHE_DIR / "audio"
            temp_dir.mkdir(parents=True, exist_ok=True)
            output_wav = str(temp_dir / f"tara_{uuid.uuid4().hex[:8]}.wav")

        os.makedirs(os.path.dirname(output_wav), exist_ok=True)

        if self.use_piper and self.voice:
            try:
                with wave.open(output_wav, "wb") as wav_file:
                    wav_file.setnchannels(1)
                    wav_file.setsampwidth(2)  # 16-bit
                    sample_rate = getattr(self.voice.config, "sample_rate", 22050)
                    wav_file.setframerate(sample_rate)

                    for chunk in self.voice.synthesize(text):
                        wav_file.writeframes(chunk.audio_int16_bytes)
                return output_wav
            except Exception as e:
                logger.error(f"Piper synthesis error: {e}")

        # Fallback to pyttsx3 save_to_file
        if self.pyttsx3_engine:
            try:
                self.pyttsx3_engine.save_to_file(text, output_wav)
                self.pyttsx3_engine.runAndWait()
                return output_wav
            except Exception as e:
                logger.error(f"pyttsx3 save_to_file error: {e}")

        return None

    def synthesize_and_play(self, text: str, blocking: bool = True):
        """Synthesizes text and plays audio."""
        if not text or not text.strip():
            return

        cancel = self._cancel
        if blocking:
            self._play_speech(text, cancel)
        else:
            threading.Thread(target=self._play_speech, args=(text, cancel), daemon=True).start()

    def _play_speech(self, text: str, cancel: threading.Event):
        logger.info(f"SiTARA Speaking: {text}")
        if self._load_thread and self._load_thread.is_alive():
            self._load_thread.join(timeout=10.0)

        with self._play_lock:
            if cancel.is_set():
                return
            try:
                if self.use_piper and self.voice:
                    import sounddevice as sd

                    rate = self.voice.config.sample_rate
                    # Play each Piper phrase as soon as it's ready. Small writes keep Stop responsive.
                    block = 2 * (rate // 50)
                    with sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16") as stream:
                        for chunk in self.voice.synthesize(text):
                            pcm = chunk.audio_int16_bytes
                            for offset in range(0, len(pcm), block):
                                if cancel.is_set():
                                    stream.abort()
                                    return
                                stream.write(pcm[offset:offset + block])
                elif self.pyttsx3_engine:
                    self.pyttsx3_engine.say(text)
                    self.pyttsx3_engine.runAndWait()
            except Exception as e:
                logger.error(f"Speech playback error: {e}")

    def play_chime(self, chime_path: Optional[str] = None):
        """Plays wake word acknowledge chime."""
        if not chime_path:
            chime_path = os.path.abspath(
                os.path.join(os.path.dirname(__file__), "assets", "ping.wav")
            )
        if os.path.exists(chime_path):
            self._play_wav(chime_path, blocking=True)
        else:
            logger.debug(f"Chime audio not found at {chime_path}")

    def stop(self):
        """Immediately stops all audio playback."""
        self._cancel.set()
        self._cancel = threading.Event()
        try:
            import sounddevice as sd
            sd.stop()
        except Exception as e:
            logger.debug(f"Error stopping sounddevice: {e}")
        if self.pyttsx3_engine:
            try:
                self.pyttsx3_engine.stop()
            except Exception as e:
                logger.debug(f"Error stopping pyttsx3: {e}")

    def _play_wav(self, file_path: str, blocking: bool = True):
        """Plays a wav file via sounddevice."""
        try:
            import sounddevice as sd
            import soundfile as sf

            data, fs = sf.read(file_path)
            sd.stop()
            sd.play(data, fs)
            if blocking:
                sd.wait()
        except Exception as e:
            logger.error(f"Error playing wav file {file_path}: {e}")
