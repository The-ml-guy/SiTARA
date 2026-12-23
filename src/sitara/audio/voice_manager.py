import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
import time
import logging
import threading
import re
from typing import Callable, Optional, Dict, Any

from sitara.audio.mic_utils import microphone_muted
from sitara.audio.wakeword_engine import WakeWordEngine
from sitara.audio.stt_engine import STTEngine
from sitara.audio.tts_engine import TTSEngine
from sitara.core.ws_bus import WebSocketBus

logger = logging.getLogger("VoiceManager")


def clean_for_speech(text: str, max_chars: int = 350) -> str:
    """
    Cleans markdown, URLs, tables, and special formatting for smooth, natural TTS speech.
    Produces a concise spoken summary so Piper synthesizes instantaneously.
    """
    if not text:
        return ""
    
    # Replace markdown links [Anchor](url) with just Anchor
    cleaned = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
    # Remove raw URLs
    cleaned = re.sub(r'https?://\S+', '', cleaned)
    # Remove markdown code blocks and inline backticks
    cleaned = re.sub(r'```[\s\S]*?```', ' Code block omitted. ', cleaned)
    cleaned = re.sub(r'`([^`]+)`', r'\1', cleaned)
    # Remove markdown headers and bullet points
    cleaned = re.sub(r'#{1,6}\s*', '', cleaned)
    cleaned = re.sub(r'^[*\-•]\s+', '', cleaned, flags=re.MULTILINE)
    # Remove markdown formatting bold/italics
    cleaned = re.sub(r'\*\*([^*]+)\*\*', r'\1', cleaned)
    cleaned = re.sub(r'\*([^*]+)\*', r'\1', cleaned)
    cleaned = re.sub(r'__([^_]+)__', r'\1', cleaned)
    cleaned = re.sub(r'_([^_]+)_', r'\1', cleaned)
    # Remove emojis and non-ascii symbols that confuse phonetic TTS
    cleaned = re.sub(r'[^\x00-\x7F]+', ' ', cleaned)
    # Normalize whitespace
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()

    # If it's a long multi-sentence report (like web search), extract first 2-3 sentences
    if len(cleaned) > max_chars:
        sentences = re.split(r'(?<=[.!?])\s+', cleaned)
        summary = ""
        for s in sentences:
            if len(summary) + len(s) < max_chars:
                summary += (" " if summary else "") + s
            else:
                break
        cleaned = summary.strip() or cleaned[:max_chars].rsplit(' ', 1)[0] + "."

    return cleaned


class VoiceState:
    IDLE = "idle"                        # Waiting for "Hey Tara"
    WAKE_DETECTED = "wake_detected"      # Wake word heard, chime playing
    LISTENING = "listening"              # Microphone actively recording user voice
    TRANSCRIBING = "transcribing"        # Whisper transcribing audio to text
    THINKING = "thinking"                # LLM / Orchestrator processing query
    SPEAKING = "speaking"                # Synthesizing and speaking reply out loud
    WAITING_REPLY = "waiting_reply"      # 5-7s follow-up window waiting for user reply
    LIVE = "live"


