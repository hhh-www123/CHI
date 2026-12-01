"""Safely insert CHI's advanced reranking hook (idempotent; makes a backup).

Run from CHI root: python scripts/install_advanced_ranking.py
Run with --check first to verify the expected upstream code is present.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import shutil

IMPORT_ANCHOR = 'from .candidate_ranking import evaluate, diversity\n'
IMPORT_LINE = 'from .multiobjective_optimizer import rerank_results\n'
EXEC_ANCHOR = '            ordered = sorted(results, key=lambda item: (-item["evaluation"]["score"], item["strategy"]))'
EXEC_LINE = '            rerank_results(results, accepted, instruction)  # measurable Pareto + TOPSIS ranking\n'


def patch_source(source: str) -> str:
    if IMPORT_LINE in source and EXEC_LINE in source:
        return source
    if IMPORT_ANCHOR not in source or EXEC_ANCHOR not in source:
        raise RuntimeError('candidate_api.py changed upstream: anchors not found, refusing unsafe patch')
    if source.count(IMPORT_ANCHOR) != 1 or source.count(EXEC_ANCHOR) != 1:
        raise RuntimeError('Unexpected duplicate anchors; manual integration required')
    if IMPORT_LINE in source or EXEC_LINE in source:
        raise RuntimeError('Only partially integrated; manual review required')
    return source.replace(IMPORT_ANCHOR, IMPORT_ANCHOR+IMPORT_LINE).replace(
        EXEC_ANCHOR, EXEC_LINE+EXEC_ANCHOR)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='Validate anchors; do not write')
    args = parser.parse_args()
    target = Path('backend/candidate_api.py')
    if not target.exists():
        raise SystemExit('Must run from the root of CHI repository')
    source = target.read_text(encoding='utf-8')
    patched = patch_source(source)
    if args.check:
        print('PASS: integration is already present' if patched == source else 'PASS: safe integration anchors found')
        return
    if patched == source:
        print('Already installed; no changes needed')
        return
    backup = target.with_suffix('.py.bak')
    if backup.exists():
        raise SystemExit(f'{backup} exists; remove or rename it after reviewing, then rerun')
    shutil.copy2(target, backup)
    target.write_text(patched, encoding='utf-8')
    print(f'Integrated: {target}; backup: {backup}')

if __name__ == '__main__':
    main()
