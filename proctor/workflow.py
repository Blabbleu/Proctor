"""Explicit single-node workflow admission, gated on verified predecessor landings."""
import argparse
import hashlib
import json
import re

from . import common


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


def definition_hash(definition):
    canonical = json.dumps(definition, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def node_key(digest, node):
    return f"workflow-{digest}-{node}"


def capacity_waits(state):
    """Validate the bounded advisory index, including its canonical policy pins."""
    from . import disk_capacity
    waits = state.get('workflow_capacity_waits', {})
    if not isinstance(waits, dict) or len(waits) > 128:
        raise WorkflowError('malformed workflow capacity waits')
    for key, pin in waits.items():
        if not isinstance(key, str) or not re.fullmatch(r'workflow-[0-9a-f]{64}-[a-z][a-z0-9_-]{0,31}', key) or not isinstance(pin, str):
            raise WorkflowError('malformed workflow capacity waits')
        try:
            values = json.loads(pin)
            if not isinstance(values, dict) or disk_capacity.policy({'workflow_disk_capacity': {'enabled': True, 'isolated_lab': True, **values}}) != pin:
                raise ValueError('invalid pin')
        except (ValueError, TypeError):
            raise WorkflowError('malformed workflow capacity waits') from None
    return waits


def read_definition(path):
    try:
        with open(path, 'rb') as f:
            raw = f.read(131073)
        if len(raw) > 131072:
            raise WorkflowError('definition exceeds 128 KiB')
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise WorkflowError('duplicate JSON key')
                result[key] = value
            return result
        return json.loads(raw, object_pairs_hook=unique)
    except (OSError, ValueError, UnicodeError) as exc:
        raise WorkflowError(f'cannot read definition: {exc}') from exc


def inspect_workflow(definition, conn):
    from . import dependency_proof, orch
    if not isinstance(definition, dict) or not isinstance(definition.get('project'), str):
        raise WorkflowError('project must be a registered project ID')
    try:
        p = common.load_project(definition['project'])
    except common.ProjectError as exc:
        raise WorkflowError(str(exc)) from exc
    validate_definition(definition, p['id'], p['roles'])
    state = orch.Store(p['id']).snapshot(init=False)
    waits = capacity_waits(state)
    digest = definition_hash(definition)
    nodes = []
    for node in definition['nodes']:
        rows = conn.execute('SELECT id,state,round,base_branch,base_commit,candidate_commit FROM jobs WHERE project=? AND idem_key=? LIMIT 2',
                            (p['id'], node_key(digest, node['id']))).fetchall()
        if len(rows) > 1:
            raise WorkflowError(f"multiple jobs for node {node['id']}; reconcile manually")
        job = dict(rows[0]) if rows else None
        if job is not None:
            job['checks'] = [dict(r) for r in conn.execute(
                'SELECT stage, name, required, status, exit_code, commit_sha FROM checks WHERE job_id=? ORDER BY id',
                (job['id'],))]
        reason = None
        if not job:
            try:
                dependency_proof.collect(conn, p, state, definition, node['id'])
            except orch.OrchError as exc:
                reason = str(exc)
        nodes.append({'id': node['id'], 'role': node['role'], 'depends_on': node['depends_on'],
                      'eligibility': ('submitted' if job else 'blocked' if reason else 'eligible'),
                      'reason': reason, 'job': job,
                      'capacity_wait': node_key(digest, node['id']) in waits})
    return {'project': p['id'], 'definition_sha256': digest,
            'notice': 'dependency eligibility only; admission, capacity and execution are separate',
            'nodes': nodes}


def add_parsers(sp):
    for name in ('preview', 'status'):
        parser = sp.add_parser(name, help=f'{name} a workflow definition (no submission)')
        parser.add_argument('definition', help='path to JSON workflow definition')
    advance = sp.add_parser('advance', help='submit one eligible node through orchestrator policy')
    advance.add_argument('definition')
    advance.add_argument('node')
    reconcile = sp.add_parser('reconcile', help='recover one interrupted workflow admission')
    reconcile.add_argument('definition')
    reconcile.add_argument('node')


def dispatch(a, conn):
    from . import orch
    try:
        definition = read_definition(a.definition)
        if a.workflow_cmd == 'reconcile':
            from . import workflow_recovery
            result = workflow_recovery.reconcile(definition, a.node, conn)
        elif a.workflow_cmd == 'advance':
            if not isinstance(definition, dict) or not isinstance(definition.get('project'), str):
                raise WorkflowError('project must be a registered project ID')
            p = common.load_project(definition['project'])
            validate_definition(definition, p['id'], p['roles'])
            node = next((n for n in definition['nodes'] if n['id'] == a.node), None)
            if node is None:
                raise WorkflowError('unknown node')

            ns = argparse.Namespace(project=definition['project'], title=node['title'], goal=node['goal'],
                                    accept=node['accept'], role=node['role'], harness=None, model=None,
                                    mock='good', force=False, json=True,
                                    workflow_definition=definition, workflow_node=node['id'],
                                    workflow_key=node_key(definition_hash(definition), node['id']))
            result = orch.run_cli(orch.cmd_submit, ns, conn)
        else:
            result = inspect_workflow(definition, conn)
    except (WorkflowError, common.ProjectError, orch.OrchError) as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(result, indent=2))
