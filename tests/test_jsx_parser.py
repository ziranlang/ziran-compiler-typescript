"""Run with the SDK compiler path as the sole argument."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


FACTORY = """declare namespace draw {
  namespace JSX { interface Element { kind: string } }
}
declare function draw(): draw.JSX.Element;
"""
COMPONENT = """declare namespace UI {
  interface Widget { new(props: { count: number }): {} }
  var View: Widget;
}
"""
CASES = [
    (FACTORY + 'const tag: string = draw().kind;', None),
    (FACTORY + 'const tag: number = draw().kind;', 'TS2322'),
    (COMPONENT + '<UI.View count={3} />', None),
    (COMPONENT + '<UI.View count="x" />', 'TS2322'),
    (r'<div title="a\" />', None),
    ('<div title="one\ntwo" />', None),
    ('<div title={"one\\ntwo"} />', None),
    ('<div icon=<span /> body=<><div /><span /></> />', None),
    ('<div>&gt; {"}"} <span /><span /></div>', None),
    ('<div attr= />', 'TS1145'),
    ('<div attr={...x} />', 'TS1109'),
    ('<div attr={} />', 'TS17000'),
    ('<div><span></div>', 'TS17008'),
    ('<div></span>', 'TS17002'),
    ('<>text</span>', 'TS17015'),
    ('<>text', 'TS17014'),
    ('<div>></div>', 'TS1382'),
    ('<div>{42}}</div>', 'TS1381'),
    ('<div /> /* gap */ <span />', 'TS2657'),
    ('<div>{ </div>', 'TS1109'),
    ('<div attr={1, 2} />', 'TS2695'),
]


def check(compiler):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'example.tsx'
        for source, expected in CASES:
            path.write_text(source)
            result = subprocess.run([compiler, 'check', path.name], cwd=directory,
                                    env=dict(os.environ, ZIRAN_ROOT=str(compiler.parents[1])),
                                    text=True, capture_output=True, timeout=10)
            output = result.stderr + result.stdout
            codes = re.findall(r'\b(TS\d+):', output)
            if expected is None:
                assert result.returncode == 0, (source, output)
            else:
                assert result.returncode > 0 and codes[:1] == [expected], (source, output)


def check_factory_signatures(compiler):
    with tempfile.TemporaryDirectory() as directory:
        for suffix in ['.d.ts', '.d.mts', '.d.cts', '.ts']:
            path = Path(directory) / ('renderer' + suffix)
            path.write_text('export function createElement(tag: string): void;')
            result = subprocess.run([compiler, 'check', path.name], cwd=directory,
                                    env=dict(os.environ, ZIRAN_ROOT=str(compiler.parents[1])),
                                    text=True, capture_output=True, timeout=10)
            if suffix == '.ts':
                assert result.returncode > 0 and 'TS2391:' in result.stderr, result.stderr
            else:
                assert result.returncode == 0, result.stderr


if __name__ == '__main__':
    check_factory_signatures(Path(sys.argv[1]).resolve())
    check(Path(sys.argv[1]).resolve())
