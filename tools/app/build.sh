#!/bin/bash
# Compila la interfaz (apps/ui) y arma Uku.app en la raíz del repositorio, con su ícono y el splash.
# Uso: tools/app/build.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="$PWD"
APP="$ROOT/Uku.app"
VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' backend/pyproject.toml)

echo "▸ Interfaz (React + Vite)"
( cd apps/ui && { [ -d node_modules ] || npm ci; } && npm run build >/dev/null )

echo "▸ Uku.app $VERSION"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp docs/img/Uku.icns "$APP/Contents/Resources/Uku.icns"
cp docs/img/uku-splash.png "$APP/Contents/Resources/splash.png"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleDisplayName</key>
	<string>Uku</string>
	<key>CFBundleExecutable</key>
	<string>Uku</string>
	<key>CFBundleIconFile</key>
	<string>Uku</string>
	<key>CFBundleIdentifier</key>
	<string>app.uku.editor</string>
	<key>CFBundleName</key>
	<string>Uku</string>
	<key>CFBundlePackageType</key>
	<string>APPL</string>
	<key>CFBundleShortVersionString</key>
	<string>$VERSION</string>
	<key>CFBundleVersion</key>
	<string>$VERSION</string>
	<key>LSMinimumSystemVersion</key>
	<string>12.0</string>
	<key>NSHighResolutionCapable</key>
	<true/>
	<key>CFBundleDocumentTypes</key>
	<array>
		<dict>
			<key>CFBundleTypeName</key>
			<string>Foto RAW</string>
			<key>CFBundleTypeRole</key>
			<string>Editor</string>
			<key>LSHandlerRank</key>
			<string>Alternate</string>
			<key>LSItemContentTypes</key>
			<array>
				<string>public.camera-raw-image</string>
			</array>
		</dict>
	</array>
</dict>
</plist>
PLIST
swiftc -O tools/app/Uku.swift -o "$APP/Contents/MacOS/Uku" -framework Cocoa -framework WebKit
codesign --force -s - "$APP"
touch "$APP"
echo "Uku.app listo"
