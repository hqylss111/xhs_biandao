#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
dst="${1:-$PWD/build/编导工作台.app}"
if [[ "$dst" != /*.app || -e "$dst" ]]; then
    echo "请提供一个尚不存在的 .app 绝对路径，以免覆盖已安装版本。" >&2
    exit 2
fi
work="$(mktemp -d "${TMPDIR:-/tmp}/biandao.XXXXXXXX")"
trap 'rm -rf "$work"' EXIT
bundle="$work/编导工作台.app"
content="$bundle/Contents"
mkdir -p "$content/Resources" "$content/MacOS" "$(dirname "$dst")"
cp Info.plist "$content/"
# A fixed list avoids bundling private caches, spreadsheets or keys.
for name in index.html studio.css studio.js skills.js library.js library.css journal.js journal.css cloud.js \
            store.py cloud.py feishu.py sync_rows.py brief_check.py pgy_import.py Collector.js; do
    cp "Resources/$name" "$content/Resources/"
done
flags=(-swift-version 5 -enable-bare-slash-regex -target "$(uname -m)-apple-macos13.0" -module-cache-path "$work/cache")
sources=(App.swift Services.swift Collector/*.swift)
if [[ "${STUDIO_TEST:-0}" == 1 ]]; then
    flags+=(-D UITEST)
    sources+=(tests/StudioTest.swift)
else
    flags+=(-O)
    xcrun swift -module-cache-path "$work/cache" Icon.swift "$work/Studio.iconset"
    /usr/bin/iconutil -c icns -o "$content/Resources/Studio.icns" "$work/Studio.iconset"
fi
xcrun --sdk macosx swiftc "${flags[@]}" "${sources[@]}" -o "$content/MacOS/BiandaoStudio"
/usr/bin/codesign --sign - "$bundle" >/dev/null
/usr/bin/codesign --verify --strict "$bundle"
/usr/bin/ditto "$bundle" "$dst"
echo "$dst"
