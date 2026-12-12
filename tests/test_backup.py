"""Backup/restore checks use only pytest-owned databases."""
import sqlite3
from pathlib import Path
import pytest
from backend import database
from scripts.backup_database import backup_database


def test_backup_restores_codes_and_provenance_without_modifying_original(tmp_path):
    source=tmp_path/'source.db';database.initialize(source)
    database.insert_materials(source,[{'source_cpse':'SYNTHETIC-A','source_material_code':'000001',
        'description':'HEX BOLT M12 SS304','category':'Bolts','uom':'EA'}],'synthetic.csv','2026-01-01T00:00:00Z')
    original=source.read_bytes()
    output=tmp_path/'backups'/'verified.db'
    report=backup_database(source,output)
    assert report['backup_verified'] and report['temporary_restore_verified']
    assert report['table_counts']['materials']==1
    assert source.read_bytes()==original
    with sqlite3.connect(output) as copied:
        assert copied.execute('SELECT source_material_code,source_filename FROM materials').fetchone()==('000001','synthetic.csv')
    with pytest.raises(FileExistsError):backup_database(source,output)
    assert source.read_bytes()==original


def test_backup_cannot_replace_source_or_create_missing_source(tmp_path):
    source=tmp_path/'source.db';database.initialize(source)
    with pytest.raises(ValueError):backup_database(source,source)
    missing=tmp_path/'missing.db'
    with pytest.raises(FileNotFoundError):backup_database(missing,tmp_path/'copy.db')
    assert not missing.exists()
