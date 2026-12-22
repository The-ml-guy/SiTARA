from typing import List, Optional
from sitara.workflows.task_graph import TaskNode

class ExecutionQueue:
    def __init__(self):
        self.queue: List[TaskNode] = []

    def enqueue(self, task: TaskNode):
        """Adds a task node to the end of the queue if not already queued."""
        if task not in self.queue:
            self.queue.append(task)

    def dequeue(self) -> Optional[TaskNode]:
        """Removes and returns the first task node from the queue."""
        if self.queue:
            return self.queue.pop(0)
        return None

    def peek(self) -> Optional[TaskNode]:
        """Returns the first item in the queue without removing it."""
        if self.queue:
            return self.queue[0]
        return None

    def is_empty(self) -> bool:
        return len(self.queue) == 0

    def size(self) -> int:
        return len(self.queue)

    def clear(self):
        self.queue = []
