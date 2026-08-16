"""
engine/planning/task_graph.py
DAG-based task dependency manager for the execution plan.

Provides:
- TaskGraph: add tasks, add dependencies, topological sort, cycle detection
- get_execution_order: returns tasks in dependency-resolved order
"""

from typing import Dict, List, Optional, Set
from collections import defaultdict, deque

from schemas.models import PlanTask, TaskStatus, TaskPriority


class CyclicDependencyError(Exception):
    pass


class TaskGraph:
    """
    Directed Acyclic Graph (DAG) for managing task execution order.
    Uses Kahn's algorithm (BFS topological sort) for cycle detection + ordering.
    """

    def __init__(self):
        self._tasks: Dict[str, PlanTask] = {}
        self._adj: Dict[str, List[str]] = defaultdict(list)   # task_id -> [dependents]
        self._indegree: Dict[str, int] = defaultdict(int)

    def add_task(self, task: PlanTask) -> None:
        """Add a task to the graph."""
        self._tasks[task.task_id] = task
        if task.task_id not in self._indegree:
            self._indegree[task.task_id] = 0

    def add_dependency(self, from_task_id: str, to_task_id: str) -> None:
        """
        Add a dependency edge: from_task must complete BEFORE to_task.
        (from_task_id -> to_task_id)
        """
        self._adj[from_task_id].append(to_task_id)
        self._indegree[to_task_id] = self._indegree.get(to_task_id, 0) + 1

    def get_execution_order(self) -> List[PlanTask]:
        """
        Compute topological ordering using Kahn's algorithm.
        Raises CyclicDependencyError if a cycle is detected.

        Returns:
            List of PlanTask in dependency-safe execution order.
        """
        # Initialize queue with all tasks that have no prerequisites
        in_deg = dict(self._indegree)
        for task_id in self._tasks:
            if task_id not in in_deg:
                in_deg[task_id] = 0

        queue = deque([tid for tid, deg in in_deg.items() if deg == 0])
        order: List[PlanTask] = []

        while queue:
            tid = queue.popleft()
            if tid in self._tasks:
                order.append(self._tasks[tid])

            for dependent in self._adj.get(tid, []):
                in_deg[dependent] -= 1
                if in_deg[dependent] == 0:
                    queue.append(dependent)

        if len(order) != len(self._tasks):
            remaining = set(self._tasks) - {t.task_id for t in order}
            raise CyclicDependencyError(f"Cyclic dependency detected in tasks: {remaining}")

        return order

    def get_ready_tasks(self, completed_ids: Set[str]) -> List[PlanTask]:
        """
        Returns tasks whose dependencies are all satisfied.
        Used by the ExecutionAgent for incremental execution.
        """
        ready = []
        for task_id, task in self._tasks.items():
            if task.status != TaskStatus.PENDING:
                continue
            deps_satisfied = all(
                dep_id in completed_ids
                for dep_id in task.depends_on
            )
            if deps_satisfied:
                ready.append(task)

        # Sort by priority: CRITICAL > HIGH > MEDIUM > LOW
        priority_order = {
            TaskPriority.CRITICAL: 0,
            TaskPriority.HIGH:     1,
            TaskPriority.MEDIUM:   2,
            TaskPriority.LOW:      3,
        }
        ready.sort(key=lambda t: priority_order.get(t.priority, 99))
        return ready

    def has_cycle(self) -> bool:
        """Check if the graph contains a cycle without raising an exception."""
        try:
            self.get_execution_order()
            return False
        except CyclicDependencyError:
            return True

    @property
    def task_count(self) -> int:
        return len(self._tasks)
