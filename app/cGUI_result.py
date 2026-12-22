import copy
import math
import time
from contextlib import contextmanager

import dearpygui.dearpygui as dpg

import cBlockIcons
from cGuiUtils import GuiUtils
from cGUI_ExportMenu import ExportMenu, export_icon
from cGUI_footer import FooterBar
from cBlocks import BLOCKS, PIN_ROLES
from cBlockIcons import ICON_H, ICON_W
from cEngine import Engine
from cSimRunner import SimRunner
from cCompiler import DEFAULT_SIM

from cStyle import *

# Board colours, so the thumbnail looks like the board
BB_GRID_BG = COL_GRID_BG
BB_GRID_LINE = COL_GRID_LINE
BB_NODE_BG = COL_NODE_BG
BB_NODE_TITLE = COL_NODE_TITLE
BB_NODE_OUTLINE = COL_NODE_OUTLINE
BB_NODE_INK = COL_NODE_INK
BB_FIELD_BG = COL_NODE_FIELD
BB_COMBO_BTN = COL_NODE_BTN
BB_LINK = COL_WIRE
# Highlighted node (the card selected on the Environment tab)
BB_NODE_HL_BG = COL_NODE_HL_BG
BB_NODE_HL_TITLE = COL_NODE_HL_TITLE
BB_NODE_HL_OUTLINE = COL_NODE_HL_OUTLINE

# ======================================================================
# CIRCUIT THUMBNAIL
# ======================================================================
class _ScaledPen:
    """Stands in for `dpg` inside cBlockIcons while an icon is painted.

    Icons are written in fixed ICON_W x ICON_H coordinates. draw_node with
    apply_transform would scale positions but not radii, thickness, arrow
    heads or text size, so this pen scales every argument and the same
    painters are reused. It relies on the painters calling `dpg.draw_*`
    through the module global.
    """

    def __init__(self, real, ox, oy, s):
        self._real, self._ox, self._oy, self._s = real, ox, oy, s

    def __getattr__(self, name):
        return getattr(self._real, name)

    def _p(self, p):
        return (self._ox + p[0] * self._s, self._oy + p[1] * self._s)

    def _k(self, kw, *names):
        for n in names:
            if n in kw:
                kw[n] = max(0.8, kw[n] * self._s)
        return kw

    def draw_line(self, p1, p2, **kw):
        return self._real.draw_line(self._p(p1), self._p(p2), **self._k(kw, "thickness"))

    def draw_arrow(self, p1, p2, **kw):
        return self._real.draw_arrow(self._p(p1), self._p(p2),
                                     **self._k(kw, "thickness", "size"))

    def draw_rectangle(self, pmin, pmax, **kw):
        return self._real.draw_rectangle(self._p(pmin), self._p(pmax),
                                         **self._k(kw, "thickness"))

    def draw_circle(self, center, radius, **kw):
        return self._real.draw_circle(self._p(center), max(0.8, radius * self._s),
                                      **self._k(kw, "thickness"))

    def draw_text(self, pos, text, **kw):
        return self._real.draw_text(self._p(pos), text, **self._k(kw, "size"))


@contextmanager
def _scaled_icons(ox, oy, s):
    real = cBlockIcons.dpg
    cBlockIcons.dpg = _ScaledPen(real, ox, oy, s)
    try:
        yield
    finally:
        cBlockIcons.dpg = real


def _synth_layout(graph):
    """Approximate geometry for a graph without a measured `layout`
    (columns by graph depth, one row per pin)."""
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    depth = {n["id"]: 0 for n in nodes}
    for _ in range(len(nodes)):                       # bounded: survives cycles
        changed = False
        for e in edges:
            if e["src"] in depth and e["dst"] in depth and depth[e["dst"]] <= depth[e["src"]]:
                if depth[e["src"]] + 1 < len(nodes):
                    depth[e["dst"]] = depth[e["src"]] + 1
                    changed = True
        if not changed:
            break

    node_w, row_h, sp, pad, title_h = 150, 18, 4, 8, 28
    col_y = {}
    out = {}
    for n in nodes:
        spec = BLOCKS.get(n["key"])
        if spec is None:
            continue
        x = 40 + depth[n["id"]] * (node_w + 70)
        y0 = col_y.get(depth[n["id"]], 40)
        title = n.get("name") or n.get("label") or spec.label
        cy = y0 + title_h + pad
        items, pins = [], []

        def pin_row(pin, role, side):
            nonlocal cy
            items.append({"kind": "text", "rect": [x + pad, cy, 8 * len(pin), row_h],
                          "text": pin, "color": PIN_ROLES.get(role)})
            pins.append({"side": side, "pin": pin.replace(" ", "_"), "role": role,
                         "y": cy + row_h / 2})
            cy += row_h + sp

        for pin, role in spec.inputs:
            pin_row(pin, role, "in")
        items.append({"kind": "icon", "rect": [x + pad, cy, ICON_W, ICON_H]})
        cy += ICON_H + sp
        for pin, role in spec.outputs:
            pin_row(pin, role, "out")

        h = cy - y0 + pad - sp
        out[n["id"]] = {"key": n["key"], "title": "" if spec.is_probe else title,
                        "box": [x, y0, node_w, h], "items": items, "pins": pins,
                        "flags": {}}
        col_y[depth[n["id"]]] = y0 + h + 30
    return {"nodes": out, "padding": [pad, pad]}


