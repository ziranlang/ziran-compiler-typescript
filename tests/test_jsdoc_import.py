"""Check the complete diagnostics for JSDoc import clauses with an SDK compiler."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile


CASES = [
    # importTag10, importTag11 and importTag12 end at successive clause boundaries.
    ('/**\n * @import\n */\n', ['1109@2:11']),
    ('/**\n * @import foo\n */\n', ['1109@2:15', '1005@3:2']),
    ('/**\n * @import foo from\n */\n', ['1109@2:20']),
    # importDeferJsdoc treats defer as a default binding and leaves ns unresolved.
    ('/**\n * @import defer * as ns from "./types"\n */\n\n'
     '/**\n * @type { ns.X }\n */\nlet a = 2;\n',
     ['1005@2:18', '1141@2:18', '2503@6:12']),
    ('/** @import defer from "./types" */\n', []),
    ('/** @import * as ns from "./types" */\n/** @type {ns.X} */ let a;\n', []),
]


def check(compiler):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / 'types.ts').write_text('export type X = 1; export default 1;\n')
        (root / 'tsconfig.json').write_text(
            '{"compilerOptions":{"allowJs":true,"checkJs":true,"strict":true,"noEmit":true}}')
        source = root / 'foo.js'
        for text, expected in CASES:
            source.write_text(text)
            run = subprocess.run([compiler, 'check', source], capture_output=True, text=True)
            errors = re.findall(r':(\d+:\d+): TS(\d+):', run.stderr)
            actual = [f'{code}@{position}' for position, code in errors]
            if run.returncode != int(bool(expected)) or actual != expected:
                raise AssertionError((text, expected, run.returncode, run.stderr))


if __name__ == '__main__':
    check(sys.argv[1])
