""""Circuit" tab of the EditorScreen: the node board.

GUI only: block types live in cBlocks.py, the compiler in cCompiler.py and
the icons in cBlockIcons.py. The OS file dialogs (tkinter) are at the end
of this file.
"""

import math
import os
import re

import dearpygui.dearpygui as dpg

import cBlockIcons
from cGuiUtils import GuiUtils
from cBlocks import BLOCK_CATALOG, BLOCKS, BlockSpec, LINK_RULES, PIN_ROLES
from cBlockIcons import ICON_H, ICON_W
import cRichText
from cCompiler import (DEFAULT_SIM, GRAPH_FORMAT_VERSION, check_equilibria,
                       equilibria, read_circuit_json, write_circuit_json)



from cStyle import *


# ======================================================================
# TAB: BLACKBOARD (node editor)
# ======================================================================
class BlackboardTab:
    """"Circuit" tab of the EditorScreen.

        +---------+--------------------------------------+---------+
        | paleta  |                                      | Next    |
        | (drag)  |            NODE EDITOR               | hints   |
        +---------+            (blackboard)              | diagn.  |
        | Species |                                      | Save    |
        | Params  |                                      | Cancel  |
        +---------+--------------------------------------+---------+

    Every item is a DIRECT child of the editor's child window, positioned
    absolutely. DPG tags are global and several editors may exist, so all
    tags carry the editor prefix (`self.P`).
    """

    KEY = "circuit"
    LABEL = "Circuit"
    TITLE = "Draw the circuit connecting the modules by nodes."

    PAYLOAD = "CIRCUIT_BLOCK"
    PROBE_EMPTY = "?"
    # Inner node padding. export_layout() needs it: DPG reports a node's
    # rect_min already shifted by this padding.
    NODE_PADDING = (10, 8)

    # One-letter shortcuts that arm a block (like clicking it in the palette)
    SHORTCUTS = {
        "P": "production",
        "D": "degradation",
        "B": "binding",
        "C": "catalysis",
        "E": "extracellular",
        "I": "cell_entry",
        "O": "export",
        "L": "probe",
        "K": "custom",
    }
    HISTORY_LIMIT = 50
    PASTE_OFFSET = 30          # same as Duplicate: down and to the right
    CURSOR_OFFSET = (16, 16)   # armed-block icon, relative to the cursor

    # Parameters that belong to a PAIR (output species, species on a pin):
    # the K of the repression of A by R is K_rep_A_R, so two repressors of A
    # never share a name. (block key, raw name) -> input pin.
    PARAM_PIN = {
        ("production", "K_rep"): "repression",
        ("production", "n_rep"): "repression",
        ("production", "K_act"): "activation",
        ("production", "n_act"): "activation",
        ("binding", "n1"): "species 1",
        ("binding", "n2"): "species 2",
        ("catalysis", "kcat"): "enzyme",
        ("catalysis", "Km"): "substrate",
        ("cell_entry", "Vmax"): "external",
        ("cell_entry", "Km"): "external",
        ("export", "Vmax"): "internal",
        ("export", "Km"): "internal",
    }
    # Explicit separator: "K_rep_AR" would be ambiguous (A + R, or AR?)
    PARAM_SEP = "_"
    PARAM_UNKNOWN = "?"        # species not known yet -> delta_?

    def __init__(self, editor):
        self.editor = editor
        self.app = editor.app
        self.P = f"{editor.prefix}_bb"
        self.ED = f"{self.P}_editor"

        self._ctx_node = None

        # link_id -> (source attribute, destination attribute)
        self.links = {}
        # pin role -> theme (one per colour, created on demand)
        self._pin_themes = {}

        self._pending_node = None
        self._pending_target = None

        # Wire dropped into empty space: the pin it starts from (taken on
        # mouse down) and whether a link was created during the drag.
        self._pin_drag = None
        self._link_event = False
        # Wire released: waiting a few frames to see whether it reached a pin
        self._dangling_check = None
        self._dangling = None        # pending wire while its menu is open

        # --- BASE design values ---
        self.base_gap = 10
        self.base_side_w = 200
        self.base_row_h = 22
        self.base_palette_h = 200

        # --- COMPUTED values ---
        self.margin = 14
        self.gap = self.base_gap
        self._body_top = 0
        self._body_w = 0
        self._palette_h = self._species_h = 0
        self.side_w = self.base_side_w

        # --- Circuit state ---
        self.nodes = {}
        self._node_counter = 0
        # Initial concentrations (Environment tab), by species NAME: two
        # blocks with the same name are one species. export_graph only
        # keeps the species that still exist.
        self.initials = {}
        # Simulation settings (Animation tab); they travel with the circuit
        self.sim = dict(DEFAULT_SIM)
        self._armed_block = None
        self._species_rows = 1
        self._param_rows = 1

        # --- History (Ctrl+Z / Ctrl+Y), only within one editing session ---
        self._undo = []
        self._redo = []
        self._suspend_history = False
        self._last_coalesce = None
        self._drag_start = None

        # --- Clipboard (Ctrl+C / Ctrl+V) ---
        self._clipboard = None
        self._paste_count = 0

        # --- "Selection" of pasted blocks ---
        # DPG cannot select nodes from code, so pasted blocks are marked with
        # a theme and move together (see pre_frame) until a click elsewhere.
        self._group = []
        self._group_pos = {}

        # Keys already handled and still pressed (no auto-repeat)
        self._held = set()

        # Cache of parameter labels (k_A, K_rep_A_R...). Cleared on every
        # change of the graph: a label depends on links and on duplicates.
        self._label_cache = None

        # What an SBML import could not represent (shown as warnings until
        # the board is cleared or another file is imported)
        self.import_warnings = []

    # The hint map belongs to the EDITOR (shared panel)
    @property
    def hoverable(self):
        return self.editor.hoverable

    # Top-level items of the tab: the editor toggles their `show`
    @property
    def items(self):
        return [f"{self.P}_palette", f"{self.P}_species", f"{self.P}_params",
                f"{self.P}_canvas"]

    # ------------------------------------------------------------------
    # CONSTRUCTION
    # ------------------------------------------------------------------
    def create(self):
        """Called INSIDE the editor's child window."""
        self.create_palette()
        self.create_info_sidebar()
        self.create_circuit_editor()

    def create_post(self):
        """Called OUTSIDE the child window: windows, themes and handlers."""
        self.create_context_menu()
        self.create_cursor_layer()
        self.apply_theme()
        self.create_handlers()
        self.refresh_sidebar()

    def destroy(self):
        for tag in (f"{self.P}_handlers", f"{self.P}_cursor_layer",
                    f"{self.P}_ctx_menu", f"{self.P}_link_menu",
                    f"{self.P}_ctx_rename", f"{self.P}_ctx_hint"):
            if dpg.does_item_exist(tag):
                dpg.delete_item(tag)

    # ------------------------------------------------------------------
    # LAYOUT (the editor computes it; only the body of the tab here)
    # ------------------------------------------------------------------
    def pre_frame(self):
        """Per-frame work: released keys, cursor icon, moving the pasted
        group and fixing the position of the first dropped node."""
        self._held = {k for k in self._held if dpg.is_key_down(k)}
        self._update_cursor_layer()
        self._follow_group()
        self._step_dangling_check()

        if self._pending_node and dpg.does_item_exist(self._pending_node):
            # Wait until DPG has drawn the node: before that its rect is 0
            # and the correction would shift the whole board origin.
            state = dpg.get_item_state(self._pending_node)
            if not state.get("rect_size") or state["rect_size"][0] <= 0 \
                    or "rect_min" not in state:
                return
            rmin = state["rect_min"]
            gpos = dpg.get_item_pos(self._pending_node)
            tx, ty = self._pending_target
            dpg.set_item_pos(self._pending_node, [gpos[0] + (tx - rmin[0]),
                                                  gpos[1] + (ty - rmin[1])])
            self._pending_node = self._pending_target = None

    def layout_key(self):
        return (self._species_rows, self._param_rows)

    def apply_metrics(self, scale, body_x, body_top, body_w, body_h, gap):
        self.margin, self.gap = body_x, gap
        self._body_top, self._body_h, self._body_w = body_top, body_h, body_w
        self.side_w = int(GuiUtils.clamp(self.base_side_w * scale, 150, body_w * 0.40))
        row_h = int(max(16, self.base_row_h * scale))

        # --- Left column: palette + species + params ---
        palette_h = int(GuiUtils.clamp(self.base_palette_h * scale, 140, body_h * 0.45))
        panel_chrome = int(56 * scale)   # title + separator + padding
        species_h = int(GuiUtils.clamp(panel_chrome + self._species_rows * row_h,
                                       70, max(70, body_h * 0.30)))
        params_h = max(80, body_h - palette_h - species_h - 2 * gap)

        dpg.configure_item(f"{self.P}_palette", width=self.side_w, height=palette_h)
        dpg.configure_item(f"{self.P}_species", width=self.side_w, height=species_h)
        dpg.configure_item(f"{self.P}_params", width=self.side_w, height=params_h)
        self._palette_h, self._species_h = palette_h, species_h

        # --- Central board ---
        canvas_w = max(200, body_w - self.side_w - gap)
        dpg.configure_item(f"{self.P}_canvas", width=canvas_w, height=body_h)

    def reposition(self, parent_w, parent_h):
        left_x = self.margin
        canvas_x = left_x + self.side_w + self.gap

        y = self._body_top
        GuiUtils.set_pos(f"{self.P}_palette", left_x, y)
        y += self._palette_h + self.gap
        GuiUtils.set_pos(f"{self.P}_species", left_x, y)
        y += self._species_h + self.gap
        GuiUtils.set_pos(f"{self.P}_params", left_x, y)

        GuiUtils.set_pos(f"{self.P}_canvas", canvas_x, self._body_top)

    # ------------------------------------------------------------------
    # LIFECYCLE
    # ------------------------------------------------------------------
    def on_open(self):
        self.disarm()
        self.clear_history()
        self.set_hint(user_data="")
        self.set_errors(self.validate_graph() if self.nodes else None)

    def collapse_states(self):
        return {tag: rec.collapsed for tag, rec in self.nodes.items()}

    def collapse_all(self):
        for tag in list(self.nodes):
            self.set_collapsed(tag, True)

    def restore_collapse(self, states):
        for tag, collapsed in states.items():
            if tag in self.nodes:
                self.set_collapsed(tag, collapsed)



    # ------------------------------------------------------------------
    # ARMED BLOCK (palette or shortcut) + ICON AT THE CURSOR
    # ------------------------------------------------------------------
    @classmethod
    def _shortcut_of(cls, key):
        return next((k for k, v in cls.SHORTCUTS.items() if v == key), None)

    def create_cursor_layer(self):
        """Top layer that draws the armed block's icon next to the cursor
        (DPG cannot change the system cursor)."""
        with dpg.viewport_drawlist(front=True, tag=f"{self.P}_cursor_layer"):
            dpg.add_draw_node(tag=f"{self.P}_cursor_node", show=False)

    def arm(self, key):
        """Arm a block: the next click on the board places it."""
        spec = BLOCKS.get(key)
        if spec is None:
            return
        self._armed_block = key
        node = f"{self.P}_cursor_node"
        if dpg.does_item_exist(node):
            dpg.delete_item(node, children_only=True)
            pad = 4
            dpg.draw_rectangle((-pad, -pad), (ICON_W + pad, ICON_H + pad),
                               color=COL_NODE_OUTLINE, fill=(*COL_NODE_BG[:3], 235),
                               rounding=5, parent=node)
            cBlockIcons.paint(key, node, {})
        # Show the block's hint while it is armed
        self.set_hint(user_data=self.hoverable.get(f"{self.P}_pal_{key}")
                      or spec.hint)
        self._update_cursor_layer()

    def disarm(self):
        was = self._armed_block is not None
        self._armed_block = None
        node = f"{self.P}_cursor_node"
        if dpg.does_item_exist(node):
            dpg.configure_item(node, show=False)
        if was:
            self.set_hint(user_data="")

    def _update_cursor_layer(self):
        node = f"{self.P}_cursor_node"
        if not dpg.does_item_exist(node):
            return
        show = bool(self._armed_block) and self._is_active()
        if show:
            mx, my = dpg.get_mouse_pos(local=False)
            ox, oy = self.CURSOR_OFFSET
            dpg.apply_transform(node, dpg.create_translation_matrix([mx + ox, my + oy]))
        if dpg.get_item_configuration(node).get("show") != show:
            dpg.configure_item(node, show=show)

    # ------------------------------------------------------------------
    # KEYBOARD
    # ------------------------------------------------------------------
    @staticmethod
    def _ctrl_down():
        return any(dpg.is_key_down(k) for k in (
            getattr(dpg, "mvKey_LControl", None),
            getattr(dpg, "mvKey_RControl", None),
            getattr(dpg, "mvKey_ModCtrl", None)) if k is not None)

    def _typing(self):
        """True while typing in a field: then there are no shortcuts."""
        items = [f"{self.P}_rename_input", f"{self.P}_hint_input",
                 self.editor.t("name_input")]
        for tag, rec in self.nodes.items():
            items += [f"{tag}_name", f"{tag}_eq"]
            items += [f"{tag}_o_{k}" for k in rec.options]
        if any(dpg.does_item_exist(i) and dpg.is_item_active(i) for i in items):
            return True
        # Rename / hint popups open, even if the field has no focus
        return any(dpg.does_item_exist(p) and dpg.is_item_shown(p)
                   for p in (f"{self.P}_ctx_rename", f"{self.P}_ctx_hint"))

    def _on_key(self, sender, app_data, user_data=None):
        key = app_data
        if key in self._held:          # auto-repeat of a held key
            return
        self._held.add(key)
        if not self._is_active() or self.editor.busy() or self._typing():
            return

        if self._ctrl_down():
            # With Ctrl only combinations, never blocks
            actions = {getattr(dpg, "mvKey_C", None): self.copy,
                       getattr(dpg, "mvKey_V", None): self.paste,
                       getattr(dpg, "mvKey_Z", None): self.undo,
                       getattr(dpg, "mvKey_Y", None): self.redo}
            action = actions.get(key)
            if action:
                action()
            return

        if key == getattr(dpg, "mvKey_Escape", None):
            self.disarm()
            return

        # Supr / Backspace delete the selected blocks and links
        if key in (getattr(dpg, "mvKey_Delete", None),
                   getattr(dpg, "mvKey_Back", None)):
            self.delete_selection()
            return

        for letter, block_key in self.SHORTCUTS.items():
            if key == getattr(dpg, f"mvKey_{letter}", None):
                self.arm(block_key)
                return

    # ------------------------------------------------------------------
    # SELECTION, COPY AND PASTE
    # ------------------------------------------------------------------
    def _selection(self):
        """Selected nodes: DPG's selection plus the just-pasted group."""
        tags = []
        try:
            selected = dpg.get_selected_nodes(self.ED) or []
        except Exception:
            selected = []
        for node_id in selected:
            tag = dpg.get_item_alias(node_id) or node_id
            if tag in self.nodes and tag not in tags:
                tags.append(tag)
        for tag in self._group:
            if tag in self.nodes and tag not in tags:
                tags.append(tag)
        return tags

    def copy(self):
        sel = self._selection()
        if not sel:
            self.set_hint(user_data="Select one or more blocks to copy.")
            return
        # Only the links with both ends in the selection
        self._clipboard = self.snapshot(only=set(sel))
        self._paste_count = 0
        n = len(sel)
        self.set_hint(user_data=f"Copied {n} block{'s' if n > 1 else ''}.")

    def paste(self):
        clip = self._clipboard
        if not clip or not clip["nodes"]:
            return
        self._record()
        self._paste_count += 1
        off = self.PASTE_OFFSET * self._paste_count

        base = self._node_counter
        mapping = {n["index"]: base + i + 1 for i, n in enumerate(clip["nodes"])}
        renamed = {}

        def rename(name):
            # The same species inside the copy gets the same new name
            if not name:
                return name
            if name not in renamed:
                renamed[name] = self._copy_name(name, set(renamed.values()))
            return renamed[name]

        tags = self._build_nodes(clip["nodes"], clip["links"],
                                 index_map=mapping, offset=(off, off),
                                 rename=rename)
        dpg.clear_selected_nodes(self.ED)
        self._set_group(list(tags.values()))
        n = len(tags)
        self.set_hint(user_data=f"Pasted {n} block{'s' if n > 1 else ''}.")

    def _copy_name(self, name, taken):
        """"A" -> "A(1)"; si ja existeix, "A(2)"... "A(1)" -> "A(2)"."""
        m = re.match(r"^(.*)\((\d+)\)$", name)
        base = m.group(1) if m else name
        existing = {rec.name for rec in self.nodes.values() if rec.name} | taken
        k = 1
        while f"{base}({k})" in existing:
            k += 1
        return f"{base}({k})"

    def _set_group(self, tags):
        self._end_group()
        self._group = [t for t in tags if dpg.does_item_exist(t)]
        self._group_pos = {t: tuple(dpg.get_item_pos(t)) for t in self._group}
        for t in self._group:
            dpg.bind_item_theme(t, self.group_theme)

    def _end_group(self):
        for t in self._group:
            if dpg.does_item_exist(t):
                dpg.bind_item_theme(t, self.node_theme)
        self._group = []
        self._group_pos = {}

    def _follow_group(self):
        """When one block of the pasted group is dragged, the rest follow."""
        if not self._group:
            return
        cur = {t: tuple(dpg.get_item_pos(t)) for t in self._group
               if dpg.does_item_exist(t)}
        moved = [t for t, p in cur.items() if p != self._group_pos.get(t)]
        if len(moved) == 1:
            t = moved[0]
            dx = cur[t][0] - self._group_pos[t][0]
            dy = cur[t][1] - self._group_pos[t][1]
            for o in cur:
                if o != t:
                    cur[o] = (cur[o][0] + dx, cur[o][1] + dy)
                    dpg.set_item_pos(o, list(cur[o]))
        self._group_pos = cur

    # ------------------------------------------------------------------
    # HISTORY (Ctrl+Z / Ctrl+Y)
    # ------------------------------------------------------------------
    def snapshot(self, only=None):
        """Full state of the board (or only of the nodes in `only`)."""
        nodes = []
        for tag, rec in self.nodes.items():
            if only is not None and tag not in only:
                continue
            if not dpg.does_item_exist(tag):
                continue
            eq = f"{tag}_eq"
            nodes.append({
                "index": rec.index, "key": rec.key, "label": rec.label,
                "name": rec.name, "params": dict(rec.params),
                "options": dict(rec.options),
                "pos": list(dpg.get_item_pos(tag)),
                "collapsed": rec.collapsed,
                "hint": self.hoverable.get(tag, ""),
                "eq": dpg.get_value(eq) if dpg.does_item_exist(eq) else None,
            })
        links = []
        for src, dst in self.links.values():
            s_node, d_node = self._attr_node(src), self._attr_node(dst)
            if s_node not in self.nodes or d_node not in self.nodes:
                continue
            if only is not None and (s_node not in only or d_node not in only):
                continue
            links.append((self.nodes[s_node].index,
                          (dpg.get_item_alias(src) or "").split("_out_")[-1],
                          self.nodes[d_node].index,
                          (dpg.get_item_alias(dst) or "").split("_in_")[-1]))
        return {"counter": self._node_counter, "nodes": nodes, "links": links}

    def _build_nodes(self, nodes, links, index_map=None, offset=(0, 0), rename=None):
        """Create nodes and links from a snapshot. Returns {index: tag}."""
        tags = {}
        for n in nodes:
            index = index_map[n["index"]] if index_map else n["index"]
            pos = [n["pos"][0] + offset[0], n["pos"][1] + offset[1]]
            tag = self.add_block(n["key"], pos, index=index)
            if tag is None:
                continue
            tags[n["index"]] = tag
            rec = self.nodes[tag]
            rec.label = n["label"]
            if rec.spec.species_field:
                rec.name = rename(n["name"]) if rename else n["name"]
                dpg.set_value(f"{tag}_name", rec.name or "")
            rec.params.update(n["params"])
            for okey, value in n["options"].items():
                rec.options[okey] = value
                if dpg.does_item_exist(f"{tag}_o_{okey}"):
                    dpg.set_value(f"{tag}_o_{okey}", value)
            if n["hint"]:
                self.hoverable[tag] = n["hint"]
            if n["eq"] is not None:
                rec.eq = n["eq"]
                if dpg.does_item_exist(f"{tag}_eq"):
                    dpg.set_value(f"{tag}_eq", n["eq"])

        for src_i, src_pin, dst_i, dst_pin in links:
            src, dst = tags.get(src_i), tags.get(dst_i)
            if not src or not dst:
                continue
            a, b = f"{src}_out_{src_pin}", f"{dst}_in_{dst_pin}"
            if not (dpg.does_item_exist(a) and dpg.does_item_exist(b)):
                continue
            a_id, b_id = dpg.get_alias_id(a), dpg.get_alias_id(b)
            link = dpg.add_node_link(a_id, b_id, parent=self.ED)
            dpg.bind_item_theme(link, self.link_theme)
            self.links[link] = (a_id, b_id)

        for n in nodes:
            tag = tags.get(n["index"])
            if tag is None:
                continue
            if n["collapsed"]:
                self.set_collapsed(tag, True)
            else:
                dpg.configure_item(tag, label=self._node_label(tag))

        self.refresh_labels()
        self.refresh_sidebar()
        return tags

    def restore(self, snap):
        self._suspend_history = True
        try:
            armed = self._armed_block
            self._clear_nodes()
            self._build_nodes(snap["nodes"], snap["links"])
            self._node_counter = max(self._node_counter, snap["counter"])
            if armed:
                self.arm(armed)
        finally:
            self._suspend_history = False
        self.set_errors(None)

    def _record(self, coalesce=None):
        """Store the state BEFORE an action. `coalesce` merges consecutive
        equal actions into one step (e.g. typing a name letter by letter)."""
        if self._suspend_history:
            return
        if coalesce is not None and coalesce == self._last_coalesce:
            return
        self._last_coalesce = coalesce
        self._push_undo(self.snapshot())

    def _push_undo(self, snap):
        self._undo.append(snap)
        del self._undo[:-self.HISTORY_LIMIT]
        self._redo.clear()

    def undo(self):
        if not self._undo:
            self.set_hint(user_data="Nothing to undo.")
            return
        self._redo.append(self.snapshot())
        self.restore(self._undo.pop())
        self._last_coalesce = None
        self.set_hint(user_data="Undo.")

    def redo(self):
        if not self._redo:
            self.set_hint(user_data="Nothing to redo.")
            return
        self._undo.append(self.snapshot())
        self.restore(self._redo.pop())
        self._last_coalesce = None
        self.set_hint(user_data="Redo.")

    def clear_history(self):
        """History only lives within one editing session."""
        self._undo.clear()
        self._redo.clear()
        self._last_coalesce = None
        self._drag_start = None
        self._end_group()

    # --- Moves: a whole drag is one undo step --------------------------
    def _on_mouse_down(self, sender, app_data, user_data=None):
        if not self._is_active() or not self._mouse_over_editor():
            return
        # Pressing on a pin starts a wire in ImNodes: remember which one, in
        # case it is dropped into empty space.
        self._pin_drag = None if self._armed_block else self._pin_under_mouse()
        self._link_event = False
        self._dangling_check = None
        # Clicking outside the pasted group deselects it
        if self._group and self._node_under_mouse(self._group) is None:
            self._end_group()
        self._drag_start = ({t: tuple(dpg.get_item_pos(t)) for t in self.nodes
                             if dpg.does_item_exist(t)},
                            self.snapshot())

    def _on_mouse_release(self, sender, app_data, user_data=None):
        drag, self._pin_drag = self._pin_drag, None
        if drag is not None and not self._link_event and self._is_active():
            # Released ON a pin: a link, never "empty space". Otherwise wait
            # a few frames: the link callback can arrive after this release.
            if self._pin_under_mouse() is None:
                self._dangling_check = {"drag": drag, "frames": self.DANGLING_FRAMES,
                                        "mouse": tuple(dpg.get_mouse_pos(local=False))}

        start, self._drag_start = self._drag_start, None
        if start is None:
            return
        before, snap = start
        moved = any(t in self.nodes and dpg.does_item_exist(t)
                    and tuple(dpg.get_item_pos(t)) != p
                    for t, p in before.items())
        if moved:
            self._push_undo(snap)
            self._last_coalesce = None

    def _on_eq_changed(self, sender, app_data, user_data):
        """Equation field INSIDE the node."""
        self.set_eq(user_data, app_data, from_node=True)

    # ------------------------------------------------------------------
    # PALETTE, SIDEBAR, BOARD
    # ------------------------------------------------------------------
    def create_palette(self):
        """Scrollable list of blocks; each button is also a drag source."""
        with dpg.child_window(tag=f"{self.P}_palette", border=True,
                              width=self.base_side_w, height=self.base_palette_h):

            dpg.add_text("Blocks:", color=COL_ACCENT)
            dpg.add_separator()

            for block in BLOCK_CATALOG:
                btn = dpg.add_button(tag=f"{self.P}_pal_{block.key}",
                                     label=block.label,
                                     width=-1,
                                     callback=self._on_palette_click,
                                     user_data=block.key)
                letter = self._shortcut_of(block.key)
                self.hoverable[f"{self.P}_pal_{block.key}"] = (
                    f"Shortcut: `{letter}`\n\n{block.hint}" if letter
                    else block.hint)

                # Drag source: the "payload" that travels to the board
                with dpg.drag_payload(parent=btn,
                                      drag_data=block.key,
                                      payload_type=self.PAYLOAD):
                    dpg.add_text(block.label)

                with dpg.tooltip(btn):
                    tip = dpg.add_group()
                cRichText.render(tip, block.hint, 300)

    # --- INFO SIDEBAR ------------------------------------------------
    def create_info_sidebar(self):
        """Species and Params lists; they grow as nodes are added."""
        with dpg.child_window(tag=f"{self.P}_species", border=True,
                              width=self.base_side_w, height=90):
            dpg.add_text("Species:", color=COL_ACCENT)
            dpg.add_separator()
            dpg.add_group(tag=f"{self.P}_species_list")

        with dpg.child_window(tag=f"{self.P}_params", border=True,
                              width=self.base_side_w, height=160):
            dpg.add_text("Params:", color=COL_ACCENT)
            dpg.add_separator()
            dpg.add_group(tag=f"{self.P}_params_list")

    # --- BOARD --------------------------------------------------------
    def create_circuit_editor(self):
        """The child window around the node editor receives the drop (the
        node_editor itself has no drop_callback); the mouse position is then
        converted to editor coordinates."""
        with dpg.child_window(tag=f"{self.P}_canvas",
                              border=False,
                              no_scrollbar=True,
                              payload_type=self.PAYLOAD,
                              drop_callback=self._on_drop):

            editor_kwargs = {}
            if hasattr(dpg, "mvNodeMiniMap_Location_BottomRight"):
                editor_kwargs["minimap"] = True
                editor_kwargs["minimap_location"] = dpg.mvNodeMiniMap_Location_BottomRight

            with dpg.node_editor(tag=self.ED,
                                 width=-1,
                                 height=-1,
                                 callback=self._on_link,
                                 delink_callback=self._on_delink,
                                 **editor_kwargs):
                pass
            self.hoverable[self.ED] = ("**Board**: click a block in *Blocks*, "
                                       "then click here to place it. Drag "
                                       "between pins to link blocks.")

    # --- SHARED PANELS (owned by the editor) --------------------------
    def set_hint(self, sender=None, user_data=None):
        self.editor.set_hint(sender=sender, user_data=user_data)

    def set_errors(self, messages=None):
        self.editor.set_errors(messages)

    # ------------------------------------------------------------------
    # STYLE AND GLOBAL EVENTS
    # ------------------------------------------------------------------
    def apply_theme(self):
        # Side panels
        with dpg.theme() as panel_theme:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, COL_PANEL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_PANEL_BORDER)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 8)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 10, 8)
        for tag in (f"{self.P}_palette", f"{self.P}_species", f"{self.P}_params"):
            dpg.bind_item_theme(tag, panel_theme)

        # Thin buttons with a subtle border, so they do not compete with the
        # nodes on the board
        with dpg.theme() as button_theme:
            with dpg.theme_component(dpg.mvButton):
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_BTN)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_PANEL_BORDER)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4)
                dpg.add_theme_style(dpg.mvStyleVar_FrameBorderSize, 1)
                dpg.add_theme_style(dpg.mvStyleVar_FramePadding, 8, 3)
        for block in BLOCK_CATALOG:
            dpg.bind_item_theme(f"{self.P}_pal_{block.key}", button_theme)

        # Board theme. IMPORTANT: colours of the "Nodes" category are NOT
        # inherited from containers; they must be bound to each item, hence
        # one theme per item type.
        with dpg.theme() as self.editor_theme:
            with dpg.theme_component(dpg.mvNodeEditor):
                self._node_color("mvNodeCol_GridBackground", COL_GRID_BG)
                self._node_color("mvNodeCol_GridLine", COL_GRID_LINE)
        dpg.bind_item_theme(self.ED, self.editor_theme)

        # Node theme: bound to every node and every attribute (pin)
        with dpg.theme() as self.node_theme:
            with dpg.theme_component(dpg.mvNode):
                self._node_color("mvNodeCol_NodeBackground", COL_NODE_BG)
                self._node_color("mvNodeCol_NodeBackgroundHovered", COL_NODE_BG_HOVER)
                self._node_color("mvNodeCol_NodeBackgroundSelected", COL_NODE_BG_SEL)
                self._node_color("mvNodeCol_NodeOutline", COL_NODE_OUTLINE)
                self._node_color("mvNodeCol_TitleBar", COL_NODE_TITLE)
                self._node_color("mvNodeCol_TitleBarHovered", COL_NODE_TITLE_HOVER)
                self._node_color("mvNodeCol_TitleBarSelected", COL_NODE_TITLE_SEL)
                self._node_style("mvNodeStyleVar_NodeCornerRounding", 8)
                self._node_style("mvNodeStyleVar_NodePadding", *self.NODE_PADDING)

            with dpg.theme_component(dpg.mvNodeAttribute):
                self._node_color("mvNodeCol_Pin", COL_PIN)
                self._node_color("mvNodeCol_PinHovered", COL_PIN_HOVER)

            # Node content: dark text on a light background
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_Text, COL_NODE_INK)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBg, COL_NODE_FIELD)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgHovered, COL_NODE_FIELD_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgActive, COL_NODE_BTN)
                # Drop-downs: the arrow uses button colours and the open list
                # popup/header colours; without these they would inherit the
                # app's dark background under the node's dark text.
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_NODE_BTN)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_NODE_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_NODE_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_PopupBg, COL_NODE_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Header, COL_NODE_TITLE_SEL)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderHovered, COL_NODE_HEADER_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderActive, COL_NODE_HEADER_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_NODE_OUTLINE)
                dpg.add_theme_color(dpg.mvThemeCol_TextSelectedBg, COL_NODE_TEXT_SEL)
                dpg.add_theme_color(dpg.mvThemeCol_ScrollbarBg, COL_NODE_SCROLL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_ScrollbarGrab, COL_NODE_BTN_HOVER)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4)
                dpg.add_theme_style(dpg.mvStyleVar_PopupRounding, 4)
                dpg.add_theme_style(dpg.mvStyleVar_PopupBorderSize, 1)

        # Link theme: bound to every link created
        with dpg.theme() as self.link_theme:
            with dpg.theme_component(dpg.mvNodeLink):
                self._node_color("mvNodeCol_Link", COL_WIRE)
                self._node_color("mvNodeCol_LinkHovered", COL_WIRE_HOVER)
                self._node_color("mvNodeCol_LinkSelected", COL_WIRE_SEL)

        # Just-pasted blocks look selected
        with dpg.theme() as self.group_theme:
            with dpg.theme_component(dpg.mvNode):
                self._node_color("mvNodeCol_NodeBackground", COL_NODE_BG_SEL)
                self._node_color("mvNodeCol_NodeBackgroundHovered", COL_NODE_BG_SEL)
                self._node_color("mvNodeCol_NodeBackgroundSelected", COL_NODE_BG_SEL)
                self._node_color("mvNodeCol_NodeOutline", COL_WIRE)
                self._node_color("mvNodeCol_TitleBar", COL_NODE_TITLE_SEL)
                self._node_color("mvNodeCol_TitleBarHovered", COL_NODE_TITLE_SEL)
                self._node_color("mvNodeCol_TitleBarSelected", COL_NODE_TITLE_SEL)
                self._node_style("mvNodeStyleVar_NodeCornerRounding", 8)
                self._node_style("mvNodeStyleVar_NodePadding", *self.NODE_PADDING)

    @staticmethod
    def _node_color(const_name, color):
        const = getattr(dpg, const_name, None)
        if const is not None:
            dpg.add_theme_color(const, color, category=dpg.mvThemeCat_Nodes)

    @staticmethod
    def _node_style(const_name, *values):
        const = getattr(dpg, const_name, None)
        if const is not None:
            dpg.add_theme_style(const, *values, category=dpg.mvThemeCat_Nodes)

    def create_handlers(self):
        """Global handlers: they only act while this tab is active."""
        with dpg.handler_registry(tag=f"{self.P}_handlers"):
            dpg.add_mouse_click_handler(button=dpg.mvMouseButton_Left,
                                        callback=self._on_canvas_click)
            dpg.add_mouse_click_handler(button=dpg.mvMouseButton_Right,
                                        callback=self._on_right_click)

            # Start and end of a drag (to undo moves)
            dpg.add_mouse_click_handler(button=dpg.mvMouseButton_Left,
                                        callback=self._on_mouse_down)
            dpg.add_mouse_release_handler(button=dpg.mvMouseButton_Left,
                                          callback=self._on_mouse_release)

            # Keyboard shortcuts (any key; the key comes in app_data),
            # including Supr / Backspace to delete
            dpg.add_key_press_handler(callback=self._on_key)

    def _is_active(self):
        """Handlers are global and there is one editor per circuit: only the
        visible editor answers, and only on this tab."""
        return self.editor.is_active() and self.editor.active_tab == self.KEY

    # ------------------------------------------------------------------
    # NODE CREATION
    # ------------------------------------------------------------------
    def _on_right_click(self, sender, app_data, user_data):
        if not self._is_active():
            return
        # With a block armed, right click only cancels it
        if self._armed_block:
            self.disarm()
            return
        mx, my = dpg.get_mouse_pos(local=False)
        for tag, rec in self.nodes.items():
            if not dpg.does_item_exist(tag):
                continue
            x0, y0 = dpg.get_item_rect_min(tag)
            w, h = dpg.get_item_rect_size(tag)
            if x0 <= mx <= x0 + w and y0 <= my <= y0 + h:
                self._ctx_node = tag
                te_hint = bool(self.hoverable.get(tag))
                dpg.configure_item(f"{self.P}_menu_hint",
                                   label="Edit hint" if te_hint else "Add hint")
                dpg.configure_item(f"{self.P}_menu_collapse",
                                   label="Expand" if rec.collapsed else "Collapse")
                dpg.set_value(f"{self.P}_ctx_title", rec.label)
                dpg.configure_item(f"{self.P}_ctx_menu", show=True, pos=[mx, my])
                return

    def _on_palette_click(self, sender, app_data, user_data):
        """Click in the palette: arm the block until the next click."""
        self.arm(user_data)

    def _on_drop(self, sender, app_data, user_data):
        """Drag and drop of a block onto the board."""
        key = app_data if isinstance(app_data, str) else None
        if key in BLOCKS:
            self._record()
            self.add_block(key, self._mouse_to_editor())

    def _on_canvas_click(self, sender, app_data, user_data):
        """Click on the board with an armed block."""
        if not self._is_active() or not self._armed_block:
            return
        if not self._mouse_over_editor():
            return

        key = self._armed_block
        self.disarm()
        self._record()
        self.add_block(key, self._mouse_to_editor())

    def _mouse_over_editor(self):
        return (dpg.does_item_exist(self.ED)
                and dpg.is_item_hovered(self.ED))

    def hover_target(self):
        """Item under the mouse, from the most specific to the most general.

        Called by the editor on every mouse move. Returns KEEP_HINT while a
        block is armed (its hint must stay). Nodes are checked first and the
        board last, because the board rect covers every node.
        """
        from cGUI_EditorScreen import KEEP_HINT


        if self._armed_block:
            return KEEP_HINT

        # 1. Nodes (compared by screen rects inside a node editor)
        node_tag = self._node_under_mouse(self.nodes)
        if node_tag is not None:
            return node_tag

        # 2. Normal widgets (palette, control buttons)
        for item in list(self.hoverable):
            if item == self.ED or item in self.nodes:
                continue
            if dpg.does_item_exist(item) and dpg.is_item_hovered(item):
                return item

        # 3. Last: the empty board
        if dpg.does_item_exist(self.ED) and dpg.is_item_hovered(self.ED):
            return self.ED

        return None

    def _node_under_mouse(self, tags):
        """Node of `tags` under the mouse; if they overlap, the one on top
        (the last created)."""
        mx, my = dpg.get_mouse_pos(local=False)
        pad_x, pad_y = self.NODE_PADDING
        for node_tag in reversed(list(tags)):
            if not dpg.does_item_exist(node_tag):
                continue
            state = dpg.get_item_state(node_tag)
            if "rect_min" not in state:
                continue
            x0, y0 = state["rect_min"]
            w, h = state["rect_size"]
            # rect_min excludes the node padding: add it back so the title
            # and borders count too
            x0, y0 = x0 - pad_x, y0 - pad_y
            if x0 <= mx <= x0 + w and y0 <= my <= y0 + h:
                return node_tag
        return None

    def _editor_origin(self):
        """Grid origin in screen coordinates, deduced from an existing node
        (recomputed every time, so it stays right after panning)."""
        for tag in self.nodes:
            if dpg.does_item_exist(tag):
                rmin = dpg.get_item_rect_min(tag)
                gpos = dpg.get_item_pos(tag)
                return [rmin[0] - gpos[0], rmin[1] - gpos[1]]
        return None

    def _mouse_to_editor(self):
        """Mouse position in editor coordinates."""
        mx, my = dpg.get_mouse_pos(local=False)
        origin = self._editor_origin()
        if origin is None:
            self._pending_target = (mx, my)   # no node yet: fix it later
            return [0, 0]
        return [mx - origin[0], my - origin[1]]

    def _pin_theme(self, role):
        """Theme of a pin by role (cached, one per colour)."""
        if role not in self._pin_themes:
            color = PIN_ROLES.get(role, PIN_ROLES["function"])
            hover = tuple(min(255, c + 45) for c in color)
            with dpg.theme() as theme_id:
                with dpg.theme_component(dpg.mvNodeAttribute):
                    self._node_color("mvNodeCol_Pin", color)
                    self._node_color("mvNodeCol_PinHovered", hover)
            self._pin_themes[role] = theme_id
        return self._pin_themes[role]

    def add_block(self, key, pos=None, index=None):
        """Create a node for block type `key`.

        `index` is only used by undo/redo to recreate a node with its tag.
        """
        spec = BLOCKS.get(key)
        if spec is None:
            return None

        if index is None:
            self._node_counter += 1
            idx = self._node_counter
        else:
            idx = index
            self._node_counter = max(self._node_counter, idx)
        node_tag = f"{self.P}_node_{idx}"
        pos = pos or [60 + 25 * (idx % 8), 60 + 25 * (idx % 8)]

        # The Block object holds the defaults the node is built from
        record = spec.instantiate(idx, node_tag)

        is_probe = bool(spec.is_probe)

        with dpg.node(tag=node_tag,
                      label="" if is_probe else f"{spec.label}",
                      parent=self.ED,
                      pos=pos):

            if self._pending_target is not None:
                self._pending_node = node_tag

            attributes = []

            # --- Inputs ---
            for pin, role in spec.inputs:
                with dpg.node_attribute(tag=f"{node_tag}_in_{self._slug(pin)}",
                                        attribute_type=dpg.mvNode_Attr_Input,
                                        shape=dpg.mvNode_PinShape_QuadFilled) as attr:
                    if not is_probe:
                        record.pin_texts.append(
                            dpg.add_text(pin, color=PIN_ROLES[role]))
                attributes.append((attr, role))

            # --- Icon: always visible, also when collapsed ---
            with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static) as attr:
                dpg.add_drawlist(width=ICON_W, height=ICON_H,
                                 tag=f"{node_tag}_icon")
            attributes.append((attr, None))

            # --- Arrow "input -> declared species" (Cell entry / Export) ---
            if spec.arrow:
                with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static) as attr:
                    with dpg.group(horizontal=True):
                        dpg.add_text("?", tag=f"{node_tag}_arrow_src", color=COL_DIM)
                        dpg.add_text("->", color=COL_ACCENT)
                        dpg.add_text("?", tag=f"{node_tag}_arrow_dst", color=COL_ACCENT)
                attributes.append((attr, None))
                record.body.append(attr)

            # --- Binding reaction: "2F + 2E -> FEF" ---
            if key == "binding":
                with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static) as attr:
                    dpg.add_text("?", tag=f"{node_tag}_rxn", color=COL_ACCENT)
                attributes.append((attr, None))
                record.body.append(attr)

            # --- Name of the species the block declares ---
            if spec.species_field:
                with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static) as attr:
                    dpg.add_input_text(tag=f"{node_tag}_name",
                                       label=spec.species_field,
                                       default_value=record.name,
                                       width=90,
                                       callback=self._on_species_renamed,
                                       user_data=node_tag)
                attributes.append((attr, None))
                record.body.append(attr)

            # --- Probe: only the species passing through ---
            if is_probe:
                with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static) as attr:
                    dpg.add_text(self.PROBE_EMPTY, tag=f"{node_tag}_probe",
                                 color=COL_ACCENT)
                attributes.append((attr, None))
                record.body.append(attr)

            # --- Free equation (Custom block) ---
            if spec.is_custom:
                # Also stored on the Block, so export never asks DPG
                record.eq = "dX/dt = ..."
                with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static) as attr:
                    dpg.add_input_text(tag=f"{node_tag}_eq",
                                       default_value=record.eq,
                                       width=180, multiline=False,
                                       callback=self._on_eq_changed,
                                       user_data=node_tag)
                attributes.append((attr, None))
                record.body.append(attr)

            # --- Option drop-downs (only if `options_on_node`; otherwise
            # they are chosen on the Environment tab) ---
            if spec.options_on_node:
                for opt in spec.options:
                    with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static) as attr:
                        dpg.add_combo(opt.choices, tag=f"{node_tag}_o_{opt.key}",
                                      label=opt.label,
                                      default_value=record.options[opt.key],
                                      width=140, callback=self._on_option_changed,
                                      user_data=(node_tag, opt.key))
                    attributes.append((attr, None))
                    record.body.append(attr)

            # --- Parameters: ONLY the name (values are set with the
            # sliders of the results screen). Hidden when not needed.
            if spec.params_on_node:
                for param in spec.params:
                    pname = param.name
                    with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static) as attr:
                        dpg.add_text(pname, tag=f"{node_tag}_p_{pname}",
                                     color=COL_NODE_INK_SOFT)
                    attributes.append((attr, None))
                    record.body.append(attr)
                    record.param_attrs[pname] = attr

            # --- Outputs ---
            for pin, role in spec.outputs:
                with dpg.node_attribute(tag=f"{node_tag}_out_{self._slug(pin)}",
                                        attribute_type=dpg.mvNode_Attr_Output,
                                        shape=dpg.mvNode_PinShape_QuadFilled) as attr:
                    if not is_probe:
                        record.pin_texts.append(
                            dpg.add_text(pin, color=PIN_ROLES[role]))
                attributes.append((attr, role))

        # Node colours must be bound item by item; pins with a role get a
        # theme that only changes the pin colour.
        dpg.bind_item_theme(node_tag, self.node_theme)
        for attr, role in attributes:
            dpg.bind_item_theme(attr, self._pin_theme(role) if role else self.node_theme)

        self.nodes[node_tag] = record
        # Register the node so it can get a custom hint
        self.hoverable[node_tag] = ""
        self.refresh_sidebar()
        self.refresh_labels()
        return node_tag

    # --- COLLAPSE ---------------------------------------------------------
    def set_collapsed(self, node_tag, collapsed):
        """Reduce the node to its icon and pins, or open it again.

        Only `show` is toggled: rebuilding the node would lose its links.
        """
        rec = self.nodes.get(node_tag)
        if rec is None or not dpg.does_item_exist(node_tag):
            return

        rec.collapsed = bool(collapsed)
        for item in rec.body + rec.pin_texts:
            if dpg.does_item_exist(item):
                dpg.configure_item(item, show=not collapsed)
        self._apply_param_visibility(node_tag)

        dpg.configure_item(node_tag, label=self._node_label(node_tag))

    def _node_label(self, node_tag):
        """Node title: the block label when open, the SPECIES name when
        collapsed (that is what tells collapsed icons apart)."""
        rec = self.nodes.get(node_tag)
        if rec is None:
            return ""
        spec = rec.spec
        if spec.is_probe:
            return ""
        if not rec.collapsed:
            return rec.label

        # Blocks declaring nothing (Degradation) show the incoming species
        name = rec.name
        if not name:
            for pin, _role in spec.inputs:
                name = self._incoming_species(node_tag, pin)
                if name:
                    break
        return name or "?"

    def _connected_inputs(self, node_tag):
        """Names of this node's input pins that have a link."""
        rec = self.nodes.get(node_tag)
        if rec is None:
            return set()
        return {pin for pin, _role in rec.spec.inputs if self._has_link(node_tag, pin)}

    def needed_params(self, node_tag):
        """Parameters that really enter this node's equation (depends on
        links and options; the rule is BlockSpec.needed_params)."""
        rec = self.nodes.get(node_tag)
        if rec is None:
            return []
        return rec.needed_params(self._connected_inputs(node_tag))

    def _apply_param_visibility(self, node_tag):
        """Hide the parameters the node does not need."""
        rec = self.nodes.get(node_tag)
        if rec is None:
            return
        needed = set(self.needed_params(node_tag))
        for pname, attr in rec.param_attrs.items():
            if dpg.does_item_exist(attr):
                dpg.configure_item(attr, show=(pname in needed) and not rec.collapsed)

    def _ctx_collapse(self, sender, app_data, user_data):
        node = self._ctx_node
        if node in self.nodes:
            self._record()
            self.set_collapsed(node, not self.nodes[node].collapsed)
        dpg.configure_item(f"{self.P}_ctx_menu", show=False)

    def refresh_icons(self):
        """Redraw the icons (Production depends on its links)."""
        for node_tag, rec in self.nodes.items():
            target = f"{node_tag}_icon"
            if not dpg.does_item_exist(target):
                continue
            flags = {}
            if rec.key == "production":
                flags["act"] = self._has_link(node_tag, "activation")
                flags["rep"] = self._has_link(node_tag, "repression")
            cBlockIcons.draw_icon(rec.key, target, flags)

    def _has_link(self, node_tag, pin_name):
        want = f"_in_{self._slug(pin_name)}"
        for _, dst_attr in self.links.values():
            alias = dpg.get_item_alias(dst_attr) or ""
            if self._attr_node(dst_attr) == node_tag and alias.endswith(want):
                return True
        return False

    @staticmethod
    def _slug(pin_name):
        """Pin name -> valid tag fragment (no spaces)."""
        return pin_name.replace(" ", "_")

    def _on_option_changed(self, sender, app_data, user_data):
        """Drop-down INSIDE the node."""
        node_tag, okey = user_data
        self.set_option(node_tag, okey, app_data, from_node=True)

    # --- API for the Environment tab ----------------------------------
    # Options, parameters and the free equation can be edited in two places
    # (node and Environment card). The value lives only in the Block and
    # both paths go through these setters, which update the other widget.
    def set_option(self, node_tag, okey, value, from_node=False):
        rec = self.nodes.get(node_tag)
        if rec is None or rec.options.get(okey) == value:
            return
        self._record()
        rec.options[okey] = value

        if not from_node:
            tag = f"{node_tag}_o_{okey}"
            if dpg.does_item_exist(tag):
                dpg.set_value(tag, value)

        # A new mode changes which parameters enter the equation
        self._apply_param_visibility(node_tag)
        self.refresh_labels()
        self.refresh_sidebar()

    def set_param(self, node_tag, pname, value):
        """Value of a parameter. The sidebar is not rebuilt (it only shows
        names, and rebuilding it while typing would steal the focus)."""
        rec = self.nodes.get(node_tag)
        if rec is None or pname not in rec.params:
            return
        try:
            value = float(value)
        except (TypeError, ValueError):
            return
        if rec.params[pname] == value:
            return
        self._record(coalesce=("param", node_tag, pname))
        rec.params[pname] = value
        # Card parameters can appear on the node (the n of "2A + B -> C")
        if pname in rec.spec.card_params:
            self.refresh_labels()

    def set_eq(self, node_tag, text, from_node=False):
        rec = self.nodes.get(node_tag)
        if rec is None or getattr(rec, "eq", None) == text:
            return
        self._record(coalesce=("eq", node_tag))
        rec.eq = text
        if not from_node and dpg.does_item_exist(f"{node_tag}_eq"):
            dpg.set_value(f"{node_tag}_eq", text)

    def delete_node(self, node_tag):
        # Delete the node's links FIRST, in DPG too: deleting a node that
        # still has links attached crashes DPG (segmentation fault).
        for link_id in [lid for lid, (s, d) in self.links.items()
                        if self._attr_node(s) == node_tag
                        or self._attr_node(d) == node_tag]:
            self.links.pop(link_id, None)
            if dpg.does_item_exist(link_id):
                dpg.delete_item(link_id)

        if node_tag in self.nodes:
            self.nodes.pop(node_tag)
        if node_tag in self._group:
            self._group.remove(node_tag)
        self.hoverable.pop(node_tag, None)   # no orphan hints
        if dpg.does_item_exist(node_tag):
            dpg.delete_item(node_tag)
        if self._ctx_node == node_tag:
            self._ctx_node = None
        self.refresh_sidebar()
        self.refresh_labels()

    def _ctx_delete(self, sender, app_data, user_data):
        if self._ctx_node in self.nodes:
            self._record()
        self.delete_node(self._ctx_node)
        dpg.configure_item(f"{self.P}_ctx_menu", show=False)

    def _ctx_duplicate(self, sender, app_data, user_data):
        rec = self.nodes.get(self._ctx_node)
        if rec:
            self._record()
            x, y = dpg.get_item_pos(self._ctx_node)
            self.add_block(rec.key, [x + self.PASTE_OFFSET, y + self.PASTE_OFFSET])
        dpg.configure_item(f"{self.P}_ctx_menu", show=False)

    def _ctx_rename(self, sender, app_data, user_data):
        """Rename the block (the node title), not its species."""
        node = self._ctx_node
        if node is None or node not in self.nodes:
            return

        if dpg.does_item_exist(f"{self.P}_ctx_rename"):
            dpg.delete_item(f"{self.P}_ctx_rename")

        with dpg.window(popup=True, tag=f"{self.P}_ctx_rename", width=220, height=60,
                        pos=dpg.get_mouse_pos(local=False)):
            dpg.add_input_text(tag=f"{self.P}_rename_input",
                               width=205, hint="Block name",
                               default_value=self.nodes[node].label,
                               callback=self._on_node_renamed,
                               user_data=node, on_enter=True)

    def _on_node_renamed(self, sender, app_data, user_data):
        node = user_data
        name = app_data.strip()
        if node in self.nodes and name and name != self.nodes[node].label:
            self._record()
            self.nodes[node].label = name
            # A collapsed node shows the species; the new title shows on expand
            dpg.configure_item(node, label=self._node_label(node))
            self.refresh_sidebar()

        # Only hide it: deleting a popup from its child's callback crashes DPG
        if dpg.does_item_exist(f"{self.P}_ctx_rename"):
            dpg.configure_item(f"{self.P}_ctx_rename", show=False)

    def _ctx_hint(self, sender, app_data, user_data):
        """Small popup to write or edit the hint of the clicked node."""
        node = self._ctx_node
        if node is None or not dpg.does_item_exist(node):
            return

        # Popups survive closing: delete before recreating ("alias exists")
        if dpg.does_item_exist(f"{self.P}_ctx_hint"):
            dpg.delete_item(f"{self.P}_ctx_hint")

        with dpg.window(popup=True, tag=f"{self.P}_ctx_hint", width=210, height=60,
                        pos=dpg.get_mouse_pos(local=False)):
            dpg.add_input_text(tag=f"{self.P}_hint_input",
                               width=200, hint="Enter hint here",
                               default_value=self.hoverable.get(node, ""),
                               callback=self._on_hint_changed,
                               user_data=node, on_enter=True)

    def create_context_menu(self):
        """The SINGLE context menu, created once. It applies to
        `self._ctx_node`, set in `_on_right_click` (the callback sender is
        always the global handler, so it cannot tell the node)."""
        # Menu entries use `_menu_`, the popups they open use `_ctx_`
        with dpg.window(popup=True, no_title_bar=True, show=False,
                        tag=f"{self.P}_ctx_menu", min_size=[130, 0]):
            dpg.add_text("", tag=f"{self.P}_ctx_title", color=COL_ACCENT)
            dpg.add_separator()
            dpg.add_selectable(tag=f"{self.P}_menu_rename",    label="Rename block", callback=self._ctx_rename)
            dpg.add_selectable(tag=f"{self.P}_menu_duplicate", label="Duplicate", callback=self._ctx_duplicate)
            dpg.add_selectable(tag=f"{self.P}_menu_delete",    label="Delete",    callback=self._ctx_delete)
            dpg.add_selectable(tag=f"{self.P}_menu_collapse", label="Collapse",  callback=self._ctx_collapse)
            dpg.add_selectable(tag=f"{self.P}_menu_hint",      label="Add hint",  callback=self._ctx_hint)

        # Menu for a wire dropped into empty space: which block to create at
        # its other end (rebuilt every time, it depends on the pin)
        with dpg.window(popup=True, no_title_bar=True, show=False,
                        tag=f"{self.P}_link_menu", min_size=[170, 0]):
            dpg.add_text("Connect to...", tag=f"{self.P}_link_menu_title",
                         color=COL_ACCENT)
            dpg.add_separator()
            dpg.add_group(tag=f"{self.P}_link_menu_list")

    # ------------------------------------------------------------------
    # WIRE DROPPED INTO EMPTY SPACE
    # ------------------------------------------------------------------
    # DPG does not report a wire released without a target, so it is
    # deduced: on mouse down, is the mouse on a pin? On release, if no
    # `_on_link` arrived, the wire was dropped in empty space.
    PIN_RADIUS = 10          # click tolerance around a pin, in pixels

    def _pin_rows(self, node_tag):
        """[(attr_id, side, y)] of a node's visible pins, in screen
        coordinates (same computation as export_layout)."""
        spacing = 4
        rows, pending, cursor = [], [], None
        for attr in dpg.get_item_children(node_tag, 1) or []:
            if not dpg.get_item_configuration(attr).get("show", True):
                continue
            alias = dpg.get_item_alias(attr) or ""
            rects = [it["rect"] for it in self._layout_items(attr)]
            if rects:
                top = min(r[1] for r in rects)
                bottom = max(r[1] + r[3] for r in rects)
                for k, row in enumerate(pending):
                    row[2] = top - spacing * (len(pending) - k)
                pending = []
                cursor = bottom + spacing
                y = (top + bottom) / 2
            else:
                y = cursor
            if "_in_" in alias or "_out_" in alias:
                row = [attr, "in" if "_in_" in alias else "out", y]
                rows.append(row)
                if y is None:
                    pending.append(row)
                elif not rects:
                    cursor += spacing
        if pending:
            x0, y0 = dpg.get_item_rect_min(node_tag)
            _w, h = dpg.get_item_rect_size(node_tag)
            for k, row in enumerate(pending):
                row[2] = y0 + h / 2 + spacing * k
        return [tuple(r) for r in rows if r[2] is not None]

    def _pin_under_mouse(self):
        """{"attr", "side", "role", "mouse"} of the pin under the mouse, or None."""
        mx, my = dpg.get_mouse_pos(local=False)
        pad_x, pad_y = self.NODE_PADDING
        r = self.PIN_RADIUS
        for node_tag in reversed(list(self.nodes)):
            if not dpg.does_item_exist(node_tag):
                continue
            state = dpg.get_item_state(node_tag)
            if "rect_min" not in state or "rect_size" not in state:
                continue
            x0, y0 = state["rect_min"]
            w, h = state["rect_size"]
            bx, by = x0 - pad_x, y0 - pad_y
            if not (bx - r <= mx <= bx + w + r and by <= my <= by + h):
                continue
            for attr, side, y in self._pin_rows(node_tag):
                px = bx if side == "in" else bx + w
                if abs(mx - px) <= r and abs(my - y) <= r:
                    role = self._pin_role(attr)
                    if role is None:
                        return None
                    return {"attr": attr, "side": side, "role": role,
                            "mouse": (mx, my)}
        return None

    @staticmethod
    def _allowed_targets(role):
        """Input roles an output `role` may go to (LINK_RULES), except that
        an extracellular species dropped in empty space only proposes Cell
        entry (wiring it by hand to other pins is still allowed)."""
        if role == "extra":
            return {"extra"}
        return LINK_RULES.get(role, set())

    def _link_options(self, side, role):
        """[(block key, pin, label)] of the blocks that fit the other end."""
        out = []
        for spec in BLOCK_CATALOG:
            if side == "out":
                pins = [p for p, r in spec.inputs if r in self._allowed_targets(role)]
            else:
                pins = [p for p, r in spec.outputs if role in self._allowed_targets(r)]
            for p in pins:
                label = spec.label if len(pins) == 1 else f"{spec.label}: {p}"
                out.append((spec.key, p, label))
        return out

    DANGLING_FRAMES = 4      # frames to wait for a late link callback

    def _step_dangling_check(self):
        check = self._dangling_check
        if check is None:
            return
        check["frames"] -= 1
        if check["frames"] > 0:
            return
        self._dangling_check = None
        if not self._link_event and self._is_active():
            self._on_dangling_link(check["drag"], check["mouse"])

    def _on_dangling_link(self, drag, mouse):
        mx, my = mouse
        sx, sy = drag["mouse"]
        if math.hypot(mx - sx, my - sy) < 2 * self.PIN_RADIUS:
            return                       # a click on the pin, not a wire
        if not self._mouse_over_editor():
            return                       # released outside the board
        if self._node_under_mouse(self.nodes) is not None:
            return                       # on a node: not "empty space"
        if not dpg.does_item_exist(drag["attr"]):
            return
        options = self._link_options(drag["side"], drag["role"])
        if not options:
            return
        origin = self._editor_origin()
        drag["pos"] = ([mx - origin[0], my - origin[1]] if origin
                       else self._mouse_to_editor())
        if len(options) == 1:
            key, pin, _label = options[0]
            self._create_linked(drag, key, pin)
            return

        self._dangling = drag
        target = f"{self.P}_link_menu_list"
        dpg.delete_item(target, children_only=True)
        # FIXED width: a default selectable fills its window and a popup
        # fits its content, so the menu grew a little every frame.
        width = self._text_width([label for _k, _p, label in options] +
                                 ["Connect to...", "Feed from..."]) + 12
        for key, pin, label in options:
            dpg.add_selectable(label=label, parent=target, width=width,
                               callback=self._on_link_menu, user_data=(key, pin))
        dpg.set_value(f"{self.P}_link_menu_title",
                      "Connect to..." if drag["side"] == "out" else "Feed from...")
        dpg.configure_item(f"{self.P}_link_menu", show=True,
                           pos=[int(mx), int(my)])

    @staticmethod
    def _text_width(labels):
        widest = 0.0
        for label in labels:
            try:
                size = dpg.get_text_size(label)
            except Exception:
                size = None
            widest = max(widest, size[0] if size else 17 * len(label))
        # get_text_size works at the loaded font size; apply the global scale
        try:
            widest *= dpg.get_global_font_scale()
        except Exception:
            pass
        return int(widest)

    def _on_link_menu(self, sender, app_data, user_data):
        dpg.configure_item(f"{self.P}_link_menu", show=False)
        drag, self._dangling = self._dangling, None
        if drag is None:
            return
        key, pin = user_data
        self._create_linked(drag, key, pin)

    def _create_linked(self, drag, key, pin):
        """Create block `key` where the wire was dropped and connect it by
        `pin`. All of it is ONE undo step."""
        attr = drag["attr"]
        if not dpg.does_item_exist(attr):
            return
        x, y = drag["pos"]
        # The new block goes on the other side of the wire
        pos = [x + 10, y - 30] if drag["side"] == "out" else [x - 210, y - 30]

        self._record()
        self._suspend_history = True
        try:
            node_tag = self.add_block(key, pos)
        finally:
            self._suspend_history = False
        if node_tag is None:
            return
        other_side = "in" if drag["side"] == "out" else "out"
        alias = f"{node_tag}_{other_side}_{self._slug(pin)}"
        if not dpg.does_item_exist(alias):
            return
        other = dpg.get_alias_id(alias)
        src, dst = (attr, other) if drag["side"] == "out" else (other, attr)
        link = dpg.add_node_link(src, dst, parent=self.ED)
        dpg.bind_item_theme(link, self.link_theme)
        self.links[link] = (src, dst)
        self.refresh_labels()
        self.refresh_sidebar()
        self.set_hint(user_data=f"Added **{BLOCKS[key].label}**, already wired.")

    # ------------------------------------------------------------------
    # EDITING
    # ------------------------------------------------------------------
    def _on_hint_changed(self, sender, app_data, user_data):
        """`user_data` is the node tag (set by `_ctx_hint`)."""
        node = user_data
        if node is None:
            return

        text = app_data.strip()
        if text != self.hoverable.get(node, ""):
            self._record()
        if text:
            self.hoverable[node] = text
        else:
            self.hoverable.pop(node, None)

        self.set_hint(user_data=text)

        if dpg.does_item_exist(f"{self.P}_ctx_hint"):
            dpg.configure_item(f"{self.P}_ctx_hint", show=False)

    def _pin_role(self, attr_id):
        """Role of a pin from its tag; None if it is not a catalog pin."""
        alias = dpg.get_item_alias(attr_id) or ""
        node_tag = self._attr_node(attr_id)
        rec = self.nodes.get(node_tag)
        if rec is None:
            return None
        spec = rec.spec
        for pin, role in list(spec.inputs) + list(spec.outputs):
            if alias.endswith(f"_in_{self._slug(pin)}") or alias.endswith(f"_out_{self._slug(pin)}"):
                return role
        return None

    def _on_link(self, sender, app_data, user_data):
        src_attr, dst_attr = app_data[0], app_data[1]
        # The wire reached a pin (even if rejected): not dropped in space
        self._link_event = True

        # Validate the roles BEFORE creating anything: the destination pin
        # gives the meaning, and some combinations mean nothing.
        src_role = self._pin_role(src_attr)
        dst_role = self._pin_role(dst_attr)
        if src_role and dst_role:
            allowed = LINK_RULES.get(src_role, set())
            if dst_role not in allowed:
                if src_role == "degrad":
                    msg = ("**Link refused**: a green `deg` terminal can only "
                           "go into a **Degradation** block.")
                else:
                    msg = (f"**Link refused**: a `{src_role}` output cannot "
                           f"feed a `{dst_role}` input.")
                self.set_hint(user_data=msg)
                return

        self._record()
        link = dpg.add_node_link(src_attr, dst_attr, parent=sender)
        dpg.bind_item_theme(link, self.link_theme)
        # Remember the ends: DPG cannot tell them once the link exists
        self.links[link] = (src_attr, dst_attr)
        # Linking renames parameters downstream: refresh the sidebar too
        self.refresh_labels()
        self.refresh_sidebar()

    def _on_delink(self, sender, app_data, user_data):
        self._record()
        self.links.pop(app_data, None)
        dpg.delete_item(app_data)
        self.refresh_labels()
        self.refresh_sidebar()

    # --- SPECIES TRAVELLING THROUGH A LINK ----------------------------
    def _attr_node(self, attr_id):
        """Tag of the node that owns an attribute (pin)."""
        parent = dpg.get_item_parent(attr_id)
        if parent is None:
            return None
        alias = dpg.get_item_alias(parent)
        return alias or parent

    def _resolve_species(self, node_tag, seen=None):
        """Name of the species leaving this node. If the node declares none,
        walk up the incoming links (`seen` stops at cycles)."""
        if seen is None:
            seen = set()
        if node_tag is None or node_tag in seen or node_tag not in self.nodes:
            return None
        seen.add(node_tag)

        rec = self.nodes[node_tag]
        if rec.name:
            return rec.name

        for src_attr, dst_attr in self.links.values():
            if self._attr_node(dst_attr) == node_tag:
                found = self._resolve_species(self._attr_node(src_attr), seen)
                if found:
                    return found
        return None

    def _resolve_pin_species(self, attr_id):
        """Species leaving a given output pin (single entry point, in case a
        block ever has outputs carrying different species)."""
        return self._resolve_species(self._attr_node(attr_id))

    # --- PARAMETER LABELS ---------------------------------------------
    def _invalidate_labels(self):
        """Drop the label cache (any change of the graph can rename
        parameters of untouched nodes)."""
        self._label_cache = None

    def _raw_param_label(self, node_tag, pname):
        """Label of a parameter BEFORE removing duplicates:
          - species parameter: delta_A
          - pair parameter (see PARAM_PIN): K_rep_A_R
        Unknown parts show as `?`: delta_?, K_rep_A_?.
        """
        rec = self.nodes.get(node_tag)
        if rec is None:
            return pname
        base = self._param_species(node_tag) or self.PARAM_UNKNOWN
        label = f"{pname}{self.PARAM_SEP}{base}"

        pin = self.PARAM_PIN.get((rec.key, pname))
        if pin is None:
            return label
        # The pin may not be wired yet: `?` until it is
        partner = self._incoming_species(node_tag, pin) or self.PARAM_UNKNOWN
        return f"{label}{self.PARAM_SEP}{partner}"

    def _build_label_map(self):
        """{(node_tag, pname): label} for the whole board, made unique.

        Uniqueness is GLOBAL: two productions of A both want "alfa_A", so
        they become alfa_A_1 and alfa_A_2 (numbered in node order). Only the
        parameters actually needed take part.
        """
        pairs = []
        for node_tag in self.nodes:
            for pname in self.needed_params(node_tag):
                pairs.append(((node_tag, pname),
                              self._raw_param_label(node_tag, pname)))

        counts = {}
        for _, label in pairs:
            counts[label] = counts.get(label, 0) + 1

        used, out = {}, {}
        for key, label in pairs:
            if counts[label] > 1:
                used[label] = used.get(label, 0) + 1
                out[key] = f"{label}{self.PARAM_SEP}{used[label]}"
            else:
                out[key] = label
        return out

    def _label_map(self):
        if self._label_cache is None:
            self._label_cache = self._build_label_map()
        return self._label_cache

    def _param_label(self, node_tag, pname):
        """Visible and UNIQUE name of a parameter."""
        return (self._label_map().get((node_tag, pname))
                or self._raw_param_label(node_tag, pname))

    def _param_species(self, node_tag):
        """Species a node's parameters refer to, or None."""
        rec = self.nodes.get(node_tag)
        if rec is None:
            return None
        if rec.key == "degradation":
            # Degradation declares nothing: use the species on its input pin
            return self._incoming_species(node_tag, "target")
        return self._resolve_species(node_tag)

    def _incoming_species(self, node_tag, pin_name):
        """Species arriving through a given input pin, or None."""
        want = f"_in_{self._slug(pin_name)}"
        for src_attr, dst_attr in self.links.values():
            alias = dpg.get_item_alias(dst_attr) or ""
            if self._attr_node(dst_attr) == node_tag and alias.endswith(want):
                return self._resolve_pin_species(src_attr)
        return None

    def refresh_labels(self):
        """Relabel parameters, icons and every text derived from the links.
        Call it after any change of the graph or of a species name."""
        self._invalidate_labels()
        for node_tag, rec in self.nodes.items():
            spec = rec.spec

            # Parameters: k_A, delta_A, ...
            for pname in rec.params:
                field = f"{node_tag}_p_{pname}"
                if dpg.does_item_exist(field):
                    dpg.set_value(field, self._param_label(node_tag, pname))

            # Probe: the species passing through
            if spec.is_probe:
                display = f"{node_tag}_probe"
                if dpg.does_item_exist(display):
                    text = self.PROBE_EMPTY
                    for src_attr, dst_attr in self.links.values():
                        if self._attr_node(dst_attr) != node_tag:
                            continue
                        text = self._resolve_pin_species(src_attr) or "?"
                        break
                    dpg.set_value(display, text)

            # Cell entry / Export: "A_ext -> A_in"
            arrow = spec.arrow
            if arrow and dpg.does_item_exist(f"{node_tag}_arrow_src"):
                src_name = self._incoming_species(node_tag, arrow[0]) or "?"
                dpg.set_value(f"{node_tag}_arrow_src", src_name)
                dpg.set_value(f"{node_tag}_arrow_dst", rec.name or "?")

            # Binding: "2 A + 2 B -> C"
            if rec.key == "binding" and dpg.does_item_exist(f"{node_tag}_rxn"):
                a = self._incoming_species(node_tag, "species 1")
                b = self._incoming_species(node_tag, "species 2")
                n1 = int(rec.params.get("n1", 1))
                n2 = int(rec.params.get("n2", 1))
                parts = []
                if a:
                    parts.append(f"{n1 if n1 > 1 else ''}{a}")
                if b:
                    parts.append(f"{n2 if n2 > 1 else ''}{b}")
                left = " + ".join(parts) if parts else "?"
                dpg.set_value(f"{node_tag}_rxn",
                              f"{left} -> {rec.name or '?'}")

        # Links and options decide which parameters are needed
        for node_tag in self.nodes:
            self._apply_param_visibility(node_tag)

        # The Production icon shows its activation / repression
        self.refresh_icons()

        # Collapsed nodes show the species name, which may have changed
        for node_tag, rec in self.nodes.items():
            if rec.collapsed and dpg.does_item_exist(node_tag):
                dpg.configure_item(node_tag, label=self._node_label(node_tag))

    def _on_species_renamed(self, sender, app_data, user_data):
        if user_data in self.nodes:
            # One undo step for a whole burst of typing
            self._record(coalesce=("species", user_data))
            self.nodes[user_data].name = app_data.strip()
            self.refresh_sidebar()
            self.refresh_labels()

    def delete_selection(self):
        """Delete the selected blocks and links (Supr / Backspace).

        Safe with nothing selected. The selection is cleared BEFORE the items
        are deleted, so ImNodes never keeps ids of deleted items.
        """
        if not self._is_active() or self._typing() or self.editor.busy():
            return
        try:
            links = [l for l in (dpg.get_selected_links(self.ED) or [])
                     if l in self.links]
        except Exception:
            links = []
        nodes = self._selection()
        if not links and not nodes:
            return
        self._record()

        try:
            dpg.clear_selected_links(self.ED)
            dpg.clear_selected_nodes(self.ED)
        except Exception:
            pass

        for link_id in links:
            self.links.pop(link_id, None)
            if dpg.does_item_exist(link_id):
                dpg.delete_item(link_id)

        for node_tag in nodes:
            self.delete_node(node_tag)
        self._end_group()

        self.refresh_sidebar()
        self.refresh_labels()

    def clear_board(self):
        """"Clear board" button (can be undone)."""
        if self.nodes:
            self._record()
        self.import_warnings = []
        self._clear_nodes()

    def _clear_nodes(self):
        self._end_group()
        for node_tag in self.nodes:
            self.hoverable.pop(node_tag, None)
        # Links first, then the nodes (see delete_node)
        for link_id in list(self.links):
            if dpg.does_item_exist(link_id):
                dpg.delete_item(link_id)
        dpg.delete_item(self.ED, children_only=True)
        self.nodes.clear()
        self.links.clear()
        self.disarm()
        self._ctx_node = None
        self.set_hint(user_data="")
        self.refresh_sidebar()

    # ------------------------------------------------------------------
    # SIDEBAR
    # ------------------------------------------------------------------
    def refresh_sidebar(self):
        """Rebuild the species and parameter lists (few rows: rebuilding
        everything avoids duplicated state)."""
        if not dpg.does_item_exist(f"{self.P}_species_list"):
            return

        if not dpg.does_item_exist(f"{self.P}_params_list"):
            return

        # The sidebar can be refreshed without refresh_labels: recompute labels
        self._invalidate_labels()
        dpg.delete_item(f"{self.P}_species_list", children_only=True)
        dpg.delete_item(f"{self.P}_params_list", children_only=True)

        species = [(t, r) for t, r in self.nodes.items() if r.name]
        if not species:
            dpg.add_text("no species yet", parent=f"{self.P}_species_list", color=COL_FAINT)

        # Two blocks with the same name are ONE species and their terms add
        # up; marked with '+' so a typo is easy to spot.
        counts = {}
        for _, rec in species:
            counts[rec.name] = counts.get(rec.name, 0) + 1

        for _, rec in species:
            with dpg.group(parent=f"{self.P}_species_list", horizontal=True):
                shared = counts[rec.name] > 1
                dpg.add_text(f"{'+' if shared else ''}{rec.name}:",
                             color=COL_SPECIES_SHARED if shared else COL_SPECIES)
                where = "ext" if rec.spec.compartment == "external" else None
                tail = rec.label.lower()
                if where:
                    tail += " [field]"
                dpg.add_text(tail, color=COL_DIM)

        # Names only, of the needed parameters (values are tuned live on the
        # results screen)
        rows = 0
        for node_tag in self.nodes:
            for pname in self.needed_params(node_tag):
                rows += 1
                dpg.add_text(self._param_label(node_tag, pname),
                             parent=f"{self.P}_params_list", color=COL_TEXT_SOFT)
        if rows == 0:
            dpg.add_text("no params yet", parent=f"{self.P}_params_list", color=COL_FAINT)

        # The number of rows changes the panel heights -> relayout
        self._species_rows = max(1, len(species))
        self._param_rows = max(1, rows)
        self.editor.invalidate_layout()
        # The Environment tab shows the same blocks: mark it for a rebuild
        self.editor.environment.mark_dirty()
        # Warnings are live: rebuilt on every change of the graph
        self.editor.refresh_diagnostics()

    # ------------------------------------------------------------------
    # LAYOUT
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # LOADING A SAVED GRAPH
    # ------------------------------------------------------------------
    def reset_board(self):
        """Empty board. Unlike clear_board it also resets the counter, so
        default species names start again at S1."""
        self._clear_nodes()
        self._node_counter = 0
        self._pending_node = self._pending_target = None
        self.initials = {}
        self.sim = dict(DEFAULT_SIM)

    def load_graph(self, graph):
        """Rebuild an exported graph on the board (inverse of export_graph).
        Position, collapse state and custom hints live in graph["layout"]."""
        self.reset_board()
        graph = graph or {}
        layout = (graph.get("layout") or {}).get("nodes", {})
        for name, value in (graph.get("initials") or {}).items():
            try:
                self.initials[name] = float(value)
            except (TypeError, ValueError):
                pass
        for key, value in (graph.get("sim") or {}).items():
            if key in DEFAULT_SIM:
                self.sim[key] = value

        id_to_tag = {}
        for node in graph.get("nodes", []):
            lay = layout.get(node["id"], {})
            tag = self.add_block(node["key"], list(lay["pos"]) if lay.get("pos") else None)
            if tag is None:
                continue
            id_to_tag[node["id"]] = tag
            rec = self.nodes[tag]

            rec.label = node.get("label") or rec.label
            if rec.spec.species_field:
                rec.name = node.get("name") or ""
                dpg.set_value(f"{tag}_name", rec.name)
            for pname, meta in (node.get("params") or {}).items():
                if pname in rec.params:
                    rec.params[pname] = float(meta["value"])
            choices = {o.key: o.choices for o in rec.spec.options}
            for okey, value in (node.get("options") or {}).items():
                # A choice this version does not have (e.g. the removed
                # "Square wave") falls back to the default
                if okey in choices and value not in choices[okey]:
                    continue
                rec.options[okey] = value
                if dpg.does_item_exist(f"{tag}_o_{okey}"):
                    dpg.set_value(f"{tag}_o_{okey}", value)
            if lay.get("hint"):
                self.hoverable[tag] = lay["hint"]
            # The free equation lives in the node (in old files, the layout)
            eq = node.get("eq") or lay.get("eq")
            if eq:
                rec.eq = eq
                if dpg.does_item_exist(f"{tag}_eq"):
                    dpg.set_value(f"{tag}_eq", eq)

        for edge in graph.get("edges", []):
            src = id_to_tag.get(edge["src"])
            dst = id_to_tag.get(edge["dst"])
            if not src or not dst:
                continue
            src_alias = f"{src}_out_{edge['src_pin']}"
            dst_alias = f"{dst}_in_{edge['dst_pin']}"
            if not (dpg.does_item_exist(src_alias) and dpg.does_item_exist(dst_alias)):
                continue
            src_id = dpg.get_alias_id(src_alias)
            dst_id = dpg.get_alias_id(dst_alias)
            link = dpg.add_node_link(src_id, dst_id, parent=self.ED)
            dpg.bind_item_theme(link, self.link_theme)
            self.links[link] = (src_id, dst_id)

        for node_id, tag in id_to_tag.items():
            if layout.get(node_id, {}).get("collapsed"):
                self.set_collapsed(tag, True)
            else:
                dpg.configure_item(tag, label=self._node_label(tag))

        self.refresh_labels()
        self.refresh_sidebar()

    # ------------------------------------------------------------------
    # SORTIDA CAP AL COMPILADOR
    # ------------------------------------------------------------------
    def export_graph(self):
        """Turn the board into plain data the compiler understands.

        This is the WHOLE coupling between the GUI and the compiler: after
        this there are no DPG tags, only data (also what goes in the .json).
        Rule: extra information is fine, missing information is not.

            {"version", "name", "nodes", "edges",
             "species": [{"name", "compartment", "declared_by"}],
             "species_names", "initials", "sim"}

        Each node:
            id, key, label, name (declared species or None),
            species_label  species its parameters refer to; nodes with the
                           same species_label are terms of one derivative
            compartment, is_probe, is_custom, eq, options,
            params         {raw: {value, min, max, label}}
            param_values   {label: value}    -> {"delta_A": 0.1}
            param_labels   {raw: label}      -> {"delta": "delta_A"}
            incoming       {input pin: species}
            outgoing       {output pin: species}
            pins           {"inputs": [[name, role]], "outputs": [...]}
        """
        # Recompute the labels: export must not depend on refresh_labels
        self._invalidate_labels()

        nodes, edges = [], []
        species, declared_by, compartments = [], {}, {}

        for node_tag, rec in self.nodes.items():
            spec = rec.spec
            ranges = {p.name: (p.min, p.max) for p in spec.params}

            # Only the parameters that enter the equation
            params, values, labels = {}, {}, {}
            for pname in self.needed_params(node_tag):
                pmin, pmax = ranges.get(pname, (0.0, 10.0))
                label = self._param_label(node_tag, pname)
                value = rec.params[pname]
                params[pname] = {"value": value, "min": pmin, "max": pmax,
                                 "label": label}
                # The dict compile() gets: keys are final names
                values[label] = value
                labels[pname] = label

            # What enters and leaves through each pin (needed for Hill terms)
            incoming = {}
            for pin, _role in spec.inputs:
                found = self._incoming_species(node_tag, pin)
                if found:
                    incoming[pin] = found
            outgoing = {}
            for pin, _role in spec.outputs:
                alias = f"{node_tag}_out_{self._slug(pin)}"
                if dpg.does_item_exist(alias):
                    found = self._resolve_pin_species(dpg.get_alias_id(alias))
                    if found:
                        outgoing[pin] = found

            nodes.append({
                "id": rec.index,
                "key": rec.key,
                "label": rec.label,
                "name": rec.name,
                # Species the parameters refer to (from the links for
                # blocks that declare none, such as Degradation)
                "species_label": self._param_species(node_tag),
                "compartment": spec.compartment,
                "is_probe": bool(spec.is_probe),
                "is_custom": bool(spec.is_custom),
                "eq": getattr(rec, "eq", None),
                "options": dict(rec.options),
                "params": params,
                "param_values": values,
                "param_labels": labels,
                "incoming": incoming,
                "outgoing": outgoing,
                "pins": {
                    "inputs": [[pin, role] for pin, role in spec.inputs],
                    "outputs": [[pin, role] for pin, role in spec.outputs],
                },
            })

            # Two blocks with the same name are ONE species: no duplicates
            if rec.name:
                if rec.name not in declared_by:
                    species.append(rec.name)
                    declared_by[rec.name] = []
                    compartments[rec.name] = spec.compartment
                declared_by[rec.name].append(rec.index)

        for src_attr, dst_attr in self.links.values():
            src_node = self.nodes.get(self._attr_node(src_attr))
            dst_node = self.nodes.get(self._attr_node(dst_attr))
            if not src_node or not dst_node:
                continue
            src_alias = dpg.get_item_alias(src_attr) or ""
            dst_alias = dpg.get_item_alias(dst_attr) or ""
            edges.append({
                "src": src_node.index,
                "src_pin": src_alias.split("_out_")[-1],
                "src_role": self._pin_role(src_attr),
                # Species travelling through the link (derived, for convenience)
                "species": self._resolve_pin_species(src_attr),
                "dst": dst_node.index,
                "dst_pin": dst_alias.split("_in_")[-1],
                "dst_role": self._pin_role(dst_attr),
            })

        return {
            "version": GRAPH_FORMAT_VERSION,
            "name": self.editor.circuit_name,
            "nodes": nodes,
            "edges": edges,
            "species": [{"name": name,
                         "compartment": compartments.get(name),
                         "declared_by": declared_by.get(name, [])}
                        for name in species],
            # Plain list of names
            "species_names": list(species),
            # Initial concentrations (Environment tab)
            "initials": {name: float(self.initials[name])
                         for name in species if name in self.initials},
            # Method, dt... (Animation tab)
            "sim": dict(self.sim),
        }

    # ------------------------------------------------------------------
    # INITIAL CONDITIONS
    # ------------------------------------------------------------------
    def equilibrium_roles(self):
        """{species: "total" | "complex"} for species in a rapid equilibrium.
        Reactants are given as TOTALS; the complex has no initial value."""
        if not any(rec.key == "binding" for rec in self.nodes.values()):
            return {}
        roles = {}
        for eq in equilibria(self.export_graph()):
            roles[eq["complex"]] = "complex"
            for sp, _n in eq["reactants"]:
                roles.setdefault(sp, "total")
        return roles

    def species_list(self):
        """[(name, compartment, has_source, role)] of the board species.

        has_source: a block already gives its initial value (ext0), so it
        cannot be typed. role: None, "total" or "complex" (see
        equilibrium_roles)."""
        roles = self.equilibrium_roles()
        out, seen = [], {}
        for rec in self.nodes.values():
            if not rec.name:
                continue
            has_source = type(rec.spec).initial is not BlockSpec.initial
            if rec.name not in seen:
                seen[rec.name] = len(out)
                out.append([rec.name, rec.spec.compartment, has_source])
            elif has_source:
                out[seen[rec.name]][2] = True
        return [tuple(x) + (roles.get(x[0]),) for x in out]

    def set_initial(self, name, value):
        try:
            value = max(0.0, float(value))
        except (TypeError, ValueError):
            return
        self.initials[name] = value

    # ------------------------------------------------------------------
    # WRITING AND READING THE .JSON
    # ------------------------------------------------------------------
    def export_json(self, path):
        """Write the exported graph to `path`, with the design geometry
        (positions, collapse), so importing restores the board. The pixel
        measurements are left out (measured=False): the export button lives
        on another tab, where they would be wrong."""
        graph = self.export_graph()
        graph["layout"] = self.export_layout(measured=False)
        write_circuit_json(graph, path)
        return path

    def export_sbml(self, path):
        """Write the circuit as an SBML model (see cSBML). The circuit itself
        travels in the SBML annotation, so the file can be imported back.
        Raises ValueError if the circuit cannot be compiled."""
        from cSBML import write_sbml
        graph = self.export_graph()
        graph["layout"] = self.export_layout(measured=False)
        write_sbml(graph, path)
        return path

    @staticmethod
    def read_json(path):
        """Read a .json written by export_json (see read_circuit_json)."""
        return read_circuit_json(path)

    def import_json(self, path):
        """Read a .json and draw it on the board (positions restored when
        the file has a layout)."""
        graph = read_circuit_json(path)
        self._record()
        self.load_graph(graph)
        return graph

    # The "Export..." / "Import..." buttons and their dialogs live in the EditorScreen

    def export_layout(self, measured=True):
        """Snapshot of the board as seen, in screen pixels.

        Two kinds of geometry:
          - `pos`, `collapsed`, `hint`, `eq`: DESIGN data, always valid.
          - `box`, `items`, `pins`: MEASURED pixels, only true while the
            nodes are being drawn (saving waits for that, see _step_capture).
        measured=False returns only the first kind (what the .json needs;
        the result thumbnails rebuild the rest with _synth_layout).
        """
        pad_x, pad_y = self.NODE_PADDING
        spacing = 4                       # ImGui default ItemSpacing.y
        nodes = {}

        for node_tag, rec in self.nodes.items():
            if not dpg.does_item_exist(node_tag):
                continue

            if not measured:
                eq_tag = f"{node_tag}_eq"
                nodes[rec.index] = {
                    "key": rec.key,
                    "title": self._node_label(node_tag),
                    "pos": [int(v) for v in dpg.get_item_pos(node_tag)],
                    "collapsed": rec.collapsed,
                    "hint": self.hoverable.get(node_tag, ""),
                    "eq": (dpg.get_value(eq_tag)
                           if dpg.does_item_exist(eq_tag) else None),
                }
                continue

            rmin = dpg.get_item_rect_min(node_tag)
            size = dpg.get_item_rect_size(node_tag)
            box = [rmin[0] - pad_x, rmin[1] - pad_y, size[0], size[1]]

            items, pins, pending = [], [], []
            cursor = None
            for attr in dpg.get_item_children(node_tag, 1) or []:
                if not dpg.get_item_configuration(attr).get("show", True):
                    continue
                alias = dpg.get_item_alias(attr) or ""
                role = self._pin_role(attr)
                row = self._layout_items(attr)
                items.extend(row)

                rects = [it["rect"] for it in row]
                if rects:
                    top = min(r[1] for r in rects)
                    bottom = max(r[1] + r[3] for r in rects)
                    # Empty pin rows before the first measurable row (probe,
                    # collapsed node) only take the item spacing
                    for k, pin in enumerate(pending):
                        pin["y"] = top - spacing * (len(pending) - k)
                    pending = []
                    cursor = bottom + spacing
                    y = (top + bottom) / 2
                else:
                    y = cursor

                if role is not None:
                    pin = {"side": "in" if "_in_" in alias else "out",
                           "pin": alias.split("_in_" if "_in_" in alias else "_out_")[-1],
                           "role": role, "y": y}
                    pins.append(pin)
                    if y is None:
                        pending.append(pin)
                    elif not rects:
                        cursor += spacing
            for k, pin in enumerate(pending):     # node with no measurable row
                pin["y"] = box[1] + box[3] / 2 + spacing * k

            flags = {}
            if rec.key == "production":
                flags = {"act": self._has_link(node_tag, "activation"),
                         "rep": self._has_link(node_tag, "repression")}

            eq = f"{node_tag}_eq"
            nodes[rec.index] = {
                "key": rec.key,
                "title": self._node_label(node_tag),
                "box": box,
                "items": items,
                "pins": pins,
                "flags": flags,
                "pos": list(dpg.get_item_pos(node_tag)),
                "collapsed": rec.collapsed,
                "hint": self.hoverable.get(node_tag, ""),
                "eq": dpg.get_value(eq) if dpg.does_item_exist(eq) else None,
            }
        return {"nodes": nodes, "padding": [pad_x, pad_y]}

    def _layout_items(self, parent):
        """Visible items of an attribute, with their rect and content."""
        out = []
        for item in dpg.get_item_children(parent, 1) or []:
            cfg = dpg.get_item_configuration(item)
            if not cfg.get("show", True):
                continue
            kind = dpg.get_item_type(item).split("::")[-1]
            if kind == "mvGroup":
                out.extend(self._layout_items(item))
                continue
            w, h = dpg.get_item_rect_size(item)
            if w <= 0 or h <= 0:
                continue
            x, y = dpg.get_item_rect_min(item)
            entry = {"rect": [x, y, w, h]}
            label = (cfg.get("label") or "").split("##")[0]
            if kind == "mvText":
                entry.update(kind="text", text=str(dpg.get_value(item) or ""),
                             color=self._cfg_color(cfg.get("color")))
            elif kind in ("mvInputText", "mvCombo"):
                entry.update(kind="input" if kind == "mvInputText" else "combo",
                             text=str(dpg.get_value(item) or ""), label=label,
                             frame_w=float(cfg.get("width") or w))
            elif kind == "mvDrawlist":
                entry.update(kind="icon")
            else:
                continue
            out.append(entry)
        return out

    @staticmethod
    def _cfg_color(color):
        """Configured colour of an item, or None if it comes from the theme."""
        if not color or color[0] < 0:
            return None
        vals = list(color)[:3]
        if max(vals) <= 1.0:                  # DPG may return it normalised
            vals = [v * 255 for v in vals]
        return tuple(int(v) for v in vals)

    def validate_graph(self):
        """Errors that prevent saving (the compiler adds its own)."""
        errors = []
        if not self.nodes:
            errors.append("The board is empty.")
            return errors

        seen = {}
        for rec in self.nodes.values():
            spec = rec.spec
            if spec.species_field and not (rec.name or "").strip():
                errors.append(f"**{rec.label}** has no species name.")
            if rec.name:
                compart = spec.compartment
                if rec.name in seen and seen[rec.name] != compart:
                    errors.append(f"Species `{rec.name}` is declared in two "
                                  f"different compartments.")
                seen[rec.name] = compart

        for node_tag, rec in self.nodes.items():
            spec = rec.spec
            for pin, role in spec.inputs:
                required = (rec.key == "degradation"
                            or (rec.key == "catalysis" and pin == "enzyme")
                            or (rec.key == "cell_entry" and pin == "external")
                            or (rec.key == "export" and pin == "internal"))
                if required and not self._has_link(node_tag, pin):
                    errors.append(f"**{rec.label}** has no `{pin}` link.")

        # Rapid equilibria: the rule lives in the compiler
        if any(rec.key == "binding" for rec in self.nodes.values()):
            errors.extend(check_equilibria(self.export_graph()))
        return errors

    # ------------------------------------------------------------------
    # WARNINGS
    # ------------------------------------------------------------------
    # An ERROR prevents saving (validate_graph). A WARNING does not: the
    # circuit runs, but probably not as intended. Warnings are live.
    # To add one, write a _warn_... method returning a list of messages
    # (Markdown) and add it to the tuple below (display order).
    def validate_warnings(self):
        warnings = []
        for check in (self._warn_import,
                      self._warn_unconnected,
                      self._warn_not_simulated,
                      self._warn_pending_supply,
                      self._warn_no_degradation,
                      self._warn_solver):
            try:
                warnings.extend(check())
            except Exception:
                # A faulty warning must never block editing
                pass
        return warnings

    def _linked_nodes(self):
        out = set()
        for src, dst in self.links.values():
            out.add(self._attr_node(src))
            out.add(self._attr_node(dst))
        return out

    def _warn_import(self):
        """What the last SBML import left out (see cSBML)."""
        return list(self.import_warnings)

    def _warn_unconnected(self):
        """Blocks without any link do nothing."""
        if len(self.nodes) < 2:
            return []
        linked = self._linked_nodes()
        return [f"**{rec.label}** is not connected to anything."
                for tag, rec in self.nodes.items() if tag not in linked]

    def _warn_not_simulated(self):
        """Blocks the simulator cannot compute yet (Custom term)."""
        return [f"**{rec.label}** cannot be simulated yet."
                for rec in self.nodes.values() if rec.spec.is_custom]

    def _warn_pending_supply(self):
        """Options still without a computation (none at the moment)."""
        out = []
        for rec in self.nodes.values():
            pending = set(getattr(rec.spec, "PENDING", ()))
            for value in rec.options.values():
                if value in pending:
                    out.append(f"**{rec.label}**: *{value}* is not computed "
                               f"yet and counts as 0.")
        return out

    def _warn_no_degradation(self):
        """Internal species without Degradation may grow without limit."""
        degraded = {self._param_species(tag) for tag, rec in self.nodes.items()
                    if rec.key == "degradation"}
        out, seen = [], set()
        for rec in self.nodes.values():
            name = rec.name
            if (not name or name in seen or rec.spec.compartment != "internal"):
                continue
            seen.add(name)
            if name not in degraded:
                out.append(f"`{name}` has no Degradation: it may grow "
                           f"without limit.")
        return out

    def _warn_solver(self):
        """Euler with a large step is usually inaccurate."""
        try:
            dt = float(self.sim.get("dt", DEFAULT_SIM["dt"]))
        except (TypeError, ValueError):
            return ["The time step `dt` is not a number."]
        if self.sim.get("solver") == "Euler" and dt > 0.1:
            return [f"Euler with `dt = {dt:g}` can be inaccurate: use RK4 or "
                    f"a smaller `dt` (Animation tab)."]
        return []


