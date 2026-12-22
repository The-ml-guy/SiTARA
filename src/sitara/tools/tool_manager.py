import logging
import json
from typing import Dict, Any, List

from sitara.tools.file_tools import FileTools
from sitara.tools.windows_tools import WindowsTools
from sitara.tools.input_control import InputControl
from sitara.tools.browser_tools import BrowserTools

logger = logging.getLogger("ToolManager")

class ToolManager:
    def __init__(self):
        self.logs: List[Dict[str, Any]] = []

    def execute_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Central router to execute tool calls. Records executions for agent feedback."""
        logger.info("Executing tool %s", name)
        result = {"status": "error", "message": f"Unknown tool: {name}"}
        
        try:
            # File system tools
            if name == "read_file":
                result = FileTools.read_file(args.get("path", ""))
            elif name == "write_file":
                result = FileTools.write_file(args.get("path", ""), args.get("content", ""))
            elif name == "search_files":
                result = FileTools.search_files(args.get("directory", "."), args.get("query", ""))
            elif name == "list_files":
                result = FileTools.list_files(args.get("directory", "downloads"), int(args.get("limit", 100)))
            
            # Windows system tools
            elif name == "run_terminal":
                as_admin = bool(args.get("as_admin", False) or args.get("admin", False))
                cmd = args.get("command", "")
                if as_admin:
                    from sitara.core.approval import ApprovalManager
                    if not ApprovalManager.get_instance().request_approval("Elevated PowerShell", cmd):
                        return {
                            "status": "denied",
                            "message": "Elevated terminal execution was denied or timed out waiting for approval.",
                        }
                result = WindowsTools.run_terminal(cmd, args.get("timeout", 30.0), as_admin=as_admin)
            elif name == "open_app":
                result = WindowsTools.open_app(args.get("path", ""))
            elif name == "close_app":
                result = WindowsTools.close_app(args.get("process_name", ""))
            elif name == "clipboard_write":
                result = WindowsTools.clipboard_write(args.get("text", ""))
            elif name == "clipboard_read":
                result = WindowsTools.clipboard_read()

            # Native Windows UI Automation (UIA) tools (Microsoft UFO pattern)
            elif name in ["windows_list", "list_windows"]:
                from sitara.tools.windows_uia import WindowsUIA
                result = WindowsUIA.list_windows(include_empty=bool(args.get("include_empty", False)))
            elif name in ["windows_focus", "focus_window"]:
                from sitara.tools.windows_uia import WindowsUIA
                target = args.get("target") or args.get("window") or args.get("title", "")
                result = WindowsUIA.focus_window(target)
            elif name in ["ui_inspect", "inspect_window"]:
                from sitara.tools.windows_uia import WindowsUIA
                result = WindowsUIA.inspect_window(
                    target=args.get("window") or args.get("target"),
                    max_elements=int(args.get("max_elements", 80)),
                    max_depth=int(args.get("max_depth", 8)),
                )
            elif name in ["ui_click", "ui_invoke"]:
                from sitara.tools.windows_uia import WindowsUIA
                target = args.get("target") or args.get("name") or args.get("automation_id", "")
                result = WindowsUIA.invoke_control(target=target, window=args.get("window"))
            elif name in ["ui_type", "ui_set_text"]:
                from sitara.tools.windows_uia import WindowsUIA
                target = args.get("target") or args.get("name") or args.get("automation_id", "")
                result = WindowsUIA.set_control_text(
                    target=target,
                    text=str(args.get("text", "")),
                    window=args.get("window"),
                    press_enter=bool(args.get("press_enter", False)),
                )
            
            # Input Control tools
            elif name == "move_mouse":
                result = InputControl.move_mouse(int(args.get("x", 0)), int(args.get("y", 0)))
            elif name == "click_mouse":
                # Button can be left or right, double can be True/False
                x = args.get("x")
                y = args.get("y")
                btn = args.get("button", "left")
                dbl = args.get("double", False)
                result = InputControl.click_mouse(
                    x=int(x) if x is not None else None,
                    y=int(y) if y is not None else None,
                    button=btn,
                    double=dbl
                )
            elif name == "type_text":
                result = InputControl.type_text(args.get("text", ""), args.get("press_enter", False))
            elif name == "key_press":
                result = InputControl.key_press(args.get("key", ""))
            
            # Browser & Web Research tools (Autonomous Agent + AgenticSeek-style)
            elif name in ["browser_task", "browser_agent", "autonomous_browser", "web_task", "browser_use"]:
                task_desc = args.get("task") or args.get("query") or args.get("instruction") or args.get("goal", "")
                max_steps = int(args.get("max_steps", 25))
                model_name = args.get("model")
                result = BrowserTools.run_browser_task(task=task_desc, headless=False, max_steps=max_steps, model=model_name)
            elif name == "browser_control" or name == "browser_open" or name == "open_browser":
                action = args.get("action", "open")
                if action in ["task", "agent", "autonomous", "browse", "navigate"] or "task" in args:
                    task_desc = args.get("task") or args.get("query") or args.get("instruction", "")
                    max_steps = int(args.get("max_steps", 25))
                    model_name = args.get("model")
                    result = BrowserTools.run_browser_task(task=task_desc, headless=False, max_steps=max_steps, model=model_name)
                elif action == "open" or "url" in args:
                    result = BrowserTools.open_url(args.get("url", "https://google.com"))
                elif action == "search" or "query" in args:
                    result = BrowserTools.search_query(args.get("query", ""))
                elif action in ["youtube", "play_youtube", "play"]:
                    result = BrowserTools.play_youtube(args.get("query", args.get("song", "")))
                elif action == "scrape":
                    result = BrowserTools.scrape_page(args.get("url", ""))
                elif action == "research":
                    result = BrowserTools.web_research(args.get("query", ""))
                else:
                    result = {"status": "error", "message": f"Unknown browser action: {action}"}
            # Dedicated Interactive Playwright Browser Tools (Hermes/OpenClaw-style)
            elif name in ["browser_navigate", "browser_open"]:
                url = args.get("url") or args.get("link") or ""
                result = BrowserTools.browser_navigate(url, visible=True)
            elif name in ["browser_click", "click_element"]:
                target = args.get("target") or args.get("selector") or args.get("text", "")
                result = BrowserTools.browser_click(target)
            elif name in ["browser_type", "type_text", "fill_input"]:
                target = args.get("target") or args.get("selector", "")
                text = args.get("text") or args.get("value", "")
                press_enter = bool(args.get("press_enter", False) or args.get("submit", False))
                result = BrowserTools.browser_type(target, text, press_enter=press_enter)
            elif name in ["browser_extract", "browser_extract_text", "read_page"]:
                selector = args.get("selector", "body")
                max_chars = int(args.get("max_chars", 4000))
                result = BrowserTools.browser_extract_text(selector=selector, max_chars=max_chars)
            elif name in ["browser_screenshot", "page_screenshot"]:
                save_path = args.get("save_path")
                result = BrowserTools.browser_screenshot(save_path=save_path)
            elif name in ["browser_scroll", "scroll_page"]:
                direction = args.get("direction", "down")
                amount = int(args.get("amount", 600))
                result = BrowserTools.browser_scroll(direction=direction, amount=amount)
            elif name in ["browser_get_page_info", "page_info"]:
                result = BrowserTools.browser_get_page_info()
            elif name == "browser_links":
                from sitara.tools.browser_tools import PlaywrightBrowserSession
                result = PlaywrightBrowserSession.get_instance().visible_links()
            elif name == "browser_follow":
                from sitara.tools.browser_tools import PlaywrightBrowserSession
                result = PlaywrightBrowserSession.get_instance().follow_link(**args)
            elif name in ["browser_close", "close_browser"]:
                result = BrowserTools.browser_close()
            elif name == "play_youtube" or name == "play_song":
                result = BrowserTools.play_youtube(args.get("query", args.get("song", args.get("name", ""))))
            # High-Power Live Web Search, News, Wikipedia & Deep Research tools
            elif name in ["web_search", "search_web", "web_research"]:
                import sitara.tools.mcp_web_server as mcp_web
                q = args.get("query") or args.get("q") or args.get("search", "")
                limit = int(args.get("max_results") or args.get("limit") or 5)
                res = mcp_web.web_search(q, max_results=limit)
                result = {"status": "success", "query": q, "content": res}
            elif name in ["search_news", "news_search", "latest_news"]:
                import sitara.tools.mcp_web_server as mcp_web
                q = args.get("query") or args.get("topic") or ""
                limit = int(args.get("max_results") or 5)
                res = mcp_web.search_news(q, max_results=limit)
                result = {"status": "success", "query": q, "content": res}
            elif name in ["wikipedia_lookup", "wikipedia", "wiki_search"]:
                import sitara.tools.mcp_web_server as mcp_web
                q = args.get("query") or args.get("topic") or args.get("entity", "")
                sentences = int(args.get("sentences", 5))
                res = mcp_web.wikipedia_lookup(q, sentences=sentences)
                result = {"status": "success", "query": q, "content": res}
            elif name in ["get_weather", "weather", "weather_search"]:
                import sitara.tools.mcp_web_server as mcp_web
                loc = args.get("location") or args.get("city") or args.get("place") or args.get("query", "")
                res = mcp_web.get_weather(loc)
                result = {"status": "success", "location": loc, "content": res}
            elif name in ["search_and_read", "deep_research", "web_research_deep"]:
                import sitara.tools.mcp_web_server as mcp_web
                q = args.get("query") or args.get("topic", "")
                pages = int(args.get("num_pages") or 2)
                res = mcp_web.search_and_read(q, num_pages=pages)
                result = {"status": "success", "query": q, "content": res}
            elif name in ["fetch_page_content", "fetch", "web_scrape", "scrape_page"]:
                import sitara.tools.mcp_web_server as mcp_web
                url = args.get("url") or args.get("link", "")
                chars = int(args.get("max_chars") or args.get("max_length") or 8000)
                res = mcp_web.fetch_page_content(url, max_chars=chars)
                result = {"status": "success", "url": url, "content": res}
            elif name in ["extract_page_summary", "page_summary"]:
                import sitara.tools.mcp_web_server as mcp_web
                url = args.get("url") or args.get("link", "")
                focus = args.get("focus_topic", "")
                res = mcp_web.extract_page_summary(url, focus_topic=focus)
                result = {"status": "success", "url": url, "content": res}
            elif name in ["extract_links", "extract_page_links"]:
                import sitara.tools.mcp_web_server as mcp_web
                url = args.get("url", "")
                filter_kw = args.get("filter_keyword", "")
                res = mcp_web.extract_page_links(url, filter_keyword=filter_kw)
                result = {"status": "success", "url": url, "content": res}

            # Semantic Vector Memory search
            elif name == "semantic_search_memory" or name == "vector_search":
                from sitara.memory.vector_store import VectorStore
                vs = VectorStore()
                collection = args.get("collection", "skills")
                query = args.get("query", "")
                res = vs.search(collection, query, top_k=int(args.get("top_k", 5)))
                result = {"status": "success", "matches": res, "count": len(res)}

            # REA & Generic MCP Tools (Reverse Engineering Anything + configured MCP servers)
            elif name in ["rea_list_tools", "mcp_list_tools"]:
                from sitara.tools.mcp_client import McpManager
                server = args.get("server", "rea")
                query = args.get("query", "")
                result = McpManager.get_instance().list_tools(server_name=server, query=query)
            elif name in ["rea_call", "mcp_call"]:
                from sitara.tools.mcp_client import McpManager
                server = args.get("server", "rea")
                t_name = args.get("tool_name") or args.get("name") or ""
                t_args = args.get("arguments") or args.get("args") or {}
                if not t_name:
                    result = {"status": "error", "message": "Missing 'tool_name' for MCP tool call."}
                else:
                    result = McpManager.get_instance().call_tool(server_name=server, tool_name=t_name, arguments=t_args)



            # Vision & Screen Tools (Lazy loading to avoid dependency order issues)
            elif name == "screenshot":
                from sitara.core.paths import CACHE_DIR
                from sitara.vision.screen_capture import ScreenCapture
                save_path = args.get("save_path") or str(CACHE_DIR / "live_screenshot.png")
                window_target = args.get("window")
                if window_target:
                    result = ScreenCapture.capture_window(window_target=window_target, save_path=save_path)
                else:
                    result = ScreenCapture.capture(save_path)
            elif name == "capture_window":
                from sitara.vision.screen_capture import ScreenCapture
                result = ScreenCapture.capture_window(
                    window_target=args.get("window") or args.get("target"),
                    save_path=args.get("save_path"),
                )
            elif name == "ocr_extract":
                from sitara.vision.ocr_engine import OcrEngine
                img_path = args.get("image_path", "screenshot.png")
                result = OcrEngine.extract_text_with_coords(img_path)
            elif name == "ocr_search":
                from sitara.vision.vision_reasoner import VisionReasoner
                query = args.get("query", "")
                img_path = args.get("image_path", "screenshot.png")
                result = VisionReasoner.find_element(query, img_path)

            # Webcam & Face Recognition Tools
            elif name == "webcam_capture":
                from sitara.vision.webcam_capture import WebcamCapture
                save_path = args.get("save_path")
                cam_idx = int(args.get("camera_index", 0))
                result = WebcamCapture.capture_frame(save_path, camera_index=cam_idx)

            elif name == "face_detect":
                from sitara.vision.face_engine import FaceEngine
                from sitara.vision.webcam_capture import WebcamCapture
                engine = FaceEngine()
                use_webcam = args.get("use_webcam", False)
                if use_webcam:
                    snap_res = WebcamCapture.capture_frame(camera_index=int(args.get("camera_index", 0)))
                    img_path = snap_res.get("path")
                else:
                    img_path = args.get("image_path", "data/webcam/latest.jpg")
                result = engine.detect_faces(img_path)

            elif name == "face_register":
                from sitara.vision.face_engine import FaceEngine
                from sitara.vision.webcam_capture import WebcamCapture
                name_str = args.get("name", "")
                use_webcam = args.get("use_webcam", False)
                if use_webcam or not args.get("image_path"):
                    snap_res = WebcamCapture.capture_frame(camera_index=int(args.get("camera_index", 0)))
                    img_path = snap_res.get("path")
                else:
                    img_path = args.get("image_path")
                
                engine = FaceEngine()
                metadata = args.get("metadata", {})
                if "notes" in args:
                    metadata["notes"] = args["notes"]
                result = engine.register_face(name=name_str, image_input=img_path, metadata=metadata)

            elif name == "face_recognize":
                from sitara.vision.face_engine import FaceEngine
                from sitara.vision.webcam_capture import WebcamCapture
                use_webcam = args.get("use_webcam", True)
                if use_webcam or not args.get("image_path"):
                    snap_res = WebcamCapture.capture_frame(camera_index=int(args.get("camera_index", 0)))
                    img_path = snap_res.get("path")
                else:
                    img_path = args.get("image_path")
                
                engine = FaceEngine()
                threshold = float(args.get("threshold", 0.363))
                result = engine.recognize_faces(img_path, threshold=threshold)

            elif name == "face_list":
                from sitara.memory.face_memory import FaceMemory
                memory = FaceMemory()
                users = memory.get_all_users()
                result = {
                    "status": "success",
                    "count": len(users),
                    "users": users
                }

            elif name == "face_delete":
                from sitara.memory.face_memory import FaceMemory
                name_str = args.get("name", "")
                memory = FaceMemory()
                success = memory.delete_user(name_str)
                result = {
                    "status": "success" if success else "error",
                    "message": f"Deleted user '{name_str}'" if success else f"User '{name_str}' not found in registry"
                }

            # 7b. Hermes-style Memory Search & Skill Reader Tools
            elif name == "search_memory":
                from sitara.memory.session_history import SessionHistoryStore
                query_str = str(args.get("query", "")).strip()
                limit = int(args.get("limit", 5))
                matches = SessionHistoryStore.get_instance().search(query_str, limit=limit)
                result = {"status": "success", "count": len(matches), "matches": matches}

            elif name == "read_skill":
                from sitara.skills.registry import SkillRegistry
                skill_name = str(args.get("name", "")).strip()
                result = SkillRegistry.execute_skill(skill_name, args.get("args", {}))

            # 8. Dynamic Learned Skills Fallback (Hermes / OpenClaw Self-Learned Tools)
            if result.get("status") == "error" and "Unknown tool" in result.get("message", ""):
                try:
                    from sitara.skills.registry import SkillRegistry
                    if SkillRegistry.has_skill(name):
                        logger.info(f"Routing to learned dynamic skill: '{name}'")
                        result = SkillRegistry.execute_skill(name, args)
                except Exception as e:
                    logger.debug(f"Skill registry fallback check error: {e}")

        except Exception as e:
            logger.exception(f"Unexpected exception executing tool {name}")
            result = {"status": "error", "message": f"Exception in ToolManager: {str(e)}"}

        # Record log entry
        log_entry = {"tool": name, "result": {"status": result.get("status")}}
        self.logs.append(log_entry)
        del self.logs[:-100]
        return result

    def get_logs(self) -> List[Dict[str, Any]]:
        return self.logs
