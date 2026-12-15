#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
work="$(mktemp -d "${TMPDIR:-/tmp}/biandao-test.XXXXXXXX")"
trap 'rm -rf "$work"' EXIT
/usr/bin/python3 -I -B -m unittest discover -s tests
if command -v node >/dev/null; then
    node tests/link-cards.js
    node tests/profile-notes.js
fi
xcrun --sdk macosx swiftc -swift-version 5 -enable-bare-slash-regex \
    -target "$(uname -m)-apple-macos13.0" -module-cache-path "$work/cache" \
    Services.swift Collector/Capture.swift Collector/NoteLinks.swift Collector/Workbook.swift tests/CollectorSmoke.swift -o "$work/CollectorSmoke"
"$work/CollectorSmoke" --model-only "$work/summary.xlsx"
"$work/CollectorSmoke" Resources/Collector.js "$work/collector.xlsx"
mkdir -p "$work/fixture/outputs/随手PO知识库V2"
touch "$work/fixture/studio-fixture"
echo '[{"选题":"S01　示例案例","博主":["示例"],"笔记ID":"000000000000000000000001","观众在等什么":"上脸如何？"}]' > "$work/fixture/outputs/随手PO知识库V2/新版案例.json"
/usr/bin/python3 -I -B Resources/pgy_import.py "$work/collector.xlsx" --root "$work/fixture" --append > "$work/preview.json"
/usr/bin/python3 -I -B -c 'import sys,json; data=json.load(open(sys.argv[1])); assert data["笔记记录"] and data["已配案例"] and data["本地新增快照"]' "$work/preview.json"
STUDIO_TEST=1 ./build.sh "$work/Test.app"
"$work/Test.app/Contents/MacOS/BiandaoStudio" "$work/fixture"
