"""Read only the shipped, declared synthetic catalogue for fresh demo storage."""
import json
from pathlib import Path

from backend.services.importer import parse_materials

ROOT = Path(__file__).resolve().parents[2]


def load_synthetic_fixture():
    metadata = json.loads((ROOT / 'data/DATASET_METADATA.json').read_text(encoding='utf-8'))
    entries = [entry for entry in metadata.get('datasets', []) if entry.get('file') == 'sample_materials.csv']
    if metadata.get('synthetic') is not True or len(entries) != 1 or entries[0].get('synthetic') is not True:
        raise ValueError('Demo initialization requires the declared synthetic CSV fixture.')
    records = parse_materials((ROOT / 'data/sample_materials.csv').read_bytes(), 'sample_materials.csv')
    if len(records) != entries[0].get('records'):
        raise ValueError('Synthetic fixture row count does not match its metadata.')
    return records
