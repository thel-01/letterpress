#!/bin/sh
set -eu
cd "$(dirname "$0")"
codesign --verify --strict dist/letterpress
"${PYTHON:-.venv/bin/python}" tests/targets.py dist/letterpress
"${PYTHON:-.venv/bin/python}" - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
from PyInstaller.archive.readers import CArchiveReader
import importlib.metadata as packages
import sysconfig, re

binary=Path('dist/letterpress')
version=re.search(r"version='Letterpress ([0-9.]+)'",Path('src/letterpress.py').read_text())[1]
folder=f'Letterpress-{version}-mac-arm64'
files={'letterpress':binary,'README.md':Path('README.md'),'LICENSE':Path('LICENSE')}
notices={}
for name in ['pypdf','pypdfium2','pillow','pyinstaller']:
    for f in packages.files(name):
        if 'licenses' not in f.parts: continue
        path=Path(name)/Path(*f.parts[f.parts.index('licenses')+1:])
        notices[str(path)]=f.locate()
notices['Python.txt']=Path(sysconfig.get_path('stdlib'))/'LICENSE.txt'
bundled=CArchiveReader(str(binary)).toc
if any('libmpdec.' in f or '_decimal.' in f for f in bundled):
    notices['mpdecimal.txt']=Path('licenses/mpdecimal.txt')
if any('libcrypto.' in f or 'libssl.' in f for f in bundled):
    raise RuntimeError('Unexpected OpenSSL dependency. Check the Python distribution.')
with TemporaryDirectory(dir='dist') as stage:
    readme=files['README.md'].read_text()
    guide=readme[readme.index('## Quick start guide'):readme.index('## Examples')]
    requirements=readme[readme.index('## Requirements'):readme.index('## Credits')]
    files['README.md']=Path(stage)/'README.md'
    files['README.md'].write_text(f'# Letterpress {version}\n\n{guide}{requirements}## License\n\n[MIT](LICENSE)\n')
    combined=Path(stage)/'THIRD_PARTY_NOTICES.txt'
    with combined.open('w',encoding='utf-8') as out:
        out.write('Letterpress third-party notices\n')
        for label,path in sorted(notices.items()):
            encoding='latin-1' if label.endswith('/freetype.txt') else 'utf-8'
            text=path.read_bytes().decode(encoding)
            out.write(f'\n{"="*72}\n{label}\n{"="*72}\n\n{text}\n')
    files[combined.name]=combined
    archive=Path(stage)/(folder+'.zip')
    with ZipFile(archive,'x',ZIP_DEFLATED) as z:
        for name,path in files.items():
            z.write(path,folder+'/'+name)
    with ZipFile(archive) as z:
        if z.testzip() or set(z.namelist())!={folder+'/'+name for name in files}:
            raise RuntimeError('Release archive verification failed')
    archive.replace(Path('dist')/archive.name)
PY
