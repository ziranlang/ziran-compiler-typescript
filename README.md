# TypeScript and JavaScript frontend source package

The TypeScript and JavaScript host frontend builds independently into
`libziran-typescript.a`. It uses the shared tree lexer and contains the parser,
type syntax and JSX. It exports the expression parser and
`source_parse`, which the [Java](../java/) and [Python](../python/) packages
require. It requires no other frontend. JSX entity decoding imports
`html_terminated_reference` from `modules/text/html`. The package receipt checks
this symbol and its declaring header. The tree checker resolves JSX renderers.

The shared tree checker reads compiled standard and DOM declarations. After
changing `library.inc`, `dom.inc`, the grammar or the declaration node layout,
run `python3 -B frontends/typescript/generate_library.py` from the compiler
checkout on Linux. Commit the resulting `semantics/types/library_nodes.inc`
with the compiler. Pass `--check` to verify that regeneration is byte-identical.

Use this compiler checkout and its pinned SDK dependencies, with Git, Python
3.12+, Make, a GNU11 C compiler, `ar` and `nm` available:

```sh
make -C frontends/typescript SDK=/absolute/path/to/ziran JOBS=1
make -C frontends/typescript check SDK=/absolute/path/to/ziran JOBS=1
python3 frontends/typescript/package.py --sdk /absolute/path/to/ziran --jobs 1 --committed
```

There is no stable binary ABI for `Frontend`, `Source` or `Node`: build the
archive against the headers used by its consumer. `frontend.mk` records the
actual header dependencies of every unit and rebuilds when those headers
change. The shared [package builder](../../tools/frontend_package.py) checks
the exact export list in `package.py`, records imports and source/header
hashes, checks that editing a shared header invalidates the archive, and
rejects symbol or header dependencies on any frontend not named in `REQUIRES`.

SDK consumers include `frontend.mk`, remove `$(TYPESCRIPT_FRONTEND_SOURCES)`
from their direct compiler units and link `$(TYPESCRIPT_FRONTEND_ARCHIVE)`
after their compiler objects, after every archive that requires it. The
production source manifest retains these units for existing SDK and Windows
source builds.

`check` builds the actual archive-linked standalone compiler, headless
saved-image consumer and independent specification validator, then runs the
fixtures for this frontend only. From the SDK root, run
`npm run check -- --frontend typescript` to include the portable compiler and
the regressions listed in `tests/sdk/suite.txt`.

To compare the SDK command driver with the standalone images, run

```sh
python3 frontends/typescript/tests/check.py --sdk /absolute/path/to/ziran \
  --validator /absolute/path/to/compiler/build/zx01-check \
  --standalone /absolute/path/to/compiler/build
```

Archive-only outputs and SDK-driver receipts live in `frontends/typescript/build/`.
Temporary object staging lives outside source and is removed after use.

TypeScript and JavaScript are checked separately: `tests/main.ts` covers
interfaces, generics, classes, discriminated unions and nullish coalescing;
`tests/main.mjs` covers untyped closures, destructuring and object rest. Each
validated saved image must print its recorded `.expected` output.

`tests/escapes.ts` exercises regular expression escapes through arrow and template
lookahead alongside division. `tests/default-properties.ts` checks constructor
defaults and instance member types. `tests/reject/` records the diagnostic code
required for each malformed escape or invalid parameter property use; package
checks must reject every case before image generation.
`tests/lookahead.tsx` covers nested JSX, fragments, raw slashes and regex escapes
inside braced expressions without confusing tags with regex literals.

`tests/checking/` checks collection type arguments and contextual nested Map
construction, imported `never` calls, callback capture and user-defined guards.
The paired reject fixtures preserve key/value checking, optional `get` results
and nullable/unknown errors on paths that have not been narrowed.
