import logging
import json
from typing import Dict, Any
from sitara.llm.gemma_client import GemmaClient
from sitara.llm.prompt_router import PromptRouter
from sitara.core.task_questions import ASK_INSTRUCTION, requested_detail
from sitara.tools.tool_manager import ToolManager

logger = logging.getLogger("DeveloperAgent")

class DeveloperAgent:
    def __init__(self, gemma_client: GemmaClient, tool_manager: ToolManager):
        self.gemma_client = gemma_client
        self.tool_manager = tool_manager
        self.stop_requested = False

    def execute_subtask(self, task_desc: str, working_mem: str, last_error: str = "") -> Dict[str, Any]:
        """Runs the developer agent execution loop to write code or modify files."""
        logger.info(f"Developer Agent starting subtask: {task_desc}")
        self.stop_requested = False
        
        max_steps = 5
        step = 0
        error_context = last_error
        successful_tools = 0
        last_result = ""

        while step < max_steps:
            if self.stop_requested:
                logger.info("Developer Agent execution stopped by user request.")
                return {"status": "failed", "message": "Subtask cancelled by user stop request."}

            step += 1
            # 1. Ask Gemma for next action
            messages = PromptRouter.get_developer_prompt(task_desc, working_mem, error_context)
            messages[0]["content"] += ASK_INSTRUCTION
            decision = self.gemma_client.generate_structured(messages, max_tokens=2048)
            
            if self.stop_requested:
                return {"status": "stopped", "message": "Developer task cancelled."}
            if not isinstance(decision, dict):
                decision = {}
            question = requested_detail(decision)
            if question:
                if not getattr(self, "ask_user", None):
                    return {"status": "waiting_for_input", "message": question}
                answer = self.ask_user(question, task_desc[:140])
                if not answer:
                    return {"status": "stopped", "message": "Task cancelled."}
                working_mem += f"\nQuestion: {question}\nUser answer: {answer}"
                max_steps += 1
                continue
            tool_call = decision.get("tool_call")
            if decision.get("finished") is True and not tool_call and successful_tools and not error_context:
                return {"status": "success", "message": last_result}

            if not isinstance(tool_call, dict) or not isinstance(tool_call.get("args", {}), dict):
                error_context = "Provide a tool_call object with name and args. Complete the task before finishing."
                continue
            tool_name = tool_call.get("name")
            tool_args = tool_call.get("args", {})

            # Safety check: developer agent can only use specific developer tools
            allowed_tools = [
                "read_file", "write_file", "run_terminal", "search_files", "list_files", "open_app",
                "play_youtube",
                "web_scrape", "web_research", "extract_links", "semantic_search_memory",
                "rea_list_tools", "rea_call", "mcp_list_tools", "mcp_call",
                "search_memory",
            ]
            if tool_name not in allowed_tools:
                error_context = f"Error: Tool '{tool_name}' is not allowed for Developer Agent. Allowed tools are: {', '.join(allowed_tools)}."
                logger.warning(f"Developer step {step}: Tool '{tool_name}' is not allowed.")
                continue

            # 2. Execute tool
            tool_res = self.tool_manager.execute_tool(tool_name, tool_args)
            
            if tool_res.get("status") != "success" or tool_res.get("return_code", 0) != 0:
                error_context = f"{tool_name} failed: {tool_res.get('message', '')} {tool_res.get('stderr', '')}"[:1000]
                continue
            successful_tools += 1
            error_context = ""
            last_result = str(tool_res.get("content") or tool_res.get("stdout")
                              or tool_res.get("message") or json.dumps(tool_res, default=str))[:3000]
            working_mem = (working_mem + f"\nTool completed: {tool_name}. Result data: {last_result}")[-6000:]

        return {"status": "failed", "message": error_context or "Step limit reached without completion."}
