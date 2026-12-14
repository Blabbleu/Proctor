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
    if (not isinstance(definition, dict) or
            set(definition) not in ({"project", "nodes"}, {"project", "nodes", "skill_manifest_sha256"})):
        raise WorkflowError("expected project, nodes, and optional skill manifest digest")
    if "skill_manifest_sha256" in definition:
        pin = definition["skill_manifest_sha256"]
        if not isinstance(pin, str) or not re.fullmatch(r"[0-9a-f]{64}", pin):
            raise WorkflowError("invalid skill manifest digest")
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


def inspect_workflow(definition, conn, *, allow_ambiguous=False):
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
            if not allow_ambiguous:
                raise WorkflowError(f"multiple jobs for node {node['id']}; reconcile manually")
            nodes.append({'id': node['id'], 'role': node['role'], 'depends_on': node['depends_on'],
                          'eligibility': 'ambiguous', 'reason': 'multiple jobs; reconcile manually',
                          'job': None, 'capacity_wait': node_key(digest, node['id']) in waits})
            continue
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


def skill_identity(definition, conn):
    """Return bounded advisory identity, never raw verifier or job metadata."""
    from . import skill_pin

    pin = definition.get('skill_manifest_sha256')
    checkout = None
    try:
        from . import portable_skills
        manifest, raw = portable_skills.verify_bundle(skill_pin.CORE_ROOT)
        version = manifest['version']
        if len(version) > 64:
            raise ValueError('oversized version')
        checkout = {'version': version, 'manifest_sha256': portable_skills.digest(raw)}
    except Exception:
        # Files, manifest and exception details are not part of the public report.
        pass
    comparison = ('unpinned' if pin is None else 'unverifiable' if checkout is None else
                  'match' if checkout['manifest_sha256'] == pin else 'drift')

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate key')
            result[key] = value
        return result

    statuses = {}
    digest = definition_hash(definition)
    for node in definition['nodes']:
        ident = node['id']
        if pin is None:
            statuses[ident] = 'not_applicable'
            continue
        rows = conn.execute(
            "SELECT CASE WHEN typeof(meta)='text' AND length(CAST(meta AS BLOB)) <= 65536 "
            "THEN CAST(meta AS BLOB) ELSE NULL END FROM jobs WHERE project=? AND idem_key=? LIMIT 2",
            (definition['project'], node_key(digest, ident))).fetchall()
        if not rows:
            statuses[ident] = 'not_submitted'
            continue
        statuses[ident] = 'unverifiable'
        if len(rows) != 1 or not isinstance(rows[0][0], bytes):
            continue
        try:
            def reject_constant(value):
                raise ValueError('invalid JSON constant')
            meta = json.loads(rows[0][0].decode('utf-8'), object_pairs_hook=unique, parse_constant=reject_constant)
            recorded = meta.get('workflow_skill_manifest_sha256') if isinstance(meta, dict) else None
            if isinstance(recorded, str) and re.fullmatch(r'[0-9a-f]{64}', recorded):
                statuses[ident] = 'match' if recorded == pin else 'mismatch'
        except (ValueError, TypeError, RecursionError):
            pass
    return {'declared_sha256': pin, 'checkout': checkout, 'comparison': comparison,
            'job_metadata': statuses}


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
    drain = sp.add_parser('drain', help='retry existing capacity waits for one pinned definition')
    drain.add_argument('definition')
    drain.add_argument('--sha256', required=True)
    drain.add_argument('--cycles', type=int, default=1)
    drain.add_argument('--interval', type=float, default=0)
    cancel = sp.add_parser('cancel-wait', help='remove an exact capacity wait')
    cancel.add_argument('definition')
    cancel.add_argument('node')
    cancel.add_argument('--sha256', required=True)


def pinned_definition(path, pin):
    if not re.fullmatch(r'[0-9a-f]{64}', pin or ''):
        raise WorkflowError('invalid definition sha256 pin')
    definition = read_definition(path)
    if definition_hash(definition) != pin:
        raise WorkflowError('definition sha256 pin mismatch')
    if not isinstance(definition, dict) or not isinstance(definition.get('project'), str):
        raise WorkflowError('project must be a registered project ID')
    project = common.load_project(definition['project'])
    validate_definition(definition, project['id'], project['roles'])
    return definition