def draw_circuit(target, graph, width, height, font_px=18, highlight=None):
    """Draw the circuit in small, as it looks on the board.

    Same colours, pins and icons, and links as Bezier curves (like imnodes).
    Text too small to read becomes a bar: at thumbnail size the shape of the
    circuit matters, not the letters.

    `highlight` is a node id, drawn in red (the card selected on the
    Environment tab). Compared as text because graphs that went through
    .json have string keys.
    """
    MIN_TEXT = 7.5
    MIN_TITLE = 9.0
    radius = 6
    dpg.draw_rectangle((0, 0), (width, height), color=BB_GRID_BG, fill=BB_GRID_BG,
                       rounding=radius, parent=target)

    if not graph or not graph.get("nodes"):
        msg = "No circuit yet"
        size = font_px * 0.9
        dpg.draw_text((width / 2 - len(msg) * size * 0.24, height / 2 - size / 2),
                      msg, color=COL_FAINT, size=size, parent=target)
        return

    layout = graph.get("layout") or {}
    lnodes = layout.get("nodes") or {}
    # Painting needs the MEASURED layout (box/items/pins). A .json only has
    # the design geometry, so synthesise it when `box` is missing.
    if not lnodes or any(n["id"] not in lnodes or "box" not in lnodes[n["id"]]
                         for n in graph["nodes"]):
        layout = _synth_layout(graph)
        lnodes = layout["nodes"]
    pad_x, pad_y = layout.get("padding", [10, 8])

    x0 = min(n["box"][0] for n in lnodes.values())
    y0 = min(n["box"][1] for n in lnodes.values())
    x1 = max(n["box"][0] + n["box"][2] for n in lnodes.values())
    y1 = max(n["box"][1] + n["box"][3] for n in lnodes.values())
    margin = 12
    s = min((width - 2 * margin) / max(1.0, x1 - x0),
            (height - 2 * margin) / max(1.0, y1 - y0), 0.85)
    ox = (width - (x1 - x0) * s) / 2 - x0 * s
    oy = (height - (y1 - y0) * s) / 2 - y0 * s

    def P(x, y):
        return (ox + x * s, oy + y * s)

    # --- Grid ---
    step = 24 * s
    while step < 9:
        step *= 2
    gx = ox % step
    while gx < width - 1:
        if gx > 1:
            dpg.draw_line((gx, 1), (gx, height - 1), color=BB_GRID_LINE, thickness=1,
                          parent=target)
        gx += step
    gy = oy % step
    while gy < height - 1:
        if gy > 1:
            dpg.draw_line((1, gy), (width - 1, gy), color=BB_GRID_LINE, thickness=1,
                          parent=target)
        gy += step

    # Reference text height: the one of the node text rows
    text_hs = sorted(it["rect"][3] for n in lnodes.values() for it in n["items"]
                     if it["kind"] == "text")
    font_h = text_hs[len(text_hs) // 2] if text_hs else 18

    def pin_point(node_id, side, pin):
        n = lnodes.get(node_id)
        if n is None:
            return None
        for p in n["pins"]:
            if p["side"] == side and p["pin"] == pin and p["y"] is not None:
                bx, _by, bw, _bh = n["box"]
                return P(bx if side == "in" else bx + bw, p["y"])
        return None

    def text_or_bar(x, y, w, h, text, color):
        size = h * s
        if size >= MIN_TEXT:
            dpg.draw_text(P(x, y), text, color=color, size=size, parent=target)
        elif w > 0:
            bh = max(1.2, h * s * 0.42)
            px, py = P(x, y + h / 2)
            dpg.draw_rectangle((px, py - bh / 2), (px + w * s, py + bh / 2),
                               color=(0, 0, 0, 0), fill=(*color[:3], 120),
                               rounding=bh / 2, parent=target)

    # --- Links: under the nodes, as in imnodes ---
    for e in graph.get("edges", []):
        a = pin_point(e["src"], "out", e["src_pin"])
        b = pin_point(e["dst"], "in", e["dst_pin"])
        if a is None or b is None:
            continue
        off = 0.25 * math.hypot(b[0] - a[0], b[1] - a[1])
        dpg.draw_bezier_cubic(a, (a[0] + off, a[1]), (b[0] - off, b[1]), b,
                              color=BB_LINK, thickness=max(1.0, 3 * s), parent=target)

    hl_key = None if highlight is None else str(highlight)

    # --- Nodes ---
    for node_id, n in lnodes.items():
        on = hl_key is not None and str(node_id) == hl_key
        body_col = BB_NODE_HL_BG if on else BB_NODE_BG
        title_col = BB_NODE_HL_TITLE if on else BB_NODE_TITLE
        outline_col = BB_NODE_HL_OUTLINE if on else BB_NODE_OUTLINE

        bx, by, bw, bh = n["box"]
        (px0, py0), (px1, py1) = P(bx, by), P(bx + bw, by + bh)
        r = max(1.5, 8 * s)
        dpg.draw_rectangle((px0, py0), (px1, py1), color=body_col, fill=body_col,
                           rounding=r, parent=target)

        tops = [it["rect"][1] for it in n["items"]]
        tops += [p["y"] for p in n["pins"] if p["y"] is not None]
        title_h = (min(tops) - by - pad_y) if (n.get("title") and tops) else 0
        if title_h > 2:
            th = title_h * s
            dpg.draw_rectangle((px0, py0), (px1, py0 + th), color=title_col,
                               fill=title_col, rounding=r, parent=target)
            if th > r:        # square bottom corners of the bar
                dpg.draw_rectangle((px0, py0 + th - r), (px1, py0 + th),
                                   color=title_col, fill=title_col,
                                   parent=target)
            # The title is kept readable (it identifies the block); if it does not
            # fit even at the minimum size, draw a bar
            size = max(font_h * s, MIN_TITLE)
            if size * 0.52 * len(n["title"]) <= (bw - pad_x) * s and th >= size * 0.8:
                dpg.draw_text((px0 + pad_x * s * 0.6, py0 + (th - size) / 2),
                              n["title"], color=BB_NODE_INK, size=size, parent=target)
            else:
                ty = by + (title_h - font_h) / 2
                text_or_bar(bx + pad_x, ty, min(bw - 2 * pad_x, 8.2 * len(n["title"])),
                            font_h, n["title"], BB_NODE_INK)

        dpg.draw_rectangle((px0, py0), (px1, py1), color=outline_col,
                           thickness=max(1.0, (2.5 if on else 1.0) * s),
                           rounding=r, parent=target)

        spec = BLOCKS.get(n.get("key"))
        for it in n["items"]:
            x, y, w, h = it["rect"]
            kind = it["kind"]
            if kind == "text":
                text_or_bar(x, y, w, h, it["text"], it.get("color") or BB_NODE_INK)
            elif kind in ("input", "combo"):
                fw = min(it.get("frame_w") or w, w)
                dpg.draw_rectangle(P(x, y), P(x + fw, y + h), color=BB_FIELD_BG,
                                   fill=BB_FIELD_BG, rounding=max(1, 4 * s),
                                   parent=target)
                if kind == "combo":
                    dpg.draw_rectangle(P(x + fw - h, y), P(x + fw, y + h),
                                       color=BB_COMBO_BTN, fill=BB_COMBO_BTN,
                                       rounding=max(1, 4 * s), parent=target)
                inner = fw - (h if kind == "combo" else 0) - 8
                text_or_bar(x + 4, y + h * 0.12, min(inner, 8.2 * len(it["text"])),
                            h * 0.8, it["text"], BB_NODE_INK)
                if it.get("label"):
                    text_or_bar(x + fw + 4, y + h * 0.12, w - fw - 4, h * 0.8,
                                it["label"], BB_NODE_INK)
            elif kind == "icon" and spec is not None:
                ix, iy = P(x, y)
                with _scaled_icons(ix, iy, s):
                    cBlockIcons.paint(spec.key, target, n.get("flags") or {})

        side = max(3.0, 7 * s)
        for p in n["pins"]:
            if p["y"] is None:
                continue
            cx, cy = P(bx if p["side"] == "in" else bx + bw, p["y"])
            col = PIN_ROLES.get(p["role"], PIN_ROLES["function"])
            dpg.draw_rectangle((cx - side / 2, cy - side / 2), (cx + side / 2, cy + side / 2),
                               color=col, fill=col, parent=target)


# ======================================================================
# SCREEN: RESULTS
# ======================================================================
class ResultScreen:
    """Screen where the circuit is simulated and plotted.

        rail (circuits + parameters) | column of plots

    A single isolated cell is simulated (no diffusion or plate yet). Plots
    are wide panels in a vertically scrolling column, so a time series is
    never tall and narrow.
    """

    tag = "result"
    SETTLE_FRAMES = 4
    # Traces keep the WHOLE history. While a plot follows the simulation only
    # the last WINDOW points are drawn; once the user pans or zooms, the whole
    # history is drawn, decimated to FREE_POINTS.
    WINDOW = 4000
    HISTORY_MAX = 200_000      # per series; beyond it old points are thinned
    FREE_POINTS = 20_000
    FREE_REFRESH = 0.3         # seconds between repaints in free view
    PREVIEW_DELAY = 1.2        # seconds resting on the selected circuit

    SPEEDS = {"1x (real)": 1.0, "2x": 2.0, "4x": 4.0, "10x": 10.0, "max": None}

    # Every card of the screen (background + soft border + rounding)
    CARDS = ("res_transport", "res_circuits", "res_params")

    def __init__(self, app):
        self.app = app

        # --- BASE design values ---
        self.base_margin = 14
        self.base_gap = 10
        self.base_transport_h = 44
        self.base_status_h = 22
        self.base_rail_w = 236
        self.base_btn_h = 28
        self.base_pad = 12           # inner padding of the cards

        self.margin = self.base_margin
        self.gap = self.base_gap
        self.transport_h = self.base_transport_h
        self.status_h = self.base_status_h
        self.rail_w = self.base_rail_w
        self.btn_h = self.base_btn_h
        self.pad = self.base_pad

        # Real measurements of the last frame (text does not scale like the
        # layout, so it is measured)
        self._line_h = 20
        self._frame_h = 26
        self._preview_w = 200
        self._preview_h = 150

        self._layout_key = None
        self._settle_frames = 0
        # Compact transport bar (short labels) when the window is too narrow.
        # `_tr_full_w` is its full width, to know when it fits again.
        self._tr_compact = False
        self._tr_full_w = 0
        self._show_clear = True

        # --- Simulation state ---
        self.engine = None
        self.circuit = None        # graph exported by the designer
        self.species = []
        self.runner = SimRunner(dt=0.05)

        # Moving a slider does NOT restart the run by default (so the change is
        # seen live); the "restart on change" checkbox does the opposite.
        self.restart_on_change = False

        # --- Plots ---
        self._graph_seq = 0
        self._graphs = []
        self.traces = {}           # series key -> ([t...], [v...])

        # --- Circuit list ---
        self.circuits = []
        self.selected = None
        self._row_theme_of = {}      # uid -> theme currently bound
        self._hover_uid = None       # row under the mouse
        self._hover_since = None     # since when (only if selected)
        self._preview_uid = None     # row whose thumbnail is shown
        self._row_h = 2 * self._line_h + 18
        self._ctx_entry = None       # row of the open context menu
        self._dlg_action = None      # what the dialog's OK does
        self._dlg_pending = None     # dialog to open in a few frames

        self.footer = FooterBar("res")
        # "Export as" menu: context menu and the icon of every circuit row
        self.export_menu = ExportMenu("res", self._on_exported)

        self.hoverable = {}

    # ------------------------------------------------------------------
    # CONSTRUCTION
    # ------------------------------------------------------------------
    def create(self):
        with dpg.child_window(tag=self.tag, show=False, parent="main_window",
                              width=-1, height=-1, no_scrollbar=True, border=False):
            self.create_transport()
            self.create_rail()
            self.create_graph_column()
            self.create_status()
            self.footer.create()

        self.create_preview_window()
        self.create_context_menu()
        self.create_dialog()
        self.create_handlers()
        self.apply_theme()
        self.export_menu.create(theme=self.popup_theme)
        self.add_graph()
        self.refresh_circuit_info()
        self.refresh_circuit_list()

    # --- TRANSPORT BAR ----------------------------------------------
    def create_transport(self):
        """Two anchored groups: time controls on the left, Guide on the
        right (positioned in _reposition, the gap depends on the width)."""
        with dpg.child_window(tag="res_transport", border=True,
                              width=-1, height=self.base_transport_h,
                              no_scrollbar=True):
            with dpg.group(tag="res_tr_left", horizontal=True):
                dpg.add_button(tag="res_btn_play", label="Play", width=76,
                               callback=self.toggle_run)
                dpg.add_button(tag="res_btn_step", label="Step", width=60,
                               callback=self.step_once)
                dpg.add_button(tag="res_btn_reset", label="Reset", width=64,
                               callback=self.reset_run)
                dpg.add_spacer(tag="res_tr_gap_0", width=14)
                dpg.add_text("speed", tag="res_speed_label", color=COL_DIM)
                dpg.add_combo(list(self.SPEEDS), tag="res_speed",
                              default_value="1x (real)", width=112,
                              callback=self._on_speed)
                dpg.add_spacer(tag="res_tr_gap_1", width=18)
                dpg.add_text("t = 0.000", tag="res_time", color=COL_ACCENT)

            with dpg.group(tag="res_tr_right", horizontal=True):
                dpg.add_button(tag="res_btn_guide", label="User guide",
                               callback=self.open_guide)

        self.hoverable.update({
            "res_btn_play": "Start or pause the integration.",
            "res_btn_step": "Advance exactly one dt. Use it to walk through a "
                            "transient one step at a time.",
            "res_btn_reset": "Back to the initial conditions. The parameter "
                             "values you have set are kept.",
            "res_speed": "1x runs in real time: one second of model time per "
                         "second on the clock. 2x, 4x and 10x are multiples "
                         "of that. max runs as fast as the computer can.",
            "res_btn_guide": "Open the user guide in its own window.",
        })

    # --- LEFT RAIL ---------------------------------------------------
    def create_rail(self):
        # Circuit list: one row per circuit (name + number of species). The
        # thumbnail appears when resting the mouse on the selected one.
        with dpg.child_window(tag="res_circuits", border=True,
                              width=self.base_rail_w, height=240,
                              no_scrollbar=True):
            with dpg.group(horizontal=True):
                dpg.add_text("Circuits", tag="res_circuit_title", color=COL_ACCENT)
                dpg.add_text("none yet", tag="res_circuit_name", color=COL_DIM)
            with dpg.child_window(tag="res_circuit_list", border=False,
                                  width=200, height=150):
                dpg.add_text("No circuits yet. Press \"New circuit\".",
                             tag="res_circuit_empty", color=COL_FAINT, wrap=190)
            with dpg.group(tag="res_circuit_btns", horizontal=True):
                dpg.add_button(tag="res_btn_new", label="New circuit", width=100,
                               height=self.base_btn_h, callback=self.new_circuit)
                dpg.add_button(tag="res_btn_edit", label="Edit circuit", width=100,
                               height=self.base_btn_h, callback=self.edit_circuit,
                               enabled=False)

        with dpg.child_window(tag="res_params", border=True,
                              width=self.base_rail_w, height=200):
            dpg.add_text("Parameters", color=COL_ACCENT)
            dpg.add_input_text(tag="res_param_filter", hint="Filter parameters",
                               width=-1, callback=self.refresh_params)
            dpg.add_spacer(height=2)
            # The sliders scroll; the checkbox stays at the bottom of the card
            with dpg.child_window(tag="res_param_scroll", border=False,
                                  width=-1, height=100):
                dpg.add_group(tag="res_param_list")
            dpg.add_checkbox(tag="res_restart", label="restart on change",
                             default_value=False, callback=self._on_restart_flag)

        self.hoverable.update({
            "res_btn_new": "Open an empty designer. Saving it adds a new "
                           "circuit to the list.",
            "res_btn_edit": "Edit the selected circuit (or double-click it).",
            "res_param_list": "Drag a slider, or Ctrl+click it to type a value.",
            "res_restart": "Restart the run whenever a parameter slider moves.",
            "res_circuit_list": "Click to select a circuit, double-click to "
                                "edit it, right-click to rename, duplicate, "
                                "export or delete it. Rest on the selected one "
                                "to see it.",
        })

    # --- PLOT COLUMN -------------------------------------------------
    def create_graph_column(self):
        with dpg.child_window(tag="res_graphs", border=False,
                              width=400, height=300):
            dpg.add_group(tag="res_graph_list")
            dpg.add_button(tag="res_btn_addgraph", label="+  Add graph",
                           width=-1, height=self.base_btn_h,
                           callback=lambda: self.add_graph())

        self.hoverable["res_btn_addgraph"] = "Add another plot panel."

    def create_status(self):
        # Not a card: a status line with a coloured dot
        with dpg.group(tag="res_status", horizontal=True):
            with dpg.drawlist(tag="res_status_dot", width=10, height=20):
                dpg.draw_circle((5, 10), 4, tag="res_status_dot_c",
                                color=COL_FAINT, fill=COL_FAINT)
            dpg.add_text("idle", tag="res_status_text", color=COL_DIM)

    def create_preview_window(self):
        """Floating thumbnail of the selected circuit (own window, so it
        can overlap the rest)."""
        with dpg.window(tag="res_preview_win", show=False, no_title_bar=True,
                        no_resize=True, no_move=True, no_collapse=True,
                        no_scrollbar=True, no_focus_on_appearing=True,
                        no_saved_settings=True, min_size=[20, 20],
                        width=self._preview_w, height=self._preview_h):
            dpg.add_drawlist(tag="res_preview_draw",
                             width=self._preview_w, height=self._preview_h)

    def create_context_menu(self):
        """Right-click menu on a circuit (a popup: closes on click outside)."""
        with dpg.window(tag="res_ctx", popup=True, show=False, autosize=True,
                        no_title_bar=True, no_move=True, no_saved_settings=True,
                        min_size=[120, 20]):
            dpg.add_text("", tag="res_ctx_title", color=COL_DIM)
            dpg.add_separator()
            dpg.add_selectable(label="Rename...", tag="res_ctx_rename", width=120,
                               callback=self._ctx_rename)
            dpg.add_selectable(label="Duplicate", tag="res_ctx_dup", width=120,
                               callback=self._ctx_duplicate)
            dpg.add_selectable(label="Edit", tag="res_ctx_edit", width=120,
                               callback=self._ctx_edit)
            dpg.add_selectable(label="Export...", tag="res_ctx_export", width=120,
                               callback=self._ctx_export)
            dpg.add_separator()
            dpg.add_selectable(label="Delete...", tag="res_ctx_delete", width=120,
                               callback=self._ctx_delete)

    def create_dialog(self):
        """One modal dialog for Rename and Delete: message, optional text
        field, OK / Cancel. What OK does is `_dlg_action`."""
        with dpg.window(tag="res_dlg", label="Circuit", modal=True, show=False,
                        no_resize=True, no_collapse=True, no_saved_settings=True,
                        width=320, height=140):
            dpg.add_text("", tag="res_dlg_msg", color=COL_ACCENT, wrap=290)
            dpg.add_input_text(tag="res_dlg_input", width=-1, on_enter=True,
                               callback=self._on_dlg_ok)
            dpg.add_text("", tag="res_dlg_err", color=COL_ERROR_STRONG, show=False)
            with dpg.group(horizontal=True):
                dpg.add_button(label="OK", tag="res_dlg_ok", width=90,
                               callback=self._on_dlg_ok)
                dpg.add_button(label="Cancel", width=90,
                               callback=self._close_dialog)

    def create_handlers(self):
        """Click = select, double click = edit, right click = menu, done with
        global handlers and hover tests (a row is a child window, which ImGui
        does not report as hovered while over its content).

        Dragging or scrolling on a plot leaves "follow" mode."""
        with dpg.handler_registry(tag="res_handlers"):
            dpg.add_mouse_click_handler(button=dpg.mvMouseButton_Left,
                                        callback=self._on_list_click)
            dpg.add_mouse_double_click_handler(button=dpg.mvMouseButton_Left,
                                               callback=self._on_list_double_click)
            dpg.add_mouse_click_handler(button=dpg.mvMouseButton_Right,
                                        callback=self._on_list_right_click)
            dpg.add_mouse_drag_handler(button=-1, threshold=4.0,
                                       callback=self._on_plot_interact)
            dpg.add_mouse_wheel_handler(callback=self._on_plot_interact)

    # ------------------------------------------------------------------
    # STYLE
    # ------------------------------------------------------------------
    def apply_theme(self):
        # Controls of the whole screen (bound to the root and inherited)
        with dpg.theme() as screen_theme:
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_BTN)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBg, COL_BAR_BG)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgActive, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_SliderGrab, COL_ACCENT_PRESS)
                dpg.add_theme_color(dpg.mvThemeCol_SliderGrabActive, COL_ACCENT)
                dpg.add_theme_color(dpg.mvThemeCol_CheckMark, COL_ACCENT)
                dpg.add_theme_color(dpg.mvThemeCol_PopupBg, COL_PANEL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Header, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderActive, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_CARD_EDGE)
                dpg.add_theme_color(dpg.mvThemeCol_TextDisabled, COL_FAINT)
                dpg.add_theme_color(dpg.mvThemeCol_ScrollbarBg, (0, 0, 0, 0))
                dpg.add_theme_color(dpg.mvThemeCol_ScrollbarGrab, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ScrollbarGrabHovered, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_ScrollbarGrabActive, COL_BTN_ACTIVE)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 6)
                dpg.add_theme_style(dpg.mvStyleVar_GrabRounding, 4)
                dpg.add_theme_style(dpg.mvStyleVar_PopupRounding, 6)
                dpg.add_theme_style(dpg.mvStyleVar_ScrollbarRounding, 6)
                dpg.add_theme_style(dpg.mvStyleVar_ScrollbarSize, 8)
                dpg.add_theme_style(dpg.mvStyleVar_FramePadding, 8, 4)
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, 8, 8)
        dpg.bind_item_theme(self.tag, screen_theme)

        with dpg.theme() as self.card_theme:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, COL_PANEL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_CARD_EDGE)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 10)
                dpg.add_theme_style(dpg.mvStyleVar_ChildBorderSize, 1)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding,
                                    self.base_pad, self.base_pad - 2)
        for tag in self.CARDS:
            dpg.bind_item_theme(tag, self.card_theme)

        # Plot column: transparent, no padding (cards align with the rest)
        with dpg.theme() as column_theme:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, (0, 0, 0, 0))
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 0, 0)
                self._column_spacing = dpg.add_theme_style(
                    dpg.mvStyleVar_ItemSpacing, 0, self.base_gap)
        dpg.bind_item_theme("res_graphs", column_theme)

        # Main action: Play is the only button filled with the accent
        with dpg.theme() as primary:
            with dpg.theme_component(dpg.mvButton):
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_ACCENT)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_ACCENT_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_ACCENT_PRESS)
                dpg.add_theme_color(dpg.mvThemeCol_Text, COL_ON_ACCENT)
        dpg.bind_item_theme("res_btn_play", primary)
        # "+" (add a species to a plot) shares the accent, so it stands out
        self.accent_theme = primary

        # Secondary buttons: no background until hovered
        with dpg.theme() as self.ghost_theme:
            with dpg.theme_component(dpg.mvButton):
                dpg.add_theme_color(dpg.mvThemeCol_Button, (0, 0, 0, 0))
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_Text, COL_DIM)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_CARD_EDGE)
                dpg.add_theme_style(dpg.mvStyleVar_FrameBorderSize, 1)
        dpg.bind_item_theme("res_btn_addgraph", self.ghost_theme)

        # Disabled buttons (Edit without a circuit)
        with dpg.theme(tag="res_disabled_theme"):
            with dpg.theme_component(dpg.mvButton, enabled_state=False):
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_BAR_BG)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_BAR_BG)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_BAR_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Text, COL_FAINT)
        dpg.bind_item_theme("res_btn_edit", "res_disabled_theme")

        # Rows of the circuit list
        def row_theme(bg):
            with dpg.theme() as th:
                with dpg.theme_component(dpg.mvChildWindow):
                    dpg.add_theme_color(dpg.mvThemeCol_ChildBg, bg)
                    dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 6)
                    dpg.add_theme_style(dpg.mvStyleVar_ChildBorderSize, 0)
                    dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 8, 4)
            return th
        self.row_idle_theme = row_theme((0, 0, 0, 0))
        self.row_hover_theme = row_theme(COL_OVERLAY_SOFT)
        self.row_selected_theme = row_theme(COL_BTN_ACTIVE)

        with dpg.theme() as list_theme:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, (0, 0, 0, 0))
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 0, 0)
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, 0, 4)
        dpg.bind_item_theme("res_circuit_list", list_theme)

        # Export icon of the circuit rows: no frame until hovered
        with dpg.theme() as self.icon_btn_theme:
            with dpg.theme_component(dpg.mvImageButton):
                dpg.add_theme_color(dpg.mvThemeCol_Button, (0, 0, 0, 0))
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_BTN_ACTIVE)
                dpg.add_theme_style(dpg.mvStyleVar_FramePadding, 3, 3)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 5)

        with dpg.theme() as ctx_theme:
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_PopupBg, COL_PANEL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_WindowBg, COL_PANEL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_PANEL_BORDER)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderActive, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBg, COL_BAR_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_BTN)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_CheckMark, COL_ACCENT)
                dpg.add_theme_style(dpg.mvStyleVar_WindowRounding, 8)
                dpg.add_theme_style(dpg.mvStyleVar_PopupRounding, 8)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 6)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 10, 8)
        self.popup_theme = ctx_theme
        for tag in ("res_ctx", "res_dlg"):
            dpg.bind_item_theme(tag, ctx_theme)

        with dpg.theme() as preview_theme:
            with dpg.theme_component(dpg.mvWindowAppItem):
                dpg.add_theme_color(dpg.mvThemeCol_WindowBg, COL_PANEL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_PANEL_BORDER)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 0, 0)
                dpg.add_theme_style(dpg.mvStyleVar_WindowRounding, 8)
                dpg.add_theme_style(dpg.mvStyleVar_WindowBorderSize, 1)
        dpg.bind_item_theme("res_preview_win", preview_theme)

        # Plots: transparent frame (the card gives the background), slightly
        # sunken plot area
        with dpg.theme() as self.plot_theme:
            with dpg.theme_component(dpg.mvPlot):
                self._plot_color("mvPlotCol_FrameBg", (0, 0, 0, 0))
                self._plot_color("mvPlotCol_PlotBg", COL_SUNKEN)
                self._plot_color("mvPlotCol_PlotBorder", (0, 0, 0, 0))
                self._plot_color("mvPlotCol_LegendBg", COL_PLOT_LEGEND_BG)
                self._plot_color("mvPlotCol_LegendBorder", COL_CARD_EDGE)
                self._plot_color("mvPlotCol_LegendText", COL_TEXT_SOFT)
                self._plot_color("mvPlotCol_AxisGrid", COL_PLOT_GRID)
                self._plot_color("mvPlotCol_XAxisGrid", COL_PLOT_GRID)
                self._plot_color("mvPlotCol_YAxisGrid", COL_PLOT_GRID)
                self._plot_color("mvPlotCol_AxisText", COL_DIM)
                self._plot_color("mvPlotCol_Crosshairs", COL_PLOT_CROSSHAIR)
                self._plot_color("mvPlotCol_AxisBg", (0, 0, 0, 0))
                self._plot_color("mvPlotCol_AxisBgHovered", COL_PLOT_AXIS_HOVER)
                self._plot_color("mvPlotCol_AxisBgActive", COL_PLOT_AXIS_ACTIVE)
                self._plot_style("mvPlotStyleVar_PlotPadding", 4, 4)
                self._plot_style("mvPlotStyleVar_LineWeight", 2.0)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 6)

        with dpg.theme() as self.graph_card_theme:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, COL_PANEL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_CARD_EDGE)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 10)
                dpg.add_theme_style(dpg.mvStyleVar_ChildBorderSize, 1)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding,
                                    self.base_pad, self.base_pad - 2)
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, 6, 6)
        for g in self._graphs:
            self._style_graph(g)

    @staticmethod
    def _plot_color(const_name, color):
        # Names change between ImPlot versions: apply whichever exists
        const = getattr(dpg, const_name, None)
        if const is not None:
            dpg.add_theme_color(const, color, category=dpg.mvThemeCat_Plots)

    @staticmethod
    def _plot_style(const_name, *values):
        const = getattr(dpg, const_name, None)
        if const is not None:
            dpg.add_theme_style(const, *values, category=dpg.mvThemeCat_Plots)

    def apply_fonts(self):
        self.invalidate_layout()

    # ------------------------------------------------------------------
    # CIRCUIT
    # ------------------------------------------------------------------
    def load_circuit(self, graph):
        """Load the graph exported by the designer."""
        self.circuit = graph
        # Only the species NAMES are needed here (series drop-downs)
        self.species = list((graph or {}).get("species_names") or
                            [s["name"] for s in (graph or {}).get("species", [])
                             if isinstance(s, dict)])
        self.build_engine()
        self.refresh_circuit_info()
        self.refresh_params()
        self.refresh_all_series_sources()
        self._prune_series()
        for g in self._graphs:
            self._fill_analysis(g)
        self._restart_traces()

    def build_engine(self):
        # Animation settings travel with the circuit
        self.apply_sim_settings()
        # Engine never raises: a circuit that does not compile keeps `error`
        self.engine = (Engine(self.circuit, solver=self.runner.solver)
                       if self.circuit else None)
        self.runner.only(self.engine)
        self.runner.pause()
        self._sync_play_label()
        # Record EVERY species, not only the plotted ones: the t(K) analysis
        # needs the regulator, and a series added later starts at t = 0
        self._rec_names = self.series_names()

    def apply_sim_settings(self):
        sim = dict(DEFAULT_SIM)
        sim.update((self.circuit or {}).get("sim") or {})
        try:
            self.runner.dt = max(1e-4, float(sim["dt"]))
        except (TypeError, ValueError):
            self.runner.dt = DEFAULT_SIM["dt"]
        self.runner.set_solver(sim["solver"] if sim["solver"] in ("RK4", "Euler")
                               else "RK4")
        try:
            self.runner.stop_at = max(0.0, float(sim.get("t_end") or 0.0))
        except (TypeError, ValueError):
            self.runner.stop_at = 0.0
        speed = sim.get("speed")
        if speed in self.SPEEDS:
            self.runner.speed = self.SPEEDS[speed]
            if dpg.does_item_exist("res_speed"):
                dpg.set_value("res_speed", speed)

    def series_names(self):
        """What can be plotted: species and, if any, probes."""
        if self.engine is not None and self.engine.error is None:
            names = self.engine.series_names()
            # species first, in the designer's order
            return [n for n in self.species if n in names] + \
                   [n for n in names if n not in self.species]
        return list(self.species)

    def _prune_series(self):
        """Remove from the plots the series of species the circuit no longer has."""
        valid = set(self.series_names())
        for g in self._graphs:
            keep = []
            for s in g["series"]:
                if s["species"] in valid:
                    keep.append(s)
                elif dpg.does_item_exist(s["tag"]):
                    dpg.delete_item(s["tag"])
            g["series"] = keep

    def refresh_circuit_info(self):
        if not dpg.does_item_exist("res_circuit_name"):
            return
        n = len(self.circuits)
        dpg.set_value("res_circuit_name", f"{n} saved" if n else "none yet")
        dpg.configure_item("res_circuit_name", color=COL_DIM if n else COL_FAINT)
        # "Edit circuit" only with a selected circuit
        if dpg.does_item_exist("res_btn_edit"):
            dpg.configure_item("res_btn_edit", enabled=self.selected is not None)

    # --- CIRCUIT LIST ------------------------------------------------
    @staticmethod
    def _row_tag(entry):
        return f"res_crow_{entry['editor'].uid}"

    def _find_entry(self, editor):
        for entry in self.circuits:
            if entry["editor"] is editor:
                return entry
        return None

    def store_circuit(self, editor, graph):
        """Add (new circuit) or update (edit) an entry and select it."""
        entry = self._find_entry(editor)
        if entry is None:
            entry = {"editor": editor, "graph": graph}
            self.circuits.append(entry)
        else:
            entry["graph"] = graph
        self.refresh_circuit_list()
        self.select_circuit(entry, force=True)

    def refresh_circuit_list(self):
        """Rebuild the rows: name (title) and species count (subtitle)."""
        target = "res_circuit_list"
        if not dpg.does_item_exist(target):
            return
        for tag in list(dpg.get_item_children(target, 1) or []):
            if dpg.get_item_alias(tag) != "res_circuit_empty":
                dpg.delete_item(tag)
        self._row_theme_of.clear()
        self._hide_preview()
        dpg.configure_item("res_circuit_empty", show=not self.circuits)

        for entry in self.circuits:
            graph = entry["graph"] or {}
            uid = entry["editor"].uid
            n = len(graph.get("species", []))
            with dpg.child_window(tag=self._row_tag(entry), parent=target,
                                  width=-1, height=self._row_h,
                                  border=False, no_scrollbar=True):
                dpg.add_text(graph.get("name") or f"Circuit {uid}",
                             tag=f"res_crow_{uid}_name", color=COL_TEXT)
                dpg.add_text(f"{n} species" if n != 1 else "1 species",
                             tag=f"res_crow_{uid}_sub", color=COL_FAINT)
                # Placed at the right end by _place_row_icons
                icon = self._icon_size()
                dpg.add_image_button(export_icon(), tag=f"res_crow_{uid}_exp",
                                     width=icon, height=icon,
                                     tint_color=COL_DIM + (255,),
                                     callback=self._on_row_export,
                                     user_data=entry, pos=[0, 0])
                dpg.bind_item_theme(f"res_crow_{uid}_exp", self.icon_btn_theme)
            self.hoverable[f"res_crow_{uid}_exp"] = "Export this circuit."
        self._icons_key = None
        self._sync_row_themes()
        self.refresh_circuit_info()

    def _icon_size(self):
        return max(14, int(self._line_h * 0.8))

    def _place_row_icons(self):
        """Export icon at the right end of every row, centred vertically.
        Rows are child windows: their content is positioned in local
        coordinates, so only the list width and the row height matter."""
        if not self.circuits or not dpg.does_item_exist("res_circuit_list"):
            return
        list_w = dpg.get_item_configuration("res_circuit_list")["width"]
        list_h = dpg.get_item_configuration("res_circuit_list")["height"]
        # Room for the list's own scrollbar when the rows do not fit
        overflow = len(self.circuits) * (self._row_h + 4) > list_h
        key = (list_w, list_h, self._row_h, self._line_h, overflow,
               len(self.circuits))
        if key == getattr(self, "_icons_key", None):
            return
        self._icons_key = key
        icon = self._icon_size()
        side = icon + 2 * 3                    # icon + frame padding
        x = list_w - side - 6 - (10 if overflow else 0)
        y = max(0, (self._row_h - side) // 2)
        for entry in self.circuits:
            tag = f"res_crow_{entry['editor'].uid}_exp"
            if dpg.does_item_exist(tag):
                dpg.configure_item(tag, width=icon, height=icon, pos=[int(x), int(y)])

    def _on_row_export(self, sender=None, app_data=None, user_data=None):
        if user_data in self.circuits:
            self._hide_preview()
            self.open_export(user_data)

    def open_export(self, entry, delay=0):
        """The same "Export as" menu as the editor's, for a saved circuit.
        Its graph carries the slider values set here."""
        self.export_menu.open(lambda: entry["graph"],
                              name=self._entry_name(entry), delay=delay)

    def _on_exported(self, ok, message):
        self._notice = (message.replace("`", ""), time.perf_counter())

    def _sync_row_themes(self):
        """Selected: marked background, accent name. Hover: soft background."""
        for entry in self.circuits:
            uid = entry["editor"].uid
            tag = self._row_tag(entry)
            if not dpg.does_item_exist(tag):
                continue
            if entry is self.selected:
                theme = self.row_selected_theme
            elif uid == self._hover_uid:
                theme = self.row_hover_theme
            else:
                theme = self.row_idle_theme
            if self._row_theme_of.get(uid) != theme:
                self._row_theme_of[uid] = theme
                dpg.bind_item_theme(tag, theme)
                dpg.configure_item(f"res_crow_{uid}_name",
                                   color=COL_ACCENT if entry is self.selected else COL_TEXT)

    @staticmethod
    def _rect(tag):
        """(x, y, w, h) of the last frame, or None if not drawn yet."""
        if not dpg.does_item_exist(tag):
            return None
        state = dpg.get_item_state(tag)
        if "rect_min" not in state or "rect_size" not in state:
            return None
        (x, y), (w, h) = state["rect_min"], state["rect_size"]
        return (x, y, w, h)

    def _entry_under_mouse(self):
        """Row under the mouse (child windows report `hovered`, already
        clipped by the list scroll)."""
        if not dpg.is_item_shown(self.tag):
            return None
        for entry in self.circuits:
            tag = self._row_tag(entry)
            if dpg.does_item_exist(tag) and dpg.is_item_hovered(tag):
                return entry
        return None

    def _modal_open(self):
        if dpg.does_item_exist("res_dlg") and dpg.is_item_shown("res_dlg"):
            return True
        if dpg.does_item_exist("res_ctx") and dpg.is_item_shown("res_ctx"):
            return True
        if self.export_menu.is_open():
            return True
        return any(dpg.does_item_exist(ed.t("name_dlg"))
                   and dpg.is_item_shown(ed.t("name_dlg"))
                   for ed in self.app.editors)

    def _on_list_click(self, sender, app_data, user_data):
        if self.app.active_screen is not self or self._modal_open():
            return
        entry = self._entry_under_mouse()
        if entry is not None:
            self.select_circuit(entry)

    def _on_list_double_click(self, sender, app_data, user_data):
        """Double click = select + "Edit circuit"."""
        if self.app.active_screen is not self or self._modal_open():
            return
        entry = self._entry_under_mouse()
        if entry is not None:
            self.select_circuit(entry)
            self.edit_circuit()

    def _on_list_right_click(self, sender, app_data, user_data):
        """Right click on a row: Rename / Duplicate / Edit / Delete. Does not
        change the selection."""
        if self.app.active_screen is not self or self._modal_open():
            return
        entry = self._entry_under_mouse()
        if entry is None:
            return
        self._ctx_entry = entry
        self._hide_preview()
        name = (entry["graph"] or {}).get("name") or f"Circuit {entry['editor'].uid}"
        dpg.set_value("res_ctx_title", name)
        # Fixed width: a default selectable fills its window and a popup
        # fits its content, so the menu grew every frame
        w = self._text_width([name, "Rename...", "Duplicate", "Export...",
                              "Delete..."]) + 12
        for tag in ("res_ctx_rename", "res_ctx_dup", "res_ctx_edit",
                    "res_ctx_export", "res_ctx_delete"):
            dpg.configure_item(tag, width=w)
        x, y = dpg.get_mouse_pos(local=False)
        dpg.configure_item("res_ctx", show=True, pos=[int(x), int(y)])

    @staticmethod
    def _text_width(labels):
        widest = 0.0
        for label in labels:
            try:
                size = dpg.get_text_size(label)
            except Exception:
                size = None
            widest = max(widest, size[0] if size else 17 * len(label))
        # get_text_size works at the loaded font size: apply the global scale
        try:
            widest *= dpg.get_global_font_scale()
        except Exception:
            pass
        return int(widest)

    def _ctx_close(self):
        if dpg.does_item_exist("res_ctx"):
            dpg.configure_item("res_ctx", show=False)

    def _ctx_target(self):
        """The menu's row, if it still exists."""
        entry = self._ctx_entry
        self._ctx_close()
        return entry if entry in self.circuits else None

    def _entry_name(self, entry):
        return (entry["graph"] or {}).get("name") or f"Circuit {entry['editor'].uid}"

    def _ctx_rename(self, sender=None, app_data=None, user_data=None):
        entry = self._ctx_target()
        if entry is None:
            return
        self._open_dialog("Rename circuit", "New name:", self._entry_name(entry),
                          lambda text: self._rename(entry, text))

    def _ctx_duplicate(self, sender=None, app_data=None, user_data=None):
        entry = self._ctx_target()
        if entry is not None:
            self.duplicate_circuit(entry)

    def _ctx_edit(self, sender=None, app_data=None, user_data=None):
        entry = self._ctx_target()
        if entry is None:
            return
        self.select_circuit(entry)
        self.edit_circuit()

    def _ctx_export(self, sender=None, app_data=None, user_data=None):
        entry = self._ctx_target()
        if entry is not None:
            # Opened a few frames later: ImGui closes a popup opened in the
            # same frame another popup (this menu) closes
            self.open_export(entry, delay=2)

    def _ctx_delete(self, sender=None, app_data=None, user_data=None):
        entry = self._ctx_target()
        if entry is None:
            return
        self._open_dialog("Delete circuit",
                          f"Delete \"{self._entry_name(entry)}\"? This cannot be undone.",
                          None, lambda _text: self.delete_circuit(entry),
                          ok_label="Delete")

    # --- Dialog ----------------------------------------------------------
    def _open_dialog(self, title, message, text, action, ok_label="OK"):
        """`text` = None hides the field. `action(text)` returns an error
        message (dialog stays open) or None.

        Opened two frames later (`_poll_dialog`): it is requested from a
        popup, and ImGui closes a modal opened in the same frame a popup
        closes."""
        self._dlg_pending = [2, (title, message, text, action, ok_label)]

    def _poll_dialog(self):
        pending = getattr(self, "_dlg_pending", None)
        if pending is None:
            return
        pending[0] -= 1
        if pending[0] > 0:
            return
        self._dlg_pending = None
        self._show_dialog(*pending[1])

    def _show_dialog(self, title, message, text, action, ok_label):
        self._dlg_action = action
        dpg.configure_item("res_dlg", label=title)
        dpg.set_value("res_dlg_msg", message)
        dpg.configure_item("res_dlg_input", show=text is not None)
        dpg.set_value("res_dlg_input", text or "")
        dpg.configure_item("res_dlg_err", show=False)
        dpg.configure_item("res_dlg_ok", label=ok_label)
        w, h = 320, (140 if text is not None else 110)
        vp_w, vp_h = GuiUtils.get_viewport_size()
        dpg.configure_item("res_dlg", show=True, width=w, height=h,
                           pos=[max(0, (vp_w - w) // 2), max(0, (vp_h - h) // 2)])
        if text is not None:
            dpg.focus_item("res_dlg_input")

    def _on_dlg_ok(self, sender=None, app_data=None, user_data=None):
        action, text = self._dlg_action, dpg.get_value("res_dlg_input")
        if action is None:
            self._close_dialog()
            return
        error = action(text)
        if error:
            dpg.set_value("res_dlg_err", error)
            dpg.configure_item("res_dlg_err", show=True)
            return
        self._close_dialog()

    def _close_dialog(self, sender=None, app_data=None, user_data=None):
        self._dlg_action = None
        self._dlg_pending = None
        if dpg.does_item_exist("res_dlg"):
            dpg.configure_item("res_dlg", show=False)

    # --- Actions on a circuit --------------------------------------------
    def _rename(self, entry, text):
        name = (text or "").strip()
        if not name:
            return "The circuit needs a name."
        taken = {self._entry_name(e) for e in self.circuits if e is not entry}
        if name in taken:
            return "There is already a circuit with that name."
        # Keep the list graph and the editor's saved graph in sync
        for graph in (entry["graph"], entry["editor"].saved_graph):
            if graph is not None:
                graph["name"] = name
        entry["editor"].circuit_name = name
        self.refresh_circuit_list()
        return None

    def _unique_name(self, base):
        taken = {self._entry_name(e) for e in self.circuits}
        name, i = f"{base} (copy)", 2
        while name in taken:
            name, i = f"{base} (copy {i})", i + 1
        return name

    def duplicate_circuit(self, entry):
        """Independent copy: a new editor with the same graph."""
        graph = copy.deepcopy(entry["graph"] or {})
        graph["name"] = self._unique_name(self._entry_name(entry))
        editor = self.app.spawn_editor()
        editor.circuit_name = graph["name"]
        editor.saved_graph = graph
        new = {"editor": editor, "graph": graph}
        self.circuits.insert(self.circuits.index(entry) + 1, new)
        self.refresh_circuit_list()

    def delete_circuit(self, entry):
        if entry not in self.circuits:
            return None
        was_selected = entry is self.selected
        self.circuits.remove(entry)
        self.app.discard_editor(entry["editor"])
        if was_selected:
            self.selected = None
            self.circuit = None
            self.species = []
            self.engine = None
            self._rec_names = []
            self.runner.only(None)
            self.runner.pause()
            self._sync_play_label()
            self.refresh_params()
            self.refresh_all_series_sources()
            self._prune_series()
            for g in self._graphs:
                self._fill_analysis(g)
            self._restart_traces()
        self.refresh_circuit_list()
        return None

    def select_circuit(self, entry, force=False):
        """Mark the row and load the circuit into the simulator."""
        changed = entry is not self.selected
        self.selected = entry
        self._hover_since = None
        self._hide_preview()
        if changed or force:
            self.load_circuit(entry["graph"])
        self._sync_row_themes()
        self.refresh_circuit_info()

    def _fit_rows(self):
        """Row height = title + subtitle + padding, measured on the last frame."""
        for entry in self.circuits:
            uid = entry["editor"].uid
            name = self._rect(f"res_crow_{uid}_name")
            sub = self._rect(f"res_crow_{uid}_sub")
            if name is None or sub is None or sub[3] <= 0:
                continue
            needed = int(sub[1] + sub[3] - name[1]) + 2 * 4 + 2
            if needed != self._row_h:
                self._row_h = needed
                for e in self.circuits:
                    if dpg.does_item_exist(self._row_tag(e)):
                        dpg.configure_item(self._row_tag(e), height=needed)
            return

    def _poll_circuit_list(self):
        """Row hover and delayed thumbnail of the selected circuit."""
        self._fit_rows()
        self._place_row_icons()
        entry = None if self._modal_open() else self._entry_under_mouse()
        uid = entry["editor"].uid if entry else None
        if uid != self._hover_uid:
            self._hover_uid = uid
            self._hover_since = None
            self._sync_row_themes()

        if entry is None or entry is not self.selected:
            self._hover_since = None
            self._hide_preview()
            return

        now = time.perf_counter()
        if self._hover_since is None:
            self._hover_since = now
        elif now - self._hover_since >= self.PREVIEW_DELAY and self._preview_uid != uid:
            self._show_preview(entry)

    def _show_preview(self, entry):
        """Thumbnail of the circuit, right of the rail: the same picture as
        the Environment preview (blocks open), so circuits are recognisable.
        """
        graph = entry["graph"] or {}
        w, h = self._preview_w, self._preview_h
        dpg.configure_item("res_preview_win", width=w, height=h)
        dpg.configure_item("res_preview_draw", width=w, height=h)
        dpg.delete_item("res_preview_draw", children_only=True)
        draw_circuit("res_preview_draw", graph, w, h, font_px=self._line_h)

        # Screen position from the texts (child windows report none): the row
        # starts 4 px above the name, the card `pad` px left of the title
        name = self._rect(f"res_crow_{entry['editor'].uid}_name")
        title = self._rect("res_circuit_title")
        if name is None or title is None:
            return
        y0 = name[1] - 4
        rx, rw = title[0] - self.pad, self.rail_w
        _, vp_h = GuiUtils.get_viewport_size()
        x = rx + rw + self.gap
        y = GuiUtils.clamp(y0, self.margin, max(self.margin, vp_h - h - self.margin))
        dpg.configure_item("res_preview_win", show=True, pos=[int(x), int(y)])
        self._preview_uid = entry["editor"].uid

    def _hide_preview(self):
        self._preview_uid = None
        if dpg.does_item_exist("res_preview_win"):
            dpg.configure_item("res_preview_win", show=False)

    def refresh_params(self, sender=None, app_data=None):
        """Live sliders, grouped by block and filtered by the search box
        (label on the left, slider on the right, in a table).
        """
        target = "res_param_list"
        if not dpg.does_item_exist(target):
            return
        dpg.delete_item(target, children_only=True)

        needle = (dpg.get_value("res_param_filter") or "").lower()
        rows = 0
        for node in (self.circuit or {}).get("nodes", []):
            params = node.get("params", {})
            species = node.get("species_label") or node.get("name")
            labels = node.get("param_labels") or {}

            def label_of(p):
                return labels.get(p) or f"{p}_{species or '?'}"

            shown = [(p, m) for p, m in params.items()
                     if not needle or needle in label_of(p).lower()]
            if not shown:
                continue

            with dpg.group(parent=target, horizontal=True):
                dpg.add_text(node.get("label") or node.get("key", ""),
                             color=COL_TEXT_SOFT)
                if species:
                    dpg.add_text(species, color=COL_FAINT)

            with dpg.table(parent=target, header_row=False,
                           policy=dpg.mvTable_SizingStretchProp,
                           pad_outerX=False):
                dpg.add_table_column(init_width_or_weight=0.4)
                dpg.add_table_column(init_width_or_weight=0.6)
                for pname, meta in shown:
                    rows += 1
                    tag = f"res_p_{node['id']}_{pname}"
                    with dpg.table_row():
                        dpg.add_text(label_of(pname), color=COL_DIM)
                        dpg.add_slider_float(tag=tag, label=f"##{tag}",
                                             default_value=float(meta["value"]),
                                             min_value=float(meta["min"]),
                                             max_value=float(meta["max"]),
                                             width=-1, format="%.3f",
                                             clamped=False,
                                             callback=self._on_param,
                                             user_data=(node["id"], pname))
            dpg.add_spacer(parent=target, height=4)

        if rows == 0:
            msg = ("No parameters match the filter." if needle and self.circuit
                   else "Load a circuit to tune its parameters.")
            dpg.add_text(msg, parent=target, color=COL_FAINT,
                         wrap=max(120, self.rail_w - 2 * self.pad))

    def _on_param(self, sender, app_data, user_data):
        node_id, pname = user_data
        value = float(app_data)
        # Ctrl+click lets the user type a value. Above the range it is accepted
        # and the slider grows; never below 0 (constants are not negative)
        if value < 0.0:
            value = 0.0
            dpg.set_value(sender, value)
        cfg = dpg.get_item_configuration(sender)
        if value > cfg["max_value"]:
            dpg.configure_item(sender, max_value=value)
        if value < cfg["min_value"]:
            dpg.configure_item(sender, min_value=value)
        for node in (self.circuit or {}).get("nodes", []):
            if node["id"] == node_id:
                meta = node["params"][pname]
                meta["value"] = value
                meta["max"] = max(float(meta["max"]), value)
                meta["min"] = min(float(meta["min"]), value)
                label = (node.get("param_labels") or {}).get(pname, pname)
                node.setdefault("param_values", {})[label] = value
                if self.engine is not None:
                    self.engine.set_param(label, value)

        if self.engine is not None:
            self.engine.substeps = getattr(self.engine, "substeps", 1)

        if self.restart_on_change:
            self.reset_run()

    def _on_restart_flag(self, sender, app_data):
        self.restart_on_change = bool(app_data)

    # ------------------------------------------------------------------
    # PLOTS
    # ------------------------------------------------------------------
    def sources(self):
        """Available series sources. A single cell is simulated, so there is
        one; kept as a list so adding one does not change the plot header.
        """
        return ["cell"]

    def _source_choice(self):
        return len(self.sources()) > 1

    def add_graph(self, series=None):
        self._graph_seq += 1
        gid = self._graph_seq
        prefix = f"res_g{gid}"
        # follow: the view follows the simulation (True) or the user moved it
        record = {"id": gid, "prefix": prefix, "series": [], "seq": 0,
                  "follow": True, "last_free": 0.0, "analysis": {},
                  "an_items": [], "last_an": 0.0}

        # Each plot is a card: sources on the left, actions on the right, plot below
        with dpg.child_window(tag=f"{prefix}_wrap", parent="res_graph_list",
                              border=True, width=-1, height=240,
                              no_scrollbar=True):
            with dpg.table(header_row=False, policy=dpg.mvTable_SizingStretchProp,
                           pad_outerX=False):
                dpg.add_table_column(init_width_or_weight=1.0)
                dpg.add_table_column(width_fixed=True)
                with dpg.table_row():
                    with dpg.group(horizontal=True):
                        # With a single possible source the drop-down is hidden
                        dpg.add_combo(self.sources(), tag=f"{prefix}_src", width=96,
                                      default_value=(self.sources() or [""])[0],
                                      show=self._source_choice())
                        names = self.series_names()
                        dpg.add_combo(names, tag=f"{prefix}_sp", width=96,
                                      default_value=(names or [""])[0])
                        dpg.add_button(tag=f"{prefix}_add", label="+", width=28,
                                       callback=self._on_add_series, user_data=gid)
                    with dpg.group(horizontal=True):
                        dpg.add_button(tag=f"{prefix}_an", label="Analysis",
                                       callback=self._on_analysis, user_data=gid)
                        dpg.add_button(tag=f"{prefix}_fit", label="Reset view",
                                       callback=self._on_fit_graph, user_data=gid)
                        dpg.add_button(tag=f"{prefix}_clear", label="Clear",
                                       callback=self._on_clear_series, user_data=gid)
                        dpg.add_button(tag=f"{prefix}_del", label="x", width=28,
                                       callback=self._on_del_graph, user_data=gid)

            # crosshairs=True: hovering the trace reads time and value
            with dpg.plot(tag=f"{prefix}_plot", height=150, width=-1,
                          crosshairs=True, anti_aliased=True):
                dpg.add_plot_legend()
                dpg.add_plot_axis(dpg.mvXAxis, label="t", tag=f"{prefix}_x")
                dpg.add_plot_axis(dpg.mvYAxis, tag=f"{prefix}_y")

        # Analysis drop-down: its own popup window (deleted in _on_del_graph)
        with dpg.window(tag=f"{prefix}_an_pop", popup=True, show=False,
                        autosize=True, no_title_bar=True, no_move=True,
                        no_saved_settings=True, min_size=[200, 40]):
            dpg.add_text("Analysis", color=COL_ACCENT)
            dpg.add_text("Items in yellow are not available yet.",
                         color=COL_FAINT)
            dpg.add_separator()
            dpg.add_group(tag=f"{prefix}_an_list")
        if hasattr(self, "popup_theme"):
            dpg.bind_item_theme(f"{prefix}_an_pop", self.popup_theme)

        self.hoverable.update({
            f"{prefix}_an": "Overlays on this plot: steady states, the time "
                            "each repression or activation switches on... "
                            "(work in progress).",
            f"{prefix}_fit": "Back to following the simulation. Dragging or "
                             "zooming the plot frees it so you can look at "
                             "earlier values.",
        })

        self._graphs.append(record)
        self._style_graph(record)
        self._fill_analysis(record)
        for s in (series or []):
            self._add_series(record, s["source"], s["species"])
        self.invalidate_layout()
        return record

    def _style_graph(self, g):
        if not hasattr(self, "plot_theme"):
            return        # called before apply_theme, which does it later
        p = g["prefix"]
        if dpg.does_item_exist(f"{p}_wrap"):
            dpg.bind_item_theme(f"{p}_wrap", self.graph_card_theme)
        if dpg.does_item_exist(f"{p}_plot"):
            dpg.bind_item_theme(f"{p}_plot", self.plot_theme)
        for tag in (f"{p}_an", f"{p}_fit", f"{p}_clear", f"{p}_del"):
            if dpg.does_item_exist(tag):
                dpg.bind_item_theme(tag, self.ghost_theme)
        if dpg.does_item_exist(f"{p}_add") and hasattr(self, "accent_theme"):
            dpg.bind_item_theme(f"{p}_add", self.accent_theme)
        if dpg.does_item_exist(f"{p}_an_pop") and hasattr(self, "popup_theme"):
            dpg.bind_item_theme(f"{p}_an_pop", self.popup_theme)

    def _find_graph(self, gid):
        for g in self._graphs:
            if g["id"] == gid:
                return g
        return None

    def _on_add_series(self, sender, app_data, user_data):
        g = self._find_graph(user_data)
        if g is None:
            return
        src = dpg.get_value(f"{g['prefix']}_src")
        sp = dpg.get_value(f"{g['prefix']}_sp")
        if src and sp and sp in self.series_names():
            self._add_series(g, src, sp)

    def _add_series(self, g, source, species):
        key = f"{source}|{species}"
        if any(s["source"] == source and s["species"] == species
               for s in g["series"]):
            return
        # Own counter for the tag: len(series) could repeat a live tag after a
        # series is removed
        g["seq"] += 1
        tag = f"{g['prefix']}_s{g['seq']}"
        if dpg.does_item_exist(tag):
            dpg.delete_item(tag)
        colour = SERIES_COLORS[len(g["series"]) % len(SERIES_COLORS)]

        label = f"{source} {species}" if self._source_choice() else species
        dpg.add_line_series([], [], label=label,
                            parent=f"{g['prefix']}_y", tag=tag)
        with dpg.theme() as th:
            with dpg.theme_component(dpg.mvLineSeries):
                dpg.add_theme_color(dpg.mvPlotCol_Line, colour,
                                    category=dpg.mvThemeCat_Plots)
        dpg.bind_item_theme(tag, th)

        g["series"].append({"source": source, "species": species,
                            "tag": tag, "key": key})
        if key not in self.traces:
            # Series added mid-run: start with the current value
            self.traces[key] = ([], [])
            v = None if self.engine is None else self.engine.value(species)
            if v is not None:
                self.traces[key][0].append(self.engine.t)
                self.traces[key][1].append(v)
        self._push_graph(g, force=True)

    def _on_fit_graph(self, sender, app_data, user_data):
        """Back to follow mode: last WINDOW points, axes fitted."""
        g = self._find_graph(user_data)
        if g is None:
            return
        g["follow"] = True
        self._push_graph(g, force=True)

    def _on_plot_interact(self, sender, app_data, user_data):
        """Dragging or scrolling on a plot frees the view: axes stay where
        the user leaves them and the whole history is drawn."""
        if self.app.active_screen is not self or self._modal_open():
            return
        for g in self._graphs:
            plot = f"{g['prefix']}_plot"
            if g["follow"] and dpg.does_item_exist(plot) and dpg.is_item_hovered(plot):
                g["follow"] = False
                self._push_graph(g, force=True)

    # --- Analysis ----------------------------------------------------------
    # Each item: (key, label, hint, implemented). Pending ones show in yellow.
    AN_REFRESH = 0.25          # seconds between recomputations while running

    def _analysis_items(self):
        items = [
            ("t50", "t50 (time to half of the final value)",
             "For each species on this plot: when it first gets halfway "
             "between its value at t = 0 and its current (last) value. Run "
             "until the curve settles for the true t50.", True),
            ("steady", "Steady state",
             "A horizontal line at the value each plotted species settles "
             "to. Not available yet.", False),
            ("peaks", "Peaks and troughs",
             "Mark the maxima and minima of each plotted species. Not "
             "available yet.", False),
        ]
        for node in (self.circuit or {}).get("nodes", []):
            labels = node.get("param_labels") or {}
            inc = node.get("incoming") or {}
            for raw, pin, verb in (("K_rep", "repression", "repression"),
                                   ("K_act", "activation", "activation")):
                label = labels.get(raw)
                if not label:
                    continue
                reg = inc.get(pin) or "?"
                target = node.get("species_label") or "?"
                items.append((f"t:{label}", f"t({label})",
                              f"First time {reg} reaches {label}. At that "
                              f"concentration the {verb} of {target} is at "
                              f"half strength: the production of {target} "
                              f"is half its maximum (beta/2).", True))
        return items

    def _fill_analysis(self, g):
        target = f"{g['prefix']}_an_list"
        if not dpg.does_item_exist(target):
            return
        dpg.delete_item(target, children_only=True)
        valid = set()
        for key, label, hint, done in self._analysis_items():
            valid.add(key)
            cb = dpg.add_checkbox(label=label, parent=target,
                                  default_value=g["analysis"].get(key, False),
                                  callback=self._on_analysis_flag,
                                  user_data=(g["id"], key))
            if not done:
                dpg.bind_item_theme(cb, self._pending_theme())
            with dpg.tooltip(cb):
                dpg.add_text(hint, wrap=280)
        # Ks of a previous circuit no longer exist
        for key in list(g["analysis"]):
            if key not in valid:
                del g["analysis"][key]
        self._update_analysis(g, force=True)

    def _pending_theme(self):
        if not hasattr(self, "_pending_th"):
            with dpg.theme() as th:
                with dpg.theme_component(dpg.mvAll):
                    dpg.add_theme_color(dpg.mvThemeCol_Text, COL_WARN)
            self._pending_th = th
        return self._pending_th

    def _line_theme(self, colour):
        cache = self.__dict__.setdefault("_line_themes", {})
        if colour not in cache:
            with dpg.theme() as th:
                for comp in (dpg.mvInfLineSeries, dpg.mvLineSeries):
                    with dpg.theme_component(comp):
                        dpg.add_theme_color(dpg.mvPlotCol_Line, colour,
                                            category=dpg.mvThemeCat_Plots)
            cache[colour] = th
        return cache[colour]

    def _on_analysis(self, sender, app_data, user_data):
        g = self._find_graph(user_data)
        if g is None:
            return
        pop = f"{g['prefix']}_an_pop"
        x, y = dpg.get_mouse_pos(local=False)
        dpg.configure_item(pop, show=True, pos=[int(x) - 180, int(y) + 12])

    def _on_analysis_flag(self, sender, app_data, user_data):
        g = self._find_graph(user_data[0])
        if g is not None:
            g["analysis"][user_data[1]] = bool(app_data)
            self._update_analysis(g, force=True)

    @staticmethod
    def _crossing(xs, ys, level, start_sign=None):
        """First t where the curve crosses `level` (interpolated), or None."""
        if not xs:
            return None
        d0 = ys[0] - level if start_sign is None else start_sign
        if d0 == 0:
            return xs[0]
        for i in range(1, len(ys)):
            d = ys[i] - level
            if d == 0 or (d > 0) != (d0 > 0):
                y_a, y_b = ys[i - 1], ys[i]
                if y_b == y_a:
                    return xs[i]
                f = (level - y_a) / (y_b - y_a)
                return xs[i - 1] + f * (xs[i] - xs[i - 1])
        return None

    def _param_value(self, label):
        for node in (self.circuit or {}).get("nodes", []):
            values = node.get("param_values") or {}
            if label in values:
                try:
                    return float(values[label])
                except (TypeError, ValueError):
                    return None
        return None

    def _analysis_results(self, g):
        """[(legend label, t or None, colour)] of the checked analyses."""
        out = []
        flags = g["analysis"]
        if flags.get("t50"):
            for i, s in enumerate(g["series"]):
                xs, ys = self.traces.get(s["key"], ([], []))
                colour = SERIES_COLORS[i % len(SERIES_COLORS)]
                if len(xs) < 2 or abs(ys[-1] - ys[0]) < 1e-12:
                    out.append((f"t50 {s['species']}: no change yet", None, colour))
                    continue
                half = ys[0] + 0.5 * (ys[-1] - ys[0])
                t = self._crossing(xs, ys, half)
                out.append((f"t50 {s['species']} = {t:.3g}" if t is not None
                            else f"t50 {s['species']}: not reached", t, colour))
        cache = self.__dict__.setdefault("_an_cache", {})
        for key, on in flags.items():
            if not on or not key.startswith("t:"):
                continue
            label = key[2:]
            K = self._param_value(label)
            reg = None
            for node in (self.circuit or {}).get("nodes", []):
                labels = node.get("param_labels") or {}
                for raw, pin in (("K_rep", "repression"), ("K_act", "activation")):
                    if labels.get(raw) == label:
                        reg = (node.get("incoming") or {}).get(pin)
            colour = COL_ANALYSIS_LINE
            if K is None or not reg:
                out.append((f"t({label}): unknown", None, colour))
                continue
            xs, ys = self.traces.get(f"cell|{reg}", ([], []))
            # The first crossing never changes as the run goes on: cache it
            ck = (label, K, reg)
            t = cache.get(ck)
            if t is None:
                t = self._crossing(xs, ys, K)
                if t is not None:
                    cache[ck] = t
            out.append((f"t({label}) = {t:.3g}" if t is not None
                        else f"t({label}): {reg} has not reached {K:g}",
                        t, colour))
        return out

    def _clear_analysis(self, g):
        for tag in g.get("an_items", []):
            if dpg.does_item_exist(tag):
                dpg.delete_item(tag)
        g["an_items"] = []

    def _update_analysis(self, g, force=False):
        """Vertical lines on the plot, with the value in the legend."""
        now = time.perf_counter()
        if not force and now - g.get("last_an", 0.0) < self.AN_REFRESH:
            return
        g["last_an"] = now
        self._clear_analysis(g)
        axis = f"{g['prefix']}_y"
        if not dpg.does_item_exist(axis) or not any(g["analysis"].values()):
            return
        for label, t, colour in self._analysis_results(g):
            if t is not None:
                item = dpg.add_inf_line_series([t], label=label, parent=axis)
            else:
                # No line, but still listed in the legend
                item = dpg.add_line_series([], [], label=label, parent=axis)
            dpg.bind_item_theme(item, self._line_theme(colour))
            g["an_items"].append(item)

    def _on_clear_series(self, sender, app_data, user_data):
        g = self._find_graph(user_data)
        if g is None:
            return
        for s in g["series"]:
            if dpg.does_item_exist(s["tag"]):
                dpg.delete_item(s["tag"])
        g["series"] = []
        self._clear_analysis(g)

    def _on_del_graph(self, sender, app_data, user_data):
        g = self._find_graph(user_data)
        if g is None:
            return
        for tag in (f"{g['prefix']}_wrap", f"{g['prefix']}_an_pop"):
            if dpg.does_item_exist(tag):
                dpg.delete_item(tag)
        self._graphs.remove(g)
        self.invalidate_layout()

    def refresh_all_series_sources(self):
        """Refresh the drop-downs when the species change."""
        for g in self._graphs:
            if dpg.does_item_exist(f"{g['prefix']}_src"):
                dpg.configure_item(f"{g['prefix']}_src", show=self._source_choice())
            for tag, items in ((f"{g['prefix']}_src", self.sources()),
                               (f"{g['prefix']}_sp", self.series_names())):
                if not dpg.does_item_exist(tag):
                    continue
                dpg.configure_item(tag, items=items)
                if dpg.get_value(tag) not in items:
                    dpg.set_value(tag, items[0] if items else "")

    # ------------------------------------------------------------------
    # TRANSPORT
    # ------------------------------------------------------------------
    def toggle_run(self):
        if self.engine is None or self.engine.error:
            return
        self.runner.toggle()
        self._sync_play_label()
        if not self.runner.running:
            self._push_plots(force=True)

    def _sync_play_label(self):
        if dpg.does_item_exist("res_btn_play"):
            dpg.configure_item("res_btn_play",
                               label="Pause" if self.runner.running else "Play")

    def step_once(self):
        if self.engine is None or self.engine.error:
            return
        self.runner.step_once()
        self._sample()
        self._sync_play_label()

    def reset_run(self):
        """Back to t = 0. Recompiles from the graph, which already holds the
        slider values (a reset keeps them). Also revives a dead engine."""
        self.runner.reset()            # calls engine.reset() -> recompiles
        self._sync_play_label()
        if self.engine is None:
            return
        for g in self._graphs:
            g["follow"] = True
        self._restart_traces()

    def _restart_traces(self):
        """Empty traces with the t = 0 point, and plots repainted."""
        self.traces = {f"cell|{n}": ([], []) for n in getattr(self, "_rec_names", [])}
        self._an_cache = {}
        if self.engine is not None and self.engine.error is None:
            self._record()
        self._push_plots(force=True)

    def _on_speed(self, sender, app_data):
        self.runner.speed = self.SPEEDS.get(app_data, 1.0)

    # ------------------------------------------------------------------
    # SAMPLING AND PLOTTING
    # ------------------------------------------------------------------
    def _series_value(self, source, species):
        if self.engine is None:
            return None
        return self.engine.value(species)

    def _record(self):
        """One sample of every species (plotted or not), on every step."""
        if self.engine is None:
            return
        t = self.engine.t
        for name in getattr(self, "_rec_names", []):
            xs, ys = self.traces.setdefault(f"cell|{name}", ([], []))
            if xs and xs[-1] == t:
                continue
            v = self.engine.value(name)
            if v is None:                       # the circuit no longer has it
                continue
            xs.append(t)
            ys.append(v)
            if len(xs) > self.HISTORY_MAX:
                self._thin(xs, ys)

    def _thin(self, xs, ys):
        """Bounded memory without losing the start: keep every other point of
        the old part; the last WINDOW points stay untouched."""
        old = len(xs) - self.WINDOW
        xs[:old] = xs[:old:2]
        ys[:old] = ys[:old:2]

    def _sample(self):          # for step_once
        self._record()
        self._push_plots(force=True)

    def _push_plots(self, force=False):
        for g in self._graphs:
            self._push_graph(g, force)

    def _push_graph(self, g, force=False):
        """Following: last WINDOW points and fitted axes, every frame.
        Free: the whole history, decimated, every FREE_REFRESH seconds."""
        now = time.perf_counter()
        if not g["follow"]:
            if not force and now - g["last_free"] < self.FREE_REFRESH:
                return
            g["last_free"] = now
        for s in g["series"]:
            if not dpg.does_item_exist(s["tag"]):
                continue
            xs, ys = self.traces.get(s["key"], ([], []))
            if g["follow"]:
                xs, ys = xs[-self.WINDOW:], ys[-self.WINDOW:]
            else:
                stride = max(1, -(-len(xs) // self.FREE_POINTS))
                if stride > 1:
                    # always include the last point: the trace reaches "now"
                    xs, ys = xs[::stride] + xs[-1:], ys[::stride] + ys[-1:]
            dpg.set_value(s["tag"], [list(xs), list(ys)])
        self._update_analysis(g, force)
        if g["follow"]:
            for axis in (f"{g['prefix']}_x", f"{g['prefix']}_y"):
                if dpg.does_item_exist(axis):
                    dpg.fit_axis_data(axis)

    # ------------------------------------------------------------------
    # LOOP
    # ------------------------------------------------------------------
    def tick(self):
        if not self.runner.running:
            return
        self.runner.tick(on_sample=self._record)   # one point per step
        self._push_plots()                          # one repaint per frame
        if self.runner.error:
            self.runner.pause()
        if not self.runner.running:                 # error or "stop at t"
            self._sync_play_label()
            # final full repaint (analysis included)
            self._push_plots(force=True)

    def _refresh_readouts(self):
        if dpg.does_item_exist("res_time") and self.engine is not None:
            dpg.set_value("res_time", f"t = {self.engine.t:.3f}")
        if not dpg.does_item_exist("res_status_text"):
            return
        if self.engine is None or not self.circuit:
            state, colour = "No circuit loaded", COL_FAINT
            detail = ""
        elif self.engine.error:
            state, colour = "Error", COL_ERROR_STRONG
            detail = f"     {self.engine.error}     (Reset to try again)"
        else:
            if self.runner.running:
                state, colour = "Running", COL_ACCENT
            elif self.engine.steps:
                state, colour = "Paused", COL_WARN
            else:
                state, colour = "Ready", COL_DIM
            detail = (f"     {self.engine.steps} steps     "
                      f"{self.runner.steps_per_sec:.0f} steps/s     "
                      f"{self.runner.solver}, dt {self.runner.dt:g}")
            if self.runner.stop_at > 0:
                detail += f"     stops at t = {self.runner.stop_at:g}"
            if self.runner.running and self.runner.lagging:
                detail += "     (slower than real time)"
        notice = getattr(self, "_notice", None)
        if notice and time.perf_counter() - notice[1] < 5.0:
            detail += f"     {notice[0]}"
        dpg.set_value("res_status_text", state + detail)
        if dpg.does_item_exist("res_status_dot_c"):
            dpg.configure_item("res_status_dot_c", color=colour, fill=colour)

    # ------------------------------------------------------------------
    # LAYOUT
    # ------------------------------------------------------------------
    def invalidate_layout(self):
        self._layout_key = None
        self._settle_frames = self.SETTLE_FRAMES

    def _measure(self):
        """Real height of a text line and of a control (last frame)."""
        _, lh = GuiUtils.get_size("res_circuit_title")
        _, fh = GuiUtils.get_size("res_speed")
        if lh > 0:
            self._line_h = int(lh)
        if fh > 0:
            self._frame_h = int(fh)

    def update_layout(self, scale=1.0):
        if not dpg.does_item_exist(self.tag):
            return

        self.tick()
        self._refresh_readouts()
        self._poll_circuit_list()
        self._poll_dialog()
        self.export_menu.poll()

        parent_w, parent_h = GuiUtils.get_size(self.tag)
        if parent_w <= 0 or parent_h <= 0:
            return

        self._measure()
        key = (scale, int(parent_w), int(parent_h),
               len(self._graphs), self._line_h, self._frame_h,
               self._source_choice())
        if key != self._layout_key:
            self._layout_key = key
            self._apply_metrics(scale, parent_w, parent_h)
            self._settle_frames = self.SETTLE_FRAMES

        if self._settle_frames > 0:
            self._reposition(parent_w, parent_h)
            self._settle_frames -= 1

    def _apply_metrics(self, scale, parent_w, parent_h):
        self.margin = int(max(8, self.base_margin * scale))
        self.gap = int(max(6, self.base_gap * scale))
        self.pad = self.base_pad
        self.transport_h = int(max(self._frame_h + 16, self.base_transport_h * scale))
        self.status_h = int(max(self._line_h + 4, self.base_status_h * scale))
        self.rail_w = int(GuiUtils.clamp(self.base_rail_w * scale, 190, parent_w * 0.32))
        self.btn_h = int(max(self._frame_h + 2, self.base_btn_h * scale))

        self.footer.apply_metrics(scale)

        body_top = self.margin + self.transport_h + self.gap
        body_bottom = parent_h - self.footer.height - self.status_h - self.gap
        body_h = max(200, body_bottom - body_top)

        self._body_top = body_top
        self._body_h = body_h
        self._status_y = body_top + body_h + int(self.gap * 0.5)

        dpg.configure_item("res_transport", height=self.transport_h,
                           width=parent_w - 2 * self.margin)
        for tag in ("res_btn_play", "res_btn_step", "res_btn_reset"):
            dpg.configure_item(tag, height=self._frame_h)
        for i, base in enumerate((14, 18)):
            dpg.configure_item(f"res_tr_gap_{i}", width=int(base * scale))

        # --- Rail: circuit card + parameter card ---
        inner_w = self.rail_w - 2 * self.pad
        spacing = 8                         # ItemSpacing.y of the screen theme
        list_h = int(GuiUtils.clamp(body_h * 0.42, 110, 300))
        circuits_h = (2 * (self.pad - 2) + self._line_h + list_h + self.btn_h
                      + 2 * spacing)
        params_h = max(110, body_h - circuits_h - self.gap)

        dpg.configure_item("res_circuit_list", width=inner_w, height=list_h)
        dpg.configure_item("res_circuit_empty", wrap=max(80, inner_w - 4))
        self._fit_rows()

        # Floating thumbnail, landscape, proportional to the scale
        self._preview_w = int(GuiUtils.clamp(420 * scale, 300, parent_w * 0.5))
        self._preview_h = int(self._preview_w * 0.66)
        half = int((inner_w - spacing) / 2)
        dpg.configure_item("res_btn_new", width=half, height=self.btn_h)
        dpg.configure_item("res_btn_edit", width=inner_w - spacing - half,
                           height=self.btn_h)
        dpg.configure_item("res_circuits", width=self.rail_w, height=circuits_h)
        dpg.configure_item("res_params", width=self.rail_w, height=params_h)
        # Slider list = card minus padding, title, filter, checkbox and gaps
        scroll_h = (params_h - 2 * (self.pad - 2) - self._line_h
                    - 2 * self._frame_h - 2 - 4 * spacing)
        dpg.configure_item("res_param_scroll", height=max(40, int(scroll_h)))
        self._circuits_h = circuits_h

        # --- Stage ---
        stage_x = self.margin + self.rail_w + self.gap
        stage_w = max(220, parent_w - self.margin - stage_x)

        graphs_x = stage_x
        graphs_w = stage_w

        dpg.configure_item("res_graphs", width=graphs_w, height=body_h)
        if hasattr(self, "_column_spacing"):
            dpg.configure_item(self._column_spacing, x=0, y=self.gap)
        dpg.configure_item("res_btn_addgraph", height=self.btn_h)

        # Cards stretch to the available width. The height is shared among the
        # plots with a minimum: few plots fill the column, many scroll. The
        # drop-downs shrink so "+" is never hidden behind the right buttons.
        combo_w = self._graph_combo_width(graphs_w)

        n = max(1, len(self._graphs))
        avail = body_h - self.btn_h - self.gap - (n - 1) * self.gap
        # -4: ImGui counts a few extra pixels; without it a 3 px scrollbar shows
        card_h = int(max(170 * scale, avail / n - 4))
        chrome = 2 * (self.pad - 2) + self._frame_h + 6 + 2
        plot_h = max(80, card_h - chrome)
        for g in self._graphs:
            p = g["prefix"]
            if dpg.does_item_exist(f"{p}_wrap"):
                dpg.configure_item(f"{p}_wrap", height=card_h)
            if dpg.does_item_exist(f"{p}_plot"):
                dpg.configure_item(f"{p}_plot", height=plot_h)
            for tag, w in ((f"{p}_src", combo_w[0]), (f"{p}_sp", combo_w[1])):
                if dpg.does_item_exist(tag) and w > 0:
                    dpg.configure_item(tag, width=w)
            for tag in (f"{p}_an", f"{p}_fit", f"{p}_clear"):
                if dpg.does_item_exist(tag):
                    dpg.configure_item(tag, show=self._show_clear)

        self._stage_x = stage_x
        self._graphs_x = graphs_x

    def _set_transport_compact(self, compact):
        self._tr_compact = compact
        dpg.configure_item("res_btn_guide", label="Guide" if compact else "User guide")
        dpg.configure_item("res_speed_label", show=not compact)
        self._settle_frames = self.SETTLE_FRAMES

    def _graph_combo_width(self, graphs_w):
        def width(suffix, label):
            for g in self._graphs:
                w, _ = GuiUtils.get_size(f"{g['prefix']}_{suffix}")
                if w > 0:
                    return w
            return max(28, len(label) * 0.55 * self._line_h + 16)

        spacing = 6
        n_combos = 2 if self._source_choice() else 1
        base = width("add", "+") + width("del", "x") + (n_combos + 2) * spacing
        # "Analysis", "Reset view" and "Clear" show or hide together
        clear_w = (width("clear", "Clear") + width("fit", "Reset view")
                   + width("an", "Analysis") + 3 * spacing)
        # card padding, cell padding and room for the scrollbar
        free = graphs_w - 2 * self.pad - base - 12
        # If it does not fit even with minimal drop-downs, the buttons give way
        self._show_clear = (free - clear_w) / n_combos >= 72
        if self._show_clear:
            free -= clear_w
        if n_combos == 1:
            return (0, int(GuiUtils.clamp(free, 60, 150)))
        # With several sources, their names are usually longer than species
        return (int(GuiUtils.clamp(free * 0.56, 60, 160)),
                int(GuiUtils.clamp(free * 0.44, 60, 140)))

    def _reposition(self, parent_w, parent_h):
        GuiUtils.set_pos("res_transport", self.margin, self.margin)

        # Inside the transport bar: left and right groups, vertically centred
        tr_w = parent_w - 2 * self.margin
        _, lh = GuiUtils.get_size("res_tr_left")
        rw, rh = GuiUtils.get_size("res_tr_right")
        lw, _ = GuiUtils.get_size("res_tr_left")
        if not self._tr_compact and lw > 0 and rw > 0:
            self._tr_full_w = lw + rw
        room = tr_w - 2 * self.pad - 24
        compact = room < self._tr_full_w
        if compact != self._tr_compact:
            self._set_transport_compact(compact)
        GuiUtils.set_pos("res_tr_left", self.pad,
                         GuiUtils.center_vertical_in(self.transport_h, lh))
        GuiUtils.set_pos("res_tr_right", max(self.pad, tr_w - rw - self.pad),
                         GuiUtils.center_vertical_in(self.transport_h, rh))

        y = self._body_top
        GuiUtils.set_pos("res_circuits", self.margin, y)
        y += self._circuits_h + self.gap
        GuiUtils.set_pos("res_params", self.margin, y)

        GuiUtils.set_pos("res_graphs", self._graphs_x, self._body_top)
        # DPG draws a horizontal group's text a few pixels lower than the
        # drawlist: measure the offset and centre the dot on the text
        if dpg.get_item_state("res_status_text").get("rect_min"):
            dy = (dpg.get_item_rect_min("res_status_text")[1]
                  - dpg.get_item_rect_min("res_status_dot")[1])
            cy = max(0, dy) + self._line_h / 2
            dpg.configure_item("res_status_dot", height=int(2 * cy))
            dpg.configure_item("res_status_dot_c", center=(5, cy))
        _, sh = GuiUtils.get_size("res_status")
        GuiUtils.set_pos("res_status", self.margin + 4,
                         self._status_y + GuiUtils.center_vertical_in(self.status_h, sh))

        self.footer.reposition(parent_w, parent_h)

    # ------------------------------------------------------------------
    # LIFECYCLE
    # ------------------------------------------------------------------
    def initialize(self, params=None):
        # Back from a saved editor: params = {"editor", "graph"}
        if params and params.get("graph") is not None:
            self.store_circuit(params["editor"], params["graph"])
        else:
            # A cancelled, never-saved editor no longer exists: drop it
            alive = [e for e in self.circuits if e["editor"] in self.app.editors]
            if len(alive) != len(self.circuits):
                self.circuits = alive
                if self.selected not in alive:
                    self.selected = None
                self.refresh_circuit_list()
        self.refresh_circuit_info()
        self.invalidate_layout()

    def close(self):
        self.runner.pause()
        self._sync_play_label()
        self._hover_uid = None
        self._hide_preview()
        self._ctx_close()
        self._close_dialog()
        self.export_menu.close()
        for g in self._graphs:
            if dpg.does_item_exist(f"{g['prefix']}_an_pop"):
                dpg.configure_item(f"{g['prefix']}_an_pop", show=False)

    def default_action(self):
        pass

    def open_guide(self, sender=None, app_data=None, user_data=None):
        """Open docs/guide.md in a separate window (its own process)."""
        from cGUI_guide import open_guide
        error = open_guide()
        if error:
            self._notice = (error, time.perf_counter())

    def new_circuit(self):
        """Create an EditorScreen for a new circuit."""
        self.runner.pause()
        self._sync_play_label()
        self.app.new_editor(self)

    def edit_circuit(self):
        """Open the EditorScreen of the selected circuit."""
        if self.selected is None:
            return
        self.runner.pause()
        self._sync_play_label()
        self.app.open_editor(self.selected["editor"], self)

    def go_menu(self):
        self.app.home_page()

    # -------------------------------------------------------------
    # 
    # -------------------------------------------------------------
