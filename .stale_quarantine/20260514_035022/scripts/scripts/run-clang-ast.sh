#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

CLANGXX="${CLANGXX:-clang++}"
AST_TIMEOUT="${AST_TIMEOUT:-30s}"
AST_FILTER="${AST_FILTER:-linscp}"
OUT_DIR="build/clang_ast"
SNAPSHOT="build/CLANG_AST_SNAPSHOT.txt"
MODE="${1:-selected}"
MAX_LINES="${AST_MAX_LINES:-300}"

if ! command -v "$CLANGXX" >/dev/null 2>&1; then
  echo "[LinSCP AST] clang++ not found. Fedora: sudo dnf install -y clang" >&2
  exit 127
fi

mkdir -p "$OUT_DIR"
: > "$SNAPSHOT"
{
  echo "LinSCP Clang AST Snapshot"
  echo "Generated: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "clang++: $($CLANGXX --version | head -n 1)"
  echo "mode: $MODE"
  echo "filter: $AST_FILTER"
  echo "timeout-per-source: $AST_TIMEOUT"
  echo "stored-lines-per-source: $MAX_LINES"
  echo
} >> "$SNAPSHOT"

if [[ "$MODE" == "--all" || "$MODE" == "all" ]]; then
  mapfile -t SOURCES < <(find src tests -type f -name '*.cpp' | sort)
else
  SOURCES=(
    "src/app/AppCore.cpp"
    "src/app/LinScpCli.cpp"
    "src/core/SessionData.cpp"
  )
fi

STATUS=0
TMP_BASE="${TMPDIR:-/tmp}/linscp_ast_$$"
mkdir -p "$TMP_BASE"
trap 'rm -rf "$TMP_BASE"' EXIT

for src in "${SOURCES[@]}"; do
  [[ -f "$src" ]] || continue
  safe_name="${src//\//_}"
  ast_head_file="$OUT_DIR/${safe_name}.ast-head.txt"
  diag_file="$OUT_DIR/${safe_name}.diag.txt"
  tmp_ast="$TMP_BASE/${safe_name}.ast.txt"
  echo "[LinSCP AST] $src" | tee -a "$SNAPSHOT"
  if command -v timeout >/dev/null 2>&1; then
    AST_CMD=(timeout "$AST_TIMEOUT" "$CLANGXX")
  else
    AST_CMD=("$CLANGXX")
  fi
  if "${AST_CMD[@]}" -std=c++17 -Wall -Wextra -Werror -pedantic -Iinclude -fsyntax-only -Xclang -ast-dump -Xclang -ast-dump-filter="$AST_FILTER" "$src" > "$tmp_ast" 2> "$diag_file"; then
    decl_count=$(grep -Ec 'CXXRecordDecl|FunctionDecl|CXXMethodDecl|NamespaceDecl|EnumDecl' "$tmp_ast" || true)
    bytes=$(wc -c < "$tmp_ast" | tr -d ' ')
    {
      echo "# AST declaration sample for $src"
      echo "# Full dump was generated in a temp folder, summarized here to keep the repo small."
      grep -E 'CXXRecordDecl|FunctionDecl|CXXMethodDecl|NamespaceDecl|EnumDecl' "$tmp_ast" | head -n "$MAX_LINES" || true
    } > "$ast_head_file"
    echo "  ok sample=$ast_head_file diag=$diag_file filter=$AST_FILTER full-bytes=$bytes decl-ish-count=$decl_count" >> "$SNAPSHOT"
  else
    STATUS=1
    echo "  FAILED sample=$ast_head_file diag=$diag_file" >> "$SNAPSHOT"
    sed 's/^/    /' "$diag_file" >> "$SNAPSHOT" || true
  fi
  rm -f "$tmp_ast"
  echo >> "$SNAPSHOT"
done

if [[ $STATUS -eq 0 ]]; then
  echo "[LinSCP AST] snapshot complete: $SNAPSHOT"
else
  echo "[LinSCP AST] snapshot completed with failures: $SNAPSHOT" >&2
fi
exit "$STATUS"
