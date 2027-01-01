#!/usr/bin/env python3
"""Compare validated saved TypeScript and JavaScript images with recorded output and the SDK driver."""

import json
from pathlib import Path
import re
import subprocess
import tempfile

PACKAGE = Path(__file__).resolve().parent.parent
TOOLS = PACKAGE.parents[1] / "tools/frontend_package.py"


def recorded_output(package, output):
    return (package / "tests/main.expected").read_text()


def recorded_module_output(package, output):
    return (package / "tests/main.mjs.expected").read_text()


# TypeScript and JavaScript are checked separately: typed and untyped sources
# take different checking and lowering paths through the same package.
FIXTURES = (("typescript-frontend", "tests/main.ts", recorded_output),
            ("javascript-frontend", "tests/main.mjs", recorded_module_output),
            ("typescript-decimals", "tests/decimals.ts",
             lambda package, output: (package / "tests/decimals.expected").read_text()),
            ("typescript-escapes", "tests/escapes.ts",
             lambda package, output: (package / "tests/escapes.expected").read_text()),
            ("typescript-default-properties", "tests/default-properties.ts",
             lambda package, output: (package / "tests/default-properties.expected").read_text()),
            ("typescript-jsx-lookahead", "tests/lookahead.tsx",
             lambda package, output: (package / "tests/lookahead.expected").read_text()))


def tools():
    module = {"__name__": "frontend_package", "__file__": str(TOOLS)}
    exec(compile(TOOLS.read_bytes(), str(TOOLS), "exec"), module)
    return module


def verify(compiler, runner, validator, package, output, env):
    results = tools()["verify_fixtures"](package, FIXTURES, compiler, runner, validator,
                                        output, env)
    verify_diagnostics(compiler, package, output, env, results)
    verify_check_js(compiler, output, env, results)
    verify_extensions(compiler, runner, output, env, results)
    verify_attributes(compiler, output, env, results)
    verify_type_imports(compiler, runner, output, env, results)
    return results


