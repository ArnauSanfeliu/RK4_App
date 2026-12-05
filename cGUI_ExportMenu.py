"""The "Export as" menu, shared by the editor and the results screen.

    +------------------------------------+
    | Export as                          |
    |------------------------------------|
    | [x] Current parameter values       |
    |------------------------------------|
    | Circuit JSON (.json)               |
    | SBML model (.xml)                  |
    +------------------------------------+

Choosing a format opens the save dialog and writes the file. With the
checkbox ticked the file keeps every parameter as it is right now (sliders
moved on the results screen included); unticked, every parameter goes back
to its block's default value, so the file is the bare design. Initial
concentrations are not parameters and are always kept.

Every place that exports (the editor buttons, the circuit list's context
menu and its export icon) opens this same menu.
"""

import copy
import os
import re

import dearpygui.dearpygui as dpg

from cBlocks import BLOCKS
from cCompiler import write_circuit_json
from cStyle import *

# format key -> (menu label, extension, native dialog file types)
FORMATS = {
    "json": ("Circuit JSON (.json)", ".json",
             (("Circuit JSON", "*.json"), ("All files", "*.*"))),
    "sbml": ("SBML model (.xml)", ".xml",
             (("SBML model", "*.xml *.sbml"), ("All files", "*.*"))),
}

CHECKBOX_LABEL = "Current parameter values"
CHECKBOX_HINT = ("Ticked: the file keeps every parameter as it is now. "
                 "Unticked: every parameter goes back to its block's default.")


# ======================================================================
# WRITING (no dearpygui needed)
# ======================================================================
def with_default_parameters(graph):
    """A copy of `graph` with every parameter at its block's default."""
    graph = copy.deepcopy(graph)
    for node in graph.get("nodes", []):
        spec = BLOCKS.get(node.get("key"))
        if spec is None:
            continue
        defaults = {p.name: p.default for p in spec.params}
        labels = node.get("param_labels") or {}
        for pname, meta in (node.get("params") or {}).items():
            if pname not in defaults:
                continue
            value = float(defaults[pname])
            meta["value"] = value
            meta["min"] = min(float(meta.get("min", value)), value)
            meta["max"] = max(float(meta.get("max", value)), value)
            label = labels.get(pname, meta.get("label", pname))
            node.setdefault("param_values", {})[label] = value
    return graph


def write_export(graph, path, fmt, current_params=True):
    """Write `graph` as Circuit JSON or SBML. Raises ValueError / OSError."""
    graph = copy.deepcopy(graph) if current_params else with_default_parameters(graph)
    if fmt == "sbml":
        from cSBML import write_sbml
        write_sbml(graph, path)
    else:
        write_circuit_json(graph, path)
    return path


def safe_file_name(name, fmt):
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name or "").strip("_")
    return f"{safe or 'circuit'}{FORMATS[fmt][1]}"


# ======================================================================
# THE ICON OF THE EXPORT BUTTON
# ======================================================================
_ICON_TEXTURES = {}


def export_icon(size=32):
    """Texture of the export icon (a tray with an arrow going up), white
    on transparent so a tint gives it any colour. Drawn once, anti-aliased
    by supersampling, without image files."""
    if size in _ICON_TEXTURES and dpg.does_item_exist(_ICON_TEXTURES[size]):
        return _ICON_TEXTURES[size]
    segments = (((0.20, 0.52), (0.20, 0.84)), ((0.20, 0.84), (0.80, 0.84)),
                ((0.80, 0.84), (0.80, 0.52)),                        # tray
                ((0.50, 0.66), (0.50, 0.14)),                        # shaft
                ((0.50, 0.14), (0.30, 0.34)), ((0.50, 0.14), (0.70, 0.34)))
    half = 0.05                                     # half the stroke width
    sub = 4
    data = []
    for py in range(size):
        for px in range(size):
            hits = 0
            for sy in range(sub):
                for sx in range(sub):
                    x = (px + (sx + 0.5) / sub) / size
                    y = (py + (sy + 0.5) / sub) / size
                    for (ax, ay), (bx, by) in segments:
                        dx, dy = bx - ax, by - ay
                        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy)
                                         / (dx * dx + dy * dy)))
                        cx, cy = ax + t * dx - x, ay + t * dy - y
                        if cx * cx + cy * cy <= half * half:
                            hits += 1
                            break
            data += [1.0, 1.0, 1.0, hits / (sub * sub)]
    if not dpg.does_item_exist("rk4_texture_registry"):
        dpg.add_texture_registry(tag="rk4_texture_registry")
    _ICON_TEXTURES[size] = dpg.add_static_texture(size, size, data,
                                                  parent="rk4_texture_registry")
    return _ICON_TEXTURES[size]


