"""Install the repository-local Windows hook with verified Gitleaks 8.30.1."""
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import urllib.request
import zipfile

root = Path(__file__).resolve().parents[1]
git = Path(subprocess.check_output(['git','-C',str(root),'rev-parse','--absolute-git-dir'],text=True).strip())
folder = git / 'oi-audit'
hook = git / 'hooks' / 'pre-push'
source = Path(__file__).with_name('pre-push').read_text(encoding='utf8')
if hook.exists() and hook.read_text(encoding='utf8') != source:
    raise SystemExit('An existing local hook needs review before installation.')
if subprocess.run(['git','-C',str(root),'config','--get','core.hooksPath'],capture_output=True).returncode == 0:
    raise SystemExit('A custom hooks directory is already configured.')
url = 'https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_windows_x64.zip'
if len(sys.argv) == 2:
    data = Path(sys.argv[1]).read_bytes()
else:
    with urllib.request.urlopen(url,timeout=60) as response:
        data = response.read()
if hashlib.sha256(data).hexdigest() != 'd29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e':
    raise SystemExit('Scanner checksum mismatch.')
folder.mkdir(exist_ok=True)
hook.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(data)) as archive:
    (folder / 'gitleaks.exe').write_bytes(archive.read('gitleaks.exe'))
(folder / 'rules.toml').write_text('[extend]\nuseDefault = true\n', encoding='ascii')
(folder / 'empty.ignore').write_bytes(b'')
hook.write_bytes(source.encode('utf8'))
hook.chmod(0o755)
print('Installed local pre-push checks for this checkout only.')
