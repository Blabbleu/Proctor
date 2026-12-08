"""Bundle the desktop plugin as the single ESM file Hermes can load."""
import base64
import subprocess
import sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
src = (root / 'art/office.js').read_text().replace('/*__CONSOLE__*/', '\n'.join((root / f).read_text() for f in ['art/vendor/marked-15.0.12.js','art/approval-brief.js','art/console.js']))
license_text = (root / 'art/vendor/marked-LICENSE.md').read_text()
src = '/* Third-party notice: marked 15.0.12\n' + license_text.replace('*/', '* /') + '\n*/\n' + src
subprocess.run([sys.executable, str(root / 'art/make_floor.py')], check=True)
png = base64.b64encode((root / 'art/signal-house.png').read_bytes()).decode()
css = '\n'.join((root / f).read_text() for f in ['art/office.css','art/approval-brief.css'])
assert src.count('__FLOOR_PNG__') == src.count('__FLOOR_CSS__') == 1
(root / 'desktop/plugin.js').write_text('// Generated from Blabbleu/Proctor:addons/proctor-office/art. Edit there, not in the Desktop release repo.\n' + src.replace('__FLOOR_PNG__',png).replace('__FLOOR_CSS__',css))
