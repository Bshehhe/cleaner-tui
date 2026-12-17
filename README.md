# Cleaner TUI

<p align="center"><img src="assets/cleaner-tui-logo.svg" alt="Cleaner TUI logo" width="220"></p>

A terminal-based file scanner and cleaner for Linux, built with [Textual](https://github.com/Textualize/textual).

Cleaner TUI scans selected locations, lets you filter and review matching files, and removes only the files you explicitly select and confirm.

> **Safe mode is enabled by default:** files are moved to the desktop Trash so they can usually be restored. If you turn safe mode off, deletion is permanent. Review the selected paths before confirming.

## Features

- Three scan modes: standard cleanup, system temporary/cache locations, and a custom directory.
- File-type filters for images, videos, audio, documents, archives, installers, and other files.
- Configurable scan depth, including unlimited depth.
- Live results table with file paths, sizes, and categories.
- Optional automatic scrolling while scanning.
- Background scanning with a stop control.
- Per-file selection and bulk selection.
- Context menu available by right-click or the `M` key.
- Safe mode is enabled by default and moves selected files to the desktop Trash.
- Optional permanent deletion when safe mode is disabled, with a separate confirmation.
- Update controls, optional automatic update checks, application restart, logs, and uninstall controls.
- Runs as the current user and does not require `sudo`.

## Requirements

- Linux
- Python 3.10 or newer
- Git
- Python `venv` support
- Internet access for the initial installation and updates

The one-line source installer below also requires `curl`. Debian packages include the Python dependencies, and Docker images include the runtime and dependencies.

## Installation

Open a terminal and run:

```bash
curl -fsSLO https://raw.githubusercontent.com/Bshehhe/cleaner-tui/main/install.sh
bash install.sh
```

The installer clones the project into:

```text
~/.local/share/cleaner-tui/app
```

It creates an isolated Python virtual environment, installs the required dependency, adds a launcher at `~/.local/bin/cleaner-tui-launch`, and creates an application-menu entry for the current user.

If `~/.local/bin` is not in your `PATH`, use the full launcher path.

#### Debian package

Download the latest `.deb` from the repository's GitHub Actions package artifact or a published release, then install it with:

```bash
sudo apt install ./cleaner-tui_VERSION_all.deb
```

The package includes its Python dependencies under `/opt/cleaner-tui/vendor`; it does not need a network connection to install those dependencies. APT manages updates and removal.

### Docker

Build the image locally:

```bash
docker build -t cleaner-tui .
```

Run it with your home directory and an optional folder to scan mounted into the container:

```bash
docker run --rm -it \
  --user "$(id -u):$(id -g)" \
  -e HOME=/host-home \
  -v "$HOME:/host-home" \
  -v "$HOME/Downloads:/scan" \
  cleaner-tui
```

Choose `/scan` in Custom directory mode. The mounted home directory makes the user's cache and Trash available to the container. The container does not receive access to host system directories such as `/var/cache`; System locations mode therefore refers to the container, not the host. Only mount folders you intend the cleaner to access.

A published image is available from GitHub Container Registry after a version tag is published:

```bash
docker pull ghcr.io/bshehhe/cleaner-tui:latest
```

### Launch

From a terminal:

```bash
~/.local/bin/cleaner-tui-launch
```

You can also start **Cleaner TUI** from your desktop environment's application menu.

## Updating

By default, Cleaner TUI checks GitHub for updates before starting. If the network or GitHub is unavailable, it continues with the currently installed version.

Updates are applied only when Git can perform a fast-forward update. If dependency installation fails after the code update, the updater attempts to restore the previous code revision and its dependencies.

Automatic update checks can be disabled from the application's **Management** menu. You can also trigger an update check manually from there.

## Uninstallation

For the source installer, use **Management → Uninstall** and confirm. It removes the installed app, launcher, menu entry, icon, settings, cache and logs. Your separate source checkout is left untouched.

For the Debian package, use:

```bash
sudo apt remove --purge cleaner-tui
```

For Docker, stop and remove the container; remove the image separately if it is no longer needed.

## Scan modes

- **Standard cleanup:** scans the user's cache and trash locations.
- **System locations:** scans selected temporary and cache directories such as `/tmp`, `/var/tmp`, `/var/cache`, and the user's cache.
- **Custom directory:** scans a directory selected by the user.

Access permissions depend on the current account. Cleaner TUI does not elevate privileges, and it does not attempt to bypass filesystem permissions.

## Safety notes

- Safe mode is enabled by default and uses the desktop Trash integration.
- In safe mode, existing Trash contents are excluded from the standard cleanup scan to avoid trying to trash them twice. Disable safe mode to scan the Trash for permanent emptying.
- Turning safe mode off permanently deletes files; this cannot be undone.
- Always review the results and selected paths before confirming deletion.
- The deletion routine is restricted to regular files found under the scan roots.
- Symbolic links are not followed during scanning or deletion.
- Safe mode uses the system Trash integration provided by `send2trash`.
- The program does not use `sudo`.
- System cache and temporary directories may contain files currently used by running applications. Removing such files can interrupt those applications or affect their current work.
- Some system files may be visible but cannot be removed by an unprivileged user. This is expected.

## Logs

Application logs are stored under:

```text
~/.local/state/cleaner-tui/
```

The exact location follows the XDG Base Directory specification when `XDG_STATE_HOME` is set.

## Development and tests

Clone the repository:

```bash
git clone https://github.com/Bshehhe/cleaner-tui.git
cd cleaner-tui
```

Create a virtual environment and install dependencies:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Run the application:

```bash
.venv/bin/python main.py
```

Run the automated checks:

```bash
.venv/bin/python -m compileall -q main.py tests
.venv/bin/python -m unittest discover -s tests -v
bash -n install.sh launch.sh update.sh uninstall.sh
```

GitHub Actions runs the compile, safety-test, and shell-syntax checks with Python 3.11, 3.12, 3.13, and 3.14.

## Dependency

- [Textual](https://github.com/Textualize/textual), constrained to the 8.x series.

## Project status

The automated safety tests and CI checks pass. A full manual user-interface test on a clean Linux installation is still required before calling a release stable.

## License

Cleaner TUI is licensed under the [MIT License](LICENSE). You may use, copy, modify, merge, publish, distribute, sublicense, and sell copies of the software, subject to the conditions in the license.
