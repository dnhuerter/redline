#!/bin/bash
# Builds redline.app next to this script. Needs the Xcode Command Line Tools and Python 3.11 or later.
set -euo pipefail
cd "$(dirname "$0")"
python="${PYTHON:-$(command -v python3)}"
python="$("$python" -c 'import sys, os; print(os.path.realpath(sys.base_prefix + "/bin/python3"))')"
app="redline.app"
new="$(mktemp -d)/$app"
files="$new/Contents/Resources"
mkdir -p "$new/Contents/MacOS" "$files/app"
cp ../{server,store,audio,compare,daw}.py "$files/app/"
cp -R ../web "$files/app/web"
echo "$python" > "$files/python-path"
"$python" -m pip install --quiet --disable-pip-version-check --target "$files/python" -r ../requirements.txt

icons="$(mktemp -d)/redline.iconset"
mkdir "$icons"
swift icon.swift ../web/icon-rl.svg "$icons"
iconutil -c icns "$icons" -o "$files/redline.icns"

cat > "$new/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>redline</string>
<key>CFBundleDisplayName</key><string>redline</string>
<key>CFBundleIdentifier</key><string>local.redline.app</string>
<key>CFBundleExecutable</key><string>redline</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.1.0</string>
<key>CFBundleVersion</key><string>1</string>
<key>CFBundleIconFile</key><string>redline.icns</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSPrincipalClass</key><string>NSApplication</string>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
PLIST
swiftc -O main.swift -o "$new/Contents/MacOS/redline"
codesign --force --sign - "$new"
rm -rf "$app"
mv "$new" "$app"
echo "Done: $PWD/$app"
