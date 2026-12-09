"""Bounded workflow definition validation (no job execution).

This module is an incomplete building block, not an orchestration interface.
"""
import re


class WorkflowError(ValueError):
    """An invalid or unsupported workflow definition."""


def validate_definition(definition, project, roles):
    """Validate an immutable task DAG and preview dependency-only eligibility.

    Eligibility here does not imply permission or capacity to submit a job.
    """
    if not isinstance(definition, dict) or set(definition) != {"project", "nodes"}:
        raise WorkflowError("expected only project and nodes")
    if definition["project"] != project:
        raise WorkflowError("project does not match registered project")
    nodes = definition["nodes"]
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 32:
        raise WorkflowError("workflow must contain 1 to 32 nodes")
    indexed = {}
    for node in nodes:
        if not isinstance(node, dict) or set(node) != {"id", "role", "title", "goal", "accept", "depends_on"}:
            raise WorkflowError("node has missing or unsupported fields")
        ident, role = node["id"], node["role"]
        if not isinstance(ident, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", ident) or ident in indexed:
            raise WorkflowError("invalid or duplicate node id")
        if not isinstance(role, str) or role not in roles:
            raise WorkflowError("unknown role")
        if not isinstance(node["title"], str) or not 1 <= len(node["title"].strip()) <= 120:
            raise WorkflowError("invalid title")
        if not isinstance(node["goal"], str) or not 15 <= len(node["goal"].strip()) <= 4000:
            raise WorkflowError("invalid goal")
        acc = node["accept"]
        if not isinstance(acc, list) or not 1 <= len(acc) <= 10 or any(not isinstance(a, str) or not a.strip() or len(a) > 1000 for a in acc) or sum(len(a.strip()) for a in acc) < 10:
            raise WorkflowError("invalid acceptance criteria")
        deps = node["depends_on"]
        if not isinstance(deps, list) or any(not isinstance(d, str) for d in deps) or len(set(deps)) != len(deps):
            raise WorkflowError("invalid dependencies")
        indexed[ident] = node
    for ident, node in indexed.items():
        if any(dep not in indexed for dep in node["depends_on"]):
            raise WorkflowError(f"unknown dependency for {ident}")
    visiting, visited = set(), set()

    def visit(ident):
        if ident in visiting:
            raise WorkflowError("dependency cycle")
        if ident in visited:
            return
        visiting.add(ident)
        for dep in indexed[ident]["depends_on"]:
            visit(dep)
        visiting.remove(ident)
        visited.add(ident)

    for ident in indexed:
        visit(ident)
    return {"eligible": [i for i, n in indexed.items() if not n["depends_on"]],
            "blocked": {i: list(n["depends_on"]) for i, n in indexed.items() if n["depends_on"]}}
