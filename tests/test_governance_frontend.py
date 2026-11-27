"""Browser checks own a disposable database/server; never use the live registry."""
from pathlib import Path
import subprocess
import sys


def test_real_browser_governance_workflow():
    root=Path(__file__).resolve().parents[1]
    result=subprocess.run([sys.executable,str(root/'scripts/run_frontend_tests.py'),'--governance'],
                          cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
    assert result.returncode==0,result.stdout+result.stderr
    assert 'PASS' in result.stdout
    print(result.stdout)


def test_real_browser_protected_governance_workflow():
    root=Path(__file__).resolve().parents[1]
    result=subprocess.run([sys.executable,str(root/'scripts/run_frontend_tests.py'),'--governance','--protected'],
                          cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
    assert result.returncode==0,result.stdout+result.stderr
    assert 'PASS' in result.stdout
    print(result.stdout)
