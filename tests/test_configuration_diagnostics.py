"""The diagnostic must identify failure conditions without disclosing secrets."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

import pytest


@pytest.mark.parametrize('kind,expected', [
    ('valid', []),
    ('missing', ['password_missing_or_empty', 'password_below_24_characters']),
    ('short', ['password_below_24_characters']),
    ('whitespace', ['password_has_outer_whitespace']),
    ('oversized', ['password_above_512_utf8_bytes']),
])
def test_safe_configuration_diagnostics(tmp_path, kind, expected):
    secret = secrets.token_urlsafe(32)
    values = {'valid': secret, 'missing': '', 'short': secret[:23],
              'whitespace': secret + '\n', 'oversized': secret + '\u00e9' * 257}
    password = values[kind]
    environment = {k: v for k, v in os.environ.items() if not k.startswith(('MATRIQ_', 'RENDER'))}
    environment.update(RENDER='true', RENDER_GIT_COMMIT='a' * 40,
        RENDER_EXTERNAL_URL='https://synthetic.example', MATRIQ_ACCESS_MODE='protected',
        MATRIQ_SYNTHETIC_DEMO='true', MATRIQ_DEMO_PASSWORD=password,
        MATRIQ_DB_PATH=str(tmp_path / 'untouched.db'))
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, str(root / 'scripts/check_render_configuration.py')],
        cwd=root, env=environment, capture_output=True, text=True, timeout=20)
    report = json.loads(result.stdout)
    assert report['password_validation_failures'] == expected
    assert report['render_git_commit'] == 'a' * 40
    assert report['configuration_valid'] is (kind == 'valid')
    assert result.returncode == (0 if kind == 'valid' else 1)
    assert not result.stderr
    if password:
        assert password not in result.stdout
    assert secret not in result.stdout
    assert not (tmp_path / 'untouched.db').exists()
