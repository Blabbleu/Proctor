import json, math, re

def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result

def parse(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=lambda x: (_ for _ in ()).throw(ValueError('nonfinite JSON')))

def same_json(left, right):
    """Compare JSON values without Python equating booleans and numbers."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(same_json(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(same_json(a, b) for a, b in zip(left, right))
    return left == right

def validate(report, spec, project, commit):
    if not isinstance(commit, str) or not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', commit):
        raise ValueError('invalid commit')
    if not isinstance(spec, dict) or any(k not in spec or k not in project or not same_json(spec[k], project[k]) for k in ('checks','prepare')):
        raise ValueError('launch policy differs from project')
    checks, prepare = spec['checks'], spec['prepare']
    if not isinstance(checks,list) or not isinstance(prepare,list):
        raise ValueError('invalid policy')
    names = []
    for c in checks:
        if not isinstance(c,dict) or not isinstance(c.get('name'),str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,30}', c['name']) or not isinstance(c.get('command'),str) or type(c.get('required',True)) is not bool:
            raise ValueError('invalid check')
        names.append(c['name'])
    if len(set(names)) != len(names) or not all(isinstance(x,str) for x in prepare):
        raise ValueError('invalid inventory')
    if not isinstance(report,dict) or report.get('commit') != commit or report.get('prepare_ok') is not True or not isinstance(report.get('prepare'),list) or not isinstance(report.get('checks'),list) or len(report['prepare']) != len(prepare) or len(report['checks']) != len(checks):
        raise ValueError('incomplete report')
    def status(row):
        if not isinstance(row,dict) or type(row.get('exit')) is not int or type(row.get('seconds')) not in (int,float) or not math.isfinite(row['seconds']) or row['seconds'] < 0:
            raise ValueError('invalid result')
        rc, st = row['exit'], row.get('status')
        if not ((st == 'pass' and rc == 0) or (st == 'fail' and rc not in (0,126,127,137,-9)) or (st == 'timeout' and rc == 124) or (st == 'error' and rc in (126,127)) or (st == 'oom' and rc in (137,-9))):
            raise ValueError('inconsistent result')
    for i,(row,cmd) in enumerate(zip(report['prepare'],prepare)):
        status(row)
        if row.get('command') != cmd or row.get('log') != f'prepare-{i}.log' or row['status'] != 'pass':
            raise ValueError('prepare failed or differs')
    for row,c in zip(report['checks'],checks):
        status(row)
        if row.get('name') != c['name'] or row.get('command') != c['command'] or type(row.get('required')) is not bool or row['required'] != c.get('required',True) or row.get('log') != 'logs/'+c['name']+'.log':
            raise ValueError('check differs')
        if row['status'] in ('timeout','oom','error'):
            raise ValueError('check infrastructure failure')
    return names
