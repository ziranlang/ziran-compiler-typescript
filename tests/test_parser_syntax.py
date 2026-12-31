"""Run with the SDK compiler path as the sole argument."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile


CASES = [
    ('d.ts', 'declare const x: number; export declare function f(): void;', None),
    ('d.ts', 'interface I { x: number } type T = I;', None),
    ('d.ts', 'export function render(): string;', None),
    ('d.ts', 'declare namespace M { function f(): void; }', None),
    ('d.ts', 'declare module "foo" { export const x: number; }', None),
    ('d.ts', 'var x: number;', '1046@1:1'),
    ('d.ts', 'function f() {}', '1046@1:1'),
    ('d.ts', 'module "foo" {}', '1046@1:1'),
    ('d.ts', 'export function f(): void {}', '1183@1:27'),
    ('d.ts', 'interface I {}\n  if (true) {}', '1036@2:3'),
    ('d.ts', 'break;', '1036@1:1'),
    ('d.ts', 'foo: bar();', '1036@1:1'),
    ('ts', 'var x: number; if (true) {}', None),
    ('ts', 'interface yield {}', '1212@1:11'),
    ('ts', 'interface T { yield: number }', None),
    ('ts', 'class C { async *get x() {} }', '1005@1:22'),
    ('ts', 'class C { async *get() {} }', None),
    ('ts', 'for await (const x in y) {}', '1005@1:20'),
    ('ts', 'async function f() { for await (const x of [1]) {} }', None),
    ('ts', '_0.0e-1', '1434@1:1'),
    ('ts', '._', '1128@1:1'),
    ('ts', 'const _0 = 1_000; _0; .5e-1;', None),
]


def check(compiler):
    with tempfile.TemporaryDirectory() as directory:
        for suffix, source, expected in CASES:
            path = Path(directory) / ('example.' + suffix)
            path.write_text(source)
            result = subprocess.run([compiler, 'check', path], capture_output=True, text=True)
            output = result.stderr or result.stdout
            match = re.search(r':(\d+:\d+): TS(\d+):', output)
            actual = f'{match[2]}@{match[1]}' if match else None
            assert actual == expected and bool(result.returncode) == bool(expected), (
                source, expected, output)


if __name__ == '__main__':
    check(sys.argv[1])
