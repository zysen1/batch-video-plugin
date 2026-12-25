"""Build the optional recovery copy of just the packaged production skill."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import json
root = Path(__file__).resolve().parents[1]
out = root / 'doubao' / 'studio-runtime.zip'
with ZipFile(root/'doubao'/'merchant-workbench.zip') as pkg, ZipFile(out, 'w') as bundle:
    cfg = json.loads(pkg.read('com.doubao/workbench/manifest.json'))
    key = cfg['reconfig']['recommendations']['persistent'][0]['action']['target']['name']
    prefix = 'skills/' + key + '/'
    for name in sorted(pkg.namelist()):
        if not name.startswith(prefix):
            continue
        rel = name[len(prefix):]
        if rel != 'SKILL.md' and not rel.startswith('scripts/'):
            continue
        data = pkg.read(name)
        if rel == 'SKILL.md':
            data = data.replace(key.encode(), b'spotdesk-product-studio')
        item = ZipInfo(rel, date_time=(2026,1,1,0,0,0))
        item.external_attr = 0o100644 << 16
        bundle.writestr(item, data, compress_type=ZIP_DEFLATED, compresslevel=9)
with ZipFile(out) as z:
    assert z.testzip() is None and {'scripts/start.sh', 'scripts/start.ps1', 'SKILL.md'} <= set(z.namelist())
print(sha256(out.read_bytes()).hexdigest(), out.name)
