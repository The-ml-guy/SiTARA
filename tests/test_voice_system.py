import os
import unittest
from sitara.audio.wakeword_engine import WakeWordEngine
from sitara.audio.stt_engine import STTEngine
from sitara.audio.tts_engine import TTSEngine
from sitara.audio.voice_manager import VoiceManager


class TestVoiceSystem(unittest.TestCase):
    def test_01_wakeword_model_loading(self):
        engine = WakeWordEngine(callback=lambda: None)
        self.assertTrue(engine.is_loaded, f"Failed to load WakeWord model at {engine.model_path}")
        self.assertTrue(os.path.exists(engine.model_path), f"Model path does not exist: {engine.model_path}")
        self.assertIn("hey_tara", engine.model_path)
        # Verify external weights data file if ONNX model
        if engine.model_path.endswith(".onnx"):
            data_file = f"{engine.model_path}.data"
            if os.path.exists(data_file):
                self.assertGreater(os.path.getsize(data_file), 100000, "ONNX data weights file is invalid")
        self.assertIn("hey tara", engine.target_phrases)
        self.assertTrue(engine.reload_model(), "WakeWordEngine reload failed")

    def test_02_tts_engine_synthesis(self):
        engine = TTSEngine()
        self.assertTrue(engine.use_piper or (engine.pyttsx3_engine is not None))
        
        # Test file synthesis
        out_wav = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data", "audio", "test_out.wav"))
        result = engine.synthesize_to_file("Hello, testing SiTARA voice.", output_wav=out_wav)
        self.assertIsNotNone(result)
        self.assertTrue(os.path.exists(out_wav), "Synthesized wav file not found")
        self.assertGreater(os.path.getsize(out_wav), 1000, "Wav file is too small")
        
        # Cleanup
        if os.path.exists(out_wav):
            os.remove(out_wav)

    def test_03_stt_model_loading(self):
        engine = STTEngine()
        self.assertTrue(engine.is_loaded, "STTEngine faster-whisper model failed to load")
        self.assertIsNotNone(engine.model)

    def test_04_voice_manager_status(self):
        from unittest.mock import patch
        from sitara.core.settings_manager import SettingsManager

        cfg = dict(SettingsManager.get_instance().settings)
        cfg["wakeword_enabled"] = True
        with patch.object(SettingsManager.get_instance(), "settings", cfg):
            vm = VoiceManager()
            for eng in (vm.tts, vm.stt):
                t = getattr(eng, "_load_thread", None)
                if t and t.is_alive():
                    t.join(timeout=15)
            status = vm.get_status()
        self.assertTrue(status["wake_word_loaded"])
        self.assertTrue(status["stt_loaded"])
        self.assertTrue(status["tts_loaded"])
        self.assertEqual(status["tts_engine"], "piper")


if __name__ == "__main__":
    unittest.main()