# Compare every code and location, including the cases with no diagnostics.
# The oracle is TypeScript 7.0.2 with this same project configuration.
JS_CHECKS = (
    ("var app = app || {};", {}, ["7022@1:5"]),
    ("var app = app ?? {};", {}, ["7022@1:5"]),
    ("var a = 1, b = b;", {}, ["7022@1:12"]),
    ("var app = app || {};", {"noImplicitAny": False}, []),
    ("/** @type {any} */ var app = app || {};", {}, []),
    ("var app = {}; var app = app || {};", {}, []),
    ("var app = function () { return app; };", {}, []),
    ("class C {\n/** @returns {false} */ test() { return false; } }", {}, []),
    ("console.log(1);", {"lib": ["ESNext", "DOM"]}, []),
    ("console.log(1);", {}, ["2584@1:1"]),
    ("document.write(\"x\");", {}, ["2584@1:1"]),
    ("const console={log(){}}; console.log();", {}, []),
    ("function f(){const console={log(){}};console.log();}", {}, []),
    ("// @ts-nocheck\nconsole.log(1);", {}, []),
    ("class A {\n/** @returns {Missing} */ f(){ throw 1; } }", {}, ["2304@2:15"]),
    ("/** @template T */ class A {\n/** @returns {T} */ f(){ throw 1; } }", {}, []),
    ("/** @typedef {{a:string|number,b:string[]|boolean}} Foo */\n/** @template {Foo} T */\nclass A {}\n/** @extends {A<{a:string,b:string[]}>} */\nclass B extends A {}", {}, []),
    ("/** @typedef {{a:string|number,b:string[]|boolean}} Foo */\n/** @template {Foo} T */\nclass A {}\n/** @extends {A<{a:string,b:string}>} */\nclass B extends A {}", {}, ["2344@4:17"]),
    ("/** @typedef {{a:string|number,b:string[]|boolean}} Foo */\n/** @template {Foo} T */\nclass A {}\n/** @extends {A<{a:boolean,b:boolean}>} */\nclass B extends A {}", {}, ["2344@4:17"]),
    ("/** @typedef {{a:string|number,b:string[]|boolean}} Foo */\n/** @template {Foo} T */\nclass A {}\n/** @extends {A<{a:number,b:boolean}>} */\nclass B extends A {}", {}, []),
    ("/** @typedef {{a:string|number,b:string[]|boolean}} Foo */\n/** @template {Foo} T */\nclass A {}\n/** @extends {A<{a:string}>} */\nclass B extends A {}", {}, ["2741@4:17"]),
    ("/** @template {string} T */\nclass A {}\n/** @augments {A<number>} */\nclass B extends A {}", {}, ["2344@3:18"]),
    ("/** @template {string} T */\nclass A {}\n/** @augments {A<string>} */\nclass B extends A {}", {}, []),
    ("class A { foo() {} }\nclass B extends A { /** @override */ bar() {} }", {}, []),
    ("class A { /** @override */ foo() {} }", {}, []),
    ("class A { foo() {} }\nclass B extends A { /** @override */ foo() {} }", {}, []),
    ("class A { foo() { return 1; } }\n/** @implements A */\nclass B { foo() { return ''; } }", {}, ["2416@3:11"]),
    ("class A { foo() { return 1; } }\n/** @implements {A} */\nclass B {}", {}, ["2720@3:7"]),
    ("class A { constructor(){ this.x=1; } }\n/** @implements A */\nclass B { x=2; }", {}, []),
    ("class A { constructor(){ this.x=1; } }\n/** @implements A */\nclass B {}", {}, ["2720@3:7"]),
    ("/** @implements {Unknown} */ class X {}", {}, ["2304@1:18"]),
    ("class A { /** @return {number} */ foo(){ throw new Error(); } }\n/** @implements A */\nclass B { /** @return {string} */ foo(){ return ''; } }", {}, []),
    ("class A { x=1; }\n/** @implements A */\nclass B { x='no'; }", {}, ["2416@3:11"]),
    ("class A { x=1; }\n/** @implements A */\nclass B { constructor(){this.x=1;} }", {}, []),
    ("class A { static foo() {} }\nclass B extends A { /** @override */ foo() {} }", {}, []),
    ("class A { foo() {} }\nclass B extends A {}\nclass C extends B { /** @override */ foo() {} }", {}, []),
    ("/** @callback F\n * @returns {number} */\n/** @type {F} */\nfunction f() {}", {}, ["2355@3:12"]),
    ("/** @callback F\n * @returns {Promise<number>} */\n/** @type {F} */\nfunction f() {}", {}, ["2355@3:12"]),
    ("/** @callback F\n * @returns {void} */\n/** @type {F} */\nfunction f() {}", {}, []),
    ("class A { foo() {} }\nclass B extends A {\n /** @override */ bar() {} }", {}, ["4122@3:19"]),
    ("class A {\n /** @override */ foo() {} }", {}, ["4121@2:19"]),
    ("class A { foo() {} }\nclass B extends A {\n /** @override */ foo() {} }", {}, []),
    ("class A {\n /** @return {number} */ foo(){ throw new Error(); } }\n/** @implements A */\nclass B {\n /** @return {string} */ foo(){ return ''; } }", {}, ["2416@5:26"]),
    ("class A { static foo() {} }\nclass B extends A {\n /** @override */ foo() {} }", {}, ["4122@3:19"]),
    ("class A { foo() {} }\nclass B extends A {}\nclass C extends B {\n /** @override */ foo() {} }", {}, []),
    ("class A { x=1; }\nclass B extends A {\n/** @override */ xy=1; }", {}, ["4122@3:18"]),
    ("class A { x=1; }\nclass B extends A {\n/** @override */ y=1; }", {}, ["4122@3:18"]),
    ("class A { x=1; }\n/** @implements A */\nclass B extends A {}", {}, []),
    ("/** @callback F\n * @returns {number} */\n/** @type {F} */\nfunction f() { throw new Error(); }", {}, []),
    ("/** @template {string} T @typedef {{k:T}} Box */\n/** @type {Box<number>} */ let x;", {}, ["2344@2:16"]),
    ("/** @template {string} T @typedef {{k:T}} Box */\n/** @type {Box<string>} */ let x;", {}, []),
    ("/** @template {string} T @typedef {{k:T}} Box */\n/** @type {Box<'ok'>} */ let x;", {}, []),
    ("/** @template {string} T @typedef {{k:T}} Box */\n/** @type {Box<false>} */ let x;", {}, ["2344@2:16"]),
    ("/** @template {string} T @typedef {{k:T}} Box */\n/** @type {Box<any>} */ let x;", {}, []),
    ("/** @template {number} T,U @typedef {{k:T, v:U}} Box */\n/** @type {Box<number, string>} */ let x;", {}, []),
    ("let obj={a:1}; obj.a=0;", {}, []),
    ("let n=1; n ??= 2;", {}, []),
    ("let n=1; n=missing=0;", {}, ["2304@1:12"]),
    ("function f(){let n; n=1;}", {}, []),
    ("function C(){} C.prototype.test = function(){};", {}, []),
    ("a=b=function(){};", {}, ["2304@1:1", "2304@1:3"]),
    ("let b; const a=b=1;", {}, []),
    ("const a=b=()=>0;", {}, ["2304@1:9"]),
    ("Element.prototype.remove ??= function() {};", {}, ["2304@1:1"]),
    ("module.exports = {};", {}, []),
    ("exports.a = 1;", {}, []),
    ("foo=1;", {}, ["2304@1:1"]),
    ("foo.bar=1;", {}, ["2304@1:1"]),
    ("// @ts-nocheck\nx=y=0;", {}, []),
    ("/** @import x = require('types') */", {}, ["1005@1:15", "1141@1:15"]),
    ("/** @import * as f from './lib' with */", {}, ["1464@1:33", "2857@1:33", "1005@1:38"]),
    ("/** @import { A } from './lib' with { type: 'json' } */\n/** @type {A} */ let a;", {}, ["2857@1:32"]),
    ("/** @import * as f from './lib' with { type: 'json' } */", {}, ["2857@1:33"]),
    ("/** @import { A } from './lib' with { 'resolution-mode': 'import' } */", {}, []),
    ("/** @import { A } from './lib' with { type: 'json' } */\n/** @import * as f from './lib' with { type: 'json' } */", {}, ["2857@1:32", "2857@2:33"]),
    ("/** @import { None } from './lib' */\n/** @type {None} */ let x;", {}, ["2614@1:15"]),
    ("/** @import { A } from './absent' */\n/** @type {A} */ let x;", {}, ["2307@1:24"]),
    ("/** @import { A } from './lib' */\n/** @type {A} */ let x;", {}, []),
    ("/** @import { A as B } from './lib' */\n/** @type {B} */ let x;", {}, []),
    ("/** @import { A as B } from './lib' */\n/** @type {A} */ let x;", {}, ["2304@2:12"]),
    ("/** @import * as ns from './lib' */\n/** @type {ns.A} */ let x;", {}, []),
    ("/** @import\n * * as ns\n * from './lib' */\n/** @type {ns.A} */ let x;", {}, []),
    ("/** @import {\n * A,\n * } from './lib' */\n/** @type {A} */ let x;", {}, []),
    ("/** @import { A } from './lib' */\n/** @type {Missing} */ let x;", {}, ["2304@2:12"]),
    ("/** @callback NS.Fn\n * @returns {string} */\n/** @type {NS.Fn} */ let f;", {}, []),
    ("/** @callback NS.Fn */\n/** @type {NS.Bad} */ let f;", {}, ["2694@2:15"]),
    ("/** @typedef {number} NS.Count */\n/** @type {NS.Count} */ const count='hi';", {}, ["2322@2:31"]),
    ("class C {\n/** @typedef {string} X */ ;\n/** @type {X} */ x=''; }", {}, []),
    ("class C {\n/** @callback Fn */ constructor(){} }\n/** @type {Fn} */ let fn;", {}, []),
    ("/** @template const T @param {T} x @return {T} */ function f(x) {return x;}", {}, []),
    ("/** @template const T @param {Y} x */ function f(x) {}", {}, ["2304@1:31"]),
    ("/** @param {Number|BigInt} x */ function f(x){}", {}, []),
    ("/** @returns {string} */ function f(){return /** @type {*} */(null);}", {}, []),
    ("/** @returns {string} */ function f(){return (null);}", {}, ["2322@1:39"]),
    ("// @ts-ignore\n/** @param {number} x */\nfunction f(x,y){}", {}, ["7006@3:14"]),
    ("// @ts-ignore\nfunction f(x){}", {}, []),
    ("// @ts-ignore\n// note\nfunction f(x){}", {}, []),
    ("// @ts-ignore\n/* note */\nfunction f(x){}", {}, ["7006@3:12"]),
    ("// @ts-ignore\n/** @type {Missing} */ let x;", {}, []),
    ("// @ts-ignore\n/** @type {Missing} */\nlet x;", {}, []),
    ("class A {}\n/** @augments A */\nclass B extends err() {}", {}, ["2304@3:17"]),
    ("class A {}\n/** @augments {A} */\nclass B extends missing {}", {}, ["8023@2:16", "2304@3:17"]),
    ("/** @extends {Missing} */ class A extends Missing {}", {}, ["2304@1:43"]),
    ("class A {}\n/** @augments */\nclass B extends A {}", {}, ["8023@2:14", "1003@2:14"]),
    ("class A {}\n/** @augments A */\nclass B extends A {}", {}, []),
    ("class A {}\n/** @extends {A} */\nclass B {}", {}, []),
    ("class A {}\n/** @extends {Mismatch} */\nclass B extends A {}", {}, ["8023@2:15"]),
    ("class A {}\n/** @extends {A} @augments B */\nclass B extends A {}", {}, ["8023@2:28"]),
    ("class A {}\n/** @augments B */\nclass C extends A {}", {}, ["8023@2:15"]),
    ("/** @extends {A} */ class A extends make() {}\nfunction make(){return class {}}", {}, []),
    ("/** @type {Missing<string>} */ let value;", {}, ["2304@1:12"]),
    ("/** @type {Missing<number> | null} */ let value;", {}, ["2304@1:12"]),
    ("/** @type {Map<number>} */ let value;", {}, ["2314@1:12"]),
    ("/** @type {Array<number, string>} */ let value;", {}, ["2314@1:12"]),
    ("/** @type {Record<string, number>} */ let value;", {}, []),
    ("/** @type {Partial<Record<string, number>>} */ let value;", {}, []),
    ("/** @template T @param {T} x */ function f(x) {\n/** @type {T} */ let y = x;\n}", {}, []),
    ("/** @template T */ class C {\n/** @param {T} x */ f(x){} }", {}, []),
    ("function f() { class Local{}\n/** @type {Local} */ let x;\n}", {}, []),
    ("/** @type {exports} */ let x;", {}, ["2304@1:12"]),
    ("/** @type {Missing} */ function f(){}", {}, ["2304@1:12", "8030@1:12"]),
    ("/** @type {Unknown<string, Bad>} */ let x;", {}, ["2304@1:12", "2304@1:28"]),
    ("/** @type {Promise<Missing>} */ let x;", {}, ["2304@1:20"]),
    ("/** @type {unknown} */ let x;", {}, []),
    ("/** @type {string} */ const x='';", {}, []),
    ("/** @type {array<string>} */ let x;", {}, ["2552@1:12"]),
    ("/** @typedef {Array<bad>} Foo */", {}, ["2304@1:21"]),
    ("/** @typedef {T} Foo */\n/** @template T @param {T} a */ function f(a){}", {}, ["2304@1:15"]),
    ("/** @template T @typedef {T} Foo */\n/** @type {Foo<number>} */ const a=1;", {}, []),
    ("/** @type {X} */ const x=1;\n/** @typedef {number} X */", {}, []),
    ("/** @param {Image} img */ function f(img){}", {}, ["2304@1:13"]),
    ("class Image {}\n/** @param {Image} img */ function f(img){}", {}, []),
    ("/** @type {Box} */ let box;\nclass Box {}", {}, []),
    ("/** @type {missing} */ let value;", {}, ["2304@1:12"]),
    ("const shape={};\n/** @type {shape} */ let value;", {}, ["2749@2:12"]),
    ("/** @type {Array} */ let items;", {}, ["2314@1:12"]),
    ("/** @param {Promise=} x */ function f(x){}", {}, ["2314@1:13"]),
    ("/** @type {Promise<number>} */ let value;", {}, []),
    ("/** @param {Array<string>} xs */ function f(xs){}", {}, []),
    ("/** @type {number[]} */ let value;", {}, []),
    ("/** @type {array} */ let value;", {}, ["2552@1:12"]),
    ("/** @type {promise} */ let value;", {}, ["2552@1:12"]),
    ("/** @type {Missing.Member} */ let value;", {}, ["2503@1:12"]),
    ("/** @type {Space.Item} */ let value;\nconst Space={};", {}, ["2503@1:12"]),
    ("/** @typedef {(t: T) => T} Fn */", {}, ["2304@1:19", "2304@1:25"]),
    ("/** @callback Fn\n * @param {T} x */", {}, ["2304@2:12"]),
    ("/** @template T @callback Fn\n * @param {T} x */", {}, []),
    ("function f(){\n/** @typedef {number} T */\n}\n/** @type {T} */ let value;", {}, ["2304@4:12"]),
    ("/** @returns {T} */ function f(){}", {}, ["2304@1:15"]),
    ("/** @template T @param {T} x @returns {T} */ function f(x){return x;}", {}, []),
    ("/** @type {MyClass} */ function MyClass(){}", {}, ["2749@1:12", "8030@1:12"]),
    ("/** @param {Map} m */ function f(m){}", {}, ["2314@1:13"]),
    ("/** @type {Map<string, number>} */ let x;", {}, []),
    ("/** @type {Date} */ let x;", {}, []),
    ("/** @type {RegExp} */ let x;", {}, []),
    ("/** @type {Object} */ let x;", {}, []),
    ("/** @type {string|Missing} */ let x;", {}, ["2304@1:19"]),
    ("class C {\n/** @param {string=} value */ set x(value){} }", {}, ["1051@2:5"]),
    ("class C {\n/** @param {string} [value] */ set x(value){} }", {}, ["1051@2:5"]),
    ("class C {\n/** @param {string | undefined} value */ set x(value){} }", {}, []),
    ("class C {\n/** @param {?string} value */ set x(value){} }", {}, []),
    ("class C {\n/** @param {string=} v */ set(v){} }", {}, []),
    ("class C {\n/** @param {number=} v */ setX(v){} }", {}, []),
    ("/** @typedef {number} X */\n/** @type {X} */ const a=1;", {}, []),
    ("function f(){\n/** @typedef {number} X */\n/** @type {X} */ const a=\"x\";\n}", {}, ["2322@3:24"]),
    ("/** @typedef {number} X */\nfunction f(){\n/** @typedef {string} X */\n/** @type {X} */ const a=\"x\";\n}\n/** @type {X} */ const b=1;", {}, []),
    ("class A {\n/** @typedef {number} X */\n/** @param {X} x */ f(x){} }", {}, []),
    ("/** @typedef {string} X */\n/** @type {X} */ const a=1;", {}, ["2322@2:24"]),
    ("class C {\n/** @param {number=} a */ set f(a){} }", {}, ["1051@2:5"]),
    ("/** @typedef {{\n foo:\n *,\n bar:\n *\n }} T */", {}, ["1110@3:3", "1110@6:2"]),
    ("/** @typedef {{\n * foo:\n * *,\n * bar:\n * *\n * }} T */", {}, []),
    ("/** @typedef {{foo: ,bar: }} X */", {}, ["1110@1:21", "1110@1:27"]),
    ("/** @typedef {{foo: \n *}} X */", {}, ["1110@2:3"]),
    ("/** @typedef {{foo: \n * number}} X */", {}, []),
    ("/** @typedef {string} T @param {T} x */ function f(x){}\nf(2);", {}, ["2345@2:3"]),
    ("/** @typedef {number} T @param {T} x */ function f(x){}\nf(2);", {}, []),
    ("/** @typedef A @property {string} name */\n/** @type {A} */ const a={name:1};", {}, ["2322@2:27"]),
    ("/** @typedef A @property {string} name */\n/** @type {A} */ const a={};", {}, ["2741@2:24"]),
    ("/** @typedef A @type {string} */\n/** @type {A} */ const a=1;", {}, ["2322@2:24"]),
    ("/** @typedef {{foo: string, bar: number}} T */\n/** @type {T} */ const t={foo:\"\",bar:1};", {}, []),
    ("/** @typedef {string} X */", {}, []),
    ("/** @typedef {string} */", {}, ["1003@1:21", "1003@1:22"]),
    ("/** @typedef A @property {string} #id */", {}, ["1003@1:35"]),
    ("/** @typedef A @type {string} @type {number} */", {}, ["8033@1:45"]),
    ("/** @typedef {Object} A @type {string} */", {}, []),
    ("/** @typedef {object} A @template T @property {string} a */", {}, ["8039@1:26"]),
    ("/** @typedef Name @template T */", {}, ["8039@1:20"]),
    ("/** @callback X @template T */", {}, ["8039@1:18"]),
    ("/** @typedef {function(string): number} A */", {}, ["1003@1:22", "1005@1:23"]),
    ("/** @typedef {{a: string}} T */", {}, []),
    ("/** @typedef {number} N @typedef {string} S */", {}, []),
    ("/** @template {string} */", {}, ["1069@1:23"]),
    ("/** @typedef {string} ~X */", {}, ["1003@1:22", "1003@1:23"]),
    ("/** @typedef {string} X.Y */", {}, []),
    ("/** @typedef {string} X~Y */", {}, []),
    ("/** @typedef {string} X#Y */", {}, []),
    ("/** @typedef {string} X @property {number} a */", {}, []),
    ("/** @typedef {Object} X @property {number} [a] */", {}, []),
    ("/** @typedef A @type {object} @property {string} foo */", {}, []),
    ("/** @typedef {string} @type {number} */", {}, ["1003@1:22", "1003@1:23"]),
    ("/** @typedef {Object} A @property {string} #x */", {}, ["1003@1:44"]),
    ("/** @typedef {Object} A @property {string} */", {}, ["1003@1:43"]),
    ("/** @typedef {function():void} F */", {}, ["1003@1:22", "1005@1:23"]),
    ("/** @callback X @param {string} p @returns {void} */", {}, []),
    ("/** @typedef {Object} X @property {function(number):string} f */", {}, ["1005@1:44"]),
    ("/** @typedef {Object} X @property {string} [x] @property {boolean} [y] */", {}, []),
    ("/** @template {T} */ class A {}", {}, ["1069@1:18"]),
    ("/** @implements */ class A {}", {}, ["1003@1:16"]),
    ("/** @template {number} */ function f(){}", {}, ["1069@1:23"]),
    ("/** @template {number} T */ function f(){}", {}, []),
    ("/** @typedef {number} */\nvar exports={};", {}, ["1003@1:21", "1003@1:22"]),
    ("/** @typedef {object} X */\n/** @type {X} */ var x={};", {}, []),
    ("/** @typedef {{\n a: *,\n b:*\n}} A */", {}, []),
    ("/** @typedef {{\n * a: *,\n * b:*\n * }} A */", {}, []),
    ("/** @typedef {function(number):string}\n * Name\n */", {}, ["1003@1:22", "1005@1:23"]),
    ("/** @typedef {object} X @property {string} foo */\n/** @type {X} */ const x={foo:\"ok\"};", {}, []),
    ("function f({a}){}", {}, ["7031@1:13"]),
    ("function f({a:b}){}", {}, ["7031@1:15"]),
    ("function f([a,b]){}", {}, ["7031@1:13", "7031@1:15"]),
    ("function f({a=\"\"}){}", {}, []),
    ("function f({a=[]}={}){}", {}, ["7031@1:13"]),
    ("function f({a=[]}){}", {}, ["7031@1:13"]),
    ("function f({a={}}){}", {}, []),
    ("function f({x:{a=[]}={}}={}){}", {}, ["7031@1:16"]),
    ("function f([a=[]]=[]){}", {}, ["7031@1:13"]),
    ("function f({a}= {a:1}){}", {}, []),
    ("function f({a,...b}){}", {}, ["7031@1:13"]),
    ("function f([...a]){}", {}, []),
    ("function f({a=null}){}", {}, []),
    ("function f({a=undefined}){}", {}, []),
    ("function f({a:b=[]}={}){}", {}, ["7031@1:15"]),
    ("/** @param {{a:string}} [options] */ function f({a}){}", {}, ["2463@1:49"]),
    ("/** @param {{a:string}} [options] */ function f({a=\"\"}){}", {}, ["2463@1:49"]),
    ("/** @param {{a:string}} [options] */ function f({a}={a:\"\"}){}", {}, []),
    ("/** @param {{a:string}} options */ function f({a}){}", {}, []),
    ("/** @param {string[]=} options */ function f([a]){}", {}, ["2463@1:46", "2488@1:46"]),
    ("/** @param {string[]} options */ function f([a]){}", {}, []),
    ("/** @param {number} [a] */ function f(a,b){}", {}, ["1016@1:41", "7006@1:41"]),
    ("/** @param {number} a @param {string} [b] */ function f(b,a){}", {}, ["1016@1:59"]),
    ("/** @param {number} [a] @param {string} b @param {number} c */ function f(a,b,c){}", {}, ["1016@1:77"]),
    ("/** @param {number} [a] @param {string} b */ function f(a=1,b){}", {}, ["1016@1:61"]),
    ("/** @param {number} [a] @param {string} b */ function f(a,...b){}", {}, ["2370@1:59"]),
    ("/** @param {number} [a] @param {string} b */ function f(a,b=\"x\"){}", {}, []),
    ("/** @param {number} `a` @param `b` {string} */ function f(a,b){}", {}, []),
    ("/** @param {number=} `a` @param `b` {string} */ function f(a,b){}", {}, ["1016@1:62"]),
    ("/** @param {...*=} args */ function f(...args){}", {}, ["1047@1:5", "2370@1:39"]),
    ("/** @param {number=} args */ function f(...args){}", {}, ["1047@1:5", "2370@1:41"]),
    ("/** @param {number} [args] */ function f(...args){}", {}, ["1047@1:5", "2370@1:42"]),
    ("/** @returns {function():string} */ function f(){return ()=>\"\";}", {}, ["1005@1:23"]),
    ("/** @this {Object} */ function f(){}", {}, []),
    ("/** @this */\nexport function f(){}", {}, ["1110@1:10"]),
    ("/** @param {number? | string} x */ function f(x){}", {}, ["1005@1:19"]),
    ("/** @param {number?=} x */ function f(x){}", {}, []),
    ("/** @param {string} a @param {string} z */ function f(a){}", {}, ["8024@1:39"]),
    ("/** @param {string} [a] @param {string} b */ const f=(a,b)=>{};", {}, ["1016@1:57"]),
    ("/** @param {function(string):number} x */ function f(x){}\nf();", {}, ["1005@1:21", "2554@2:1"]),
    ("/** @param {string} x */ function f(x){}\nf();", {}, ["2554@2:1"]),
    ("/** @param {string} [x] */ function f(x){}\nf();", {}, []),
    ("/** @param {function(string):number} x */ function f(x){}", {}, ["1005@1:21"]),
    ("/** @param {!function():string} x */ function f(x){}", {}, ["1005@1:22"]),
    ("/** @param {(x:string)=>number} x */ function f(x){}", {}, []),
    ("/** @param {number?[]} x */ function f(x){}", {}, ["1005@1:19"]),
    ("/** @param {number![]} x */ function f(x){}", {}, []),
    ("/** @param {number?!} x */ function f(x){}", {}, ["1005@1:19"]),
    ("/** @param {?} x */ function f(x){}", {}, ["1110@1:14"]),
    ("/** @param {...number?} x */ function f(x){}", {}, []),
    ("/** @param {number extends number ? 1 : 0} x */ function f(x){}", {}, []),
    ("/** @param {number} [a] @param {string} b */ function f(a,b){}", {}, ["1016@1:59"]),
    ("/** @param {number=} a @param {string} b */ function f(a,b){}", {}, ["1016@1:58"]),
    ("/** @param {number=} a @param {...string} b */ function f(a,...b){}", {}, []),
    ("/** @param {string} other */ function f(x){}", {}, ["8024@1:21", "7006@1:41"]),
    ("/** @param {string} other */ function f(){}", {}, ["8024@1:21"]),
    ("/** @this */ function f(){}", {}, ["1110@1:10"]),
    ("/** @param {number} `x` */ function f(x){}", {}, []),
    ("/** @param {number} [a] @param {string} [b] */ function f(a,b){}", {}, []),
    ("/** @param {...number} args */ function f(...args){}", {}, []),
    ("/** @param {...number=} args */ function f(...args){}", {}, ["1047@1:5", "2370@1:44"]),
    ("/** @param {number} a @param {string} b */ function f(a=1,b){}", {}, []),
    ("class C {\n/** @param {function():string} fn */ m(fn){} }", {}, ["1005@2:21"]),
    ("/** @type {Function} */ function f(a){}", {}, ["8030@1:12", "7006@1:36"]),
    ("/** @type {function} */ function f(a){}", {}, ["8030@1:12", "7006@1:36"]),
    ("/** @type {?} */ function f(a){}", {}, ["8030@1:12", "1110@1:13", "7006@1:29"]),
    ("const a={} || 1, b=null && 2, c=false || 3, d=true && 4;", {}, ["2872@1:9", "2873@1:20"]),
    ("const a = \"\" && 1;", {}, ["2873@1:11"]),
    ("const a = (2 || 1);", {}, ["2872@1:12"]),
    ("const a = (2) || 1;", {}, ["2872@1:11"]),
    ("/** @type {Function} */ const f=x=>x;", {}, ["7006@1:33"]),
    ("/** @type {function} */ const f=x=>x;", {}, ["7006@1:33"]),
    ("const o={\n/** @type {(x: number)=>number} */ f(a){return a;} };", {}, []),
    ("const o={\n/** @type {function(number):number} */ f:a=>a };", {}, ["1005@2:20", "7006@2:42"]),
    ("const a=0.0 || 1, b=0x1 && 1, c=2 && 1;", {}, ["2872@1:33"]),
    ("/** @type {?number} */ const x=null;", {}, []),
    ("/** @type {?} */ let x = 1;", {}, ["1110@1:13"]),
    ("/** @type {*} */ let x = 1;", {}, []),
    ("/** @type {function(number): number} */ const f = x=>x;", {}, ["1005@1:20", "7006@1:51"]),
    ("const o={\n/** @type {function(number):number} */ f(a){return a;} };", {}, ["8030@2:12", "1005@2:20", "7006@2:42"]),
    ("/** @returns {number} */ function f(){return 5 || 1;}", {}, ["2872@1:46"]),
    ("/** @returns {number} */ function f(){return 1 || 2;}", {}, []),
    ("/** @returns {number} */ function f(){return 0 || 2;}", {}, []),
    ("/** @returns {string} */ function f(){return \"x\" || \"\";}", {}, ["2872@1:46"]),
    ("/** @returns {string} */ function f(){return \"\" || \"x\";}", {}, ["2873@1:46"]),
    ("/** @param {number} a */ function f(a){{let a=\"\"; a=\"ok\";}}", {}, []),
    ("/** @param {number} a */ function f(a=1){}\nf(); f(undefined); f(null);", {}, ["2345@2:22"]),
    ("/** @param {number} a @param {string=} b */ function f(a,b){}\nf(1); f(1,2); f(1,\"ok\"); f();", {}, ["2345@2:11", "2554@2:26"]),
    ("/** @param {number=} x */ function f(x){x=null; x=undefined;}\nf(); f(1); f(null); f(undefined); f(\"no\");", {}, ["2322@1:41", "2345@2:14", "2345@2:37"]),
    ("/** @param {number} x */ function f(x){x=null; x=undefined;}\nf(); f(1); f(null); f(undefined); f(\"no\");", {}, ["2322@1:40", "2322@1:48", "2554@2:1", "2345@2:14", "2345@2:23", "2345@2:37"]),
    ("/** @param {?number=} x */ function f(x){x=null; x=undefined;}\nf(); f(1); f(null); f(undefined); f(\"no\");", {}, ["2345@2:37"]),
    ("/** @param {number|null=} x */ function f(x){x=null; x=undefined;}\nf(); f(1); f(null); f(undefined); f(\"no\");", {}, ["2345@2:37"]),
    ("/** @param {number|undefined} x */ function f(x){x=null; x=undefined;}\nf(); f(1); f(null); f(undefined); f(\"no\");", {}, ["2322@1:50", "2554@2:1", "2345@2:14", "2345@2:37"]),
    ("/** @param {number|undefined=} x */ function f(x){x=null; x=undefined;}\nf(); f(1); f(null); f(undefined); f(\"no\");", {}, ["2322@1:51", "2345@2:14", "2345@2:37"]),
    ("/** @param {???!?number?=} x */ function f(x){x=null; x=undefined;}\nf(); f(1); f(null); f(undefined); f(\"no\");", {}, ["2345@2:37"]),
    ("/** @param {number=} a */ function f(a){a=null;}\nf(null);", {}, ["2322@1:41", "2345@2:3"]),
    ("/** @param {number=} a */ function f(a){a=null;}\nf(null);", {"strict": False, "strictNullChecks": True}, ["2322@1:41", "2345@2:3"]),
    ("/** @param {number=} a */ function f(a){a=null;}\nf(null);", {"strictNullChecks": False}, []),
    ("/** @param {number} [a] */ function f(a){a=undefined;}\nf(); f(undefined); f(1);", {}, []),
    ("/** @param {number=} a */ function f(a){}\nf(\"wrong\");", {}, ["2345@2:3"]),
    ("/** @type {number} */ const x = null;", {}, ["2322@1:29"]),
    ("/** @template out T @typedef {{x:T}} Box */\n/** @type {Box<string>} */ let a={x:\"s\"};\n/** @type {Box<unknown>} */ let b={x:1};\na=b; b=a;", {}, ["2322@4:1"]),
    ("/** @template in T @typedef {{f:(x:T)=>void}} Box */\n/** @type {Box<string>} */ let a={f:x=>x};\n/** @type {Box<unknown>} */ let b={f:x=>x};\na=b; b=a;", {}, ["2322@4:6"]),
    ("/** @template in out T @typedef {{f:(x:T)=>T}} Box */\n/** @type {Box<string>} */ let a={f:x=>x};\n/** @type {Box<unknown>} */ let b={f:x=>x};\na=b; b=a;", {}, ["2322@4:1", "2322@4:6"]),
    ("/** @template [T=string] @typedef {[T]} A */\n/** @type {A} */ const x=[1];", {}, ["2322@2:27"]),
    ("/** @template [T=string] @typedef {[T]} A */\n/** @type {A<number>} */ const x=[1];", {}, []),
    ("/** @template [T=string] @typedef {[T]} A */\n/** @type {A} */ const x=[\"ok\"];", {}, []),
    ("/** @template [T=string] @typedef {[T]} A */\n/** @type {A<number>} */ const x=[\"ok\"];", {}, ["2322@2:35"]),
    ("/** @template T @template [U=T] @typedef {[T,U]} Pair */\n/** @type {Pair<number>} */ const p=[1,2];", {}, []),
    ("/** @template T @template [U=T] @typedef {[T,U]} Pair */\n/** @type {Pair<number>} */ const p=[1,\"x\"];", {}, ["2322@2:40"]),
    ("/** @template T @template {keyof T} K @typedef {T[K]} Get */\nconst x={a:1,b:\"hello\"};\n/** @type {Get<typeof x,\"a\">} */ const y=1;", {}, []),
    ("/** @template T @template {keyof T} K @typedef {T[K]} Get */\nconst x={a:1,b:\"hello\"};\n/** @type {Get<typeof x,\"a\">} */ const y=\"x\";", {}, ["2322@3:40"]),
    ("/** @satisfies {(x:string)=>void} */ const f = x=>{};\n/** @typedef {Parameters<typeof f>} Args */\n/** @type Args */ const args=[1];", {}, ["2322@3:31"]),
    ("/** @satisfies {(x:string)=>void} */ const f = x=>{};\n/** @typedef {Parameters<typeof f>} Args */\n/** @type Args */ const args=[\"x\"];", {}, []),
    ("function f(){\n/** @type {string[]} */ let a=[];\n/** @type {string[]} */ let b;\nb=a; }", {}, []),
    ("function f(){\n/** @type {string[]} */ let a=[];\n/** @type {number[]} */ let b;\nb=a; }", {}, ["2322@4:1"]),
    ("/** @template T @typedef {{x:T}} Box */\n/** @type {Box<number>} */ const b={x:1};", {}, []),
    ("/** @template T @typedef {{x:T}} Box */\n/** @type {Box<string>} */ const b={x:1};", {}, ["2322@2:37"]),
    ("/** @type {string} */ function f(x){ return 1; }", {}, ["8030@1:12", "7006@1:34"]),
    ("/** @type {number} */ const f = x => x;", {}, ["2322@1:29", "7006@1:33"]),
    ("/** @type {(n:number)=>string} */ const f = function(n){return n;};", {}, ["2322@1:41"]),
    ("/** @type {()=>string} */ const f = ()=>{return 1;};", {}, ["2322@1:33"]),
    ("/** @type {()=>string} */ const f = function(){return 1;};", {}, ["2322@1:33"]),
    ("/** @returns {string} */ const f = ()=>{return 1;};", {}, ["2322@1:41"]),
    ("/** @type {number} */ const f = () => \"a\";", {}, ["2322@1:29"]),
    ("/** @type {number} */ const f = () => { return 1; };", {}, ["2322@1:33"]),
    ("/** @type {string} */ const f = () => 1;", {}, ["2322@1:29"]),
    ("/** @type {string} */ const f = () => \"a\";", {}, ["2322@1:33"]),
    ("/** @type {string} */ const f = function(){return \"s\";};", {}, ["2322@1:29"]),
    ("/** @type {number} */ const f = () => true;", {}, ["2322@1:29"]),
    ("/** @param {Object.<string,boolean>} x */ function f(x){ x.a=1; x.b=false; }", {}, ["2322@1:58"]),
    ("/** @type {123} */ const x = 42;", {}, ["2322@1:26"]),
    ("/** @type {123} */ const x = 123;", {}, []),
    ("/** @type {\"ok\"|\"no\"} */ const x = \"bad\";", {}, ["2322@1:32"]),
    ("/** @type {\"ok\"|\"no\"} */ const x = \"no\";", {}, []),
    ("/** @type {false} */ const x = true;", {}, ["2322@1:28"]),
    # JSDoc variable, return and property annotations.
    ("/** @type {string} */ const x = 1;", {}, ["2322@1:29"]),
    ("/** @type {String} */ var x = true;", {}, ["2322@1:27"]),
    ("/** @type {number|string} */ let x = false;", {}, ["2322@1:34"]),
    ("/** @type {number|string} */ let x = \"ok\";", {}, []),
    ("/** @type {string} */ module.exports = 1;", {}, ["2322@1:23"]),
    ("function C(){}\n/** @type {string} */ C.prototype = 1;", {}, ["2322@2:23"]),
    ("const o = {};\n/** @type {string} */ o.x = 1;", {}, ["2322@2:23"]),
    ("const o = {/** @type {string|undefined} */ x: 1};", {}, []),
    ("/** @returns {string} */ function f(){ return 1; }", {}, ["2322@1:40"]),
    ("/** @return {string} */ const f = () => 1;", {}, ["2322@1:41"]),
    ("/** @type {(a:number)=>string} */ function f(a){ return a; }", {}, ["2322@1:50"]),
    ("/** @type {(a:number)=>string} */ const f=x=>x;", {}, ["2322@1:46"]),
    ("/** @type {{(a:number):string}} */ const f=x=>x;", {}, ["2322@1:47"]),
    ("/** @param {number} a @returns {string} */ function f(a){ return a; }", {}, ["2322@1:59"]),
    ("/** @param {number} x.a */ function f(x){return x.a}", {}, ["8032@1:21", "7006@1:39"]),
    ("/** @param {number} x.a.b */ function f(x){return x.a}", {}, ["8032@1:21", "7006@1:41"]),
    ("/** @param {object} x.a @param {number} x.a.b */ function f(x){return x.a}", {}, ["8032@1:21", "7006@1:61"]),
    ("/** @type {number} */ function f(){ return 1; }", {}, ["8030@1:12"]),
    ("/** @type {number} */ const f = () => 1;", {}, ["2322@1:33"]),
    ("/** @returns {string=} */ function f(){return 5;}", {}, ["2322@1:40"]),
    ("/** @returns {string} */ function f(){return \"ok\";}", {}, []),
    ("/** @type {number} */ const x = 1;", {}, []),
    ("/** @type {string} */ const x = true, y = 0;", {}, ["2322@1:29"]),
    ("/** @type {string} */ const x = \"yes\", y = 0;", {}, []),
    ("/** @typedef {number} N */\n/** @type {N} */ const x=false;", {}, ["2322@2:24"]),
    ("/** @param {number} x.a */ function f(y){return y}", {}, ["8032@1:21", "7006@1:39"]),
    ("const o = {\n/** @type {string|undefined} */ x: 1};", {}, ["2322@2:33"]),
    ("const o = {\n/** @type {number} */ x: \"x\"};", {}, ["2322@2:23"]),
    ("class A {\n/** @type {string} */ #foo=1; }", {}, ["2322@2:23"]),
    ("class A {\n/** @type {string} */ foo=1; }", {}, ["2322@2:23"]),
    ("/** @param {object} x @param {number} x.a */ function f(x){}", {}, []),
    ("/** @param {object} x @param {number} x.a.b */ function f(x){}", {}, ["8032@1:39"]),
    ("/** @param {object} x @param {object} x.a @param {number} x.a.b */ function f(x){}", {}, []),
    ("/** @param {string} x @param {number} x.a */ function f(x){}", {}, ["8032@1:39"]),
    ("/** @param {object} x.a @param {number} x.a.b */ function f(x){}", {}, ["8032@1:21", "7006@1:61"]),
    ("/** @param {string} x @param {number} y.a */ function f(x){}", {}, ["8032@1:39"]),
    ("/** @type {number} */ const f = function(){return 1;};", {}, ["2322@1:29"]),
    ("/** @type {{x:number}} */ function f(){}", {}, ["8030@1:12"]),
    ("/** @type {number} */ let a = \"hi\";", {}, ["2322@1:27"]),
    ("/** @type {number} */ const a = \"hi\";", {}, ["2322@1:29"]),
    ("/** @type {string} */ let x = 1; /** @type {string} */ let y=1;", {}, ["2322@1:27"]),
    ("/** @type {(n:number)=>string} */ const f = n=>{return n;};", {}, ["2322@1:41"]),
    ("/** @returns {string} */ function f(){function g(){return 1;} return \"a\";}", {}, []),
    ("/** @returns {string|boolean} */ function f(){return 1;}", {}, ["2322@1:47"]),
    ("/** @returns {string|number} */ function f(){return 1;}", {}, []),
    ("/** @param {number} x @return {number} */ function f(x){return x;}", {}, []),
    ("exports.x=1; function f(){} module.exports=f;", {}, ["2339@1:9", "2309@1:29"]),
    ("function f(){} f.x=1; module.exports=f; exports.x=2;", {}, ["2309@1:23"]),
    ("exports.x=1; module.exports=exports[\"x\"];", {}, ["7022@1:1", "2309@1:14", "7022@1:14"]),
    ("exports.x=1; module.exports=exports.y;", {}, ["7022@1:1", "2303@1:14", "2309@1:14"]),
    ("exports.x=1; module.exports=module.exports.x;", {}, ["7022@1:1", "2303@1:14", "2309@1:14"]),
    ("exports.x=1; module.exports=module.exports[\"x\"];", {}, ["7022@1:1", "2309@1:14", "7022@1:14"]),
    ("module.exports=exports[\"x\"]; exports.x=1;", {}, ["2309@1:1", "7022@1:1"]),
    ("module.exports=exports.x; exports.x=1;", {}, ["2303@1:1", "2309@1:1"]),
    ("module.exports=exports[\"x\"];", {}, ["7022@1:1"]),
    ("module.exports=exports.x;", {}, ["2303@1:1"]),
    ("module.exports={a:1}; module.exports={b:2}; exports.a=1;", {}, ["2309@1:1"]),
    ("module.exports={a:1}; module.exports={b:2}; exports.b=1;", {}, ["2309@1:1"]),
    ("module.exports={}; module.exports={b:2}; exports.z=1;", {}, ["2309@1:1", "2339@1:50"]),
    # CommonJS replacement and named exports in checked JavaScript.
    ("module.exports = {}; module.exports.x = 1;", {}, ["2309@1:1", "2339@1:37"]),
    ("module.exports = {}; exports.a = 2;", {}, ["2309@1:1", "2339@1:30"]),
    ("module.exports = {}; module.exports = 1;", {}, []),
    ("module.exports = {}; module.exports.x;", {}, ["2339@1:37"]),
    ("module.exports = {}; module.exports.default = 1;", {}, ["2309@1:1", "2339@1:37"]),
    ("module.exports = {}; module.exports[\"x\"] = 1;", {}, ["2309@1:1", "7053@1:22"]),
    ("module.exports = {}; exports[\"x\"] = 1;", {}, ["2309@1:1", "7053@1:22"]),
    ("module.exports = {}; Object.defineProperty(exports, \"x\", {value:1});", {}, ["2309@1:1"]),
    ("exports.x = 1; module.exports = {};", {}, ["2339@1:9", "2309@1:16"]),
    ("module.exports = exports; exports.x=1;", {}, []),
    ("const obj = module.exports = {}; module.exports.x = 1;", {}, ["2309@1:13", "2339@1:49"]),
    ("module.exports = { x: 1 }; module.exports.x = 2;", {}, ["2309@1:1"]),
    ("module.exports = {}; module.exports.y = 1; module.exports.z = 2;", {}, ["2309@1:1", "2339@1:37", "2339@1:59"]),
    ("module.exports = {};", {}, []),
    ("exports.a = 1; exports.b = 2;", {}, []),
    ("module.exports = {x:1}; exports.x=2;", {}, ["2309@1:1"]),
    ("module.exports = {x:1}; module.exports[\"x\"]=2;", {}, ["2309@1:1"]),
    ("module[\"exports\"] = {x:1}; exports.x=2;", {}, ["2309@1:1"]),
    ("module.exports = {x:1}; exports[\"x\"]=2;", {}, ["2309@1:1"]),
    ("module.exports = {x:1}; exports.toString();", {}, []),
    ("const x = module.exports = {k:0}; exports.k=1;", {}, ["2309@1:11"]),
    ("exports.k=1; module.exports={k:2};", {}, ["2309@1:14"]),
    ("module.exports = {x:1}; Object.defineProperty(module.exports,\"foo\",{value:2});", {}, ["2309@1:1"]),
    ("module.exports = {}; exports.x = exports.y = 1;", {}, ["2309@1:1", "2339@1:30", "2339@1:42"]),
    ("module.exports = {}; exports.x = 1;", {"checkJs": False}, []),
    ("/** @satisfies {{\n * x: string,\n * y?: number\n * }} */\nconst pt = {x: 1};", {}, ["2322@5:13"]),
    ("/** @satisfies {{\n * x: string,\n * y?: number\n * }} */\nconst pt = {x: \"ok\"};", {}, []),
    ("/** @satisfies {{x:number}} */ const pt = { x: 1, [2]: 1 };", {}, ["2353@1:51"]),
    ("/** @satisfies {{x:number}} */ const pt = { x: 1, z: true };", {}, ["2353@1:51"]),
    ("/** @satisfies {{x:number}} */ const pt = {x:1, y:2, z:3};", {}, ["2353@1:49"]),
    ("/** @satisfies {{x:number}} */ const pt = {x:false};", {}, ["2322@1:44"]),
    ("/** @satisfies {{a: string}} */ const foo = {a: 1, b: true};", {}, ["2322@1:46"]),
    ("/** @satisfies number */ const x = 1;", {}, ["1005@1:16"]),
    ("const x = /** @satisfies number */ (1);", {}, ["1005@1:26"]),
    ("/** @satisfies */ const x = 1;", {}, ["1005@1:15"]),
    ("/** @satisfies {{x:number}} */ const pt = {x:\"no\"};", {}, ["2322@1:44"]),
    ("/** @typedef {Object.<string, boolean>} Flags */\nconst flags = /** @satisfies {Flags} */ ({a:true,b:\"no\"});", {}, ["2322@2:50"]),
    ("/** @satisfies {Record<string, number>} */ const pt = {x: 1, y: false};", {}, ["2322@1:62"]),
    ("/** @satisfies {{x:string, y:boolean}} */ const pt = {x:\"yes\", y:true};", {}, []),
    ("/** @satisfies {Object.<string, boolean>} */ const vals = {a:true,b:false};", {}, []),
    ("/** @satisfies {{size:number}} */ const pt = {size:false, extra:0};", {}, ["2322@1:47"]),
    ("/** @satisfies {{x:string, y:boolean}} */ const pt = {x:1, y:2};", {}, ["2322@1:55", "2322@1:60"]),
    ("/** @satisfies {number} */ const x = \"no\";", {}, ["1360@1:6"]),
    ("const x = /** @satisfies {string} */ (1);", {}, ["1360@1:16"]),
    ("/** @satisfies {Object<string, number>} */ const pt = {x:\"no\"};", {}, ["2322@1:56"]),
    ("/** @satisfies {{x:number}} */ const pt = { x: -1 };", {}, []),
    ("/** @satisfies {string} */ const x = \"ok\";", {}, []),
    ("/** @satisfies {number} */ const x = 1;", {}, []),
    ("/** @satisfies {{x:number}} */ const pt = { x: 1, y: 2 };", {}, ["2353@1:51"]),
    ("/** @satisfies {{x:number}} */ const pt = {};", {}, ["2741@1:6"]),
    ("const pt = /** @satisfies {{x:number}} */ ({});", {}, ["2741@1:17"]),
    ("export default /** @satisfies {{x:number}} */ ({});", {}, ["2741@1:21"]),
    ("/** @satisfies {{x:number,y:number}} */ const pt = {};", {}, ["2739@1:6"]),
    ("/** @typedef {Object} Box\n * @property {number} size\n * @property {string} [label]\n */\nconst b = /** @satisfies {Box} */ ({size: 2});", {}, []),
    ("/** @typedef {Object} Box\n * @property {number} size\n */\n/** @satisfies {Box} */ const b = {size: 1, other: 0};", {}, ["2353@4:45"]),
    ("/** @typedef {'red'|'blue'} Color */\nconst c = /** @satisfies {Partial<Record<Color, number>>} */ ({red: 1, green: 0});", {}, ["2353@2:72"]),
    ("/** @satisfies {Record<string, {x:number}>} */ const pts = {a:{x:1}, b:{x:2,z:3}};", {}, ["2353@1:77"]),
    ("/** @satisfies {Partial<{x:number}>} */ const pt = {};", {}, []),
    ("const rest = {z: 2}; /** @satisfies {{x:number}} */\nconst pt = {x: 1, ...rest};", {}, []),
    ("/** @satisfies {{x:number, y?:number}} */ const pt = {x: 1};", {}, []),
    ("const pt = /** @satisfies {{x:number}} */ ({x: 1, ['y']: 2});", {}, ["2353@1:51"]),
    ("/** @satisfies {Record<string, number>} */ const pt = {x: 1, y: 2};", {}, []),
    ("/** @satisfies {{x:number}} */ const pt = { x: 1 };", {}, []),
    ("const pt = /** @satisfies {{x:number,y:number}} */ ({});", {}, ["2739@1:17"]),
    ("/** @satisfies {{x:number}} */ const pt = { ...{x:1} };", {}, []),
    ("/** @satisfies {{a:{x:number}}} */ const pt = {a:{}};", {}, ["2741@1:48"]),
    ("/** @satisfies {{x:number}} */ const pt = {y: 1};", {"checkJs": False}, []),
    ("/** @typedef {number} N @param {N} x */ function id(x) { return x; }", {}, []),
    ("/** @param x {number} */ function id(x) { return x; }", {}, []),
    ("/** @param {number} a */ var f = a => a, g = b => b;", {}, ["7006@1:46"]),
    ("/** @param {number} x */ function f(x) { return () => this.x; }", {}, ["2683@1:55"]),
    ("function Box() { this.x = 1; this.y = 2; }", {}, ["2683@1:18", "2683@1:30"]),
    ("function capture() { return () => this.x; }", {}, ["2683@1:35"]),
    ("/** @this {{x:number}} */ function read() { return this.x; }", {}, []),
    ("/** @constructor */ function Box() { this.x = 1; }", {}, ["2683@1:38"]),
    ("class Box { x = 1; read() { return this.x; } }", {}, []),
    ("const box = { x: 1, read() { return this.x; } };", {}, []),
    ("/** @param {number} x */ function sum(x, y) { return x + y; }", {}, ["7006@1:42"]),
    ("/** @param {{n: number}} x */ const read = x => x.n;", {}, []),
    ("/** @param {number} [x] */ function read(x) { return x; }", {}, []),
    ("function read(/** @type {number} */ x) { return x; }", {}, []),
    ("function read(x = 2) { return x; }", {}, []),
    ("class Box { setValue(x) {} }", {}, ["7006@1:22"]),
    ("function collect(...args) {}", {}, ["7019@1:18"]),
    ("function f(x) { this.x = x; }", {"checkJs": False}, []),
    ("function f(x) { this.x = x; }", {"strict": False}, []),
    ("function f(x) { this.x = x; }", {"noImplicitAny": False}, ["2683@1:17"]),
    ("function f(x) { this.x = x; }", {"noImplicitThis": False}, ["7006@1:12"]),
    ("/**\n * @param\n * {number} x\n * @param {string}\n * y\n */\nfunction f(x, y) {}", {}, []),
    ("/** @param {number}\n * * x */\nfunction f(x) {}", {}, []),
    ("/** @param *\n * {number} x */\nfunction f(x) {}", {}, ["7006@3:12"]),
    ("/** @param {*} x */ function f(x) {}", {}, []),
    ("// @ts-check\nfunction f() {return this.x}", {"checkJs": False}, ["2683@2:22"]),
    ("// @ts-nocheck\nfunction f() {return this.x}", {}, []),
    ("const a = 1; const f = a ? a && (a) : (x = 0) => x;", {}, []),
    ("const a = 1; const f = a ? !(a) : (x = 0) => x;", {}, []),
    ("let a = 1; const f = a ? a = (a) : (x = 0) => x;", {}, []),
    # Leading directives and syntax errors in JavaScript source.
    ("// @ts-check\nfunction id(x) { return x; }", {"checkJs": False}, ["7006@2:13"]),
    ("/* license */\n/// @TS-CHECK: yes\r\nfunction id(x) { return x; }",
     {"checkJs": False}, ["7006@3:13"]),
    ("// @ts-check\n// @ts-nocheck\nfunction id(x) { return x; }", {"checkJs": False}, []),
    ("/* @ts-check */\n// @ts-check-extra\nfunction id(x) { return x; }", {"checkJs": False}, []),
    ("const s = '// @ts-check';\n// @ts-check\nfunction id(x) { return x; }", {"checkJs": False}, []),
    ("// @ts-nocheck\nfunction id(x) { return x; }", {}, []),
    ("// @ts-nocheck\n// @ts-check\nfunction id(x) { return x; }", {}, ["7006@3:13"]),
    ("// @ts-nocheck\nconst f = (a): string => a;", {}, ["8010@2:16"]),
    ("function add(x: number): string {return x}", {}, ["8010@1:17", "8010@1:26"]),
    ("const f = (a?: number) => a;", {}, ["8009@1:13", "8010@1:16"]),
    ("let x: string = 1;", {}, ["8010@1:8"]),
    ("function foo<T>(x: T) {return x}", {}, ["8004@1:14", "8010@1:20"]),
    ("class C { value: number = 42; f(): number { return 1 } }", {}, ["8010@1:18", "8010@1:36"]),
    ("const box = { f(x): string {return x} };", {}, ["8010@1:21"]),
    ('import { type A } from "./lib";', {}, ["8006@1:10"]),
    ('import type { A } from "./lib";', {}, ["8006@1:1"]),
    ("const foo = 0; export { type foo };", {}, ["8006@1:25"]),
    ("const foo = 0; export type { foo };", {}, ["8006@1:16"]),
    ('import { type as alias } from "./lib"; void alias;', {}, []),
    ('import { type } from "./lib"; void type;', {}, []),
    ('import type from "./lib"; void type;', {}, []),
    ("const type = 1; export { type as alias };", {}, []),
    ("enum A {X}", {}, ["8006@1:6"]),
    ("interface A {}", {}, ["8006@1:11"]),
    ("type A = string;", {}, ["8008@1:6"]),
    ("class A { readonly x = 1 }", {}, ["8009@1:11"]),
    ("class A { override() {} static async run() {} }", {}, []),
    ("const f = true ? (x): string => x : null;", {}, ["8010@1:23"]),
    ("const f = true ? false ? 1 : (2) : (x = 0) => x;", {}, []),
    ("const a = 1; const f = a ? a ? a : (a) : (x = 0) => x;", {}, []),
    ("const a = 1; const f = a ? (a) : () => ({ a: 1 });", {}, []),
    ("/** @param {number} x */\nfunction id(x) { return x; }", {}, []),
)