def drain(path, pin, cycles, interval, conn, sweep=None):
    """Bounded opt-in scan. A caller may supply a release sweep at each boundary."""
    import math
    import time
    from . import orch
    if not 1 <= cycles <= 100 or not math.isfinite(interval) or not 0 <= interval <= 60:
        raise WorkflowError('cycles must be 1..100 and interval 0..60 seconds')
    results = []
    releases = []
    for cycle in range(cycles):
        definition = pinned_definition(path, pin)
        if sweep is not None:
            try:
                released = sweep(conn, orch.load_settings(), project_id=definition['project'])
            except Exception:
                raise WorkflowError('capacity release sweep refused') from None
            releases.append({'cycle': cycle + 1, 'jobs': sorted(released)})
        waits = capacity_waits(orch.Store(definition['project']).snapshot(init=False))
        nodes = sorted(definition['nodes'], key=lambda item: item['id'])
        offset = cycle % len(nodes)
        for node in nodes[offset:] + nodes[:offset]:
            key = node_key(pin, node['id'])
            if key not in waits:
                continue
            # Refuse definition replacement between passes or individual attempts.
            pinned_definition(path, pin)
            ns = argparse.Namespace(project=definition['project'], title=node['title'], goal=node['goal'],
                                    accept=node['accept'], role=node['role'], harness=None, model=None,
                                    mock='good', force=False, json=True,
                                    workflow_definition=definition, workflow_node=node['id'],
                                    workflow_key=key, _workflow_wait_only=True)
            try:
                # Snapshot identifies a candidate only; reconcile rechecks the
                # nonce, wait and reservation under the project lock.
                state = orch.Store(definition['project']).snapshot(init=False)
                pending = state.get('workflow_pending')
                if isinstance(pending, dict) and pending.get('key') == key:
                    from . import workflow_recovery
                    if pending.get('version') != 2:
                        raise WorkflowError('pending admission is not a v2 reservation')
                    recovered = workflow_recovery.reconcile(
                        definition, node['id'], conn,
                        expected_nonce=pending.get('nonce'), wait_required=True)
                    if recovered['result'] == 'recovered':
                        results.append({'cycle': cycle + 1, 'node': node['id'], 'result': recovered})
                        continue
                    pinned_definition(path, pin)
                result = orch.run_cli(orch.cmd_submit, ns, conn)
                results.append({'cycle': cycle + 1, 'node': node['id'], 'result': result})
            except (orch.OrchError, WorkflowError, common.ProjectError) as exc:
                results.append({'cycle': cycle + 1, 'node': node['id'], 'error': str(exc)})
        if cycle + 1 < cycles and interval:
            time.sleep(interval)
    return {'definition_sha256': pin, 'cycles': cycles, 'releases': releases, 'attempts': results}


def dispatch(a, conn):
    from . import orch
    try:
        if a.workflow_cmd == 'drain':
            from . import capacity_release
            result = drain(a.definition, a.sha256, a.cycles, a.interval, conn, sweep=capacity_release.sweep)
            print(json.dumps(result, indent=2))
            return
        if a.workflow_cmd == 'cancel-wait':
            definition = pinned_definition(a.definition, a.sha256)
            if a.node not in {node['id'] for node in definition['nodes']}:
                raise WorkflowError('unknown node')
            key = node_key(a.sha256, a.node)
            store = orch.Store(definition['project'])
            with store.locked(durable=True) as state:
                if 'workflow_pending' in state:
                    raise WorkflowError('pending workflow admission; reconcile before cancellation')
                waits = capacity_waits(state)
                removed = waits.pop(key, None) is not None
            print(json.dumps({'removed': removed, 'node': a.node}))
            return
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
        elif a.workflow_cmd in ('status', 'preview'):
            result = inspect_workflow(definition, conn, allow_ambiguous=True)
            result['skill_identity'] = skill_identity(definition, conn)
        else:
            raise WorkflowError('unknown workflow command')
    except (WorkflowError, common.ProjectError, orch.OrchError) as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(result, indent=2))
