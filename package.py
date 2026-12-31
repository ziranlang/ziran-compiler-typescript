#!/usr/bin/env python3
"""Build the TypeScript and JavaScript frontend archive using this compiler's exact shared headers."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent
COMPILER = ROOT.parents[1]
NAME = "typescript"
DISPLAY_NAME = "TypeScript"
SOURCE_ENDINGS = ()
CORE_CONTRACT = 2
MAKE_PREFIX = "TYPESCRIPT_FRONTEND"
ARCHIVE = "libziran-typescript.a"
UNITS = (
    "lexer.c", "parser.c", "type_syntax.c", "jsx.c", "library.c",
)
GUEST_SOURCES = ()
EXPORTS = (
    "compiler_parse_type", "frontend_library_type", "lex_identifier_part",
    "lex_next", "parse_assertion_type",
    "parse_binding_name", "parse_binding_type",
    "parse_check_accessor", "parse_check_literal", "parse_class_factory",
    "parse_class_receiver", "parse_constructor_parameters",
    "parse_declaration_parameters", "parse_directive", "parse_expected",
    "parse_expression", "parse_function_literal", "parse_heritage_type",
    "parse_infer_class_name", "parse_jsx", "parse_keyword", "parse_member_name",
    "parse_name", "parse_pair_computed_accessors", "parse_parameters", "parse_pattern",
    "parse_pattern_signature", "parse_property_name",
    "parse_reserved", "parse_resolution_mode", "parse_script_literal",
    "parse_semicolon", "parse_statement", "parse_strict_identifier", "parse_type",
    "parse_type_parameters", "signature_parameters", "source_braced_escape",
    "source_parse", "source_parse_unit", "source_reexports",
    "source_template", "source_unescape", "token_expect", "token_is", "token_take",
    "typescript_predefined_type",
)
# Java and Python require the exported lexer, expression and source parsers.
REQUIRES = ()
# JSX entity decoding uses the shared HTML module, outside frontend link order.
MODULE_IMPORTS = {"modules/text/html/document.h": ("html_terminated_reference",)}
PORTABLE_REQUIRES = REQUIRES
USES_TREE = True
USES_JVM = False
RECORD_PROVIDERS = (ROOT / "library_records.py",)


if __name__ == "__main__":
    tools = COMPILER / "tools/frontend_package.py"
    loader = {"__name__": "frontend_package", "__file__": str(tools)}
    exec(compile(tools.read_bytes(), str(tools), "exec"), loader)
    loader["package_main"](ROOT, __doc__)