class VoiceManager:
    """
    Coordinates WakeWord ('Hey Tara'), STT (Faster-Whisper), and TTS (Piper/Browser).
    Implements continuous multi-turn hands-free conversation with 5-7s follow-up window.
    """

    _session_lock = threading.Lock()

    def __init__(
        self,
        on_command_callback: Optional[Callable[[str], str]] = None,
        auto_speak_response: bool = True,
    ):
        self.on_command_callback = on_command_callback
        self.auto_speak_response = auto_speak_response
        self.is_processing = False
        self._cancel = threading.Event()
        self.decode_ms = None

        # Live conversation telemetry state
        self.state = VoiceState.IDLE
        self.transcript = ""
        self.reply = ""
        self._caption = (0.0, "")
        self.countdown_remaining = 0
        self.follow_up_seconds = 6.0
        self.continuous_conversation = True

        # Load persisted settings if available
        wakeword_enabled = False
        try:
            from sitara.core.settings_manager import SettingsManager
            cfg = SettingsManager.get_instance().settings
            self.follow_up_seconds = float(cfg.get("follow_up_seconds", 6.0))
            self.continuous_conversation = bool(cfg.get("continuous_conversation", True))
            wakeword_enabled = bool(cfg.get("wakeword_enabled", False))
        except Exception:
            pass

        # Initialize engines (lazy-load TTS & STT so server boot is instant; skip WakeWord when disabled)
        self.tts = TTSEngine(lazy_load=True)
        self.wake_word = WakeWordEngine(callback=self._handle_wake_word) if wakeword_enabled else None
        self.stt = STTEngine(lazy_load=True)
        if self.wake_word:
            self.wake_word.device_index = self.stt.device_index

    def _set_state(self, new_state: str):
        self.state = new_state
        WebSocketBus.get_instance().broadcast("voice_state", {
            "state": new_state, "decode_ms": getattr(self, "decode_ms", None),
        })
        logger.info(f"🎙️ [VoiceState] → {new_state.upper()}")

    def _claim_session(self) -> bool:
        with self._session_lock:
            if self.is_processing:
                return False
            self.is_processing = True
            self._cancel = threading.Event()
            return True

    def _finish_session(self):
        with self._session_lock:
            self.countdown_remaining = 0
            self.is_processing = False
            self._set_state(VoiceState.IDLE)
            if self.wake_word:
                self.wake_word.resume_listening(cooldown=0.5)

    def begin_live(self):
        if not self._claim_session():
            return None
        if self.wake_word:
            self.wake_word.pause_listening()
        self.tts.stop()
        self._set_state(VoiceState.LIVE)
        return self._cancel

    def end_live(self):
        self._cancel.set()
        self._finish_session()

    def _mic_blocked(self) -> bool:
        if microphone_muted(self.stt.device_index) is not True:
            return False
        logger.info("Windows microphone is muted. Skipping voice capture.")
        self.transcript = ""
        self.reply = "Your microphone is muted. Unmute it and tap the orb again."
        self.publish_caption(self.reply)
        return True

    def _listen(self, **options) -> str:
        from sitara.core.settings_manager import SettingsManager

        fast = SettingsManager.get_instance().settings.get("fast_dialogue_mode", True)
        self.decode_ms = None
        started = None

        def decoding():
            nonlocal started
            started = time.perf_counter()
            self._set_state(VoiceState.TRANSCRIBING)

        text = self.stt.listen_and_transcribe(
            **options, fast=fast, cancel=self._cancel, on_transcribing=decoding,
        )
        if started is not None:
            self.decode_ms = round((time.perf_counter() - started) * 1000)
        return "" if self._cancel.is_set() else (text or "").strip()

    def _handle_wake_word(self, claimed=False):
        """Callback invoked when 'Hey Tara' wake word is detected."""
        if not claimed and not self._claim_session():
            logger.info("Already in a voice interaction session. Skipping wake trigger.")
            return

        try:
            if self._cancel.is_set() or self._mic_blocked():
                return
            logger.info("Starting voice session (%s).", "manual" if claimed else "wake word")
            self._set_state(VoiceState.WAKE_DETECTED)
            self.tts.play_chime()
            if not self._cancel.is_set():
                self._run_conversation_turn_loop()
        except Exception as e:
            logger.exception(f"Voice interaction error: {e}")
        finally:
            self._finish_session()

    def trigger_manual_listen(self) -> bool:
        """Starts a full voice conversation turn on-demand (used by the desktop orb / UI button)."""
        if not self._claim_session():
            logger.info("Voice session already active; ignoring manual trigger.")
            return False
        if self.wake_word:
            self.wake_word.pause_listening()
        try:
            threading.Thread(target=self._handle_wake_word, args=(True,), daemon=True,
                             name="ManualVoiceTrigger").start()
        except RuntimeError:
            self._finish_session()
            raise
        return True

    def _run_conversation_turn_loop(self):
        """
        Multi-turn hands-free conversational loop:
        1. Listens for initial query
        2. Transcribes & executes LLM
        3. Speaks reply
        4. Waits 5-7s for user follow-up reply without requiring 'Hey Tara'
        5. Loops if speech is detected; returns to standby if silent
        """
        # --- Turn 1: Initial query after 'Hey Tara' ---
        self._set_state(VoiceState.LISTENING)
        query_text = self._listen(
            initial_timeout=6.0,
            on_speech_started=lambda: self._set_state(VoiceState.LISTENING)
        )
        query_text = (query_text or "").strip()

        if not query_text:
            if not self._cancel.is_set() and not self._mic_blocked():
                logger.info("No speech recognized after activation.")
                self.transcript = ""
                self.reply = "I didn't catch that. Tap the orb and speak when it says LISTEN."
                self.publish_caption(self.reply)
            return

        self._process_and_speak(query_text)

        # --- Follow-up Conversational Turns (5-7 seconds window) ---
        exit_phrases = ["bye", "goodbye", "stop", "exit", "quit", "nevermind", "thank you", "thanks", "that's all", "thats all"]
        if any(p == query_text.lower() or p in query_text.lower().split() for p in exit_phrases):
            logger.info("Exit phrase detected in initial query. Ending session.")
            return

        # Check latest setting for follow-up
        try:
            from sitara.core.settings_manager import SettingsManager
            cfg = SettingsManager.get_instance().settings
            self.follow_up_seconds = float(cfg.get("follow_up_seconds", 6.0))
            self.continuous_conversation = bool(cfg.get("continuous_conversation", True))
        except Exception:
            pass

        if not self.continuous_conversation or self.follow_up_seconds <= 0:
            return

        while not self._cancel.is_set():
            logger.info(f"👂 Tara is now waiting {self.follow_up_seconds}s for user follow-up reply...")
            self._set_state(VoiceState.WAITING_REPLY)
            self.countdown_remaining = int(self.follow_up_seconds)

            # Countdown ticker thread
            stop_countdown = threading.Event()
            def _countdown_ticker():
                for sec in range(int(self.follow_up_seconds), 0, -1):
                    if stop_countdown.is_set():
                        break
                    self.countdown_remaining = sec
                    if stop_countdown.wait(1.0):
                        return
                self.countdown_remaining = 0

            countdown_thread = threading.Thread(target=_countdown_ticker, daemon=True)
            countdown_thread.start()

            # Listen with initial timeout
            follow_up_text = self._listen(
                initial_timeout=self.follow_up_seconds,
                on_speech_started=lambda: (stop_countdown.set(), self._set_state(VoiceState.LISTENING))
            )
            stop_countdown.set()
            self.countdown_remaining = 0

            follow_up_text = (follow_up_text or "").strip()
            if not follow_up_text:
                logger.info(f"Silence timeout ({self.follow_up_seconds}s) reached. Closing conversational turn.")
                break

            logger.info(f"🗣️ User follow-up input: '{follow_up_text}'")
            self._process_and_speak(follow_up_text)

            if any(p == follow_up_text.lower() or p in follow_up_text.lower().split() for p in exit_phrases):
                logger.info("Exit phrase in follow-up. Gracefully closing session.")
                break

    def _process_and_speak(self, text: str):
        """Processes query via callback, displays transcript, and speaks response."""
        if self._cancel.is_set():
            return
        self.transcript = text
        self._set_state(VoiceState.THINKING)

        previous_caption = getattr(self, "_caption", None)
        response_text = ""
        if self.on_command_callback:
            try:
                response_text = self.on_command_callback(text)
            except Exception as e:
                logger.exception(f"Error executing command callback for '{text}': {e}")
                response_text = "I encountered an error while processing that request."

        if self._cancel.is_set():
            return
        self.reply = response_text or ""
        # A quick background task can finish before its acknowledgement returns.
        if self.reply and getattr(self, "_caption", None) is previous_caption:
            self.publish_caption(self.reply)

        # Speak response if enabled
        from sitara.core.settings_manager import SettingsManager
        spoken = SettingsManager.get_instance().settings.get("tts_engine", "piper") == "piper"
        if self.auto_speak_response and spoken and response_text:
            logger.info(f"🔊 Speaking response: {response_text[:80]}...")
            self.speak(response_text, blocking=True)

    def publish_caption(self, text: str) -> None:
        self._caption = (time.time(), str(text))

    def start_wake_word(self) -> bool:
        """Starts background continuous listening for wake word."""
        if not self.wake_word:
            self.wake_word = WakeWordEngine(callback=self._handle_wake_word)
            self.wake_word.device_index = self.stt.device_index
        return self.wake_word.start_listening()

    def stop_wake_word(self):
        """Stops background listening."""
        if self.wake_word:
            self.wake_word.stop_listening()

    def listen_once(self, record_seconds: Optional[float] = None) -> str:
        """Records once on-demand and returns transcribed text."""
        if not self._claim_session():
            return ""
        if self.wake_word:
            self.wake_word.pause_listening()
        self._set_state(VoiceState.LISTENING)
        try:
            if self._mic_blocked():
                return ""
            text = self._listen(record_seconds=record_seconds)
            self.transcript = text or ""
            return text
        finally:
            self._finish_session()

    def speak(self, text: str, blocking: bool = False):
        """Speaks the given text using TTS engine with speech sanitization."""
        cleaned_text = clean_for_speech(text)
        if not cleaned_text:
            return

        def _do_speak():
            if self.wake_word:
                self.wake_word.pause_listening()
            self._set_state(VoiceState.SPEAKING)
            self.reply = text
            try:
                self.tts.synthesize_and_play(cleaned_text, blocking=True)
            except Exception as e:
                logger.error(f"Speech playback error: {e}")
            finally:
                self._set_state(VoiceState.IDLE)
                if self.wake_word and not self.is_processing:
                    self.wake_word.resume_listening(cooldown=1.0)

        if blocking:
            _do_speak()
        else:
            threading.Thread(target=_do_speak, daemon=True).start()

    def stop(self):
        """Immediately silences TTS speech output and resets conversation state."""
        logger.info("🛑 [VoiceManager] Stopping speech and resetting conversation.")
        with self._session_lock:
            self._cancel.set()
        self.tts.stop()
        self._set_state(VoiceState.IDLE)
        self.countdown_remaining = 0
        if self.wake_word and not self.is_processing:
            self.wake_word.resume_listening(cooldown=0.5)

    def reload_wake_word(self, model_path: Optional[str] = None) -> bool:
        """Reloads the wake word engine with new model file or default candidate."""
        if not self.wake_word:
            return False
        success = self.wake_word.reload_model(model_path)
        logger.info(f"Wake word model reloaded (success={success}, model={self.wake_word.model_path})")
        return success

    def get_status(self) -> Dict[str, Any]:
        """Returns diagnostic status and live telemetry of all audio components."""
        caption_at, caption = getattr(self, "_caption", (0.0, ""))
        return {
            "caption_at": caption_at,
            "caption": caption if time.time() - caption_at < 10 else "",
            "wake_word_loaded": self.wake_word.is_loaded if self.wake_word else False,
            "wake_word_listening": self.wake_word.is_listening if self.wake_word else False,
            "wake_word_model": self.wake_word.model_path if self.wake_word else None,
            "wake_word_phrase": "hey tara",
            "wake_word_phrases": getattr(self.wake_word, "target_phrases", ["hey tara", "okay tara", "hello tara"]),
            "wake_word_sensitivity": getattr(self.wake_word, "threshold", 0.30),
            "stt_loaded": self.stt.is_loaded if self.stt else False,
            "stt_model": self.stt.model_size if self.stt else None,
            "fast_stt_model": ("parakeet-tdt-v2" if self.stt.parakeet is not None
                               else self.stt.model_size) if self.stt else None,
            "tts_loaded": self.tts.use_piper or (self.tts.pyttsx3_engine is not None) if self.tts else False,
            "tts_engine": "piper" if (self.tts and self.tts.use_piper) else "pyttsx3",
            "is_processing": self.is_processing,
            "state": self.state,
            "decode_ms": self.decode_ms,
            "transcript": self.transcript,
            "reply": self.reply,
            "countdown_remaining": self.countdown_remaining,
            "follow_up_seconds": self.follow_up_seconds,
            "continuous_conversation": self.continuous_conversation,
        }
