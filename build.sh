#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
# Both apps use the same collector. Never copy a whole resources directory:
# the standalone app needs no library, cloud, or account files.
resources=(Collector.js ProfileNotes.js backfill.py)
sources=(Services.swift Collector/*.swift)
if [[ "${STANDALONE:-0}" == 1 ]]; then
    plist=Standalone.plist
    sources+=(Standalone.swift)
else
    plist=Info.plist
    sources+=(App.swift)
    resources+=(index.html studio.css studio.js skills.js library.js library.css journal.js journal.css cloud.js
                store.py cloud.py feishu.py sync_rows.py brief_check.py pgy_import.py)
fi
app_name="$(/usr/bin/plutil -extract CFBundleName raw -o - "$plist")"
executable="$(/usr/bin/plutil -extract CFBundleExecutable raw -o - "$plist")"
dst="${1:-$PWD/build/$app_name.app}"
if [[ "$dst" != /*.app || -e "$dst" || -L "$dst" ]]; then
    echo "请提供一个尚不存在的 .app 绝对路径，以免覆盖已安装版本。" >&2
    exit 2
fi
work="$(mktemp -d "${TMPDIR:-/tmp}/biandao.XXXXXXXX")"
trap 'rm -rf "$work"' EXIT
bundle="$work/$app_name.app"
content="$bundle/Contents"
mkdir -p "$content/Resources" "$content/MacOS" "$(dirname "$dst")"
cp "$plist" "$content/Info.plist"
for name in "${resources[@]}"; do
    cp "Resources/$name" "$content/Resources/"
done
flags=(-swift-version 5 -enable-bare-slash-regex -target "$(uname -m)-apple-macos13.0" -module-cache-path "$work/cache")
if [[ "${STANDALONE:-0}" == 1 ]]; then
    flags+=(-D STANDALONE)
fi
if [[ "${STUDIO_TEST:-0}" == 1 && "${STANDALONE:-0}" != 1 ]]; then
    flags+=(-D UITEST)
    sources+=(tests/StudioTest.swift)
else
    flags+=(-O)
    xcrun swift -module-cache-path "$work/cache" Icon.swift "$work/Studio.iconset"
    /usr/bin/iconutil -c icns -o "$content/Resources/Studio.icns" "$work/Studio.iconset"
fi
xcrun --sdk macosx swiftc "${flags[@]}" "${sources[@]}" -o "$content/MacOS/$executable"
/usr/bin/codesign --sign - "$bundle" >/dev/null
/usr/bin/codesign --verify --strict "$bundle"
/usr/bin/ditto "$bundle" "$dst"
echo "$dst"
