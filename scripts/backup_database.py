"""Create a SQLite-consistent backup, then verify a restore in temporary storage.

This command never restores over the source or overwrites an existing backup.
Run it as an operator; it is deliberately not exposed as a public API.
"""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile


def counts(connection):
    names=[r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    return {name:connection.execute('SELECT COUNT(*) FROM "'+name.replace('"','""')+'"').fetchone()[0] for name in names}


def verify(connection):
    if connection.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
        raise ValueError('Backup integrity verification failed.')
    if connection.execute('PRAGMA foreign_key_check').fetchall():
        raise ValueError('Backup foreign-key verification failed.')
    return counts(connection)


def backup_database(source,destination):
    source=Path(source).resolve();destination=Path(destination).resolve()
    if source==destination:raise ValueError('Backup destination must differ from the source.')
    if not source.is_file():raise FileNotFoundError('Source database does not exist.')
    destination.parent.mkdir(parents=True,exist_ok=True)
    # Exclusive creation prevents accidental replacement of an existing backup.
    fd=os.open(destination,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
    try:
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as original:
            with closing(sqlite3.connect(destination)) as copied:
                original.backup(copied)
                expected=verify(copied)
                # Exercise a restore only into a disposable database, never live.
                with tempfile.TemporaryDirectory(prefix='matriq-restore-check-') as temporary:
                    with closing(sqlite3.connect(Path(temporary)/'restored.db')) as restored:
                        copied.backup(restored)
                        if verify(restored)!=expected:raise ValueError('Temporary restore counts differ from backup.')
    except BaseException:
        # Only the newly created incomplete output is removed on failure.
        destination.unlink(missing_ok=True)
        raise
    return {'backup_verified':True,'temporary_restore_verified':True,'table_counts':expected}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(backup_database(args.db,args.output),indent=2))


if __name__=='__main__':main()