def verify_check_js(compiler, output, env, results):
    with tempfile.TemporaryDirectory(dir=output) as folder:
        source = Path(folder) / "entry.js"
        config = source.with_name("tsconfig.json")
        source.with_name("lib.ts").write_text("export interface A {} export const type = 1; export default type;")
        for text, overrides, expected in JS_CHECKS:
            options = dict(strict=True, checkJs=True, allowJs=True, noEmit=True,
                           lib=["ESNext"], types=[], target="ESNext", module="ESNext",
                           moduleResolution="bundler")
            options.update(overrides)
            config.write_text(json.dumps({"compilerOptions": options, "files": [source.name]}))
            source.write_text(text + "\n")
            run = subprocess.run([str(compiler), "check", str(source)], env=env,
                                 capture_output=True, text=True)
            errors = re.findall(r":(\d+):(\d+): TS(\d+):", run.stderr)
            actual = [f"{code}@{line}:{column}" for line, column, code in errors]
            if run.returncode != int(bool(expected)) or actual != expected:
                raise AssertionError((text, options, expected, run.returncode, run.stderr))
        # Only explicit JavaScript script roots share globals with this TS root.
        entry = source.with_name("consumer.ts")
        source.with_name("unlisted.js").write_text("const outside = 1;")
        scripts = [
            ("/** @import { A } from './lib' */\n/** @import { A } from './lib' */\n"
             "/** @type {number} */ var x;", "var x: number;", []),
            ("/** @type {string} */ var x;", "var x: number;", ["2403"]),
            ("/** @type {string} */ var x;", "var x: string;", []),
            ("/** @type {String} */ var x;", "var x: string;", []),
            ("/** @type {Object} */ var x;", "var x: any;", ["2403"]),
            ("/** @type {Object} */ var x;", "var x: object;", ["2403"]),
            ("/** @type {object} */ var x;", "var x: any;", ["2403"]),
            ("/** @type {boolean} */ var x;", "var x: any;", ["2403"]),
            ("/** @type {any} */ var x;", "var x: number;", ["2403"]),
            ("/** @type {Number} */ var x;", "var x: number;", []),
            ("/** @type {Number} */ var x;", "var x: Number;", ["2403"]),
            ("/** @type {Object} */ var x;", "var x: Object;", []),
            ("/** @type {object} */ var x;", "var x: object;", []),
            ("/** @type {number} */ var x;\nexport {};", "var x:string;", []),
            ("/** @type {number} */ var x;\nmodule.exports={};", "var x:string;", []),
            ("const x = 1;", "const y: number = x;", []),
            ("const x = 1;", "const y: string = x;", ["2322"]),
            ("const x = 1;", "x();", ["2349"]),
            ("function helper() { return 1; }", "helper();", []),
            ("function helper() { return 1; }", "const v: string = helper();", ["2322"]),
            ("const handler = function(a,b,...rest) {};", "handler(true, '');", []),
            ("function helper() { const hidden = 0; }", "hidden;", ["2304"]),
            ("const x = 1;", "function f(x: string) { return x; }", []),
            ("const x = 1;", "outside;", ["2304"]),
            ("export const x = 1;", "x;", ["2304"]),
            ("const x = 1; export {};", "x;", ["2304"]),
            ("const x = 1; module.exports = x;", "x;", ["2304"]),
            ("const x = 1; exports.x = x;", "x;", ["2304"]),
            ("const x = require('./lib');", "x;", ["2304"]),
        ]
        config.write_text(json.dumps({"compilerOptions": dict(strict=True, checkJs=True,
            allowJs=True, noEmit=True, lib=["ESNext"], types=[], target="ESNext",
            module="ESNext", moduleResolution="bundler"), "files": [source.name, entry.name]}))
        for js, ts, expected in scripts:
            source.write_text(js + "\n")
            entry.write_text(ts + "\n")
            run = subprocess.run([str(compiler), "check", str(entry)], env=env,
                                 capture_output=True, text=True)
            actual = re.findall(r": TS(\d+):", run.stderr)
            if run.returncode != int(bool(expected)) or actual != expected:
                raise AssertionError((js, ts, expected, run.returncode, run.stderr))
        entry = source.with_name("consumer.js")
        config.write_text(json.dumps({"compilerOptions": dict(strict=True, checkJs=True,
            allowJs=True, noEmit=True, lib=["ESNext"], types=[], target="ESNext",
            module="ESNext", moduleResolution="bundler"), "files": [source.name, entry.name]}))
        namespace = "const ns = {};\n/** @typedef {number} ns.Num */\n"
        alias = "/** @typedef {string} Alias */\n"
        names = [
            (alias, "Alias", []),
            (alias + "export {};", "Alias", ["2304"]),
            (alias + "module.exports = {};", "Alias", ["2304"]),
            (namespace, "ns.Num", []),
            (namespace, "ns.Unknown", ["2694"]),
            (namespace + "export {};", "ns.Num", ["2503"]),
        ]
        imports = [("export {ns};", "import {ns as api} from './entry.js';"),
                   ("exports.ns = ns;", "const {ns:api} = require('./entry.js');")]
        projects = [(js, "", name, errors) for js, name, errors in names]
        for export, local in imports:
            for name, errors in [("api.Num", []), ("ns.Num", ["2503"]), ("api.Unknown", ["2694"])]:
                projects.append((namespace + export, local, name, errors))
        for js, local, name, expected in projects:
            source.write_text(js + "\n")
            entry.write_text(local + "\n/** @type {" + name + "} */ let value;\n")
            run = subprocess.run([str(compiler), "check", str(entry)], env=env,
                                 capture_output=True, text=True)
            actual = re.findall(r": TS(\d+):", run.stderr)
            if run.returncode != int(bool(expected)) or actual != expected:
                raise AssertionError((js, local, name, expected, run.returncode, run.stderr))
        writes = [
            ("class C {} module.exports = {C};", "const {C} = require('./entry');\n"
             "/** @type {C[]} */ let c;\nclass X {\n/** @returns {C} */ make(){return new C();} }", ["2749", "2749"]),
            ("const console = {log(){}};", "console.log();", []),
            ("const a = {}; a.d = function() {};", "a.d.prototype = {};", []),
            ("function C() {}", "C.prototype.foo = function() {};", []),
            ("function C() {} export {};", "C.prototype.foo = 1;", ["2304"]),
            ("const a = {}; module.exports = a;", "a.x = 1;", ["2304"]),
            ("function f() { let a = {}; }", "a.x = 1;", ["2304"]),
            ("let a;", "outside = 1;", ["2304"]),
        ]
        for script, write, expected in writes:
            source.write_text(script + "\n")
            entry.write_text(write + "\n")
            run = subprocess.run([str(compiler), "check", str(entry)], env=env,
                                 capture_output=True, text=True)
            actual = re.findall(r": TS(\d+):", run.stderr)
            if run.returncode != int(bool(expected)) or actual != expected:
                raise AssertionError((script, write, expected, run.returncode, run.stderr))
        declaration = source.with_name("definition.d.ts")
        config_data = json.loads(config.read_text())
        config_data["files"] = [declaration.name, entry.name]
        config.write_text(json.dumps(config_data))
        heritage = "/** @augments A<number> */\nclass B extends A {}"
        roots = [
            ("interface Base { m(): number; }", "/** @implements {Base} */\nclass Impl { m(){return 1;} }", []),
            ("interface Base { m(): number; }", "/** @implements {Base} */\nclass Impl { m(){return 'x';} }", ["2416"]),
            ("interface Base { m(): number; }", "/** @implements {Base} */\nclass Impl {  }", ["2420"]),
            ("interface Base { m?(): number; }", "/** @implements {Base} */\nclass Impl {  }", []),
            ("interface Base { x: number; }", "/** @implements {Base} */\nclass Impl { x=0; }", []),
            ("interface Base { x: number; }", "/** @implements {Base} */\nclass Impl { x='a'; }", ["2416"]),
            ("interface Base { x: number; }", "/** @implements {Base} */\nclass Impl { constructor(){this.x=0;} }", []),
            ("interface Base { (): number; }", "/** @implements {Base} */\nclass Impl {  }", ["2420"]),
            ("type Box<T extends string> = {k:T};", "/** @type {Box<number>} */ let x;", ["2344"]),
            ("type Box<T extends string> = {k:T};", "/** @type {Box<string>} */ let x;", []),
            ("declare class A<T> { x: T }", heritage, []),
            ("export declare class A<T> {}", heritage, ["2304"]),
            ("declare class Other<T> {}", heritage, ["2304"]),
            ("interface A<T> {}", heritage, ["2693"]),
            ("interface A {}", "/** @type {A} */ let value;", []),
            ("export interface A {}", "/** @type {A} */ let value;", ["2304"]),
        ]
        for operator, errors in [(".", []), ("?.", ["2749"])]:
            roots.append(("export class C {}", "const C = require('./definition')" + operator +
                          "C;\n/** @type {C} */ let c;", errors))
        for definition, js, expected in roots:
            declaration.write_text(definition + "\n")
            entry.write_text(js + "\n")
            run = subprocess.run([str(compiler), "check", str(entry)], env=env,
                                 capture_output=True, text=True)
            actual = re.findall(r": TS(\d+):", run.stderr)
            if run.returncode != int(bool(expected)) or actual != expected:
                raise AssertionError((definition, js, expected, run.returncode, run.stderr))
    results["jsDeclarationRoots"] = {"cases": len(roots)}
    results["jsDocRoots"] = {"cases": len(projects) + len(writes)}
    results["jsScriptRoots"] = {"cases": len(scripts)}
    results["checkJs"] = {"cases": len(JS_CHECKS)}


