import os
import unittest
import numpy as np
import cv2

from sitara.vision.webcam_capture import WebcamCapture
from sitara.vision.face_engine import FaceEngine
from sitara.memory.face_memory import FaceMemory
from sitara.tools.tool_manager import ToolManager


class TestFaceEngine(unittest.TestCase):
    def setUp(self):
        self.test_dir = "tests/test_artifacts"
        os.makedirs(self.test_dir, exist_ok=True)
        self.test_registry_path = os.path.join(self.test_dir, "test_face_registry.json")
        self.test_image_path = os.path.join(self.test_dir, "test_face_image.jpg")
        
        # Create a synthetic image containing a face-like pattern or standard shape
        img = np.zeros((480, 640, 3), dtype=np.uint8)
        img[:] = (200, 200, 200) # bright background
        # Draw face features
        cv2.ellipse(img, (320, 240), (100, 130), 0, 0, 360, (180, 150, 130), -1) # Head
        cv2.circle(img, (280, 210), 15, (255, 255, 255), -1) # Left eye
        cv2.circle(img, (360, 210), 15, (255, 255, 255), -1) # Right eye
        cv2.circle(img, (280, 210), 6, (40, 40, 40), -1) # Pupil L
        cv2.circle(img, (360, 210), 6, (40, 40, 40), -1) # Pupil R
        cv2.circle(img, (320, 250), 10, (150, 110, 90), -1) # Nose
        cv2.ellipse(img, (320, 290), (40, 15), 0, 0, 180, (50, 50, 200), -1) # Mouth
        
        cv2.imwrite(self.test_image_path, img)

    def tearDown(self):
        # Clean up test artifacts
        if os.path.exists(self.test_image_path):
            try:
                os.remove(self.test_image_path)
            except Exception:
                pass
        if os.path.exists(self.test_registry_path):
            try:
                os.remove(self.test_registry_path)
            except Exception:
                pass

    def test_webcam_capture(self):
        capture_path = os.path.join(self.test_dir, "webcam_snap.jpg")
        res = WebcamCapture.capture_frame(save_path=capture_path, camera_index=0)
        self.assertIn(res["status"], ["success", "mock"])
        self.assertTrue(os.path.exists(capture_path))
        self.assertGreater(res["width"], 0)
        self.assertGreater(res["height"], 0)
        if os.path.exists(capture_path):
            os.remove(capture_path)

    def test_face_memory_operations(self):
        mem = FaceMemory(registry_path=self.test_registry_path)
        
        # Test empty state
        self.assertEqual(len(mem.get_all_users()), 0)
        
        # Register user
        dummy_emb = [0.1] * 128
        reg_res = mem.register_user("Alice", self.test_image_path, dummy_emb, {"role": "Admin"})
        self.assertEqual(reg_res["status"], "success")
        self.assertEqual(reg_res["user"], "Alice")
        
        # Check user profile
        user = mem.get_user("Alice")
        self.assertIsNotNone(user)
        self.assertEqual(user["name"], "Alice")
        self.assertEqual(len(user["embeddings"]), 1)
        self.assertEqual(user["metadata"].get("role"), "Admin")
        
        # Add another sample
        mem.register_user("Alice", self.test_image_path, [0.12] * 128)
        self.assertEqual(len(mem.get_user("Alice")["embeddings"]), 2)
        
        # Test match
        matched_user, score, _ = mem.find_match(
            [0.1] * 128,
            lambda a, b: 1.0 if a == b else 0.5,
            threshold=0.8
        )
        self.assertEqual(matched_user, "Alice")
        self.assertEqual(score, 1.0)
        
        # Delete user
        self.assertTrue(mem.delete_user("Alice"))
        self.assertIsNone(mem.get_user("Alice"))

    def test_face_engine_initialization_and_similarity(self):
        mem = FaceMemory(registry_path=self.test_registry_path)
        engine = FaceEngine(face_memory=mem)
        self.assertTrue(engine.is_ready)
        
        # Test Cosine similarity calculation
        emb1 = [1.0, 0.0, 0.0]
        emb2 = [1.0, 0.0, 0.0]
        emb3 = [0.0, 1.0, 0.0]
        
        score_identical = engine.compute_similarity(emb1, emb2)
        score_orthogonal = engine.compute_similarity(emb1, emb3)
        
        self.assertAlmostEqual(score_identical, 1.0, places=4)
        self.assertAlmostEqual(score_orthogonal, 0.0, places=4)

    def test_face_engine_detect_and_recognize(self):
        mem = FaceMemory(registry_path=self.test_registry_path)
        engine = FaceEngine(face_memory=mem)
        
        # Test detection on synthetic test image
        det = engine.detect_faces(self.test_image_path)
        self.assertIn(det["status"], ["success", "mock"])
        self.assertIn("faces", det)
        
        # Test registration with synthetic/mock embeddings
        dummy_emb = [0.5] * 128
        mem.register_user("Commander", self.test_image_path, dummy_emb, {"clearance": "level_5"})
        
        # Test recognition call
        rec = engine.recognize_faces(self.test_image_path)
        self.assertIn(rec["status"], ["success", "mock"])
        self.assertIn("faces", rec)

    def test_tool_manager_face_tools(self):
        tm = ToolManager()
        
        # 1. Test webcam_capture tool
        snap_res = tm.execute_tool("webcam_capture", {"save_path": os.path.join(self.test_dir, "tool_snap.jpg")})
        self.assertIn(snap_res["status"], ["success", "mock"])
        
        # 2. Test face_list tool
        list_res = tm.execute_tool("face_list", {})
        self.assertEqual(list_res["status"], "success")
        self.assertIn("users", list_res)
        
        # 3. Test face_detect tool
        det_res = tm.execute_tool("face_detect", {"image_path": self.test_image_path})
        self.assertIn(det_res["status"], ["success", "mock"])
        
        # 4. Test face_recognize tool
        rec_res = tm.execute_tool("face_recognize", {"image_path": self.test_image_path})
        self.assertIn(rec_res["status"], ["success", "mock"])


if __name__ == "__main__":
    unittest.main()
