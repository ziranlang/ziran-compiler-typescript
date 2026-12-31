"""Check ES6 declaration syntax with the SDK compiler path as sole argument."""
import sys
from test_parser_syntax import check


if __name__ == '__main__':
    library = ('api.ts', 'export interface T {} export default class C {}')
    check(sys.argv[1], [
        ('ts', 'declare const decorate: ClassDecorator; const d: ClassDecorator = decorate;', None),
        ('ts', 'var decorate: ClassDecorator;\n@decorate\nexport default class C {}', '2454@2:2'),
        ('ts', 'var decorate: ClassDecorator;\n@decorate\nexport default class {}', '2454@2:2'),
        ('ts', 'export default class C {} interface C {}', '2652@1:22'),
        ('ts', 'interface C {} export default class C {}', '2652@1:11'),
        ('ts', 'export default class C {} namespace C {}', '2652@1:22'),
        ('ts', 'class C {} interface C {} export default C;', None),
        ('ts', 'export default class {} interface C {}', None),
        ('d.ts', 'declare class Task { constructor(id: number); } export = Task;', None),
        ('d.ts', 'declare const x: number; export = x; export { x };', '2309@1:26'),
        ('ts', 'const x = 1; export = x;', '1203@1:14'),
        ('ts', 'import a = require(filename);', '1141@1:20'),
        ('ts', 'import a = require();', '1109@1:20'),
        ('ts', 'import type = require("./lib");', '1202@1:1'),
        ('ts', 'import { type as export } from "./lib";', '1003@1:18'),
        ('ts', 'interface A {} export type { type A };', '2207@1:30'),
        ('ts', 'interface A {} const b = 0; export { type A, b };', None),
        ('ts', 'export type Result = number;', None),
        ('ts', 'export type * from "./api";', None, library),
        ('ts', 'export type * as ns from "./api";', None, library),
        ('ts', 'import type C, { T } from "./api";', '1363@1:8', library),
        ('ts', 'import type { type T } from "./api";', '2206@1:15', library),
        ('ts', 'import type from = require("./api"); let a: from.T;', None, library),
        ('js', 'export type * from "./api";', '8006@1:1', library),
        ('d.ts', 'export as namespace SDK; export interface Item {}', None),
        ('d.ts', 'declare class C {} export = C; export as namespace SDK;', None),
        ('d.ts', 'export as namespace SDK;', '1314@1:1'),
        ('ts', 'export {}; export as namespace SDK;', '1315@1:12'),
        ('d.ts', 'declare module "lib" { export as namespace SDK; }', '1316@1:24'),
        ('d.ts', 'export namespace A { export as namespace SDK; }', '1316@1:22'),
        ('d.ts', 'export {}; declare export as namespace SDK;', '1184@1:12'),
        ('d.ts', 'export {}; declare const await: any; declare class C extends await {}', None),
        ('ts', 'export {}; declare const await: any;', None),
        ('ts', 'export {}; const await = 1;', '1262@1:18'),
        ('ts', 'import Alias = Missing;', '2503@1:16'),
        ('ts', 'namespace N { export const x = 1; } import Alias = N; Alias.x;', None),
        ('d.ts', 'declare const Base: any; declare class Child extends Base {}', None),
        ('d.ts', 'declare const Base: number; declare class Child extends Base {}', '2507@1:57'),
        ('d.ts', 'declare class Base {} declare class Child extends Base {}', None),
    ])
