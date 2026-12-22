import logging
from typing import Dict, Any, List
from sitara.llm.gemma_client import GemmaClient
from sitara.memory.long_term_memory import LongTermMemory
from sitara.workflows.task_graph import TaskGraph

logger = logging.getLogger("ReflectionEngine")

class ReflectionEngine:
    def __init__(self, gemma_client: GemmaClient, long_term_mem: LongTermMemory):
        self.gemma_client = gemma_client
        self.long_term_mem = long_term_mem

    def reflect_on_failure(self, goal: str, failed_task_id: str, error_msg: str, task_graph: TaskGraph) -> Dict[str, Any]:
        """Examines the logs, queries Gemma for a remedy, and adds a fix task to the graph."""
        logger.info(f"Reflecting on failure in subtask {failed_task_id}: {error_msg}")
        
        system_instruction = (
            "You are a Self-Improving Reflection Engine.\n"
            "An agent failed to execute a task in the PC automation system.\n"
            "Analyze the goal, failed task description, and error logs.\n"
            "Provide the root cause and output a remedial task to insert into the task graph.\n"
            "IMPORTANT: Respond in structured JSON only matching the schema:\n"
            "{\n"
            "  \"reasoning\": \"explanation of why it failed\",\n"
            "  \"solution_applied\": \"precise description of the correction required\",\n"
            "  \"new_remedial_task\": {\n"
            "    \"id\": \"remedial_id\",\n"
            "    \"agent\": \"developer|tester|browser|ui\",\n"
            "    \"description\": \"specific instruction to correct the issue\"\n"
            "  }\n"
            "}"
        )
        
        failed_node = task_graph.nodes.get(failed_task_id)
        failed_agent = failed_node.agent if failed_node else "unknown"
        failed_desc = failed_node.description if failed_node else ""
        user_content = (
            f"Goal: {goal}\n"
            f"Failed Task ID: {failed_task_id} (agent={failed_agent})\n"
            f"Failed Task Description: {failed_desc}\n"
            f"Error Logs:\n{error_msg}\n\n"
            "Provide the reflection and output the JSON structure."
        )
        
        messages = [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": user_content}
        ]
        
        reflection_res = self.gemma_client.generate_structured(messages, max_tokens=1024)
        reasoning = reflection_res.get("reasoning", "Unknown failure cause.")
        solution = reflection_res.get("solution_applied", "Manual intervention required.")
        new_task = reflection_res.get("new_remedial_task", {})

        # Log this failure to long term memory to learn and avoid in future
        self.long_term_mem.add_failure_log(goal, error_msg, solution)
        
        # Modify task graph: Add the correction task and make the failed task depend on it, or reset the status
        if new_task:
            task_id = new_task.get("id", f"fix_{failed_task_id}")
            if task_id in task_graph.nodes:
                task_id = f"{task_id}_{len(task_graph.nodes) + 1}"
            agent = new_task.get("agent", "developer")
            desc = new_task.get("description", f"Fix: {solution}")

            # Prevent infinite loops when reflection suggests the exact same remedial task
            existing_descs = {n.description.strip().lower() for n in task_graph.nodes.values()}
            if desc.strip().lower() in existing_descs:
                return {
                    "status": "failed",
                    "message": "Reflection engine repeated an already-attempted remedial task.",
                    "reasoning": reasoning,
                }
            
            # Add remedial task
            task_graph.add_task(task_id, agent, desc)
            
            # Make the failed task depend on the fix and reset failed task to pending
            failed_node = task_graph.nodes.get(failed_task_id)
            if failed_node:
                failed_node.dependencies.append(task_id)
                failed_node.status = "pending"
                
            return {
                "status": "replanned",
                "message": f"Inserted remedial subtask {task_id}: {desc}",
                "reasoning": reasoning
            }
            
        return {
            "status": "failed",
            "message": "Reflection engine could not establish a concrete fix.",
            "reasoning": reasoning
        }
