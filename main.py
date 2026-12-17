import os
import stat
import threading
import subprocess
from pathlib import Path

from textual import work
from textual.events import MouseDown
from textual.app import App, ComposeResult
from textual.containers import Vertical, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Header, Footer, Button, Static, DataTable, Input, LoadingIndicator, Switch, Select


FILE_FILTERS = {
    "all": ("Усі файли", None),
    "photos": ("Фото", {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".svg", ".raw", ".cr2", ".nef", ".arw", ".dng"}),
    "videos": ("Відео", {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".3gp", ".ts"}),
    "audio": ("Аудіо", {".mp3", ".wav", ".flac", ".aac", ".ogg", ".opus", ".m4a", ".wma", ".mid", ".midi"}),
    "documents": ("Документи", {".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".xls", ".xlsx", ".ods", ".csv", ".ppt", ".pptx", ".odp"}),
    "archives": ("Архіви", {".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz", ".zst", ".tgz"}),
    "installers": ("Інсталятори", {".deb", ".rpm", ".appimage", ".sh", ".run", ".bin", ".exe", ".msi", ".apk", ".jar", ".flatpak"}),
}
KNOWN_EXTENSIONS = set().union(*(extensions for _, extensions in FILE_FILTERS.values() if extensions))


def safe_unlink_under_root(root_fd, relative, device):
    """Видаляє лише звичайний файл через відкритий дескриптор кореня."""
    if not relative.parts or any(part in ("", ".", "..") for part in relative.parts):
        raise ValueError("Некоректний відносний шлях")

    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise OSError("Платформа не підтримує безпечний обхід каталогів")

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
                raise ValueError("Каталог на іншій файловій системі")
            os.close(parent_fd)
            parent_fd = next_fd

        filename = relative.parts[-1]
        info = os.stat(filename, dir_fd=parent_fd, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Це не звичайний файл")
        if info.st_dev != device:
            raise ValueError("Файл на іншій файловій системі")

        os.unlink(filename, dir_fd=parent_fd)
        return info.st_size
    finally:
        os.close(parent_fd)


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
                yield Button("СКАСУВАТИ", id="cancel")
                yield Button("ТАК, ВИДАЛИТИ", id="confirm", variant="error")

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
            yield Static("ДІЇ З ФАЙЛОМ")
            yield Button("☑  Вибрати / зняти вибір", id="toggle")
            yield Button("🗑  Видалити цей файл", id="delete", variant="error")
            yield Button("Закрити", id="cancel")

    def on_button_pressed(self, event: Button.Pressed):
        self.dismiss(None if event.button.id == "cancel" else event.button.id)


class ManagementScreen(ModalScreen[str | None]):
    def __init__(self, auto_update: bool):
        super().__init__()
        self.auto_update = auto_update

    CSS = 'ManagementScreen { align: center middle; } #management-box { width: 50; height: auto; padding: 1 2; border: round $primary; background: $surface; } #management-box Button { width: 1fr; margin: 1 0 0 0; }'
    def compose(self) -> ComposeResult:
        with Vertical(id='management-box'):
            yield Static('КЕРУВАННЯ CLEANER TUI')
            yield Button('Перевірити оновлення зараз', id='update', variant='success')
            yield Button(('Автоперевірка: УВІМКНЕНА' if self.auto_update else 'Автоперевірка: ВИМКНЕНА'), id='auto_update')
            yield Button('Перезапустити', id='restart')
            yield Button('Показати журнал помилок', id='logs')
            yield Button('Видалити програму', id='uninstall', variant='error')
            yield Button('Закрити', id='close')
    def on_button_pressed(self, event: Button.Pressed):
        self.dismiss(None if event.button.id == 'close' else event.button.id)

class LogsScreen(ModalScreen[None]):
    CSS = 'LogsScreen { align: center middle; } #logs-box { width: 90%; height: 85%; padding: 1 2; border: round $primary; background: $surface; } #logs-text { height: 1fr; overflow-y: auto; } #logs-box Button { width: 20; margin-top: 1; }'
    def __init__(self, content: str):
        super().__init__()
        self.content = content
    def compose(self) -> ComposeResult:
        with Vertical(id='logs-box'):
            yield Static('ЖУРНАЛ CLEANER TUI')
            yield Static(self.content, markup=False, id='logs-text')
            yield Button('Закрити', id='close')
    def on_button_pressed(self, event: Button.Pressed):
        self.dismiss()

class CleanerApp(App):
    BINDINGS = [("m", "show_context_menu", "Меню файлу"), ("space", "toggle_current", "Вибрати файл")]
    TITLE = "CLEANER TUI"
    SUB_TITLE = "File management utility"

    CSS = """
    Screen { background: #10151c; }
    #top { height: auto; border: round #398b70; padding: 1 2; margin: 1; }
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
    #files { height: 1fr; border: round #398b70; margin: 0 1; }
    #loader { height: 1; }
    """

    def __init__(self):
        super().__init__()
        self.stop_event = None
        self.scanning = False
        self.deleting = False
        self.updating_switches = False
        self.file_sizes = {}
        self.selected = set()
        self.scan_roots = []
        self.select_column = None
        self.file_filter = 'all'
        self.scan_mode = "mode1"

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="top"):
            yield Static("CLEANER TUI  /  FILE CLEANER")
            yield Static("РЕЖИМ СКАНУВАННЯ")
            yield Select(
                [
                    ("01  Звичайне очищення", "mode1"),
                    ("02  Системні каталоги", "mode2"),
                    ("03  Кастомна папка", "mode3"),
                ],
                value="mode1", allow_blank=False, id="scan-mode", classes="filter-select",
            )
            yield Static("ТИП ФАЙЛІВ")
            yield Select(
                [(label, key) for key, (label, _) in FILE_FILTERS.items()] + [("Інше", "other")],
                value="all", allow_blank=False, id="file-filter", classes="filter-select",
            )
            yield Static("ГЛИБИНА СКАНУВАННЯ")
            yield Select(
                [("1 рівень", "1"), ("2 рівні", "2"), ("3 рівні", "3"), ("5 рівнів", "5"), ("Власна", "custom"), ("Без обмежень", "0")],
                value="0", allow_blank=False, id="scan-depth", classes="filter-select",
            )
            yield Input(value="4", placeholder="Кількість рівнів (наприклад, 4)", id="custom-depth", classes="filter-select")
            with Horizontal(classes="mode-row"):
                yield Static("Автопрокрутка таблиці")
                yield Switch(value=True, id="autoscroll")
            yield Input(placeholder="Шлях до власної папки...", id="custom_path")
            with Horizontal(id="controls"):
                yield Button("▶ СКАНУВАТИ", id="start", variant="success")
                yield Button("■ STOP", id="stop", variant="error")
                yield Button("⚙ КЕРУВАННЯ", id="manage")
                yield Button("⏻ ВИХІД", id="exit")
            with Horizontal(id="delete-controls"):
                yield Button("ВИДАЛИТИ ВИБРАНЕ", id="delete-selected", variant="warning")
                yield Button("ВИДАЛИТИ ВСЕ", id="delete-all", variant="error")
            yield Static("● ГОТОВИЙ ДО РОБОТИ", id="status")
            yield LoadingIndicator(id="loader")
            yield Static("Файлів: 0  |  Вибрано: 0  |  Розмір: 0 B", id="stats")
        yield DataTable(id="files")
        yield Footer()

    def on_mount(self):
        table = self.query_one("#files", DataTable)
        self.select_column = table.add_columns("✓", "Шлях до файлу", "Розмір", "Категорія", "Дерево каталогів")[0]
        table.cursor_type = "row"
        self.query_one("#loader").display = False
        self.query_one("#custom-depth", Input).display = False
        self.query_one("#stop").disabled = True
        self.query_one("#delete-selected").disabled = True
        self.query_one("#delete-all").disabled = True

    def on_key(self, event):
        key = event.key
        focused = self.focused

        # У відкритому Select стрілки мають переміщати варіанти списку.
        if isinstance(focused, Select) and getattr(focused, "expanded", False):
            return

        # У таблиці стрілки рухають курсор між файлами.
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

    def on_button_pressed(self, event: Button.Pressed):
        button = event.button.id
        if button == "start":
            self.start_scan()
        elif button == "stop" and self.stop_event:
            self.stop_event.set()
            self.set_status("Зупиняю сканування...")
        elif button == "manage":
            self.open_management()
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
            launcher = Path(__file__).resolve().parent / 'launch.sh'
            self.exit(result='restart')
        elif action == 'logs':
            self.show_logs()
        elif action == 'uninstall':
            self.push_screen(
                ConfirmDeleteScreen("Буде видалено Cleaner TUI та ярлик. Журнали залишаться. Продовжити?"),
                self.confirm_uninstall,
            )

    def toggle_auto_update(self):
        config = Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config'))) / 'cleaner-tui' / 'auto-update'
        current = self.auto_update_enabled()
        try:
            config.parent.mkdir(parents=True, exist_ok=True)
            temp = config.with_suffix('.tmp')
            temp.write_text('0' if current else '1', encoding='utf-8')
            temp.replace(config)
            self.set_status('Автоперевірку оновлень вимкнено.' if current else 'Автоперевірку оновлень увімкнено.')
            self.open_management()
        except OSError as error:
            self.set_status(f'Не вдалося зберегти налаштування: {error}')

    def confirm_uninstall(self, confirmed):
        if not confirmed:
            return
        script = Path(__file__).resolve().parent / 'uninstall.sh'
        self.exit(result='uninstall')

    @work(thread=True, exclusive=True)
    def run_update(self):
        script = Path(__file__).resolve().parent / 'update.sh'
        try:
            result = subprocess.run(['bash', str(script)], cwd=script.parent, capture_output=True, text=True, timeout=90)
            output = (result.stdout + chr(10) + result.stderr).strip()
        except Exception as error:
            output = str(error)
        self.call_from_thread(self.finish_update, output)

    def finish_update(self, output):
        self.set_status(output.splitlines()[0][:120] if output else 'Перевірку завершено.')
        self.push_screen(LogsScreen(output or 'Перевірку завершено.'))

    def show_logs(self):
        state_dir = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "cleaner-tui"
        sections = []
        for filename in ("errors.log", "deletions.log"):
            path = state_dir / filename
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                body = chr(10).join(lines[-80:]) if lines else "Поки порожньо."
            except FileNotFoundError:
                body = "Файл журналу ще не створено."
            except OSError as error:
                body = f"Не вдалося прочитати: {error}"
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
        label = "Інше" if filter_id == "other" else FILE_FILTERS[filter_id][0]
        self.set_status(f"Фільтр файлів: {label}")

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
            self.set_status("Спочатку вибери файл у таблиці.")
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
            "Буде видалено один файл:\n"
            f"{path}\n"
            f"Розмір: {format_size(size)}.\n\n"
            "Операція незворотна. Продовжити?"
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
            f"Файлів: {len(self.file_sizes)}  |  Вибрано: {len(self.selected)} ({format_size(selected_size)})  |  Розмір: {format_size(total)}"
        )
        self.query_one("#delete-selected").disabled = not self.selected or self.scanning or self.deleting
        self.query_one("#delete-all").disabled = not self.file_sizes or self.scanning or self.deleting

    def start_scan(self):
        if self.scanning or self.deleting:
            return
        mode = self.query_one("#scan-mode", Select).value
        if mode not in ("mode1", "mode2", "mode3"):
            self.set_status("Оберіть режим сканування!")
            return
        if mode == "mode1":
            paths = [Path.home() / ".cache", Path.home() / ".local/share/Trash/files", Path.home() / ".local/share/Trash/info"]
            title = "Звичайне очищення"
        elif mode == "mode2":
            paths = [Path("/tmp"), Path("/var/tmp"), Path("/var/cache"), Path.home() / ".cache"]
            title = "Системне сканування"
        else:
            raw = self.query_one("#custom_path", Input).value.strip()
            if not raw:
                self.set_status("Вкажи шлях до папки!")
                return
            path = Path(raw).expanduser()
            try:
                if not path.is_dir():
                    self.set_status("Каталог не знайдено!")
                    return
            except OSError:
                self.set_status("Немає доступу до каталогу!")
                return
            paths, title = [path], "Кастомне сканування"

        depth_value = self.query_one("#scan-depth", Select).value
        if depth_value == "custom":
            raw_depth = self.query_one("#custom-depth", Input).value.strip()
            if not raw_depth.isdigit() or int(raw_depth) < 1:
                self.set_status("Вкажи власну глибину: ціле число від 1.")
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
        filter_label = "Інше" if filter_id == "other" else FILE_FILTERS[filter_id][0]
        self.set_status(f"Сканування: {title} | {filter_label}")
        self.scan_files(paths, title, self.stop_event, filter_id, max_depth)

    def add_batch(self, rows, count, total_size):
        table = self.query_one("#files", DataTable)
        for path, size, category, tree_label in rows:
            self.file_sizes[path] = size
            table.add_row("☐", path, format_size(size), category, tree_label, key=path)
        if self.query_one("#autoscroll", Switch).value:
            table.scroll_end(animate=False)
        self.update_stats()
        self.set_status(f"Знайдено файлів: {count}")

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
                # Рівень 1 = лише вміст кореневої папки; рівень 2 додає її підпапки.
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
                        category = "Кошик"
                    elif str(path).startswith("/var/"):
                        category = "Системний кеш"
                    elif suffix in FILE_FILTERS["photos"][1]:
                        category = "Фото"
                    elif suffix in FILE_FILTERS["videos"][1]:
                        category = "Відео"
                    elif suffix in FILE_FILTERS["audio"][1]:
                        category = "Аудіо"
                    elif suffix in FILE_FILTERS["documents"][1]:
                        category = "Документ"
                    elif suffix in FILE_FILTERS["archives"][1]:
                        category = "Архів"
                    elif suffix in FILE_FILTERS["installers"][1]:
                        category = "Інсталятор"
                    else:
                        category = "Інший файл"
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
        status = "СКАНУВАННЯ ЗУПИНЕНО" if stopped else "СКАНУВАННЯ ЗАВЕРШЕНО"
        self.set_status(f"{status} | {title} | Помилок доступу: {errors}")
        self.update_stats()

    def confirm_delete(self, selected_only):
        if self.scanning or self.deleting:
            return
        paths = sorted(self.selected if selected_only else self.file_sizes.keys())
        if not paths:
            self.set_status("Немає файлів для видалення.")
            return
        total = sum(self.file_sizes.get(p, 0) for p in paths)
        scope = "вибрані файли" if selected_only else "УСІ файли зі списку"
        message = (
            f"Буде видалено {len(paths)} файл(ів): {scope}.\n"
            f"Загальний розмір: {format_size(total)}.\n\n"
            "Видаляються лише звичайні файли всередині каталогів сканування. "
            "Операція незворотна. Продовжити?"
        )
        self.push_screen(ConfirmDeleteScreen(message), lambda ok: self.begin_delete(paths) if ok else None)

    def begin_delete(self, paths):
        if self.scanning or self.deleting:
            return
        self.deleting = True
        self.query_one("#start").disabled = True
        self.query_one("#delete-selected").disabled = True
        self.query_one("#delete-all").disabled = True
        self.set_status("Видалення файлів...")
        self.delete_files(paths, list(self.scan_roots))

    @work(thread=True, exclusive=True)
    def delete_files(self, paths, roots):
        deleted, freed, errors = [], 0, []
        root_handles = []

        # Обхід через файлові дескриптори не дозволяє symlink перенаправити видалення.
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
                            match = (relative, device, root_fd)
                            break
                        except ValueError:
                            continue

                    if match is None:
                        raise ValueError("Файл поза каталогами сканування")

                    relative, device, root_fd = match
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
                errors.append(f"Не вдалося записати журнал: {error}")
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
        self.update_stats()
        self.set_status(
            f"Видалено: {len(deleted)} | Звільнено: {format_size(freed)} | Помилок: {len(errors)}"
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
