"""Fixed local demo worker; it writes only the sample candidate."""
from pathlib import Path

Path('candidate.txt').write_text('proctor sample candidate\n', encoding='utf-8')
