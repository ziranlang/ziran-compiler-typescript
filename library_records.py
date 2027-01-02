"""SDK library probes and source dependencies for TypeScript."""
from pathlib import Path

PROBES = {
    'operands.ts': ('function sum(a: number[]) { let n = 0; for (const v of a) n += v; return n } '
                    'console.log("sum: " + sum([2,3,5])); console.log("count: " + ["a","b"].length);'),
    'console.ts': 'function plus(a: any,b: any){return a+b} console.log(plus("3",4), +"2.3e4", (plus("3",4) & 7), [1,2].join("-"));',
    'dispose.ts': ('function run(d: Disposable) { using r = d; } '
                   'async function task(d: AsyncDisposable) { await using r = d; }'),
    'math.ts': 'Math.random();',
    'iterator.ts': 'class Values extends Iterator<string> { next() { return {done:false as const, value:"a"}; } } new Values();',
    'proxy.ts': 'new Proxy({}, {});',
    'promise.ts': 'async function run() { await Promise.resolve(1); } run();',
    'methods.ts': 'String.prototype.slice.call(42, 0);',
    'locale.ts': '"a".localeCompare("b");',
    'number.ts': 'Number.prototype.toFixed.call(1, 2);',
    'typed.ts': 'Uint8Array.prototype.slice.call(new Uint8Array(2), 0);',
    'map.ts': 'new Map([["a",1],["b",2]]);',
    # Plain field access can omit object.c. Read constructor metadata to require it.
    'object.ts': ('class A { constructor(public value = 1) {} } class B extends A {} '
                  'console.log(new B().value); console.log(new B().constructor.name);'),
    'simple.ts': 'function show(a: any){console.log(a)} show({x: 1});',
}


JS = ('proxy', 'disposable', 'async-disposable', 'math', 'iterator', 'promise',
      'collection-source', 'string-methods', 'array-methods', 'typed-array-methods',
      'locale', 'number-methods', 'object', 'operands',
      'operators', 'json', 'console')

# The order of the imports determines which unit owns shared globals.
modules = Path(__file__).resolve().parents[4] / 'modules'
js = modules / 'javascript'
sources = {name: js / (name + '.c') for name in JS}
sources['console-no-json'] = js / 'console.c'
GROUPS = {'javascript': (PROBES, sources)}
GROUPS['regexp'] = (
    {'regexp.ts': 'new RegExp("a").test("abc");'},
    {name: js / (name + '.c') for name in ('regexp', 'regexp-pattern')})
# Application helpers share tentative C globals. Export main so the compiler
# does not isolate each package as it would for an importable library.
entry = 'export function main() {}'
mixed = (entry + 'export function sum(x:number[]){return x[0]+x[1]} '
         'export function add(a:any,b:any){return a+b}')
operators = {name: js / (name + '.c') for name in ('operands', 'operators')}
GROUPS['object-number'] = (
    {'class.ts': 'import * as obj from "ziran/javascript/object";' + PROBES['math.ts'] + PROBES['locale.ts']},
    {'object-' + name: js / (name + '.c') for name in ('string-number', 'math', 'locale')}, (js / 'object.c',))
GROUPS['object-first'] = (
    {'classes.ts': 'class A { constructor(public value = 1) {} } '
                   'export function sum(x:number[]){return x[0]+new A().value}'
                   'export function ctor(){return new A().constructor.name}' + entry},
    {'object-operands': js / 'operands.c'}, (js / 'object.c',))
# When object.c owns the shared math globals, these helpers call its static
# accessor as well as string-number's. Keep both console layouts distinct.
GROUPS['object-console'] = (
    {'pattern.js': 'const p = /a/; const key = "exec"; console.log(p[key]("a")[0]);',
     'object-json.ts': 'class A {} console.log(new A().constructor.name);' + PROBES['console.ts']},
    {'object-json': js / 'json.c', 'object-operators': js / 'operators.c',
     'object-console': js / 'console.c', 'object-console-no-json': js / 'console.c',
     'object-regexp': js / 'regexp.c', 'object-regexp-pattern': js / 'regexp-pattern.c'},
    (js / 'object.c', js / 'string-number.c'))
GROUPS['number-object'] = (
    {'number-object.js': 'Math.random(); class A {} console.log(new A().constructor.name);'},
    {'number-object': js / 'object.c'}, (js / 'string-number.c', js / 'math.c'))
GROUPS['operands-first'] = (
    {'mixed.ts': mixed},
    {'operands-string-number': js / 'string-number.c',
     'operands-operators': js / 'operators.c'}, (js / 'operands.c',))
GROUPS['intl'] = (
    {'intl.ts': 'new Intl.NumberFormat().format(1);' + mixed},
    {'intl': js / 'intl.c', 'temporal-state': js / 'temporal-state.c',
     'number-operands': js / 'operands.c'}, (js / 'operators.c',))
GROUPS['schedule'] = (
    {'schedule.ts': 'import * as timers from "ziran/process/schedule";'},
    {'process-schedule': modules / 'process/schedule.c'})
for package, entry, units in [('text', 'utf8', ('utf8', 'text')),
                              ('bytes', 'hex', ('bytes',))]:
    paths = {name: modules / package / (name + '.c') for name in units}
    paths.update(operators)
    GROUPS[package] = (
        {package + '.ts': f'import * as lib from "ziran/{package}/{entry}";' + mixed},
        {package + '-' + name: path for name, path in paths.items()},
        (modules / package / 'zx-package.json',) +
        ((modules / 'bytes/hex.ts',) if package == 'bytes' else ()))

# Only primary package records are defaults. Additional layouts depend on
# earlier imports and the console variant depends on whether JSON is linked.
DEFAULT_PREFIXES = {
    'javascript': ('javascript', ''), 'regexp': ('javascript', ''), 'intl': ('javascript', ''),
    'schedule': ('process', 'process-'), 'text': ('text', 'text-'), 'bytes': ('bytes', 'bytes-'),
}
