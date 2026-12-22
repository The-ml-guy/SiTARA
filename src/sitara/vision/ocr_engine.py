import os
import json
import subprocess
from pathlib import Path
import logging
from typing import Dict, Any, List

logger = logging.getLogger("OcrEngine")

try:
    import pytesseract
    from PIL import Image
    
    # Check standard install locations for Windows
    STANDARD_PATHS = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        os.path.expanduser(r"~\AppData\Local\Programs\Tesseract-OCR\tesseract.exe")
    ]
    for path in STANDARD_PATHS:
        if os.path.exists(path):
            pytesseract.pytesseract.tesseract_cmd = path
            logger.info(f"Tesseract found and configured at: {path}")
            break
except ImportError:
    pytesseract = None
    logger.info("Using platform OCR.")

class OcrEngine:
    @staticmethod
    def extract_text_with_coords(image_path: str) -> Dict[str, Any]:
        """Runs OCR on the given image path and returns words alongside bounding boxes."""
        if pytesseract is None:
            return OcrEngine._windows_ocr(image_path)

        if not os.path.exists(image_path):
            return {"status": "error", "message": f"Image file not found: {image_path}"}

        try:
            with Image.open(image_path) as img:
                # Use image_to_data to get words, line numbers, and coordinates
                data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
            
            elements = []
            n_boxes = len(data['text'])
            for i in range(n_boxes):
                # Filter out empty or whitespace-only detections
                text = data['text'][i].strip()
                if text:
                    elements.append({
                        "text": text,
                        "x": data['left'][i],
                        "y": data['top'][i],
                        "w": data['width'][i],
                        "h": data['height'][i],
                        "confidence": float(data['conf'][i])
                    })
            
            return {
                "status": "success",
                "elements": elements
            }
        except Exception as e:
            logger.debug("Tesseract unavailable: %s", e)
            return OcrEngine._windows_ocr(image_path)

    @staticmethod
    def _windows_ocr(image_path: str) -> Dict[str, Any]:
        if os.name != "nt":
            return {"status": "error", "message": "OCR unavailable", "elements": []}
        try:
            script = Path(__file__).with_name("windows_ocr.ps1")
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script.read_text(encoding="utf8")],
                env={**os.environ, "SITARA_OCR_IMAGE": os.path.abspath(image_path)},
                capture_output=True, encoding="utf8", errors="replace", timeout=15,
                creationflags=subprocess.CREATE_NO_WINDOW, check=True,
            )
            return {"status": "success", "elements": json.loads(result.stdout), "engine": "Windows OCR"}
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            logger.warning("Windows OCR failed: %s", getattr(exc, "stderr", None) or type(exc).__name__)
            return {"status": "error", "message": "Could not read image with OCR.", "elements": []}

ZOcrEngine = OcrEngine
