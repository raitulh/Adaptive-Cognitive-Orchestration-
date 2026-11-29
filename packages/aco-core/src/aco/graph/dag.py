from __future__ import annotations

import ast
from collections import defaultdict, deque

from aco.errors import GraphValidationError
from aco.models import AgentResult, EdgeCondition, TaskNode, Workflow


def _safe_eval_condition(expr: str, outputs: dict[str, AgentResult]) -> bool:
    """Evaluate a strict condition expression without arbitrary code execution.

    Supported forms:
    - "always" / "true" / "false"
    - "node_id.output contains 'text'"
    - "node_id.output != ''"
    - "node_id in completed"
    """
    raw = expr.strip()
    lower = raw.lower()
    if lower in {"", "always", "true"}:
        return True
    if lower == "false":
        return False

    if " contains " in raw:
        left, right = raw.split(" contains ", 1)
        node_id = left.strip().removesuffix(".output")
        needle = ast.literal_eval(right.strip())
        if not isinstance(needle, str):
            raise GraphValidationError("Condition right-hand side must be a string literal")
        result = outputs.get(node_id)
        return bool(result and needle.lower() in result.output.lower())

    if " in completed" in lower:
        node_id = raw.split(" ", 1)[0].strip()
        return node_id in outputs

    try:
        tree = ast.parse(raw, mode="eval")
    except SyntaxError as exc:
        raise GraphValidationError(f"Invalid condition expression: {expr}") from exc

    def _resolve(node: ast.AST):
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, int, float, bool)):
            return node.value
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.attr == "output":
            res = outputs.get(node.value.id)
            return res.output if res else ""
        if isinstance(node, ast.Name):
            res = outputs.get(node.id)
            return res.output if res else ""
        raise GraphValidationError(f"Unsupported AST element in condition: {type(node).__name__}")

    if isinstance(tree.body, ast.Compare) and len(tree.body.ops) == 1 and len(tree.body.comparators) == 1:
        left_val = _resolve(tree.body.left)
        right_val = _resolve(tree.body.comparators[0])
        op = tree.body.ops[0]
        if isinstance(op, ast.Eq):
            return bool(left_val == right_val)
        if isinstance(op, ast.NotEq):
            return bool(left_val != right_val)
        if isinstance(op, ast.In):
            return str(left_val) in str(right_val)
    raise GraphValidationError(f"Unsupported condition expression: {expr}")


class DAG:
    """Directed Acyclic Graph engine with cycle checks, conditional routing, and dynamic expansion."""

    def __init__(self, workflow: Workflow) -> None:
        self.workflow = workflow
        self.nodes: dict[str, TaskNode] = {node.id: node for node in workflow.nodes}
        if len(self.nodes) != len(workflow.nodes):
            raise GraphValidationError("Workflow contains duplicate node IDs")
        self.edges_by_target: dict[str, list[EdgeCondition]] = defaultdict(list)
        for edge in workflow.edges:
            if edge.source_node_id not in self.nodes or edge.target_node_id not in self.nodes:
                raise GraphValidationError(
                    f"Edge '{edge.source_node_id}' -> '{edge.target_node_id}' references unknown node"
                )
            if edge.source_node_id == edge.target_node_id:
                raise GraphValidationError(f"Edge cannot reference self: '{edge.source_node_id}'")
            self.edges_by_target[edge.target_node_id].append(edge)
            if edge.source_node_id not in self.nodes[edge.target_node_id].depends_on:
                self.nodes[edge.target_node_id].depends_on.append(edge.source_node_id)

        self._validate_references()
        self.levels = self._topological_levels()

    def _validate_references(self) -> None:
        max_nodes = self.workflow.policy.max_graph_nodes
        if len(self.nodes) > max_nodes:
            raise GraphValidationError(f"Workflow node count {len(self.nodes)} exceeds policy limit {max_nodes}")
        for node in self.workflow.nodes:
            if node.id in node.depends_on:
                raise GraphValidationError(f"Node '{node.id}' cannot depend on itself")
            unknown = set(node.depends_on) - self.nodes.keys()
            if unknown:
                raise GraphValidationError(f"Node '{node.id}' references unknown dependencies: {sorted(unknown)}")

    def _topological_levels(self) -> list[list[TaskNode]]:
        indegree = {node_id: 0 for node_id in self.nodes}
        children: dict[str, list[str]] = defaultdict(list)
        for node in self.workflow.nodes:
            indegree[node.id] = len(node.depends_on)
            for parent in node.depends_on:
                children[parent].append(node.id)
        ready = deque(sorted(node_id for node_id, count in indegree.items() if count == 0))
        levels: list[list[TaskNode]] = []
        visited = 0
        while ready:
            current_ids = sorted(ready, key=lambda nid: self.nodes[nid].priority, reverse=True)
            ready.clear()
            levels.append([self.nodes[node_id] for node_id in current_ids])
            visited += len(current_ids)
            for node_id in current_ids:
                for child in children[node_id]:
                    indegree[child] -= 1
                    if indegree[child] == 0:
                        ready.append(child)
        if visited != len(self.nodes):
            raise GraphValidationError("Workflow contains a dependency cycle")
        return levels

    def topological_order(self) -> list[TaskNode]:
        return [node for level in self.levels for node in level]

    def should_execute(
        self,
        node: TaskNode,
        *,
        completed_outputs: dict[str, AgentResult],
        failed_nodes: set[str],
        skipped_nodes: set[str],
    ) -> bool:
        if node.condition_expr:
            if not _safe_eval_condition(node.condition_expr, completed_outputs):
                return False

        edges = self.edges_by_target.get(node.id, [])
        if not edges:
            # Default: run unless any hard dependency failed or was skipped
            return not any(dep in failed_nodes or dep in skipped_nodes for dep in node.depends_on)

        for edge in edges:
            src = edge.source_node_id
            if edge.operator == "on_failure":
                if src in failed_nodes:
                    return True
                continue
            if src in failed_nodes or src in skipped_nodes:
                continue
            res = completed_outputs.get(src)
            text = res.output if res else ""
            if edge.operator == "always":
                return True
            if edge.operator == "not_empty" and bool(text.strip()):
                return True
            if edge.operator == "contains" and edge.value.lower() in text.lower():
                return True
            if edge.operator == "equals" and text.strip() == edge.value.strip():
                return True
        return False

    def expand_subgraph(self, *, after_node_id: str, new_nodes: list[TaskNode]) -> "DAG":
        """Dynamically insert validated child nodes after an existing node and re-validate."""
        if after_node_id not in self.nodes:
            raise GraphValidationError(f"Cannot expand after unknown node '{after_node_id}'")
        existing_ids = set(self.nodes.keys())
        patched_nodes: list[TaskNode] = []
        for item in new_nodes:
            if item.id in existing_ids:
                raise GraphValidationError(f"Expanded node ID '{item.id}' collides with existing node")
            deps = list(item.depends_on)
            if after_node_id not in deps:
                deps.insert(0, after_node_id)
            patched_nodes.append(item.model_copy(update={"depends_on": deps}))
        updated_workflow = self.workflow.model_copy(update={"nodes": [*self.workflow.nodes, *patched_nodes]})
        return DAG(updated_workflow)