def verify_extensions(compiler, runner, output, env, results):
    with tempfile.TemporaryDirectory(dir=output) as folder:
        root = Path(folder)
        image = root / "entry.zx"
        def execute(name, source, expected):
            entry = root / name
            entry.write_text(source)
            subprocess.run([str(compiler), "source", str(entry), "-o", str(image)], env=env, check=True)
            actual = subprocess.check_output([str(runner), str(image)], env=env, text=True)
            if actual.strip() != expected:
                raise AssertionError((name, expected, actual))

        for ext, value in [("mts", 1), ("mjs", 2), ("cts", 3), ("ts", 4), ("tsx", 5)]:
            (root / ("unit." + ext)).write_text(f"export const value = {value};")
        execute("entry.ts", 'import { value as a } from "./unit.mjs"; '
                'import { value as b } from "./unit.cjs"; import { value as c } from "./unit.js"; '
                'console.log(a, b, c);', "1 3 4")
        (root / "unit.ts").unlink()
        execute("jsx.ts", 'import { value } from "./unit.js"; console.log(value);', "5")
        # Text in an element can start with a character that no name can have.
        execute("symbol.jsx", 'const a = 2; const v = () => <b>⌄ {a}</b>; console.log(a);', "2")
        execute("plain.mjs", 'import { value } from "./unit.mjs"; console.log(value);', "2")
        execute("dynamic.ts", 'import("./unit.mjs").then(m => console.log(m.value));', "2")
        (root / "tsconfig.json").write_text(json.dumps({"compilerOptions": {"checkJs": True}}))
        execute("checked.js", 'import { value } from "./unit.mjs"; console.log(value);', "1")
    results["extensions"] = {"cases": 5}


