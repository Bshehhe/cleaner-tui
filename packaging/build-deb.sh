#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
VERSION="${1:-$(python3 -c 'import re; from pathlib import Path; p=Path("main.py").read_text(); m=re.search(r"VERSION\s*=\s*[\"\x27]([^\"]+)", p); print(m.group(1) if m else "0.1.0")' 2>/dev/null || true)}"
VERSION="${VERSION:-0.1.0}"
ARCH="all"
PACKAGE="cleaner-tui"
BUILD_ROOT="$ROOT/build/deb"
STAGE="$BUILD_ROOT/$PACKAGE"
OUTPUT="$ROOT/dist"

command -v dpkg-deb >/dev/null 2>&1 || { echo "dpkg-deb is required (install dpkg-dev)." >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "Python 3 is required." >&2; exit 1; }

rm -rf "$BUILD_ROOT"
mkdir -p "$STAGE/opt/cleaner-tui/vendor" "$STAGE/usr/bin" \
    "$STAGE/usr/share/applications" "$STAGE/usr/share/icons/hicolor/scalable/apps" \
    "$STAGE/DEBIAN" "$OUTPUT"

python3 -m pip install --disable-pip-version-check --no-compile --no-warn-script-location \
    --target "$STAGE/opt/cleaner-tui/vendor" -r "$ROOT/requirements.txt"

install -m 644 "$ROOT/main.py" "$STAGE/opt/cleaner-tui/main.py"
install -m 644 "$ROOT/requirements.txt" "$STAGE/opt/cleaner-tui/requirements.txt"
cp -a "$ROOT/assets/." "$STAGE/opt/cleaner-tui/assets/"

cat > "$STAGE/opt/cleaner-tui/launch.sh" <<'LAUNCH'
#!/usr/bin/env bash
set -e
export PYTHONPATH="/opt/cleaner-tui/vendor${PYTHONPATH:+:$PYTHONPATH}"
exec python3 /opt/cleaner-tui/main.py "$@"
LAUNCH
cat > "$STAGE/opt/cleaner-tui/update.sh" <<'UPDATE'
#!/usr/bin/env bash
echo "This installation is managed by APT. Use: sudo apt update && sudo apt upgrade"
UPDATE
cat > "$STAGE/opt/cleaner-tui/uninstall.sh" <<'UNINSTALL'
#!/usr/bin/env bash
echo "This installation is managed by APT. Remove it with: sudo apt remove --purge cleaner-tui"
UNINSTALL
chmod 755 "$STAGE/opt/cleaner-tui/"*.sh

cat > "$STAGE/usr/bin/cleaner-tui" <<'LAUNCHER'
#!/usr/bin/env bash
exec /opt/cleaner-tui/launch.sh "$@"
LAUNCHER
chmod 755 "$STAGE/usr/bin/cleaner-tui"

install -m 644 "$ROOT/assets/cleaner-tui-logo.svg" \
    "$STAGE/usr/share/icons/hicolor/scalable/apps/cleaner-tui.svg"
cat > "$STAGE/usr/share/applications/cleaner-tui.desktop" <<'DESKTOP'
[Desktop Entry]
Version=1.0
Type=Application
Name=Cleaner TUI
Comment=Scan and clean files
Exec=cleaner-tui
Icon=cleaner-tui
Terminal=true
Categories=Utility;System;
DESKTOP

cat > "$STAGE/DEBIAN/control" <<CONTROL
Package: cleaner-tui
Version: $VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Maintainer: Cleaner TUI contributors
Depends: python3 (>= 3.10)
Description: Terminal-based file scanner and cleaner
 Cleaner TUI scans selected locations, filters files and lets the user
 review and remove selected regular files.
CONTROL

cat > "$STAGE/DEBIAN/postinst" <<'POSTINST'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t /usr/share/icons/hicolor || true
fi
exit 0
POSTINST
chmod 755 "$STAGE/DEBIAN/postinst"

dpkg-deb --root-owner-group --build "$STAGE" "$OUTPUT/${PACKAGE}_${VERSION}_${ARCH}.deb"
echo "Built: $OUTPUT/${PACKAGE}_${VERSION}_${ARCH}.deb"
