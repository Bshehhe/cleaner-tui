# Changelog

All notable project changes are documented here.

## Unreleased

### Added
- Safe mode, enabled by default, moves selected files to the desktop Trash.
- An SVG application logo, also installed as the desktop application icon.

### Added
- File context menu accessible by right-click or the `M` key.
- File-type filters for images, videos, audio, documents, archives, installers, and other files.
- Selection of individual files and bulk selection.
- Confirmation before deleting selected files.
- File deletion logs and error logs.
- Selected-file count and total selected size.

### Safety
- Restrict deletion to regular files located under the scan roots.
- Reject symbolic-link traversal and parent-directory traversal.
- Check filesystem device boundaries before deletion.

### Maintenance
- Add automated safety tests and GitHub Actions checks for Python 3.11–3.14.
- Improve installer, updater, launcher, and uninstaller behavior.

## Initial implementation

- Three scan modes.
- File results table with paths, sizes, and categories.
- Configurable scan depth and automatic scrolling.
- Background scanning with a stop control.
- Update and application-management controls.
