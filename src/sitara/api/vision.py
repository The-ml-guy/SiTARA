from typing import Any, Dict
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from sitara.core.paths import CACHE_DIR
from sitara.core.runtime import SiTaraRuntime
from sitara.vision.ocr_engine import OcrEngine
from sitara.vision.screen_capture import ScreenCapture

router = APIRouter(tags=["vision"])


@router.get("/screenshot")
def get_screenshot():
    """Takes a fresh screenshot and returns the file response."""
    screenshot_path = str(CACHE_DIR / "live_screenshot.png")
    res = ScreenCapture.capture(screenshot_path)
    if res.get("status") == "success":
        return FileResponse(screenshot_path, media_type="image/png")
    raise HTTPException(status_code=500, detail="Failed to capture screenshot")


@router.get("/ocr")
def get_ocr_data():
    """Returns the OCR text bounding boxes from the current screen state."""
    screenshot_path = str(CACHE_DIR / "live_screenshot.png")
    if ScreenCapture.capture(screenshot_path).get("status") != "success":
        raise HTTPException(status_code=500, detail="Failed to capture screenshot")
    return OcrEngine.extract_text_with_coords(screenshot_path)


@router.post("/face/webcam/capture")
def capture_webcam(camera_index: int = 0):
    """Snaps a photo from the connected webcam and returns status and path."""
    from sitara.vision.webcam_capture import WebcamCapture

    return WebcamCapture.capture_frame(camera_index=camera_index)


@router.post("/face/detect")
def detect_faces_endpoint(payload: Dict[str, Any] = None):
    """Detects faces in an image path or captures a fresh webcam photo."""
    payload = payload or {}
    use_webcam = payload.get("use_webcam", False)
    image_path = payload.get("image_path")

    if use_webcam or not image_path:
        from sitara.vision.webcam_capture import WebcamCapture

        snap = WebcamCapture.capture_frame(camera_index=int(payload.get("camera_index", 0)))
        image_path = snap.get("path")

    engine = SiTaraRuntime.get_instance().get_face_engine()
    return engine.detect_faces(image_path)


@router.post("/face/register")
def register_face_endpoint(payload: Dict[str, Any]):
    """Registers a new user face profile with a webcam capture or image file."""
    name = payload.get("name", "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name parameter is required")

    use_webcam = payload.get("use_webcam", False)
    image_path = payload.get("image_path")

    if use_webcam or not image_path:
        from sitara.vision.webcam_capture import WebcamCapture

        snap = WebcamCapture.capture_frame(camera_index=int(payload.get("camera_index", 0)))
        image_path = snap.get("path")

    engine = SiTaraRuntime.get_instance().get_face_engine()
    res = engine.register_face(
        name=name, image_input=image_path, metadata=payload.get("metadata", {})
    )
    if res.get("status") != "success":
        raise HTTPException(status_code=400, detail=res.get("message", "Registration failed"))
    return res


@router.post("/face/recognize")
def recognize_face_endpoint(payload: Dict[str, Any] = None):
    """Identifies the user in front of the webcam or from an image path."""
    payload = payload or {}
    use_webcam = payload.get("use_webcam", True)
    image_path = payload.get("image_path")

    if use_webcam or not image_path:
        from sitara.vision.webcam_capture import WebcamCapture

        snap = WebcamCapture.capture_frame(camera_index=int(payload.get("camera_index", 0)))
        image_path = snap.get("path")

    engine = SiTaraRuntime.get_instance().get_face_engine()
    threshold = float(payload.get("threshold", 0.363))
    return engine.recognize_faces(image_path, threshold=threshold)


@router.get("/face/users")
def list_registered_users():
    """Lists all registered face profiles and image sample counts."""
    memory = SiTaraRuntime.get_instance().get_face_memory()
    return {"users": memory.get_all_users()}


@router.delete("/face/users/{name}")
def delete_registered_user(name: str):
    """Deletes an enrolled user from face memory."""
    memory = SiTaraRuntime.get_instance().get_face_memory()
    success = memory.delete_user(name)
    if not success:
        raise HTTPException(status_code=404, detail=f"User '{name}' not found")
    return {"status": "success", "message": f"Deleted user '{name}'"}
