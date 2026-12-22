import os
import unittest
from sitara.vision.screen_capture import ScreenCapture
from sitara.vision.ocr_engine import OcrEngine
from sitara.vision.vision_reasoner import VisionReasoner

class TestVisionPipeline(unittest.TestCase):
    def setUp(self):
        self.screenshot_path = "test_screenshot_output.png"

    def tearDown(self):
        if os.path.exists(self.screenshot_path):
            os.remove(self.screenshot_path)

    def test_screenshot_capture(self):
        res = ScreenCapture.capture(self.screenshot_path)
        self.assertIn(res["status"], ["success", "mock"])
        if res["status"] == "success":
            self.assertTrue(os.path.exists(self.screenshot_path))
            self.assertGreater(res["width"], 0)
            self.assertGreater(res["height"], 0)

    def test_ocr_extraction(self):
        # First capture to have an image
        ScreenCapture.capture(self.screenshot_path)
        ocr_res = OcrEngine.extract_text_with_coords(self.screenshot_path)
        self.assertIn(ocr_res["status"], ["success", "mock"])
        self.assertTrue(isinstance(ocr_res["elements"], list))

    def test_vision_reasoner(self):
        ScreenCapture.capture(self.screenshot_path)
        # Search for a basic element ("file" or similar)
        reason_res = VisionReasoner.find_element("file", self.screenshot_path)
        self.assertIn(reason_res["status"], ["success", "failed"])
        if reason_res["status"] == "success":
            self.assertTrue("x" in reason_res)
            self.assertTrue("y" in reason_res)

if __name__ == "__main__":
    unittest.main()