def verify_attributes(compiler, output, env, results):
    with tempfile.TemporaryDirectory(dir=output) as folder:
        root = Path(folder)
        (root / "unit.ts").write_text("export const value = 1;")
        (root / "data.json").write_text('{"value":1}')
        declaration = 'declare global { interface ImportAttributes { type: "json" | "text" } }'
        cases = [
            ("entry.ts", 'import "./unit" with { field: 0 };', ["2322", "2858"]),
            ("entry.ts", 'import "./unit" with { field: `text` };', ["2858"]),
            ("entry.ts", 'import "./unit" with { field: true };', ["2322", "2858"]),
            ("entry.ts", 'import "./unit" with { field: ["bad"] };', ["2322", "2858"]),
            ("entry.ts", 'import "./unit" with { type: "bad" };' + declaration, ["2322"]),
            ("entry.ts", declaration + 'import "./data.json" with { type: "json" };', []),
            ("entry.js", 'import "./unit" with { field: 0 };', ["1003"]),
            ("entry.js", 'function unused() { return import(); }', ["1109"]),
            ("entry.js", 'with (import.source()) {}', ["1109"]),
            ("entry.js", 'with ({}) { import.defer(); }', ["1109"]),
            ("entry.js", '"use strict"; with (import("unit")) {}', ["1101"]),
            ("entry.ts", 'with ({}) {}', ["1101", "2410"]),
            ("entry.js", 'import.source();', ["1109"]),
            ("entry.js", 'import.defer();', ["1109"]),
            ("entry.js", 'import("", {}, 1);', ["1005"]),
            ("entry.js", 'import(...[]);', ["1325"]),
            ("entry.js", 'import("", ...[]);', ["1325"]),
            ("entry.js", 'import.defer("", ...[]);', ["1325"]),
            ("entry.js", 'import("",); import((0, ""), {},);', []),
            ("entry.js", 'const o = {import(...args) {}}; o.import(); o.import(...[]);', []),
        ]
        for name, text, expected in cases:
            entry = root / name
            entry.write_text(text)
            run = subprocess.run([str(compiler), "check", str(entry)], env=env,
                                 capture_output=True, text=True)
            actual = re.findall(r": TS(\d+):", run.stderr)
            if run.returncode != int(bool(expected)) or actual != expected:
                raise AssertionError((text, expected, run.returncode, run.stderr))
    results["attributes"] = {"cases": len(cases)}


