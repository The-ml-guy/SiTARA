import os
import time
import logging
import urllib.request
from typing import Dict, Any, List, Optional, Tuple, Union

logger = logging.getLogger("FaceEngine")

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None
    logger.warning("OpenCV/NumPy is not installed. FaceEngine will run in simulated mode.")

from sitara.core.paths import DATA_DIR, VISION_MODELS_DIR
from sitara.memory.face_memory import FaceMemory

# Model download URLs from official OpenCV Zoo
YUNET_URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
SFACE_URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"


class FaceEngine:
    def __init__(self, models_dir: str = "", face_memory: Optional[FaceMemory] = None):
        self.models_dir = models_dir or str(VISION_MODELS_DIR)
        self.face_memory = face_memory or FaceMemory()
        
        self.yunet_path = os.path.join(self.models_dir, "face_detection_yunet_2023mar.onnx")
        self.sface_path = os.path.join(self.models_dir, "face_recognition_sface_2021dec.onnx")
        
        self.detector = None
        self.recognizer = None
        self.is_ready = False
        
        self._initialize_models()

    def _initialize_models(self):
        """Ensures ONNX models are present and loads YuNet and SFace into OpenCV DNN."""
        if cv2 is None or np is None:
            logger.warning("OpenCV unavailable; skipping model initialization.")
            return

        try:
            os.makedirs(self.models_dir, exist_ok=True)
            
            # Download YuNet if missing
            if not os.path.exists(self.yunet_path) or os.path.getsize(self.yunet_path) < 10000:
                logger.info(f"Downloading YuNet face detection model from {YUNET_URL}...")
                urllib.request.urlretrieve(YUNET_URL, self.yunet_path)
                
            # Download SFace if missing
            if not os.path.exists(self.sface_path) or os.path.getsize(self.sface_path) < 1000000:
                logger.info(f"Downloading SFace face recognition model from {SFACE_URL}...")
                urllib.request.urlretrieve(SFACE_URL, self.sface_path)

            # Initialize FaceDetectorYN and FaceRecognizerSF
            self.detector = cv2.FaceDetectorYN_create(
                self.yunet_path,
                "",
                (320, 320),
                0.6,   # score_threshold
                0.3,   # nms_threshold
                5000   # top_k
            )
            self.recognizer = cv2.FaceRecognizerSF_create(self.sface_path, "")
            self.is_ready = True
            logger.info("FaceEngine successfully loaded YuNet and SFace models.")

        except Exception as e:
            logger.error(f"Failed to initialize FaceEngine models: {e}")
            self.is_ready = False

    def detect_faces(self, image_input: Union[str, Any], score_threshold: float = 0.6) -> Dict[str, Any]:
        """
        Detects all faces in an image path or numpy image array.
        
        :param image_input: File path (str) or loaded OpenCV image (np.ndarray).
        :param score_threshold: Minimum confidence threshold.
        :return: Dict containing status, face count, and list of detected faces with bounding boxes & landmarks.
        """
        img, path_str = self._load_image(image_input)
        if img is None:
            return {"status": "error", "message": f"Could not load image from: {path_str}", "faces": []}

        if not self.is_ready or self.detector is None:
            return self._mock_detect_faces(img)

        h, w = img.shape[:2]
        self.detector.setInputSize((w, h))
        self.detector.setScoreThreshold(score_threshold)

        _, faces = self.detector.detect(img)

        results = []
        if faces is not None:
            for face in faces:
                # YuNet format: [x, y, w, h, x_re, y_re, x_le, y_le, x_nt, y_nt, x_rcm, y_rcm, x_lcm, y_lcm, score]
                bx, by, bw, bh = int(face[0]), int(face[1]), int(face[2]), int(face[3])
                score = float(face[-1])
                
                # Extract 5 landmarks (Right Eye, Left Eye, Nose Tip, Right Mouth, Left Mouth)
                landmarks = [
                    {"name": "right_eye", "x": float(face[4]), "y": float(face[5])},
                    {"name": "left_eye", "x": float(face[6]), "y": float(face[7])},
                    {"name": "nose_tip", "x": float(face[8]), "y": float(face[9])},
                    {"name": "right_mouth", "x": float(face[10]), "y": float(face[11])},
                    {"name": "left_mouth", "x": float(face[12]), "y": float(face[13])}
                ]

                results.append({
                    "box": {"x": bx, "y": by, "w": bw, "h": bh},
                    "confidence": score,
                    "landmarks": landmarks,
                    "_raw_face": face.tolist()
                })

        return {
            "status": "success",
            "face_count": len(results),
            "image_size": {"width": w, "height": h},
            "faces": results
        }

    def extract_embedding(self, image_input: Union[str, Any], raw_face: List[float]) -> Optional[List[float]]:
        """
        Aligns a detected face and extracts its 128-dimensional SFace feature embedding.
        """
        if not self.is_ready or self.recognizer is None or cv2 is None or np is None:
            return None

        img, _ = self._load_image(image_input)
        if img is None:
            return None

        try:
            face_arr = np.array(raw_face, dtype=np.float32)
            aligned_face = self.recognizer.alignCrop(img, face_arr)
            feature = self.recognizer.feature(aligned_face)
            return feature.flatten().tolist()
        except Exception as e:
            logger.error(f"Error extracting face embedding: {e}")
            return None

    def compute_similarity(self, emb1: List[float], emb2: List[float]) -> float:
        """
        Computes the Cosine similarity score between two 128-d face embeddings.
        Score range: [-1.0, 1.0] (Values > ~0.363 indicate the same identity in SFace).
        """
        if np is None:
            return 0.0
        try:
            vec1 = np.array(emb1, dtype=np.float32)
            vec2 = np.array(emb2, dtype=np.float32)
            norm1 = np.linalg.norm(vec1)
            norm2 = np.linalg.norm(vec2)
            if norm1 == 0 or norm2 == 0:
                return 0.0
            return float(np.dot(vec1, vec2) / (norm1 * norm2))
        except Exception as e:
            logger.error(f"Similarity computation error: {e}")
            return 0.0

    def recognize_faces(self, image_input: Union[str, Any], threshold: float = 0.363) -> Dict[str, Any]:
        """
        Detects all faces in an image and matches them against the registered user face profiles.
        
        :param image_input: Path to image or loaded image array.
        :param threshold: Cosine similarity threshold (default: 0.363 for SFace).
        :return: Dict with list of recognized faces and identification results.
        """
        detection = self.detect_faces(image_input)
        if detection.get("status") != "success":
            return detection

        recognized = []
        img, _ = self._load_image(image_input)

        for face in detection.get("faces", []):
            raw_face = face.get("_raw_face")
            emb = self.extract_embedding(img, raw_face) if raw_face else None

            if emb is not None:
                matched_user, score, profile = self.face_memory.find_match(
                    query_embedding=emb,
                    similarity_func=self.compute_similarity,
                    threshold=threshold
                )
            else:
                matched_user, score, profile = None, 0.0, None

            recognized.append({
                "user": matched_user if matched_user else "Unknown",
                "is_recognized": matched_user is not None,
                "confidence": round(score, 4),
                "box": face["box"],
                "landmarks": face.get("landmarks", []),
                "metadata": profile.get("metadata", {}) if profile else {}
            })

        return {
            "status": "success",
            "face_count": len(recognized),
            "recognized_count": sum(1 for r in recognized if r["is_recognized"]),
            "faces": recognized
        }

    def register_face(self, name: str, image_input: Union[str, Any], metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Enrolls a new face sample for a given user name.
        Saves the cropped face image to disk and stores the embedding in FaceMemory.
        """
        img, path_str = self._load_image(image_input)
        if img is None:
            return {"status": "error", "message": f"Could not load image: {path_str}"}

        detection = self.detect_faces(img)
        if detection.get("status") != "success" or detection.get("face_count", 0) == 0:
            return {"status": "error", "message": "No face detected in the provided image"}

        # Select the primary (highest confidence or largest) face
        primary_face = max(detection["faces"], key=lambda f: f["confidence"] * (f["box"]["w"] * f["box"]["h"]))
        raw_face = primary_face.get("_raw_face")

        emb = self.extract_embedding(img, raw_face)
        if emb is None:
            return {"status": "error", "message": "Failed to extract facial feature embedding"}

        # Save cropped face image
        crops_dir = DATA_DIR / "faces" / "user_crops"
        crops_dir.mkdir(parents=True, exist_ok=True)
        timestamp = int(time.time())
        clean_name = "".join(c for c in name if c.isalnum() or c in ("-", "_")).lower()
        crop_path = str(crops_dir / f"{clean_name}_{timestamp}.jpg")
        
        bx = max(0, primary_face["box"]["x"])
        by = max(0, primary_face["box"]["y"])
        bw = primary_face["box"]["w"]
        bh = primary_face["box"]["h"]
        
        # Add slight margin around face crop
        margin_x = int(bw * 0.15)
        margin_y = int(bh * 0.15)
        x1 = max(0, bx - margin_x)
        y1 = max(0, by - margin_y)
        x2 = min(img.shape[1], bx + bw + margin_x)
        y2 = min(img.shape[0], by + bh + margin_y)
        
        crop_img = img[y1:y2, x1:x2]
        if cv2 is not None and crop_img.size > 0:
            cv2.imwrite(crop_path, crop_img)

        # Register into FaceMemory
        reg_res = self.face_memory.register_user(
            name=name,
            image_path=os.path.abspath(crop_path),
            embedding=emb,
            metadata=metadata
        )

        return {
            "status": "success",
            "message": f"Successfully enrolled face for '{name}'",
            "user": name,
            "crop_path": os.path.abspath(crop_path),
            "face_box": primary_face["box"],
            "confidence": primary_face["confidence"]
        }

    def _load_image(self, image_input: Union[str, Any]) -> Tuple[Optional[Any], str]:
        """Helper to load image from path or return numpy array."""
        if isinstance(image_input, str):
            if not os.path.exists(image_input):
                return None, image_input
            if cv2 is not None:
                img = cv2.imread(image_input)
                return img, image_input
            return None, image_input
        elif cv2 is not None and np is not None and isinstance(image_input, np.ndarray):
            return image_input, "numpy_array"
        return None, "invalid_input"

    def _mock_detect_faces(self, img: Any) -> Dict[str, Any]:
        """Provides simulated detection result if DNN models are unavailable."""
        h, w = (img.shape[:2]) if hasattr(img, "shape") else (480, 640)
        return {
            "status": "mock",
            "face_count": 1,
            "image_size": {"width": w, "height": h},
            "faces": [{
                "box": {"x": w // 4, "y": h // 4, "w": w // 2, "h": h // 2},
                "confidence": 0.95,
                "landmarks": [],
                "_raw_face": [w // 4, h // 4, w // 2, h // 2] + [0.0] * 10 + [0.95]
            }]
        }
