"""Small environment helpers; diagnostics contain metadata, never secret values."""
import os
from pathlib import Path
import re
import tempfile


def ephemeral_demo_enabled():
    value = os.environ.get('MATRIQ_EPHEMERAL_DEMO', 'false')
    if value not in ('true', 'false'):
        raise ValueError('MATRIQ_EPHEMERAL_DEMO must be true or false.')
    return value == 'true'


def ephemeral_database_path():
    """Confine this explicit disposable mode to temporary storage, including symlinks."""
    temporary = Path(tempfile.gettempdir()).resolve()
    configured = os.environ.get('MATRIQ_DB_PATH', str(temporary / 'matriq-demo' / 'matriq.db'))
    path = Path(configured)
    if not configured or not path.is_absolute():
        raise ValueError('Ephemeral mode requires an absolute MATRIQ_DB_PATH in temporary storage.')
    path = path.resolve()
    if path == temporary or not path.is_relative_to(temporary):
        raise ValueError('Ephemeral MATRIQ_DB_PATH must be inside the system temporary directory.')
    return path


def startup_diagnostics():
    """Allowlisted presence/length facts only; never log raw settings or hashes."""
    names = ('MATRIQ_ACCESS_MODE', 'MATRIQ_SYNTHETIC_DEMO', 'MATRIQ_DEMO_USERNAME',
             'MATRIQ_DEMO_PASSWORD', 'MATRIQ_PUBLIC_ORIGIN', 'MATRIQ_DB_PATH',
             'MATRIQ_EPHEMERAL_DEMO', 'MATRIQ_WRITE_REQUESTS_PER_MINUTE',
             'MATRIQ_EXPORTS_PER_MINUTE', 'RENDER', 'RENDER_SERVICE_ID', 'RENDER_EXTERNAL_URL')
    password = os.environ.get('MATRIQ_DEMO_PASSWORD', '')
    failures = []
    if not password: failures.append('password_missing_or_empty')
    if len(password) < 24: failures.append('password_below_24_characters')
    if len(password.encode()) > 512: failures.append('password_above_512_utf8_bytes')
    if password.strip() != password: failures.append('password_has_outer_whitespace')
    commit = os.environ.get('RENDER_GIT_COMMIT', '')
    return {'variables_present': {name: name in os.environ for name in names},
            'password_characters': len(password), 'password_utf8_bytes': len(password.encode()),
            'password_has_outer_whitespace': password.strip() != password,
            'password_validation_failures': failures,
            'render_git_commit': commit if re.fullmatch(r'[0-9a-fA-F]{40,64}', commit) else 'unavailable'}
