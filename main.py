import os
import stat
import subprocess
import threading
from pathlib import Path

from send2trash import send2trash

from textual import work
from textual.events import MouseDown
from textual.app import App, ComposeResult
from textual.containers import Vertical, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Header, Footer, Button, Static, DataTable, Input, LoadingIndicator, Switch, Select


FILE_FILTERS = {
    "all": ("All files", None),
    "photos": ("Images", {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".svg", ".raw", ".cr2", ".nef", ".arw", ".dng"}),
    "videos": ("Videos", {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".3gp", ".ts"}),
    "audio": ("Audio", {".mp3", ".wav", ".flac", ".aac", ".ogg", ".opus", ".m4a", ".wma", ".mid", ".midi"}),
    "documents": ("Documents", {".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".xls", ".xlsx", ".ods", ".csv", ".ppt", ".pptx", ".odp"}),
    "archives": ("Archives", {".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz", ".zst", ".tgz"}),
    "installers": ("Installers", {".deb", ".rpm", ".appimage", ".sh", ".run", ".bin", ".exe", ".msi", ".apk", ".jar", ".flatpak"}),
}
KNOWN_EXTENSIONS = set().union(*(extensions for _, extensions in FILE_FILTERS.values() if extensions))


def safe_unlink_under_root(root_fd, relative, device):
    """Deletes only a regular file through an open root directory descriptor."""
    if not relative.parts or any(part in ("", ".", "..") for part in relative.parts):
        raise ValueError("Invalid relative path")

    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise OSError("This platform does not support safe directory traversal")

    nofollow = os.O_NOFOLLOW
    directory_flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_CLOEXEC", 0)
        | nofollow
    )
    parent_fd = os.dup(root_fd)
    try:
        for component in relative.parts[:-1]:
            next_fd = os.open(component, directory_flags, dir_fd=parent_fd)
            if os.fstat(next_fd).st_dev != device:
                os.close(next_fd)
                raise ValueError("Directory is on a different filesystem")
            os.close(parent_fd)
            parent_fd = next_fd

        filename = relative.parts[-1]
        info = os.stat(filename, dir_fd=parent_fd, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Not a regular file")
        if info.st_dev != device:
            raise ValueError("File is on a different filesystem")

        os.unlink(filename, dir_fd=parent_fd)
        return info.st_size
    finally:
        os.close(parent_fd)


def move_to_trash_under_root(root, path, device):
    """Move one regular file under root to the desktop trash."""
    root = Path(root).resolve(strict=True)
    path = Path(path)
    try:
        relative = path.relative_to(root)
    except ValueError as error:
        raise ValueError("File is outside the scan directory") from error
    if not relative.parts or any(part in ("", ".", "..") for part in relative.parts):
        raise ValueError("Invalid relative path")

    trash_base = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "Trash"
    for trash_subdir in (trash_base / "files", trash_base / "info"):
        try:
            path.relative_to(trash_subdir.resolve(strict=False))
        except ValueError:
            continue
        raise ValueError("File is already in the Trash")

    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Not a regular file")
    if info.st_dev != device:
        raise ValueError("File is on a different filesystem")
    path.resolve(strict=True).relative_to(root)
    send2trash(str(path))
    return info.st_size


def self_cleanup_size(path):
    """Calculate regular-file bytes under a cache directory without following symlinks."""
    total = 0
    for current, dirs, files in os.walk(path, topdown=True, followlinks=False):
        dirs[:] = [
            name for name in dirs
            if not (Path(current) / name).is_symlink()
        ]
        for name in files:
            candidate = Path(current) / name
            try:
                info = os.lstat(candidate)
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
            except OSError:
                continue
    return total


def format_size(size):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


class ConfirmDeleteScreen(ModalScreen[bool]):
    CSS = """
    ConfirmDeleteScreen { align: center middle; background: $background 70%; }
    #confirm-box { width: 70; height: auto; max-height: 80%; padding: 1 2; border: round $error; background: $surface; }
    #confirm-buttons { height: 3; margin-top: 1; align: center middle; }
    #confirm-buttons Button { margin: 0 1; width: 1fr; }
    """

    def __init__(self, message: str):
        super().__init__()
        self.message = message

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-box"):
            yield Static(self.message)
            with Horizontal(id="confirm-buttons"):
                yield Button("CANCEL", id="cancel")
                yield Button("CONFIRM", id="confirm", variant="error")

    def on_button_pressed(self, event: Button.Pressed):
        self.dismiss(event.button.id == "confirm")


class FileContextMenuScreen(ModalScreen[str | None]):
    CSS = """
    FileContextMenuScreen { align: center middle; background: $background 65%; }
    #file-menu { width: 46; height: auto; padding: 1 2; border: round $primary; background: $surface; }
    #file-menu Button { width: 1fr; margin: 1 0 0 0; }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="file-menu"):
            yield Static("FILE ACTIONS")
            yield Button("☑  Select / deselect", id="toggle")
            yield Button("🗑  Delete this file", id="delete", variant="error")
            yield Button("Close", id="cancel")

    def on_button_pressed(self, event: Button.Pressed):
        self.dismiss(None if event.button.id == "cancel" else event.button.id)


class SelfCleanupScreen(ModalScreen[bool]):
    CSS = """
    SelfCleanupScreen { align: center middle; background: $background 70%; }
    #self-cleanup-box { width: 90%; height: 85%; padding: 1 2; border: round $primary; background: $surface; }
    #self-cleanup-preview { height: 1fr; overflow-y: auto; }
    #self-cleanup-buttons { height: 3; align: center middle; }
    #self-cleanup-buttons Button { width: 1fr; margin: 0 1; }
    """

    def __init__(self, targets):
        super().__init__()
        self.targets = targets

    def compose(self) -> ComposeResult:
        total = sum(size for _, size in self.targets)
        with Vertical(id="self-cleanup-box"):
            yield Static("MULTIBOX / CLEANER SELF-CLEANUP")
            if self.targets:
                yield Static(
                    f"Found {len(self.targets)} safe-to-remove cache/temp items. "
                    f"Total: {format_size(total)}.\n"
                    "The items below will be moved to the desktop Trash."
                )
                lines = [
                    f"{format_size(size):>10}  {path.name}"
                    for path, size in self.targets[:150]
                ]
                if len(self.targets) > 150:
                    lines.append(f"... and {len(self.targets) - 150} more items")
                yield Static("\\n".join(lines), markup=False, id="self-cleanup-preview")
            else:
                yield Static("Nothing to clean. No temporary files or application caches were found.")
                yield Static("", id="self-cleanup-preview")
            with Horizontal(id="self-cleanup-buttons"):
                yield Button("MOVE TO TRASH", id="clean", variant="warning", disabled=not self.targets)
                yield Button("CANCEL", id="cancel")

    def on_button_pressed(self, event: Button.Pressed):
        self.dismiss(event.button.id == "clean")


class ManagementScreen(ModalScreen[str | None]):
    def __init__(self, auto_update: bool):
        super().__init__()
        self.auto_update = auto_update

    CSS = 'ManagementScreen { align: center middle; } #management-box { width: 50; height: auto; padding: 1 2; border: round $primary; background: $surface; } #management-box Button { width: 1fr; margin: 1 0 0 0; }'
    def compose(self) -> ComposeResult:
        with Vertical(id='management-box'):
            yield Static('MULTIBOX / CLEANER SETTINGS')
            yield Button('Check for updates now', id='update', variant='success')
            yield Button(('Automatic updates: ON' if self.auto_update else 'Automatic updates: OFF'), id='auto_update')
            yield Button('Restart', id='restart')
            yield Button('Show error log', id='logs')
            yield Button('Clean application files', id='clean_app', variant='warning')
            yield Button('Uninstall application', id='uninstall', variant='error')
            yield Button('Close', id='close')
    def on_button_pressed(self, event: Button.Pressed):
        self.dismiss(None if event.button.id == 'close' else event.button.id)

class LogsScreen(ModalScreen[None]):
    CSS = 'LogsScreen { align: center middle; } #logs-box { width: 90%; height: 85%; padding: 1 2; border: round $primary; background: $surface; } #logs-text { height: 1fr; overflow-y: auto; } #logs-box Button { width: 20; margin-top: 1; }'
    def __init__(self, content: str):
        super().__init__()
        self.content = content
    def compose(self) -> ComposeResult:
        with Vertical(id='logs-box'):
            yield Static('MULTIBOX / CLEANER LOG')
            yield Static(self.content, markup=False, id='logs-text')
            yield Button('Close', id='close')
    def on_button_pressed(self, event: Button.Pressed):
        self.dismiss()

class HomeScreen(ModalScreen[str | None]):
    """First screen shown by Multibox. Cleaner remains the only available tool."""

    CSS = """
    HomeScreen {
        align: center middle;
        background: #10151c;
    }
    #home-shell {
        width: 76;
        max-width: 92%;
        height: auto;
        padding: 2 3;
        border: round #398b70;
        background: #17232b;
    }
    #home-brand {
        height: 3;
        content-align: center middle;
        text-style: bold;
        color: #d9eee7;
    }
    #home-tagline {
        height: 2;
        content-align: center middle;
        color: #9aada8;
        margin-bottom: 2;
    }
    #tool-card {
        height: auto;
        padding: 1 2;
        border: round #398b70;
        background: #101c22;
    }
    #tool-name {
        text-style: bold;
        color: #69d6a8;
    }
    #tool-description {
        color: #c2d2ce;
        margin-top: 1;
        margin-bottom: 1;
    }
    #open-cleaner {
        width: 100%;
        margin-top: 1;
    }
    #home-hint {
        height: 2;
        content-align: center middle;
        color: #718780;
        margin-top: 1;
    }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="home-shell"):
            yield Static("MULTIBOX", id="home-brand")
            yield Static("One toolbox. Your tools in one place.", id="home-tagline")
            with Vertical(id="tool-card"):
                yield Static("01  /  CLEANER", id="tool-name")
                yield Static(
                    "Find unnecessary files, review the results, and move selected items to Trash.",
                    id="tool-description",
                )
                yield Button("OPEN CLEANER  →", id="open-cleaner", variant="success")
            yield Static("↑ / ↓  Navigate     ENTER  Open Cleaner     ESC  Return", id="home-hint")

    def on_mount(self):
        self.query_one("#open-cleaner", Button).focus()

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "open-cleaner":
            self.dismiss("cleaner")


