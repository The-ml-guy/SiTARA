import os
import time
import logging
from typing import Dict, Any, Optional, Tuple

logger = logging.getLogger("WebcamCapture")

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None
    logger.warning("OpenCV or NumPy is not available. WebcamCapture will run in mock mode.")


class WebcamCapture:
    @staticmethod
    def capture_frame(save_path: Optional[str] = None, camera_index: int = 0, warmup_frames: int = 5) -> Dict[str, Any]:
        """
        Captures a single frame from the specified webcam index and optionally saves it to disk.
        
        :param save_path: File path to save the captured image (e.g. 'data/faces/live.jpg').
                          If None, a default timestamped file in 'data/webcam/' is used.
        :param camera_index: Index of the video device (default: 0).
        :param warmup_frames: Number of initial frames to discard to allow auto-exposure to stabilize.
        :return: Dict containing status, message, file path, width, and height.
        """
        if save_path is None:
            os.makedirs("data/webcam", exist_ok=True)
            timestamp = int(time.time())
            save_path = f"data/webcam/capture_{timestamp}.jpg"

        # Ensure destination directory exists
        dir_name = os.path.dirname(save_path)
        if dir_name:
            os.makedirs(dir_name, exist_ok=True)

        if cv2 is None:
            return WebcamCapture._generate_mock_frame(save_path, "OpenCV not installed")

        try:
            # Open webcam device
            cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW if os.name == 'nt' else cv2.CAP_ANY)
            if not cap.isOpened():
                # Try default backend if DirectShow fails
                cap = cv2.VideoCapture(camera_index)
                
            if not cap.isOpened():
                logger.warning(f"Could not open camera at index {camera_index}. Falling back to mock capture.")
                return WebcamCapture._generate_mock_frame(save_path, f"Camera index {camera_index} unavailable")

            # Warmup frames for camera sensor auto-exposure / white balance
            for _ in range(warmup_frames):
                ret, _ = cap.read()
                if not ret:
                    break

            ret, frame = cap.read()
            cap.release()

            if not ret or frame is None:
                logger.warning("Failed to read frame from webcam. Generating mock frame.")
                return WebcamCapture._generate_mock_frame(save_path, "Frame capture failed")

            # Save the captured frame
            success = cv2.imwrite(save_path, frame)
            if not success:
                return {"status": "error", "message": f"Failed to write image to {save_path}"}

            h, w = frame.shape[:2]
            logger.info(f"Webcam frame saved to {save_path} ({w}x{h})")
            return {
                "status": "success",
                "message": "Webcam frame captured successfully",
                "path": os.path.abspath(save_path),
                "width": w,
                "height": h
            }

        except Exception as e:
            logger.exception(f"Exception during webcam capture: {e}")
            return WebcamCapture._generate_mock_frame(save_path, str(e))

    @staticmethod
    def get_raw_frame(camera_index: int = 0) -> Tuple[bool, Optional[Any]]:
        """
        Grabs a single raw numpy frame directly from the camera without saving to disk.
        
        :param camera_index: Index of the camera device.
        :return: Tuple of (success: bool, frame: Optional[np.ndarray])
        """
        if cv2 is None:
            return False, None

        try:
            cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW if os.name == 'nt' else cv2.CAP_ANY)
            if not cap.isOpened():
                cap = cv2.VideoCapture(camera_index)
            if not cap.isOpened():
                return False, None

            ret, frame = cap.read()
            cap.release()
            return ret, frame
        except Exception as e:
            logger.error(f"Error fetching raw frame: {e}")
            return False, None

    @staticmethod
    def _generate_mock_frame(save_path: str, reason: str) -> Dict[str, Any]:
        """Generates a fallback placeholder frame when hardware camera is not available."""
        w, h = 640, 480
        if np is not None and cv2 is not None:
            try:
                frame = np.zeros((h, w, 3), dtype=np.uint8)
                # Dark tech background
                frame[:] = (25, 20, 20)
                # Draw placeholder graphics
                cv2.circle(frame, (w // 2, h // 2 - 30), 80, (80, 80, 80), -1)
                cv2.ellipse(frame, (w // 2, h // 2 + 130), (130, 80), 0, 0, 180, (80, 80, 80), -1)
                cv2.putText(frame, "SiTara Vision - Webcam Mock", (30, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 200), 2)
                cv2.putText(frame, f"Note: {reason}", (30, h - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (180, 180, 180), 1)
                cv2.imwrite(save_path, frame)
                return {
                    "status": "mock",
                    "message": f"Mock webcam frame generated ({reason})",
                    "path": os.path.abspath(save_path),
                    "width": w,
                    "height": h
                }
            except Exception as e:
                logger.error(f"Failed to generate numpy mock frame: {e}")

        return {
            "status": "mock",
            "message": f"Webcam unavailable ({reason}). No image written.",
            "path": os.path.abspath(save_path),
            "width": w,
            "height": h
        }