# ======================================================================
# NATIVE FILE DIALOGS (tkinter)
# ======================================================================
# Both return: str with the path (chosen), "" (cancelled) or None (tkinter
# not available, the caller falls back to DPG's dialog). The dialog is
# modal and blocks the DPG loop while open, as any "Save as" does.

import subprocess
import sys

def _mac_dialog(command, title, initial_dir, default_name=""):
    """Native macOS dialog in a separate process (no tkinter)."""
    script = f'''on run argv
    set startDir to POSIX file (item 2 of argv)
    return POSIX path of ({command})
end run'''
    try:
        r = subprocess.run(
            ["osascript", "-e", script, title,
             initial_dir or os.path.expanduser("~"), default_name],
            capture_output=True, text=True)
    except OSError:
        return None
    if r.returncode == 0:
        return r.stdout.rstrip("\n")
    return "" if "-128" in r.stderr else None      # -128 = cancelled

def native_open_dialog(title="Open file", initial_dir=None,
                       filetypes=(("JSON files", "*.json"), ("All files", "*.*"))):
    """The OS "Open" dialog."""

    if sys.platform == "darwin":
        return _mac_dialog("choose file with prompt (item 1 of argv) "
                        "default location startDir", title, initial_dir)
    
    try:
        import tkinter
        from tkinter import filedialog
    except Exception:
        return None

    root = None
    try:
        root = tkinter.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        root.update()
        path = filedialog.askopenfilename(
            parent=root,
            title=title,
            initialdir=initial_dir or os.getcwd(),
            filetypes=list(filetypes),
        )
    except Exception:
        return None
    finally:
        if root is not None:
            try:
                root.update()
                root.destroy()
            except Exception:
                pass

    # "" when cancelled, () in some versions
    return path or ""