# ======================================================================
# THE MENU
# ======================================================================
class ExportMenu:
    """One per screen. `open(get_graph, name)` shows it at the mouse;
    `on_done(ok, message)` reports the result (Markdown)."""

    # Remembered between exports (and shared by every menu)
    current_params = True

    def __init__(self, prefix, on_done):
        self.P = f"{prefix}_export"
        self.on_done = on_done
        self._get_graph = None
        self._name = None
        self._fmt = "json"
        self._last_dir = None
        self._pending = None        # (frames to wait, x, y)

    # --- construction --------------------------------------------------
    def create(self, theme=None):
        with dpg.window(tag=self.P, popup=True, show=False, no_title_bar=True,
                        autosize=True, no_saved_settings=True, min_size=[150, 20]):
            dpg.add_text("Export as", color=COL_ACCENT)
            dpg.add_separator()
            dpg.add_checkbox(tag=f"{self.P}_cur", label=CHECKBOX_LABEL,
                             default_value=ExportMenu.current_params,
                             callback=self._on_check)
            with dpg.tooltip(f"{self.P}_cur"):
                dpg.add_text(CHECKBOX_HINT, wrap=260)
            dpg.add_separator()
            for fmt, (label, _ext, _types) in FORMATS.items():
                dpg.add_selectable(label=label, tag=f"{self.P}_{fmt}",
                                   callback=self._on_format, user_data=fmt)
        if theme is not None:
            dpg.bind_item_theme(self.P, theme)

        # Fallback file dialog (when the OS dialog is not available)
        with dpg.file_dialog(tag=f"{self.P}_dlg", label="Export circuit",
                             directory_selector=False, show=False, modal=True,
                             width=560, height=380,
                             callback=self._on_dialog_path,
                             cancel_callback=lambda *a: None):
            dpg.add_file_extension(".json", color=COL_ACCENT)
            dpg.add_file_extension(".xml", color=COL_ACCENT)
            dpg.add_file_extension(".*")

    def destroy(self):
        for tag in (self.P, f"{self.P}_dlg"):
            if dpg.does_item_exist(tag):
                dpg.delete_item(tag)

    def is_open(self):
        return any(dpg.does_item_exist(t) and dpg.is_item_shown(t)
                   for t in (self.P, f"{self.P}_dlg"))

    def close(self):
        self._pending = None
        if dpg.does_item_exist(self.P):
            dpg.configure_item(self.P, show=False)

    # --- opening -------------------------------------------------------
    def open(self, get_graph, name=None, pos=None, delay=0):
        """Show the menu. `get_graph()` is called when a format is chosen,
        so the file has the values of that moment. `delay` (frames) is
        needed when opening from another popup, which ImGui closes in the
        same frame (call `poll()` every frame then)."""
        self._get_graph = get_graph
        self._name = name
        if pos is None:
            x, y = dpg.get_mouse_pos(local=False)
            pos = (int(x), int(y) + 8)
        if delay > 0:
            self._pending = [delay, pos]
            return
        self._show(pos)

    def poll(self):
        if self._pending is None:
            return
        self._pending[0] -= 1
        if self._pending[0] <= 0:
            pos = self._pending[1]
            self._pending = None
            self._show(pos)

    def _show(self, pos):
        dpg.set_value(f"{self.P}_cur", ExportMenu.current_params)
        w = self._text_width([CHECKBOX_LABEL + "      "] +
                             [label for label, _e, _t in FORMATS.values()]) + 16
        for fmt in FORMATS:
            dpg.configure_item(f"{self.P}_{fmt}", width=w)
        dpg.configure_item(self.P, show=True, pos=[int(pos[0]), int(pos[1])])

    @staticmethod
    def _text_width(labels):
        try:
            scale = dpg.get_global_font_scale()
            return int(max(dpg.get_text_size(l)[0] for l in labels) * scale)
        except Exception:
            return 220

    # --- callbacks -----------------------------------------------------
    def _on_check(self, sender, app_data, user_data=None):
        ExportMenu.current_params = bool(app_data)

    def _on_format(self, sender=None, app_data=None, fmt="json"):
        from cGUI_BlackboardTab import native_save_dialog
        dpg.configure_item(self.P, show=False)
        self._fmt = fmt
        label, ext, types = FORMATS[fmt]
        default = safe_file_name(self._name, fmt)
        path = native_save_dialog(title=f"Export circuit as {label}",
                                  default_name=default,
                                  initial_dir=self._last_dir,
                                  extension=ext, filetypes=types)
        if path is not None:
            if path:                      # "" = cancelled
                self.write(path)
            return
        dpg.configure_item(f"{self.P}_dlg", default_filename=default, show=True)

    def _on_dialog_path(self, sender=None, app_data=None, user_data=None):
        path = (app_data or {}).get("file_path_name")
        if not path:
            return
        ext = FORMATS[self._fmt][1]
        if not path.lower().endswith(ext):
            path = os.path.splitext(path)[0] + ext
        self.write(path)

    def write(self, path, fmt=None):
        """Write the file (also usable without the menu, e.g. in tests)."""
        fmt = fmt or self._fmt
        self._last_dir = os.path.dirname(path)
        try:
            graph = self._get_graph() if self._get_graph else None
            if not graph:
                raise ValueError("there is no circuit to export")
            write_export(graph, path, fmt, ExportMenu.current_params)
        except (OSError, ValueError) as exc:
            self.on_done(False, f"Could not export: {exc}")
            return False
        what = "SBML model" if fmt == "sbml" else "Circuit"
        values = ("current parameter values" if ExportMenu.current_params
                  else "default parameter values")
        self.on_done(True, f"{what} exported to `{os.path.basename(path)}` "
                           f"({values}).")
        return True
