"""Assemble the desktop plugin from an explicitly ordered source manifest.

All sources share the generated ESM scope; only React and the host SDK are
runtime imports. No Node tooling is required to build the plugin.
"""
from pathlib import Path

root = Path(__file__).resolve().parents[1]
js_files = [
    'art/src/core/shared.js',
    'art/src/house/rooms.js',
    'art/src/house/brand.js',
    'art/src/house/samples.js',
    'art/src/house/office-art.js',
    'art/src/house/sprite.js',
    'art/src/house/floor-map.js',
    'art/src/house/inspector.js',
    'art/src/core/format.js',
    'art/src/house/log-view.js',
    'art/src/house/live-log.js',
    'art/src/house/job-dialog.js',
    'art/src/house/house.js',
    'art/src/house/office.js',
    'art/vendor/marked-15.0.12.js',
    'art/src/approvals/brief.js',
    'art/src/core/console-helpers.js',
    'art/src/console/runs.js',
    'art/src/console/projects.js',
    'art/src/console/usage.js',
    'art/src/console/workspace.js',
    'art/src/console/intake.js',
    'art/src/console/dossier.js',
    'art/src/console/approvals.js',
    'art/src/approvals/candidates.js',
    'art/src/entry.js',
]
css_files = [
    'art/styles/tokens.css', 'art/styles/house.css',
    'art/styles/console.css', 'art/styles/approval-brief.css',
]
src = '\n'.join((root / f).read_text() for f in js_files)
license_text = (root / 'art/vendor/marked-LICENSE.md').read_text()
src = '/* Third-party notice: marked 15.0.12\n' + license_text.replace('*/', '* /') + '\n*/\n' + src
css = '\n'.join((root / f).read_text() for f in css_files)
assert src.count('__FLOOR_CSS__') == 1 and '`' not in css and '${' not in css
(root / 'desktop/plugin.js').write_text('// Generated from Blabbleu/Proctor:addons/proctor-office/art. Edit there, not in the Desktop release repo.\n' + src.replace('__FLOOR_CSS__', css))