def verify_type_imports(compiler, runner, output, env, results):
    with tempfile.TemporaryDirectory(dir=output) as folder:
        root = Path(folder)
        entry = root / "entry.cts"
        image = root / "entry.zx"
        (root / "unit.mts").write_text('console.log("executed"); export const x: number = 2; '
                                       'export function foo(a: number): number {return a + 1;}')
        query = 'typeof import("./unit.mts")'
        options = '{ with: { "resolution-mode": "require" } }'
        entry.write_text('import type {} from "./unit.mts" with { "resolution-mode": "import" };'
                         f'type Value = typeof import("./unit.mts", {options}).x; '
                         'const value: Value = 10; console.log(value);')
        subprocess.run([str(compiler), "source", str(entry), "-o", str(image)], env=env, check=True)
        actual = subprocess.check_output([str(runner), str(image)], env=env, text=True)
        if actual.strip() != "10":
            raise AssertionError(("Type-only dependency executed", actual))
        cases = [
            (f'const invalid: {query}.x = "bad";', "2322"),
            (f'const invalid: {query}.foo = 1;', "2322"),
            (f'const invalid: {query} = {{x: "bad"}};', "2322"),
            ('type Missing = typeof import("./absent.mts");', "2307"),
            ('type Bad = typeof import("./unit.mts", {with: {"resolution-mode":"other"}});', "1453"),
            ('type Bad = typeof import("./unit.mts", {with: {"other":"require"}});', "1463"),
            ('import type * as unit from "./unit.mts"; console.log(unit.x);', "1361"),
        ]
        for text, code in cases:
            entry.write_text(text)
            image.unlink(missing_ok=True)
            run = subprocess.run([str(compiler), "source", str(entry), "-o", str(image)],
                                 env=env, capture_output=True, text=True)
            if run.returncode != 1 or f"TS{code}:" not in run.stderr or image.exists():
                raise AssertionError((text, code, run.returncode, run.stderr))
    results["typeImports"] = {"cases": 1 + len(cases)}


