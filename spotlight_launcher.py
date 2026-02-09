#!/usr/bin/env python3
"""
Spotlight Launcher - A lightweight application launcher for XFCE
"""

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, Gio, GLib, GdkPixbuf

import os
import sys
import json
import time
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

APP_ID = "com.spotlight.launcher"
CONFIG_DIR = Path.home() / ".config" / "spotlight-launcher"
HISTORY_FILE = CONFIG_DIR / "history.json"

DESKTOP_DIRS = [
    Path("/usr/share/applications"),
    Path("/usr/local/share/applications"),
    Path.home() / ".local/share/applications",
]

CSS = """
window {
    background-color: rgba(40, 40, 40, 0.95);
    border-radius: 8px;
}
entry {
    font-size: 18px;
    padding: 12px;
    border: none;
    background: transparent;
    color: white;
}
entry:focus {
    outline: none;
    box-shadow: none;
}
.search-entry {
    background-color: rgba(60, 60, 60, 0.8);
    border-radius: 6px;
    margin: 8px;
    border: 1px solid rgba(255, 255, 255, 0.3);
}
listbox {
    background: transparent;
}
listbox row {
    padding: 8px 12px;
    background: transparent;
    color: white;
}
listbox row:selected {
    background-color: rgba(80, 80, 80, 0.9);
}
listbox row:hover {
    background-color: rgba(70, 70, 70, 0.7);
}
.app-name {
    color: white;
    font-size: 14px;
}
"""


class AppEntry:
    """Represents a desktop application."""
    def __init__(self, name: str, exec_cmd: str, icon: Optional[str], keywords: List[str]):
        self.name = name
        self.exec_cmd = exec_cmd
        self.icon = icon
        self.keywords = keywords

    def launch(self):
        """Launch the application."""
        # Clean up exec command (remove field codes like %u, %U, %f, %F)
        cmd = self.exec_cmd
        for code in ['%u', '%U', '%f', '%F', '%i', '%c', '%k']:
            cmd = cmd.replace(code, '')
        cmd = cmd.strip()

        try:
            subprocess.Popen(cmd, shell=True, start_new_session=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            print(f"Failed to launch {self.name}: {e}", file=sys.stderr)


class AppDiscovery:
    """Discovers and caches desktop applications."""

    @staticmethod
    def parse_desktop_file(path: Path) -> Optional[AppEntry]:
        """Parse a .desktop file and return an AppEntry."""
        try:
            config = {}
            current_section = None

            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                for line in f:
                    line = line.strip()
                    if line.startswith('[') and line.endswith(']'):
                        current_section = line[1:-1]
                    elif '=' in line and current_section == 'Desktop Entry':
                        key, value = line.split('=', 1)
                        config[key.strip()] = value.strip()

            # Skip if hidden or no display
            if config.get('NoDisplay', '').lower() == 'true':
                return None
            if config.get('Hidden', '').lower() == 'true':
                return None

            # Must have Name and Exec
            name = config.get('Name')
            exec_cmd = config.get('Exec')
            if not name or not exec_cmd:
                return None

            icon = config.get('Icon')
            keywords = config.get('Keywords', '').split(';')
            keywords = [k.strip() for k in keywords if k.strip()]

            return AppEntry(name, exec_cmd, icon, keywords)

        except Exception:
            return None

    @staticmethod
    def discover_apps() -> List[AppEntry]:
        """Discover all applications from desktop directories."""
        apps = {}  # Use dict to dedupe by name

        for directory in DESKTOP_DIRS:
            if not directory.exists():
                continue

            for desktop_file in directory.glob("*.desktop"):
                app = AppDiscovery.parse_desktop_file(desktop_file)
                if app and app.name not in apps:
                    apps[app.name] = app

        return list(apps.values())


class HistoryManager:
    """Manages application usage history."""

    def __init__(self):
        self.history: Dict[str, dict] = {}
        self._load()

    def _load(self):
        """Load history from disk."""
        try:
            if HISTORY_FILE.exists():
                with open(HISTORY_FILE, 'r') as f:
                    self.history = json.load(f)
        except Exception:
            self.history = {}

    def _save(self):
        """Save history to disk."""
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            with open(HISTORY_FILE, 'w') as f:
                json.dump(self.history, f, indent=2)
        except Exception as e:
            print(f"Failed to save history: {e}", file=sys.stderr)

    def record_launch(self, app_name: str):
        """Record that an app was launched."""
        if app_name not in self.history:
            self.history[app_name] = {"count": 0, "last_used": 0}

        self.history[app_name]["count"] += 1
        self.history[app_name]["last_used"] = time.time()
        self._save()

    def get_last_used(self, app_name: str) -> float:
        """Get last used timestamp for an app."""
        return self.history.get(app_name, {}).get("last_used", 0)


class AppRow(Gtk.ListBoxRow):
    """A row in the results list showing an app."""

    def __init__(self, app: AppEntry):
        super().__init__()
        self.app = app

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.set_margin_start(8)
        box.set_margin_end(8)

        # Icon
        icon_widget = self._create_icon(app.icon)
        box.pack_start(icon_widget, False, False, 0)

        # App name
        label = Gtk.Label(label=app.name)
        label.set_halign(Gtk.Align.START)
        label.get_style_context().add_class("app-name")
        box.pack_start(label, True, True, 0)

        self.add(box)

    def _create_icon(self, icon_name: Optional[str]) -> Gtk.Image:
        """Create an icon widget."""
        icon_size = 24

        if icon_name:
            # Try as icon theme name
            icon_theme = Gtk.IconTheme.get_default()
            if icon_theme.has_icon(icon_name):
                return Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.LARGE_TOOLBAR)

            # Try as file path
            if os.path.isfile(icon_name):
                try:
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                        icon_name, icon_size, icon_size, True)
                    return Gtk.Image.new_from_pixbuf(pixbuf)
                except Exception:
                    pass

        # Fallback icon
        return Gtk.Image.new_from_icon_name("application-x-executable", Gtk.IconSize.LARGE_TOOLBAR)


