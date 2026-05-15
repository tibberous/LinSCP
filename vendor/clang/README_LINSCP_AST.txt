LinSCP Clang AST Tooling
========================

This folder keeps the small Clang AST plugin/tool source that was added to the LinSCP repo so future porting passes can use Clang-based structure checks instead of grep-only inspection.

Files
-----
- Makefile: original plugin build file. It expects llvm-config and Clang development headers.
- ngx-ast.cc: small Clang AST plugin source with Apache-2.0 license header. It is kept as a reference/template for LinSCP-specific AST checks.

How LinSCP uses it now
----------------------
The portable workflow is the repo-level script:

    ./scripts/run-clang-ast.sh

or:

    make ast

That script does not require building this plugin. It uses clang++ AST dumps against selected LinSCP C++ translation units and writes reports under:

    reports/clang_ast/
    reports/CLANG_AST_SNAPSHOT.txt

Optional plugin build
---------------------
If llvm-config and matching Clang development headers are installed, the gifted plugin can be built manually:

    cd vendor/clang
    make

On Fedora this usually requires LLVM/Clang development packages. This plugin is not part of the normal LinSCP build yet, because the normal build must stay runnable on a clean user machine.
