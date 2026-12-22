from typing import List, Dict, Any

class UiParser:
    @staticmethod
    def parse_screen_layout(ocr_elements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Groups raw word coordinates into logical text lines and ui components."""
        if not ocr_elements:
            return []

        # Sort elements by top (y) and then left (x)
        sorted_elements = sorted(ocr_elements, key=lambda e: (e['y'], e['x']))
        
        grouped_lines: List[Dict[str, Any]] = []
        
        # Simple heuristic: words on the same line if their y-difference is small
        # and x-difference is reasonable (e.g. less than 3x the height)
        for elem in sorted_elements:
            matched = False
            for line in grouped_lines:
                # Check if same horizontal line
                y_diff = abs(line['y'] - elem['y'])
                avg_h = (line['h'] + elem['h']) / 2
                
                # Check distance from the end of the current line
                line_right_edge = line['x'] + line['w']
                x_gap = elem['x'] - line_right_edge
                
                if y_diff < (avg_h * 0.7) and x_gap < (avg_h * 4.0):
                    # Append word
                    line['text'] += " " + elem['text']
                    line['w'] = (elem['x'] + elem['w']) - line['x']
                    line['h'] = max(line['h'], elem['h'])
                    if line['confidence'] is not None and elem.get('confidence') is not None:
                        line['confidence'] = (line['confidence'] + elem['confidence']) / 2
                    else:
                        line['confidence'] = None
                    matched = True
                    break
            
            if not matched:
                grouped_lines.append({
                    "text": elem['text'],
                    "x": elem['x'],
                    "y": elem['y'],
                    "w": elem['w'],
                    "h": elem['h'],
                    "confidence": elem.get('confidence'),
                    "type": "text_label"
                })

        # Classify grouped lines based on heuristics
        for line in grouped_lines:
            text_lower = line['text'].lower()
            if any(btn in text_lower for btn in ["login", "submit", "ok", "cancel", "save", "register", "apply"]):
                line["type"] = "button"
            elif any(menu in text_lower for menu in ["file", "edit", "selection", "view", "go", "run", "terminal", "help"]):
                # Usually menus are near the top of the screen
                if line['y'] < 80:
                    line["type"] = "menu_item"
            elif "error" in text_lower or "failed" in text_lower or "exception" in text_lower:
                line["type"] = "error_log"

        return grouped_lines