class SpotlightWindow(Gtk.ApplicationWindow):
    """Main launcher window."""

    MAX_RESULTS = 8

    def __init__(self, app: Gtk.Application, apps: List[AppEntry], history: HistoryManager):
        super().__init__(application=app)
        self.apps = apps
        self.history = history

        self._setup_window()
        self._setup_widgets()
        self._apply_css()
        self._connect_signals()

    def _setup_window(self):
        """Configure window properties."""
        self.set_decorated(False)
        self.set_default_size(600, -1)
        self.set_resizable(False)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)

        # Enable transparency
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.set_app_paintable(True)

    def _setup_widgets(self):
        """Create and arrange widgets."""
        self.main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(self.main_box)

        # Search entry
        self.search_entry = Gtk.Entry()
        self.search_entry.set_placeholder_text("Search applications...")
        self.search_entry.get_style_context().add_class("search-entry")
        self.main_box.pack_start(self.search_entry, False, False, 0)

        # Results listbox
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.main_box.pack_start(self.listbox, False, False, 0)

        self.main_box.show_all()

    def _apply_css(self):
        """Apply CSS styling."""
        css_provider = Gtk.CssProvider()
        css_provider.load_from_data(CSS.encode())

        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def _connect_signals(self):
        """Connect widget signals."""
        self.search_entry.connect("changed", self._on_search_changed)
        self.search_entry.connect("key-press-event", self._on_key_press)
        self.listbox.connect("row-activated", self._on_row_activated)
        self.connect("focus-out-event", self._on_focus_out)

    def _on_search_changed(self, entry: Gtk.Entry):
        """Handle search text changes."""
        query = entry.get_text().strip().lower()
        self._update_results(query)

    def _update_results(self, query: str):
        """Update the results list based on search query."""
        # Clear existing results
        for child in self.listbox.get_children():
            self.listbox.remove(child)

        if not query:
            self.listbox.hide()
            self._resize_window()
            return

        # Find matching apps
        matches = []
        for app in self.apps:
            name_lower = app.name.lower()
            if query in name_lower:
                matches.append(app)
            elif any(query in kw.lower() for kw in app.keywords):
                matches.append(app)

        # Sort by last used (descending), then alphabetically
        matches.sort(key=lambda a: (-self.history.get_last_used(a.name), a.name.lower()))

        # Show top results
        for app in matches[:self.MAX_RESULTS]:
            row = AppRow(app)
            self.listbox.add(row)

        self.listbox.show_all()

        # Select first result
        if matches:
            first_row = self.listbox.get_row_at_index(0)
            if first_row:
                self.listbox.select_row(first_row)

        self._resize_window()

    def _resize_window(self):
        """Resize window to fit content."""
        self.resize(600, 1)  # Let it auto-size height

    def _on_key_press(self, widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        """Handle keyboard navigation."""
        keyval = event.keyval

        if keyval == Gdk.KEY_Escape:
            self._hide_and_reset()
            return True

        elif keyval == Gdk.KEY_Return or keyval == Gdk.KEY_KP_Enter:
            self._launch_selected()
            return True

        elif keyval == Gdk.KEY_Down:
            self._move_selection(1)
            return True

        elif keyval == Gdk.KEY_Up:
            self._move_selection(-1)
            return True

        return False

    def _move_selection(self, delta: int):
        """Move the selection up or down."""
        selected = self.listbox.get_selected_row()
        if not selected:
            new_row = self.listbox.get_row_at_index(0)
        else:
            new_index = selected.get_index() + delta
            new_row = self.listbox.get_row_at_index(new_index)

        if new_row:
            self.listbox.select_row(new_row)

    def _launch_selected(self):
        """Launch the selected application."""
        selected = self.listbox.get_selected_row()
        if selected and isinstance(selected, AppRow):
            app = selected.app
            self.history.record_launch(app.name)
            app.launch()
            self._hide_and_reset()

    def _on_row_activated(self, listbox: Gtk.ListBox, row: Gtk.ListBoxRow):
        """Handle row click/activation."""
        if isinstance(row, AppRow):
            app = row.app
            self.history.record_launch(app.name)
            app.launch()
            self._hide_and_reset()

    def _on_focus_out(self, widget: Gtk.Widget, event: Gdk.EventFocus) -> bool:
        """Hide window when it loses focus."""
        self._hide_and_reset()
        return False

    def _hide_and_reset(self):
        """Hide window and reset state."""
        self.hide()
        self.search_entry.set_text("")
        for child in self.listbox.get_children():
            self.listbox.remove(child)

    def refresh_apps(self, apps: List[AppEntry]):
        """Update the app list."""
        self.apps = apps

    def toggle_visibility(self):
        """Toggle window visibility."""
        if self.is_visible():
            self._hide_and_reset()
        else:
            self.show_all()
            self.listbox.hide()  # Hide empty results
            self.present()
            self.search_entry.grab_focus()


class SpotlightApp(Gtk.Application):
    """Main application with DBus single-instance support."""

    def __init__(self):
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.FLAGS_NONE
        )
        self.window = None
        self.apps = []
        self.history = None

    def do_startup(self):
        """Called on first instance startup."""
        Gtk.Application.do_startup(self)

        # Discover apps and load history
        self.apps = AppDiscovery.discover_apps()
        self.history = HistoryManager()

    def do_activate(self):
        """Called on activation (including from remote instances)."""
        # Re-discover apps each time so newly installed apps appear
        self.apps = AppDiscovery.discover_apps()

        if not self.window:
            self.window = SpotlightWindow(self, self.apps, self.history)
        else:
            self.window.refresh_apps(self.apps)

        self.window.toggle_visibility()


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Spotlight Launcher for XFCE")
    parser.add_argument("--daemon", action="store_true",
                       help="Start as background daemon")
    parser.add_argument("--toggle", action="store_true",
                       help="Toggle window visibility (activates running instance)")
    args = parser.parse_args()

    app = SpotlightApp()

    if args.toggle:
        # Just activate - if daemon is running, it will toggle
        # If not running, start and show
        app.run([])
    elif args.daemon:
        # Run as daemon (same as normal, but semantic)
        app.run([])
    else:
        # Normal run
        app.run([])


if __name__ == "__main__":
    main()
