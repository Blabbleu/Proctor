"""Prepare (never activate) a guarded copy of the existing same-layout instance."""
import argparse
import ast
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from proctor.project_update import GUARD_SHA256, check, guarded, payload, stage


def prepare(source, output, expected):
    check(payload(source) == expected, 'installed payload does not match reviewed source')
    check(not (source/'commands.py').exists(), 'already converted or unsupported command layout')
    check(source not in output.resolve().parents, 'output must be outside source')
    wrapper = (ROOT/'proctor/cli.py').read_bytes()
    check(hashlib.sha256(wrapper).hexdigest() == GUARD_SHA256, 'unrecognized admission protocol')
    old = (source/'cli.py').read_text(encoding='utf-8')
    suffix = 'if __name__ == "__main__":\n    main()'
    check(old.rstrip().endswith(suffix) and old.count('def main():') == 1, 'unrecognized CLI entry point')
    commands = old.rstrip().removesuffix(suffix) + 'dispatch = main\n'
    ast.parse(commands)
    output.mkdir(mode=0o700, exist_ok=False)
    target = output/source.name
    stage(source,target)
    check(payload(target) == expected and payload(source) == expected, 'source changed during staging')
    implementation = target/'commands.py'
    implementation.write_text(commands, encoding='utf-8')
    implementation.chmod(0o644)
    (target/'cli.py').write_bytes(wrapper)
    check(guarded(target), 'incomplete guard')
    return {'current':expected,'target':payload(target),'package':str(target),
            'status':'prepared-only','offline_bootstrap_required':True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--from-id',required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.source.absolute(),args.output.absolute(),args.from_id),indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, SyntaxError) as exc:
        sys.exit(f'Cannot prepare guarded package: {exc}')
