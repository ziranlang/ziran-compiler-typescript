"""Check ES6 declaration syntax with the SDK compiler path as sole argument."""
import sys
from test_parser_syntax import check


if __name__ == '__main__':
    check(sys.argv[1], [
        ('ts', 'declare const decorate: ClassDecorator; const d: ClassDecorator = decorate;', None),
        ('ts', 'var decorate: ClassDecorator;\n@decorate\nexport default class C {}', '2454@2:2'),
        ('ts', 'var decorate: ClassDecorator;\n@decorate\nexport default class {}', '2454@2:2'),
        ('ts', 'export default class C {} interface C {}', '2652@1:22'),
        ('ts', 'interface C {} export default class C {}', '2652@1:11'),
        ('ts', 'export default class C {} namespace C {}', '2652@1:22'),
        ('ts', 'class C {} interface C {} export default C;', None),
        ('ts', 'export default class {} interface C {}', None),
    ])
