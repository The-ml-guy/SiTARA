import logging
from typing import Dict, Any, Optional
from sitara.vision.ocr_engine import OcrEngine
from sitara.vision.ui_parser import UiParser

logger = logging.getLogger("VisionReasoner")

class VisionReasoner:
    @staticmethod
    def find_element(query: str, image_path: str = "screenshot.png") -> Dict[str, Any]:
        """Looks for a text query in a screenshot and returns coordinates for clicking."""
        logger.info(f"Searching for UI element matching: '{query}' in {image_path}")
        
        ocr_result = OcrEngine.extract_text_with_coords(image_path)
        if ocr_result.get("status") != "success":
            return {"status": "error", "message": ocr_result.get("message", "OCR retrieval failed")}
            
        elements = ocr_result.get("elements", [])
        parsed_components = UiParser.parse_screen_layout(elements)
        
        best_match: Optional[Dict[str, Any]] = None
        query_lower = query.lower()
        
        # Look for direct substring match first
        for comp in parsed_components:
            text = comp["text"].lower()
            if query_lower in text:
                best_match = comp
                break
                
        # If no direct match, check single words
        if not best_match:
            for elem in elements:
                text = elem["text"].lower()
                if query_lower in text:
                    best_match = elem
                    break

        if best_match:
            # Calculate centroid coordinates
            centroid_x = int(best_match["x"] + (best_match["w"] / 2))
            centroid_y = int(best_match["y"] + (best_match["h"] / 2))
            return {
                "status": "success",
                "text": best_match.get("text", query),
                "x": centroid_x,
                "y": centroid_y,
                "box": {
                    "x": best_match["x"],
                    "y": best_match["y"],
                    "w": best_match["w"],
                    "h": best_match["h"]
                }
            }
            
        return {
            "status": "failed",
            "message": f"Could not find any screen element matching '{query}'"
        }
