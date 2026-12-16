#!/usr/bin/env python3
"""Stage an offline Office/adapter bundle; never install or edit a profile."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys

import hermes_adapter_export as adapter

ROOT = Path(__file__).resolve().parents[1]
OFFICE_FILES = ('plugin.yaml', '__init__.py', 'dashboard/manifest.json',
                'dashboard/plugin_api.py', 'dashboard/decision_writer.py',
                'dashboard/legacy_workflows.py', 'desktop/plugin.js')
MAX_FILE = 8 * 1024 * 1024


def office_snapshot(directory):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('Office source must be a real directory')
    result = {}
    for name in OFFICE_FILES:
        path = directory / name
        for parent in path.relative_to(directory).parents:
            if str(parent) != '.' and (directory / parent).is_symlink():
                raise ValueError('symlink in Office source')
        data = adapter.bounded_regular_file(path, MAX_FILE)
        mode = stat.S_IMODE(path.stat(follow_symlinks=False).st_mode)
        result[name] = (data, mode)
    manifest = json.loads(result['dashboard/manifest.json'][0].decode('utf-8'))
    names = [line.strip() for line in result['plugin.yaml'][0].decode('utf-8').splitlines()
             if line.startswith('name:')]
    if (not isinstance(manifest, dict) or manifest.get('name') != 'proctor-office'
            or manifest.get('api') != 'plugin_api.py' or names != ['name: proctor-office']):
        raise ValueError('Office package identity mismatch')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='new bundle directory outside source trees')
    parser.add_argument('--previous-office', type=Path, help='trusted complete prior Office package, for paired rollback')
    args = parser.parse_args()
    made = False
    try:
        output = args.output.absolute()
        roots = [ROOT.resolve()]
        if args.previous_office is not None:
            roots.append(args.previous_office.resolve())
        if any(output.resolve().is_relative_to(root) for root in roots):
            raise ValueError('output must be outside the checkout and previous package')
        candidate = office_snapshot(ROOT / 'addons/proctor-office')
        pinned = adapter.source_snapshot(ROOT / 'addons/hermes-proctor', adapter.catalog())
        prior = office_snapshot(args.previous_office) if args.previous_office else None
        # Creation is exclusive; a failed stage removes only our newly created tree.
        output.mkdir(mode=0o700)
        made = True
        hashes, source_modes = {}, {}
        def write(prefix, items):
            for name, (data, mode) in sorted(items.items()):
                rel = prefix + '/' + name
                dest = output / rel
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with dest.open('xb') as stream:
                    stream.write(data)
                dest.chmod(0o600)
                hashes[rel] = hashlib.sha256(data).hexdigest()
                source_modes[rel] = mode
        write('candidate/proctor-office', candidate)
        write('candidate/proctor', {
            n: (data, stat.S_IMODE((ROOT / 'addons/hermes-proctor' / n).stat(follow_symlinks=False).st_mode))
            for n, data in pinned.items()})
        if prior is not None:
            write('previous/proctor-office', prior)
        manifest = {'schema': 1, 'navigation_id': 'proctor-office',
                    'adapter_commit': adapter.COMMIT, 'previous_office': prior is not None,
                    'sha256': hashes, 'source_modes': source_modes}
        with (output / 'manifest.json').open('x', encoding='utf-8') as stream:
            json.dump(manifest, stream, sort_keys=True, indent=2)
            stream.write('\n')
        (output / 'manifest.json').chmod(0o600)
        print('Staged offline bundle at ' + str(output))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        if made:
            shutil.rmtree(output)
        print('Office bundle stage: ' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
