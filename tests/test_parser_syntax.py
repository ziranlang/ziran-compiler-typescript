"""Run with the SDK compiler path as the sole argument."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile


CASES = [
    ('ts', 'import defer type * as ns from "./mod";', '1005@1:19'),
    ('ts', 'import.bad();', '18061@1:8'),
    ('ts', 'import.bad;', '17012@1:8'),
    ('ts', 'import.defer;', '1005@1:13'),
    ('ts', 'import defer thing from "./mod";', '18058@1:8'),
    ('ts', 'import defer from from "./mod";', '18058@1:8'),
    ('ts', 'import defer {thing} from "./mod";', '18059@1:8'),
    ('ts', 'import defer from "./mod"; defer;', None, ('mod.ts', 'export default 1;')),
    ('ts', 'export defer * as ns from "./mod";', '1128@1:1'),
    ('ts', 'const x = import {a} from "./mod";', '1109@1:11'),
    ('ts', 'import\nimport {a} from "./mod";', '1109@2:1'),
    ('ts', 'import<string>("./mod");', '1326@1:1'),
    ('ts', 'import(...["./mod"]);', '1325@1:8'),
    ('ts', 'new import("./mod");', '1109@1:5'),
    ('ts', 'const obj = {import: () => 1}; obj.import();', None),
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
    ('ts', 'function* g() { let x; x = yield 1; }', '7057@1:28'),
    ('ts', 'function* g() { let x = 0; x = yield 1; }', None),
    ('ts', 'function* g() { let x = []; yield* x; }', '7034@1:21'),
    ('ts', 'function* g() { let x = []; x.push(1); yield* x; }', None),
    ('js', 'function* g() { var x; while (true) { x = yield x; } }', '7057@1:43'),
    ('js', 'function* g() { let x = yield 1; }', '7057@1:25'),
    ('js', 'function* g() { yield 1; }', None),
    ('ts', '_0.0e-1', '1434@1:1'),
    ('ts', '._', '1128@1:1'),
    ('ts', 'const _0 = 1_000; _0; .5e-1;', None),
]


def check(compiler, cases=CASES):
    for suffix, source, expected, *dependencies in cases:
        with tempfile.TemporaryDirectory() as directory:
            for name, content in dependencies:
                (Path(directory) / name).write_text(content)
            path = Path(directory) / ('example.' + suffix)
            if suffix == 'js':
                (path.parent / 'tsconfig.json').write_text(
                    '{"compilerOptions":{"allowJs":true,"checkJs":true,"strict":true,"noEmit":true}}')
            path.write_text(source)
            result = subprocess.run([compiler, 'check', path], capture_output=True, text=True)
            output = result.stderr or result.stdout
            match = re.search(r':(\d+:\d+): TS(\d+):', output)
            actual = f'{match[2]}@{match[1]}' if match else None
            assert actual == expected and bool(result.returncode) == bool(expected), (
                source, expected, output)


if __name__ == '__main__':
    check(sys.argv[1])