def native_save_dialog(title="Save file", default_name="circuit.json",
                       initial_dir=None, extension=".json",
                       filetypes=(("JSON files", "*.json"), ("All files", "*.*"))):
    """The OS "Save as" dialog (tkinter calls the native one on Windows,
    macOS and most Linux desktops)."""

    if sys.platform == "darwin":
        path = _mac_dialog("choose file name with prompt (item 1 of argv) "
                           "default name (item 3 of argv) "
                           "default location startDir",
                           title, initial_dir, default_name)
        if path and not path.lower().endswith(extension):
            path += extension
        return path
    
    try:
        import tkinter
        from tkinter import filedialog
    except Exception:
        # Some Python installs have no tkinter: the caller has a plan B
        return None

    root = None
    try:
        root = tkinter.Tk()
        root.withdraw()             # hide tkinter's empty window
        # Otherwise the dialog may open BEHIND the DPG window
        root.attributes("-topmost", True)
        root.update()
        path = filedialog.asksaveasfilename(
            parent=root,
            title=title,
            initialfile=default_name,
            initialdir=initial_dir or os.getcwd(),
            defaultextension=extension,
            filetypes=list(filetypes),
        )
    except Exception:
        return None
    finally:
        if root is not None:
            try:
                root.update()       # flush the dialog's pending events
                root.destroy()
            except Exception:
                pass

    return path or ""
