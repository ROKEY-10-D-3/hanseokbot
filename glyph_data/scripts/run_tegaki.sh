#!/usr/bin/env bash
# Generate the 650 Chosun Gungseo glyphs with Tegaki and write a stroke-order report.
#
# usage: scripts/run_tegaki.sh OUT_DIR [tegaki generate options...]
#   adopted:  scripts/run_tegaki.sh outputs/my_run \
#               --reference-datasets punctuation --reference-file data/references/gungseo-sujung-fix2.strokes.json
# env: TEGAKI_DIR (default: tegaki/ next to the repository root, commit bf18556), BUN (default ~/.bun/bin/bun)
#      CHARS (default: the 650 chars of data/chosun_gs/glyphData.json), e.g. CHARS=곽샘톰 for glyphs outside the 650
# stroke-order-report accepts only reference options; with --ink-* options the report step is skipped.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TEGAKI_DIR="${TEGAKI_DIR:-$ROOT/../../tegaki}"
BUN="${BUN:-$HOME/.bun/bin/bun}"
OUT="$(realpath -m "$1")"; shift
[ -e "$OUT" ] && { echo "output exists: $OUT (choose a new directory)" >&2; exit 1; }
FONT="$ROOT/data/chosun_gs/chosun.ttf"
[ -f "$FONT" ] || { echo "missing font: $FONT (see README: 입력 준비)" >&2; exit 1; }
CHARS="${CHARS:-$(python3 -c "import json,sys;print(''.join(json.load(open(sys.argv[1]))))" "$ROOT/data/chosun_gs/glyphData.json")}"
ARGS=()
for a in "$@"; do  # resolve relative file paths against the project root (tegaki runs in its own directory)
  if [ -f "$ROOT/$a" ]; then ARGS+=("$ROOT/$a"); else ARGS+=("$a"); fi
done
mkdir -p "$OUT"
{ echo "tegaki_commit: $(git -C "$TEGAKI_DIR" rev-parse HEAD)"; echo "font_sha256: $(sha256sum "$FONT" | cut -d' ' -f1)"
  echo "chars: ${#CHARS} $([ ${#CHARS} -le 100 ] && echo "$CHARS")"; echo "args: ${ARGS[*]}"; date -Iseconds; } > "$OUT/RUN.txt"
cd "$TEGAKI_DIR"
"$BUN" start generate --font-file "$FONT" -c "$CHARS" "${ARGS[@]}" -o "$OUT" > "$OUT/generate.log" 2>&1
if printf '%s\n' "${ARGS[@]}" | grep -q -- '^--ink-\|^--continuation\|^--extraction'; then
  echo "report skipped (extraction options)" >> "$OUT/RUN.txt"
else
  "$BUN" start stroke-order-report --font-file "$FONT" -c "$CHARS" "${ARGS[@]}" \
    -j "$OUT/stroke_order_report.json" > "$OUT/stroke_order_report.txt" 2>&1
fi
echo "done: $OUT"
