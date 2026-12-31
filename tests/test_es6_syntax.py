"""Check ES6 declaration syntax with the SDK compiler path as sole argument."""
import sys
from test_parser_syntax import check


if __name__ == '__main__':
    check(sys.argv[1], [
        ('ts', 'declare const decorate: ClassDecorator; const d: ClassDecorator = decorate;', None),
        ('ts', 'var decorate: ClassDecorator;\n@decorate\nexport default class C {}', '2454@2:2'),
        ('ts', 'var decorate: ClassDecorator;\n@decorate\nexport default class {}', '2454@2:2'),
    ])
