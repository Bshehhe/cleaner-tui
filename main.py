import os
import stat
import threading
from pathlib import Path

from textual.app import App, ComposeResult
from textual import work
from textual.containers import Vertical, Horizontal
from textual.widgets import (
    Header, Footer, Button, Static, DataTable,
    Input, LoadingIndicator, Switch
)


def format_size(size):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


class CleanerApp(App):
    TITLE = "CLEANER TUI"
    SUB_TITLE = "Version 1.0 | File management utility"

    CSS = """
    Screen {
        background: #10151c;
    }

    #top {
        height: auto;
        border: round #398b70;
        padding: 1 2;
        margin: 1;
    }

    .mode-row {
        height: 3;
        padding: 0 1;
        border-bottom: solid #283b40;
    }

    .mode-row Static {
        width: 1fr;
        content-align: left middle;
    }

    Switch {
        margin-left: 2;
    }

    #custom_path {
        margin-top: 1;
    }

    #controls {
        height: 3;
        align: center middle;
        margin-top: 1;
    }

    #controls Button {
        width: 1fr;
        margin: 0 1;
    }

    #status {
        height: 2;
        color: #69d6a8;
        padding: 0 1;
    }

    #stats {
        height: 2;
        padding: 0 1;
    }

    #files {
        height: 1fr;
        border: round #398b70;
        margin: 0 1;
    }

    #loader {
        height: 1;
    }
    """

    def __init__(self):
        super().__init__()
        self.stop_event = None
        self.scanning = False
        self.updating_switches = False

    def compose(self) -> ComposeResult:
        yield Header()

        with Vertical(id="top"):
            yield Static("CLEANER TUI 1.0  /  SCANNER")

            with Horizontal(classes="mode-row"):
                yield Static("01  Звичайне очищення")
                yield Switch(value=True, id="mode1")

            with Horizontal(classes="mode-row"):
                yield Static("02  Системні каталоги")
                yield Switch(value=False, id="mode2")

            with Horizontal(classes="mode-row"):
                yield Static("03  Кастомна папка")
                yield Switch(value=False, id="mode3")

            with Horizontal(classes="mode-row"):
                yield Static("Автопрокрутка таблиці")
                yield Switch(value=True, id="autoscroll")

            yield Input(
                placeholder="Шлях до власної папки...",
                id="custom_path"
            )

            with Horizontal(id="controls"):
                yield Button("▶ START", id="start", variant="success")
                yield Button("■ STOP", id="stop", variant="error")
                yield Button("⏻ ВИХІД", id="exit", variant="default")

            yield Static("● ГОТОВИЙ ДО РОБОТИ", id="status")
            yield LoadingIndicator(id="loader")
            yield Static("Файлів: 0  |  Розмір: 0 B", id="stats")

        yield DataTable(id="files")
        yield Footer()

    def on_mount(self):
        table = self.query_one("#files", DataTable)
        table.add_columns("Шлях до файлу", "Розмір", "Категорія")
        table.cursor_type = "row"

        self.query_one("#loader").display = False
        self.query_one("#stop").disabled = True

    def on_switch_changed(self, event: Switch.Changed):
        # Автопрокрутка не є режимом сканування.
        if event.switch.id == "autoscroll":
            return

        if self.updating_switches or self.scanning:
            return

        if event.value:
            self.updating_switches = True

            for mode in ("mode1", "mode2", "mode3"):
                if mode != event.switch.id:
                    self.query_one(f"#{mode}", Switch).value = False

            self.updating_switches = False

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "start":
            self.start_scan()

        elif event.button.id == "stop":
            if self.stop_event:
                self.stop_event.set()
                self.set_status("Зупиняю сканування...")

        elif event.button.id == "exit":
            if self.stop_event:
                self.stop_event.set()
            self.exit()

    def set_status(self, message):
        self.query_one("#status", Static).update(message)

    def start_scan(self):
        if self.scanning:
            return

        active = [
            mode for mode in ("mode1", "mode2", "mode3")
            if self.query_one(f"#{mode}", Switch).value
        ]

        if len(active) != 1:
            self.set_status("Оберіть один режим сканування!")
            return

        mode = active[0]

        if mode == "mode1":
            paths = [
                Path.home() / ".cache",
                Path.home() / ".local/share/Trash/files",
            ]
            title = "Звичайне очищення"

        elif mode == "mode2":
            paths = [
                Path("/tmp"),
                Path("/var/tmp"),
                Path("/var/cache"),
                Path.home() / ".cache",
            ]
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

            paths = [path]
            title = "Кастомне сканування"

        self.query_one("#files", DataTable).clear()
        self.query_one("#stats", Static).update(
            "Файлів: 0  |  Розмір: 0 B"
        )

        self.scanning = True
        self.stop_event = threading.Event()

        self.query_one("#start").disabled = True
        self.query_one("#stop").disabled = False

        for name in ("mode1", "mode2", "mode3"):
            self.query_one(f"#{name}", Switch).disabled = True

        self.query_one("#loader").display = True
        self.set_status(f"Сканування: {title}")

        self.scan_files(paths, title, self.stop_event)

    def add_batch(self, rows, count, total_size):
        table = self.query_one("#files", DataTable)

        for path, size, category in rows:
            table.add_row(path, format_size(size), category)

        if self.query_one("#autoscroll", Switch).value:
            table.scroll_end(animate=False)

        self.query_one("#stats", Static).update(
            f"Файлів: {count}  |  Розмір: {format_size(total_size)}"
        )

        self.set_status(f"Знайдено файлів: {count}")

    @work(thread=True, exclusive=True)
    def scan_files(self, paths, title, stop_event):
        count = 0
        total_size = 0
        errors = 0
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

            for current, dirs, files in os.walk(
                root, followlinks=False,
                onerror=lambda e: None
            ):
                if stop_event.is_set():
                    stopped = True
                    break

                current_path = Path(current)

                # Не виходимо за корінь і не переходимо
                # на інші файлові системи.
                safe_dirs = []

                for directory in dirs:
                    candidate = current_path / directory

                    try:
                        if candidate.is_symlink():
                            continue

                        if candidate.stat().st_dev != root_device:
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

                        if not stat.S_ISREG(info.st_mode):
                            continue

                        if info.st_dev != root_device:
                            continue

                        path.resolve(strict=True).relative_to(root)

                        size = info.st_size

                    except (OSError, ValueError):
                        errors += 1
                        continue

                    count += 1
                    total_size += size

                    if ".Trash" in str(path):
                        category = "Кошик"
                    elif "/var/" in str(path):
                        category = "Системний кеш"
                    else:
                        category = "Кеш / користувацький файл"

                    batch.append((str(path), size, category))

                    if len(batch) >= 50:
                        self.call_from_thread(
                            self.add_batch,
                            batch.copy(), count, total_size
                        )
                        batch.clear()

                if stopped:
                    break

            if stopped:
                break

        if batch:
            self.call_from_thread(
                self.add_batch, batch.copy(), count, total_size
            )

        self.call_from_thread(
            self.finish_scan,
            count, total_size, errors, stopped, title
        )

    def finish_scan(self, count, total_size, errors, stopped, title):
        self.scanning = False
        self.stop_event = None

        self.query_one("#loader").display = False
        self.query_one("#start").disabled = False
        self.query_one("#stop").disabled = True

        for name in ("mode1", "mode2", "mode3"):
            self.query_one(f"#{name}", Switch).disabled = False

        if stopped:
            status = "СКАНУВАННЯ ЗУПИНЕНО"
        else:
            status = "СКАНУВАННЯ ЗАВЕРШЕНО"

        self.set_status(
            f"{status} | {title} | Помилок доступу: {errors}"
        )

        self.query_one("#stats", Static).update(
            f"Файлів: {count}  |  Розмір: {format_size(total_size)}"
        )


if __name__ == "__main__":
    CleanerApp().run()