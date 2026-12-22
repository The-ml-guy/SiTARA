from typing import Dict, List, Any, Set

class TaskNode:
    def __init__(self, task_id: str, agent: str, description: str, dependencies: List[str] = None):
        self.id = task_id
        self.agent = agent  # developer, tester, ui, orchestrator
        self.description = description
        self.dependencies = dependencies or []
        self.status = "pending"  # pending, running, success, failed
        self.feedback = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "agent": self.agent,
            "description": self.description,
            "dependencies": self.dependencies,
            "status": self.status,
            "feedback": self.feedback
        }

class TaskGraph:
    def __init__(self):
        self.nodes: Dict[str, TaskNode] = {}

    def add_task(self, task_id: str, agent: str, description: str, dependencies: List[str] = None):
        """Adds a new subtask node to the graph."""
        if task_id in self.nodes:
            return
        self.nodes[task_id] = TaskNode(task_id, agent, description, dependencies)

    def update_task_status(self, task_id: str, status: str, feedback: str = ""):
        """Updates status of a node and records feedback description."""
        if task_id in self.nodes:
            self.nodes[task_id].status = status
            if feedback:
                self.nodes[task_id].feedback = feedback

    def get_runnable_tasks(self) -> List[TaskNode]:
        """Returns pending nodes whose dependencies are all successfully completed."""
        runnable = []
        for node in self.nodes.values():
            if node.status != "pending":
                continue
            
            # Check dependencies
            deps_satisfied = True
            for dep in node.dependencies:
                dep_node = self.nodes.get(dep)
                if not dep_node or dep_node.status != "success":
                    deps_satisfied = False
                    break
            
            if deps_satisfied:
                runnable.append(node)
        return runnable

    def is_complete(self) -> bool:
        """Returns True if all nodes in the graph are marked successful."""
        if not self.nodes:
            return False
        return all(node.status == "success" for node in self.nodes.values())

    def has_failures(self) -> bool:
        """Returns True if any task node has failed."""
        return any(node.status == "failed" for node in self.nodes.values())

    def clear(self):
        self.nodes = {}

    def to_dict(self) -> List[Dict[str, Any]]:
        return [node.to_dict() for node in self.nodes.values()]