class CleanerApp(App):
    BINDINGS = [("m", "show_context_menu", "File menu"), ("space", "toggle_current", "Select file"), ("escape", "go_home", "Home")]
    TITLE = "MULTIBOX"
    SUB_TITLE = "Your tools in one place"

    CSS = """
    Screen { background: #10151c; }
    #top {
        height: auto;
        max-height: 45%;
        overflow-y: auto;
        border: round #398b70;
        padding: 1 2;
        margin: 1;
    }
    .mode-row { height: 3; padding: 0 1; border-bottom: solid #283b40; }
    .mode-row Static { width: 1fr; content-align: left middle; }
    Switch { margin-left: 2; }
    #custom_path { margin-top: 1; }
    #controls, #delete-controls { height: 3; align: center middle; margin-top: 1; }
    #controls Button, #delete-controls Button { width: 1fr; margin: 0 1; }
    .filter-select { width: 100%; margin-top: 1; }
    Select { border: round #398b70; background: #17232b; color: #d9eee7; }
    Select:focus { border: round #69d6a8; }
    #status { height: 2; color: #69d6a8; padding: 0 1; }
    #stats { height: 2; padding: 0 1; }
    #files {
        height: 1fr;
        min-height: 8;
        border: round #398b70;
        margin: 0 1;
    }
    #loader { height: 1; }
    #github-test { height: 1; color: #e5b85c; content-align: center middle; }
    #keyboard-help { height: 1; color: #9aada8; padding: 0 1; }
    """

    def __init__(self):
        super().__init__()
        self.stop_event = None
        self.scanning = False
        self.deleting = False
        self.file_sizes = {}
        self.selected = set()
        self.scan_roots = []
        self.select_column = None
        self.file_filter = 'all'
        self.scan_mode = "mode1"
        self.safe_mode = True

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="top"):
            yield Static("MULTIBOX  /  CLEANER")
            yield Static("SCAN MODE")
            yield Select(
                [
                    ("01  Standard cleanup", "mode1"),
                    ("02  System locations", "mode2"),
                    ("03  Custom directory", "mode3"),
                ],
                value="mode1", allow_blank=False, id="scan-mode", classes="filter-select",
            )
            yield Static("FILE TYPE")
            yield Select(
                [(label, key) for key, (label, _) in FILE_FILTERS.items()] + [("Other", "other")],
                value="all", allow_blank=False, id="file-filter", classes="filter-select",
            )
            yield Static("SCAN DEPTH")
            yield Select(
                [("1 level", "1"), ("2 levels", "2"), ("3 levels", "3"), ("5 levels", "5"), ("Custom", "custom"), ("Unlimited", "0")],
                value="0", allow_blank=False, id="scan-depth", classes="filter-select",
            )
            yield Input(value="4", placeholder="Depth (for example, 4)", id="custom-depth", classes="filter-select")
            with Horizontal(classes="mode-row"):
                yield Static("Auto-scroll results")
                yield Switch(value=True, id="autoscroll")
            with Horizontal(classes="mode-row"):
                yield Static("Safe mode (move files to Trash)")
                yield Switch(value=True, id="safemode")
            yield Input(placeholder="Path to custom directory...", id="custom_path")
            with Horizontal(id="controls"):
                yield Button("▶ SCAN", id="start", variant="success")
                yield Button("■ STOP", id="stop", variant="error")
                yield Button("⌂ HOME", id="home")
                yield Button("⚙ MANAGEMENT", id="manage")
                yield Button("⏻ EXIT", id="exit")
            with Horizontal(id="delete-controls"):
                yield Button("DELETE SELECTED", id="delete-selected", variant="warning")
                yield Button("DELETE ALL", id="delete-all", variant="error")
            yield Static("● READY", id="status")
            yield LoadingIndicator(id="loader")
            yield Static("Files: 0  |  Selected: 0  |  Size: 0 B", id="stats")
            yield Static("↑ / ↓ Navigate  •  ENTER Activate  •  SPACE Select file  •  ESC Home  •  M Optional file menu", id="keyboard-help")
        yield DataTable(id="files")
        yield Static("GITHUB UPDATE TEST", id="github-test")
        yield Footer()

    def on_mount(self):
        table = self.query_one("#files", DataTable)
        self.select_column = table.add_columns("✓", "File path", "Size", "Category", "Directory tree")[0]
        table.cursor_type = "row"
        self.query_one("#loader").display = False
        self.query_one("#custom-depth", Input).display = False
        self.query_one("#stop").disabled = True
        self.query_one("#delete-selected").disabled = True
        self.query_one("#delete-all").disabled = True
        self.push_screen(HomeScreen())

    def on_key(self, event):
        key = event.key
        focused = self.focused

        # In an open Select, arrow keys should move through the options.
        if isinstance(focused, Select) and getattr(focused, "expanded", False):
            return

        # In the table, arrow keys move the cursor between files.
        if isinstance(focused, DataTable):
            return

        if key in ("up", "down"):
            controls = [
                widget for widget in self.query("Select, Switch, Input, Button, DataTable")
                if widget.display and not widget.disabled
            ]
            if not controls:
                return
            try:
                index = controls.index(focused)
            except ValueError:
                index = -1 if key == "down" else 0
            step = 1 if key == "down" else -1
            self.set_focus(controls[(index + step) % len(controls)])
            event.stop()

    def on_switch_changed(self, event: Switch.Changed):
        if event.switch.id == "autoscroll":
            return
        if event.switch.id == "safemode":
            if self.deleting:
                event.switch.value = self.safe_mode
                return
            self.safe_mode = event.value

    def action_go_home(self):
        if not isinstance(self.screen, HomeScreen):
            self.push_screen(HomeScreen())

    def on_button_pressed(self, event: Button.Pressed):
        button = event.button.id
        if button == "start":
            self.start_scan()
        elif button == "stop" and self.stop_event:
            self.stop_event.set()
            self.set_status("Stopping scan...")
        elif button == "manage":
            self.open_management()
        elif button == "home":
            self.push_screen(HomeScreen())
        elif button == "exit":
            if self.stop_event:
                self.stop_event.set()
            self.exit()
        elif button == "delete-selected":
            self.confirm_delete(True)
        elif button == "delete-all":
            self.confirm_delete(False)


    def auto_update_enabled(self):
        config = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "cleaner-tui" / "auto-update"
        try:
            return not config.exists() or config.read_text(encoding="utf-8").strip() != "0"
        except OSError:
            return True

    def open_management(self):
        self.push_screen(ManagementScreen(self.auto_update_enabled()), self.handle_management_action)

    def handle_management_action(self, action):
        if action == 'update':
            self.run_update()
        elif action == 'auto_update':
            self.toggle_auto_update()
        elif action == 'restart':
            self.exit(result='restart')
        elif action == 'logs':
            self.show_logs()
        elif action == 'clean_app':
            self.open_self_cleanup()
        elif action == 'uninstall':
            self.push_screen(
                ConfirmDeleteScreen("This will remove the installed Cleaner TUI, its menu entry, desktop shortcut, launcher, icon, settings, cache and logs. Your separate source-code checkout will remain untouched. Continue?"),
                self.confirm_uninstall,
            )

    def find_self_cleanup_targets(self):
        """Find disposable app-local caches and temporary files only."""
        root = Path(__file__).resolve().parent
        cache_dirs = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
        temp_suffixes = {".pyc", ".pyo", ".tmp", ".temp", ".bak", ".old"}
        targets = []

        for current, dirs, files in os.walk(root, topdown=True, followlinks=False):
            dirs.sort()
            files.sort()
            current_path = Path(current)
            kept_dirs = []
            for name in dirs:
                candidate = current_path / name
                if name in {".git", ".venv"} or candidate.is_symlink():
                    continue
                if name in cache_dirs:
                    targets.append((candidate, self_cleanup_size(candidate)))
                else:
                    kept_dirs.append(name)
            dirs[:] = kept_dirs

            for name in files:
                candidate = current_path / name
                try:
                    info = os.lstat(candidate)
                except OSError:
                    continue
                if stat.S_ISREG(info.st_mode) and candidate.suffix.lower() in temp_suffixes:
                    targets.append((candidate, info.st_size))

        return sorted(targets, key=lambda item: str(item[0]))

    def open_self_cleanup(self):
        if self.scanning or self.deleting:
            self.set_status("Wait until the current operation finishes.")
            return
        targets = self.find_self_cleanup_targets()
        self.push_screen(
            SelfCleanupScreen(targets),
            lambda confirmed: self.confirm_self_cleanup(targets) if confirmed else None,
        )

    def confirm_self_cleanup(self, targets):
        if not targets:
            return
        total = sum(size for _, size in targets)
        message = (
            f"Move {len(targets)} application cache/temp items "
            f"({format_size(total)}) to the desktop Trash?\\n\\n"
            "The virtual environment, Git repository, settings and logs are excluded."
        )
        self.push_screen(
            ConfirmDeleteScreen(message),
            lambda confirmed: self.run_self_cleanup(targets) if confirmed else None,
        )

    @work(thread=True, exclusive=True)
    def run_self_cleanup(self, targets):
        root = Path(__file__).resolve().parent
        moved = 0
        freed = 0
        errors = []
        for path, _size in targets:
            try:
                path = Path(path)
                path.relative_to(root)
                info = os.lstat(path)
                if stat.S_ISLNK(info.st_mode):
                    raise ValueError("Symbolic links are not eligible")
                if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                    raise ValueError("Not a regular file or directory")
                resolved = path.resolve(strict=True)
                resolved.relative_to(root)
                send2trash(str(path))
                moved += 1
                freed += _size
            except FileNotFoundError:
                continue
            except (OSError, ValueError) as error:
                errors.append(f"{path}: {error}")

        self.call_from_thread(self.finish_self_cleanup, moved, freed, errors)

    def finish_self_cleanup(self, moved, freed, errors):
        self.set_status(
            f"Application cleanup: {moved} items moved to Trash | "
            f"{format_size(freed)} | Errors: {len(errors)}"
        )
        if errors:
            state_dir = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "cleaner-tui"
            try:
                state_dir.mkdir(parents=True, exist_ok=True)
                with (state_dir / "errors.log").open("a", encoding="utf-8") as log:
                    log.write("\\n".join(errors) + "\\n")
            except OSError:
                pass

    def toggle_auto_update(self):
        config = Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config'))) / 'cleaner-tui' / 'auto-update'
        current = self.auto_update_enabled()
        try:
            config.parent.mkdir(parents=True, exist_ok=True)
            temp = config.with_suffix('.tmp')
            temp.write_text('0' if current else '1', encoding='utf-8')
            temp.replace(config)
            self.set_status('Automatic update checks disabled.' if current else 'Automatic update checks enabled.')
            self.open_management()
        except OSError as error:
            self.set_status(f'Could not save settings: {error}')

    def confirm_uninstall(self, confirmed):
        if not confirmed:
            return
        self.exit(result='uninstall')

    @work(thread=True, exclusive=True)
    def run_update(self):
        script = Path(__file__).resolve().parent / 'update.sh'
        try:
            result = subprocess.run(['bash', str(script)], cwd=script.parent, capture_output=True, text=True)
            output = (result.stdout + chr(10) + result.stderr).strip()
        except Exception as error:
            output = str(error)
        self.call_from_thread(self.finish_update, output)

    def finish_update(self, output):
        self.set_status(output.splitlines()[0][:120] if output else 'Update check completed.')
        self.push_screen(LogsScreen(output or 'Update check completed.'))

    def show_logs(self):
        state_dir = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "cleaner-tui"
        sections = []
        for filename in ("errors.log", "deletions.log"):
            path = state_dir / filename
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                body = chr(10).join(lines[-80:]) if lines else "Nothing here yet."
            except FileNotFoundError:
                body = "The log file has not been created yet."
            except OSError as error:
                body = f"Could not read log: {error}"
            sections.append(f"--- {filename} ---" + chr(10) + body)
        self.push_screen(LogsScreen((chr(10) + chr(10)).join(sections)))

    def on_select_changed(self, event: Select.Changed):
        if event.value is Select.BLANK:
            return
        if event.select.id == "file-filter":
            self.set_file_filter(event.value)
        elif event.select.id == "scan-mode":
            if self.scanning or self.deleting:
                event.select.value = self.scan_mode
            else:
                self.scan_mode = event.value
        elif event.select.id == "scan-depth":
            custom_input = self.query_one("#custom-depth", Input)
            custom_input.display = event.value == "custom"

    def set_file_filter(self, filter_id):
        if self.scanning or self.deleting or (filter_id not in FILE_FILTERS and filter_id != "other"):
            self.query_one("#file-filter", Select).value = self.file_filter
            return
        self.file_filter = filter_id
        label = "Other" if filter_id == "other" else FILE_FILTERS[filter_id][0]
        self.set_status(f"File filter: {label}")

    def on_mouse_down(self, event: MouseDown):
        if event.button != 3 or self.scanning or self.deleting:
            return
        table = self.query_one("#files", DataTable)
        if event.widget is not table or table.row_count == 0:
            return
        row = table.hover_coordinate.row
        if 0 <= row < table.row_count:
            table.move_cursor(row=row)
            self.open_file_context_menu()

    def action_show_context_menu(self):
        self.open_file_context_menu()

    def open_file_context_menu(self):
        if self.scanning or self.deleting:
            return
        table = self.query_one("#files", DataTable)
        if table.cursor_row is None or table.row_count == 0:
            self.set_status("Select a file in the table first.")
            return
        try:
            path = str(table.get_row_at(table.cursor_row)[1])
        except (IndexError, TypeError):
            return
        if path not in self.file_sizes:
            return
        self.push_screen(
            FileContextMenuScreen(),
            lambda action: self.handle_file_context_action(action, path),
        )

    def handle_file_context_action(self, action, path):
        if action == "toggle" and path in self.file_sizes:
            if path in self.selected:
                self.selected.remove(path)
                mark = "☐"
            else:
                self.selected.add(path)
                mark = "☑"
            self.query_one("#files", DataTable).update_cell(path, self.select_column, mark)
            self.update_stats()
        elif action == "delete" and path in self.file_sizes:
            self.confirm_delete_file(path)

    def confirm_delete_file(self, path):
        size = self.file_sizes.get(path)
        if size is None:
            return
        message = (
            ("The following file will be moved to the Trash:\n" if self.safe_mode else "The following file will be permanently deleted:\n")
            + f"{path}\n"
            + f"Size: {format_size(size)}.\n\n"
            + ("You can usually restore it from the Trash. Continue?" if self.safe_mode else "This action cannot be undone. Continue?")
        )
        self.push_screen(
            ConfirmDeleteScreen(message),
            lambda ok: self.begin_delete([path]) if ok else None,
        )

    def on_data_table_cell_selected(self, event: DataTable.CellSelected):
        if event.data_table.id == "files":
            self.action_toggle_current()

    def action_toggle_current(self):
        if self.scanning or self.deleting:
            return
        table = self.query_one("#files", DataTable)
        if table.cursor_row is None:
            return
        try:
            path = str(table.get_row_at(table.cursor_row)[1])
        except (IndexError, TypeError):
            return
        if path not in self.file_sizes:
            return
        if path in self.selected:
            self.selected.remove(path)
            mark = "☐"
        else:
            self.selected.add(path)
            mark = "☑"
        table.update_cell(path, self.select_column, mark)
        self.update_stats()

    def set_status(self, message):
        self.query_one("#status", Static).update(message)

    def update_stats(self):
        total = sum(self.file_sizes.values())
        selected_size = sum(self.file_sizes.get(p, 0) for p in self.selected)
        self.query_one("#stats", Static).update(
            f"Files: {len(self.file_sizes)}  |  Selected: {len(self.selected)} ({format_size(selected_size)})  |  Size: {format_size(total)}"
        )
        self.query_one("#delete-selected").disabled = not self.selected or self.scanning or self.deleting
        self.query_one("#delete-all").disabled = not self.file_sizes or self.scanning or self.deleting

    def start_scan(self):
        if self.scanning or self.deleting:
            return
        mode = self.query_one("#scan-mode", Select).value
        if mode not in ("mode1", "mode2", "mode3"):
            self.set_status("Select a scan mode first.")
            return
        if mode == "mode1":
            paths = [Path.home() / ".cache"]
            if not self.safe_mode:
                paths.extend([Path.home() / ".local/share/Trash/files", Path.home() / ".local/share/Trash/info"])
            title = "Standard cleanup"
        elif mode == "mode2":
            paths = [Path("/tmp"), Path("/var/tmp"), Path("/var/cache"), Path.home() / ".cache"]
            title = "System scan"
        else:
            raw = self.query_one("#custom_path", Input).value.strip()
            if not raw:
                self.set_status("Enter a directory path.")
                return
            path = Path(raw).expanduser()
            try:
                if not path.is_dir():
                    self.set_status("Directory not found.")
                    return
            except OSError:
                self.set_status("Directory access denied.")
                return
            paths, title = [path], "Custom scan"

        depth_value = self.query_one("#scan-depth", Select).value
        if depth_value == "custom":
            raw_depth = self.query_one("#custom-depth", Input).value.strip()
            if not raw_depth.isdigit() or int(raw_depth) < 1:
                self.set_status("Enter a custom depth as an integer greater than or equal to 1.")
                return
            max_depth = int(raw_depth)
        else:
            max_depth = int(depth_value)

        self.query_one("#files", DataTable).clear()
        self.file_sizes.clear()
        self.selected.clear()
        self.scan_roots = list(paths)
        self.update_stats()
        self.scanning = True
        self.stop_event = threading.Event()
        self.query_one("#start").disabled = True
        self.query_one("#stop").disabled = False
        self.query_one("#scan-mode", Select).disabled = True
        self.query_one("#loader").display = True
        self.query_one("#scan-depth", Select).disabled = True
        self.query_one("#custom-depth", Input).disabled = True
        filter_id = self.file_filter
        filter_label = "Other" if filter_id == "other" else FILE_FILTERS[filter_id][0]
        self.set_status(f"Scanning: {title} | {filter_label}")
        self.scan_files(paths, title, self.stop_event, filter_id, max_depth)

    def add_batch(self, rows, count, total_size):
        table = self.query_one("#files", DataTable)
        for path, size, category, tree_label in rows:
            self.file_sizes[path] = size
            table.add_row("☐", path, format_size(size), category, tree_label, key=path)
        if self.query_one("#autoscroll", Switch).value:
            self.call_after_refresh(self.scroll_files_to_bottom)
        self.update_stats()
        self.set_status(f"Files found: {count}")

    def scroll_files_to_bottom(self):
        """Scroll the results table after Textual has laid out newly added rows."""
        if not self.is_mounted or not self.query_one("#autoscroll", Switch).value:
            return
        table = self.query_one("#files", DataTable)
        table.scroll_end(animate=False)

    @work(thread=True, exclusive=True)
    def scan_files(self, paths, title, stop_event, filter_id, max_depth):
        count = total_size = errors = 0
        batch = []
        stopped = False
        for root in paths:
            if stop_event.is_set():
                stopped = True
                break
            try:
                root = root.resolve(strict=True)
                if not root.is_dir():
                    continue
                root_device = root.stat().st_dev
            except OSError:
                errors += 1
                continue

            def walk_error(_error):
                nonlocal errors
                errors += 1

            for current, dirs, files in os.walk(root, followlinks=False, onerror=walk_error):
                dirs.sort()
                files.sort()
                current_depth = len(Path(current).relative_to(root).parts)
                # Level 1 scans only the root directory contents; level 2 also scans its subdirectories.
                if max_depth and current_depth >= max_depth - 1:
                    dirs[:] = []
                if stop_event.is_set():
                    stopped = True
                    break
                current_path = Path(current)
                safe_dirs = []
                for directory in dirs:
                    candidate = current_path / directory
                    try:
                        if candidate.is_symlink() or candidate.stat().st_dev != root_device:
                            continue
                        candidate.resolve(strict=True).relative_to(root)
                        safe_dirs.append(directory)
                    except (OSError, ValueError):
                        continue
                dirs[:] = safe_dirs
                for name in files:
                    if stop_event.is_set():
                        stopped = True
                        break
                    path = current_path / name
                    try:
                        info = os.lstat(path)
                        if not stat.S_ISREG(info.st_mode) or info.st_dev != root_device:
                            continue
                        path.resolve(strict=True).relative_to(root)
                        size = info.st_size
                    except (OSError, ValueError):
                        errors += 1
                        continue
                    suffix = path.suffix.lower()
                    if filter_id == "other":
                        if suffix in KNOWN_EXTENSIONS:
                            continue
                    elif filter_id != "all" and suffix not in FILE_FILTERS[filter_id][1]:
                        continue

                    count += 1
                    total_size += size
                    if "Trash" in path.parts:
                        category = "Trash"
                    elif str(path).startswith("/var/"):
                        category = "System cache"
                    elif suffix in FILE_FILTERS["photos"][1]:
                        category = "Images"
                    elif suffix in FILE_FILTERS["videos"][1]:
                        category = "Videos"
                    elif suffix in FILE_FILTERS["audio"][1]:
                        category = "Audio"
                    elif suffix in FILE_FILTERS["documents"][1]:
                        category = "Document"
                    elif suffix in FILE_FILTERS["archives"][1]:
                        category = "Archive"
                    elif suffix in FILE_FILTERS["installers"][1]:
                        category = "Installer"
                    else:
                        category = "Other file"
                    relative = path.relative_to(root)
                    tree_label = "  " * (len(relative.parts) - 1) + ("└── " if name == files[-1] else "├── ") + name
                    batch.append((str(path), size, category, tree_label))
                    if len(batch) >= 50:
                        self.call_from_thread(self.add_batch, batch.copy(), count, total_size)
                        batch.clear()
                if stopped:
                    break
            if stopped:
                break
        if batch:
            self.call_from_thread(self.add_batch, batch.copy(), count, total_size)
        self.call_from_thread(self.finish_scan, count, total_size, errors, stopped, title)

    def finish_scan(self, count, total_size, errors, stopped, title):
        self.scanning = False
        self.stop_event = None
        self.query_one("#loader").display = False
        self.query_one("#start").disabled = False
        self.query_one("#stop").disabled = True
        self.query_one("#scan-mode", Select).disabled = False
        self.query_one("#scan-depth", Select).disabled = False
        self.query_one("#custom-depth", Input).disabled = False
        status = "SCAN STOPPED" if stopped else "SCAN COMPLETE"
        self.set_status(f"{status} | {title} | Access errors: {errors}")
        self.update_stats()

    def confirm_delete(self, selected_only):
        if self.scanning or self.deleting:
            return
        paths = sorted(self.selected if selected_only else self.file_sizes.keys())
        if not paths:
            self.set_status("No files to delete.")
            return
        total = sum(self.file_sizes.get(p, 0) for p in paths)
        scope = "selected files" if selected_only else "ALL files in the list"
        action = "moved to the desktop Trash" if self.safe_mode else "permanently deleted"
        warning = "You can usually restore these files from the Trash." if self.safe_mode else "This action cannot be undone."
        message = (
            f"Files to be {action}: {len(paths)} ({scope}).\n"
            f"Total size: {format_size(total)}.\n\n"
            "Only regular files inside the scan directories are eligible. "
            f"{warning} Continue?"
        )
        self.push_screen(ConfirmDeleteScreen(message), lambda ok: self.begin_delete(paths) if ok else None)

    def begin_delete(self, paths):
        if self.scanning or self.deleting:
            return
        self.deleting = True
        self.query_one("#start").disabled = True
        self.query_one("#delete-selected").disabled = True
        self.query_one("#delete-all").disabled = True
        self.set_status("Moving files to Trash..." if self.safe_mode else "Permanently deleting files...")
        self.query_one("#safemode", Switch).disabled = True
        self.delete_files(paths, list(self.scan_roots), self.safe_mode)

    @work(thread=True, exclusive=True)
    def delete_files(self, paths, roots, safe_mode):
        deleted, freed, errors = [], 0, []
        root_handles = []

        # Directory traversal through file descriptors prevents symlinks from redirecting deletion.
        for item in roots:
            try:
                root = Path(item).resolve(strict=True)
                if not root.is_dir():
                    continue
                device = root.stat().st_dev
                flags = (
                    os.O_RDONLY
                    | getattr(os, "O_DIRECTORY", 0)
                    | getattr(os, "O_CLOEXEC", 0)
                    | getattr(os, "O_NOFOLLOW", 0)
                )
                root_fd = os.open(root, flags)
                root_handles.append((root, device, root_fd))
            except OSError:
                continue

        try:
            for raw_path in paths:
                path = Path(raw_path)
                try:
                    match = None
                    for root, device, root_fd in root_handles:
                        try:
                            relative = path.relative_to(root)
                            if not relative.parts or any(part in ("", ".", "..") for part in relative.parts):
                                continue
                            match = (root, relative, device, root_fd)
                            break
                        except ValueError:
                            continue

                    if match is None:
                        raise ValueError("File is outside the scan directories")

                    root, relative, device, root_fd = match
                    if safe_mode:
                        size = move_to_trash_under_root(root, path, device)
                    else:
                        size = safe_unlink_under_root(root_fd, relative, device)
                    deleted.append(raw_path)
                    freed += size

                except FileNotFoundError:
                    continue
                except (OSError, ValueError) as error:
                    errors.append(f"{raw_path}: {error}")
        finally:
            for _, _, root_fd in root_handles:
                os.close(root_fd)

        if deleted:
            state_dir = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
            log_path = state_dir / "cleaner-tui" / "deletions.log"
            try:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                with log_path.open("a", encoding="utf-8") as log:
                    log.write("\n".join(deleted) + "\n")
            except OSError as error:
                errors.append(f"Could not write log: {error}")
        self.call_from_thread(self.finish_delete, deleted, freed, errors)

    def finish_delete(self, deleted, freed, errors):
        table = self.query_one("#files", DataTable)
        for path in deleted:
            self.file_sizes.pop(path, None)
            self.selected.discard(path)
            try:
                table.remove_row(path)
            except Exception:
                pass
        self.deleting = False
        self.query_one("#start").disabled = False
        self.query_one("#safemode", Switch).disabled = False
        action = "Moved to Trash" if self.safe_mode else "Permanently deleted"
        self.update_stats()
        self.set_status(
            f"{action}: {len(deleted)} | Size: {format_size(freed)} | Errors: {len(errors)}"
        )
        if errors:
            state_dir = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
            log_path = state_dir / "cleaner-tui" / "errors.log"
            try:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                with log_path.open("a", encoding="utf-8") as log:
                    log.write("\n".join(errors) + "\n")
            except OSError:
                pass


if __name__ == "__main__":
    result = CleanerApp().run()
    if result == "restart":
        launcher = Path(__file__).resolve().parent / "launch.sh"
        os.execv("/bin/bash", ["/bin/bash", str(launcher)])
    elif result == "uninstall":
        script = Path(__file__).resolve().parent / "uninstall.sh"
        os.execv("/bin/bash", ["/bin/bash", str(script), "--yes"])
