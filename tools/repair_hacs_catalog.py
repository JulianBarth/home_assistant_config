"""Repair the verified Afvalhulp catalog duplicate in an offline HACS snapshot.

Does not contact HA or edit its storage. Apply a reviewed output only while
Core is stopped, keeping the original in the deployment rollback archive.
"""
import argparse
import copy
import json
from pathlib import Path

CANONICAL_ID = '1453745002'  # Verified against GitHub's repository API, 2026-11-15.
STALE_ID = '1374033446'
REPOSITORY = 'joery/hass-afvalhulp'


def repair_catalog(document, canonical_id):
    if canonical_id != CANONICAL_ID:
        raise ValueError('The canonical repository ID must be independently verified')
    records = document.get('data')
    if not isinstance(records, dict) or CANONICAL_ID not in records:
        raise ValueError('Canonical repository record is missing')
    for key in (CANONICAL_ID, STALE_ID):
        if key not in records:
            continue
        record = records[key]
        if (record.get('full_name', '').casefold() != REPOSITORY
                or record.get('category') != 'integration'):
            raise ValueError('Repository identity differs from the verified duplicate')
        if (record.get('new') is not True or record.get('installed')
                or record.get('installed_version') or record.get('installed_commit')):
            raise ValueError('Installed or customized repositories require manual review')
    result = copy.deepcopy(document)
    result['data'].pop(STALE_ID, None)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('--canonical-id', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    repaired = repair_catalog(json.loads(args.snapshot.read_text()), args.canonical_id)
    # Exclusive creation also prevents accidentally overwriting the input.
    with args.output.open('x') as output:
        json.dump(repaired, output, indent=2)
        output.write('\n')


if __name__ == '__main__':
    main()