def rejected_sources(package, output):
    yield from sorted((package / "tests/reject").glob("*.ts"))
    # Keep malformed syntax and exact line endings out of the formatter's TypeScript inputs.
    with tempfile.TemporaryDirectory(dir=output) as folder:
        for name, text in (
            ("empty-query.ts", "declare function f<T>(): T;\ntype A = typeof f<>;"),
            ("empty-declaration-list.ts", "for (let x of []) {\n  foo: var;\n"
             "  (function () { return x; });\n}"),
            ("reserved-parameter.ts", "type Broken<out in> = {};"),
            ("reserved-variance-class.ts", "type A<out class> = {};"),
            ("diagnostic-columns.ts", "const x = \"\U0001F408\"; missing; nextValue;\r\n"
             "foo; bar;\rquux;\nlast;\u2028after;\u2029another;"),
            ("reserved-variance-default.ts", "type T<out default> = {};"),
            ("reserved-variance-typeof.ts", "type T<out typeof> = {};"),
        ):
            source = Path(folder) / name
            source.write_text(text + "\n")
            yield source


def verify_diagnostics(compiler, package, output, env, results):
    # Preserve source positions for fixtures compared with the pinned tsc.
    expectations = {}
    for row in (package / "tests/reject.expected").read_text().splitlines():
        name, *diagnostics = row.split()
        if not diagnostics or name in expectations:
            raise AssertionError(row)
        expectations[name] = diagnostics
    for source in sorted((package / "tests/checking").glob("*.ts")):
        subprocess.run([str(compiler), "check", str(source)], env=env, check=True)
        results[f"{source.parent.name}/{source.stem}"] = {"checked": True}
    for source in rejected_sources(package, output):
        expected = expectations.pop(source.name, None)
        if expected is None:
            first = source.read_text().splitlines()[0]
            if not re.fullmatch(r"// TS[0-9]+", first):
                raise AssertionError(f"Missing diagnostic expectation for {source.name}")
            expected = first[3:]
        image = output / "typescript-rejected.zx"
        try:
            result = subprocess.run([str(compiler), "encode", str(source), "-o", str(image)],
                                    env=env, text=True, capture_output=True)
            errors = re.findall(r":(\d+):(\d+): (TS\d+):", result.stderr)
            actual = [f"{code}@{line}:{column}" for line, column, code in errors]
            matches = (expected == actual if isinstance(expected, list)
                       else any(code == expected for _, _, code in errors))
            if result.returncode != 1 or not matches:
                raise AssertionError((source.name, expected, result.returncode, result.stderr))
            results[f"{source.parent.name}/{source.stem}"] = {"rejected": expected}
        finally:
            image.unlink(missing_ok=True)
    if expectations:
        raise AssertionError(f"Missing reject fixtures: {sorted(expectations)}")


if __name__ == "__main__":
    tools()["sdk_driver_main"](PACKAGE, FIXTURES, __doc__)
