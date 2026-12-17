import subprocess,sys,zipfile
from pathlib import Path
root=Path(__file__).resolve().parent
files=['merge.py','clean_rules.py','dedup_sites.py','multi_filter.py','test_autofix.py','build_release.py','policy.example.json','source_bases.example.json','README_V9.md','.github/workflows/publish.yml']
subprocess.run([sys.executable,'-m','unittest','-v','test_autofix'],cwd=root,check=True)
output=root/'V9_NoHash.zip'
tmp=output.with_suffix('.tmp')
try:
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
        for f in files:z.write(root/f,f)
        z.writestr('sources.example.txt','# Authorized JSON sources only\n')
    with zipfile.ZipFile(tmp) as z:
        assert z.testzip() is None
    tmp.replace(output)
finally:tmp.unlink(missing_ok=True)
