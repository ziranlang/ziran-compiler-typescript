#!/usr/bin/env python3
"""Regenerate the shared tree checker's standard library with the actual parser."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = HERE.parents[1]
ROOT = COMPILER.parents[1]
OUTPUT = COMPILER / 'semantics/types/library_nodes.inc'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    units = [HERE / name for name in ('generate_library.c', 'parser.c', 'type_syntax.c', 'jsx.c')]
    units.extend(COMPILER / name for name in (
        'core/arena.c', 'core/strings.c', 'core/diagnostics.c',
        'semantics/binding/tree_lexer.c', 'semantics/binding/interface.c',
        'semantics/binding/modules.c', 'semantics/types/types.c',
        'semantics/checking/check_expression.c'))
    units.extend(ROOT / 'modules/text/html' / name for name in ('storage.c', 'references.c'))
    rule = 'library-runtime: ; @printf "%s\\n" $(ZX_CORE) $(ZX_JSON_HOST) src/zx/execute.c'
    units.extend(subprocess.check_output(['make', '-s', '--eval', rule, 'library-runtime'],
                                         cwd=ROOT, text=True).splitlines())
    with tempfile.TemporaryDirectory(prefix='declaration-generator-') as work:
        exe = Path(work) / 'generate'
        subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Isrc', '-Wno-trigraphs',
                        '-ffunction-sections', '-fdata-sections', '-Wl,--gc-sections',
                        *units, '-lm', '-o', exe], cwd=ROOT, check=True)
        data = subprocess.check_output([exe])
    if args.check:
        if OUTPUT.read_bytes() != data:
            raise SystemExit('Run generate_library.py to refresh library_nodes.inc')
    else:
        OUTPUT.write_bytes(data)


if __name__ == '__main__':
    main()
