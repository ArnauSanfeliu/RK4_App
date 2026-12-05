import math

import dearpygui.dearpygui as dpg

from cGuiUtils import GuiUtils
from cBlocks import BLOCKS
from cGUI_result import draw_circuit

from cStyle import *

DETAIL_EMPTY = "Click a card to select it: the block is highlighted in the " \
               "circuit above and its hint stays on the right."


# ======================================================================
# TAB: ENVIRONMENT
# ======================================================================
class EnvironmentTab:
    """"Environment" tab of the EditorScreen: what the topology alone
    cannot say.

        +------------------+------------------------------------------+
        | circuit preview  |  Extracellular supplies                  |
        +------------------+  [card] [card] [card]                    |
        | initial          |  Custom equations                        |
        | concentrations   |  [card]                                  |
        +------------------+  Blocks with options                     |
        | selected block   |  [card] [card]                           |
        +------------------+------------------------------------------+

    Hints work by SELECTION here, not by hover: clicking a card selects it,
    highlights the block in the preview, fills the detail panel and keeps
    its hint in the editor's hint panel until another card is clicked (or
    empty space, or Esc).

    Values live in the Block: every field goes through
    BlackboardTab.set_option / set_param / set_eq, which also update the
    widgets inside the node, so both views always agree.
    """

    KEY = "environment"
    LABEL = "Environment"
    TITLE = "Supplies, initial values, free equations and the options of every block."

    # Base card sizes (scale 1.0)
    BASE_CARD_W = 200
    BASE_CARD_H = 190
    BASE_CUSTOM_H = 210

    def __init__(self, editor):
        self.editor = editor
        self.app = editor.app
        self.P = f"{editor.prefix}_env"

        self.margin = 14
        self.gap = 10
        self._body_top = 0
        self._left_w = 260
        self._preview_h = 200
        self._init_h = 160
        self._detail_h = 200
        self._cards_w = 400
        self._cards_x = 0
        self._card_w = self.BASE_CARD_W
        self._card_h = self.BASE_CARD_H
        self._custom_h = self.BASE_CUSTOM_H
        self._bar_h = 28
        self._cols = 0
        self._draw_w = 200
        self._draw_h = 150

        # The cards must be rebuilt (graph changed, or number of columns)
        self._dirty = True
        # card tag -> node tag / section / direct children
        self._card_node = {}
        self._card_section = {}
        self._card_items = {}
        # card tag -> height measured from its content (see _fit_cards)
        self._fit_h = {}
        self._fit_extra = {}
        # Selected node (survives card rebuilds)
        self._selected = None
        # Highlight in the preview: wanted vs. already drawn
        self._want_hl = None
        self._drawn_hl = "__none__"
        self._drawn_key = None

    @property
    def hoverable(self):
        return self.editor.hoverable

    @property
    def blackboard(self):
        return self.editor.blackboard

    @property
    def items(self):
        return [f"{self.P}_preview", f"{self.P}_init", f"{self.P}_detail",
                f"{self.P}_cards"]

    def mark_dirty(self):
        """The graph changed. Only marks: the rebuild happens in pre_frame,
        when the tab is visible (never from a board callback)."""
        self._dirty = True
        self._drawn_key = None

    # ------------------------------------------------------------------
    # CONSTRUCTION
    # ------------------------------------------------------------------
    def create(self):
        """Called INSIDE the editor's child window."""
        with dpg.child_window(tag=f"{self.P}_preview", border=True, show=False,
                              width=260, height=200, no_scrollbar=True):
            dpg.add_drawlist(tag=f"{self.P}_draw", width=200, height=150)

        # One row per species, rebuilt together with the cards
        with dpg.child_window(tag=f"{self.P}_init", border=True, show=False,
                              width=260, height=160):
            dpg.add_text("Initial concentrations", tag=f"{self.P}_init_title",
                         color=COL_ACCENT)
            dpg.add_text("Values at t = 0. In a rapid-equilibrium binding "
                         "they are totals (free + bound).",
                         tag=f"{self.P}_init_note", color=COL_FAINT, wrap=220)
            dpg.add_separator()
            dpg.add_group(tag=f"{self.P}_init_rows")

        with dpg.child_window(tag=f"{self.P}_detail", border=True, show=False,
                              width=260, height=200):
            dpg.add_text("Block detail", tag=f"{self.P}_detail_title",
                         color=COL_ACCENT)
            dpg.add_separator()
            dpg.add_text(DETAIL_EMPTY, tag=f"{self.P}_detail_text",
                         color=COL_FAINT, wrap=220)

        with dpg.child_window(tag=f"{self.P}_cards", border=False, show=False,
                              width=400, height=300):
            dpg.add_group(tag=f"{self.P}_sections")

    def create_post(self):
        """Called OUTSIDE the child window: themes and handlers."""
        with dpg.theme() as panel_theme:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, COL_PANEL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_PANEL_BORDER)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 8)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 10, 8)
        for tag in (f"{self.P}_preview", f"{self.P}_init", f"{self.P}_detail"):
            dpg.bind_item_theme(tag, panel_theme)

        # Card column: transparent; the cards bring their own background
        with dpg.theme() as column_theme:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, (0, 0, 0, 0))
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 0, 0)
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, 8, 8)
        dpg.bind_item_theme(f"{self.P}_cards", column_theme)

        self.card_theme = self._card_theme(COL_CARD_BG, COL_CARD_BORDER, 1)
        self.card_selected_theme = self._card_theme(COL_CARD_SEL_BG,
                                                    COL_CARD_SEL_BORDER, 2)

        # Card title bar: the same blue as a node title bar
        with dpg.theme() as self.card_title_theme:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, COL_CARD_TITLE)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 5)
                dpg.add_theme_style(dpg.mvStyleVar_ChildBorderSize, 0)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 6, 3)

        with dpg.theme() as self.section_theme:
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_Header, COL_BAR_BG)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderActive, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_Text, COL_ACCENT)

        # Selection: left click on a card, Esc to clear
        with dpg.handler_registry(tag=f"{self.P}_handlers"):
            dpg.add_mouse_click_handler(button=dpg.mvMouseButton_Left,
                                        callback=self._on_click)
            dpg.add_key_press_handler(key=dpg.mvKey_Escape,
                                      callback=self._on_escape)

    @staticmethod
    def _card_theme(bg, border, border_size):
        """Light card with dark text. Frames, combos and popups are recoloured
        too, or they would keep the app's dark background under dark text."""
        with dpg.theme() as theme:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, bg)
                dpg.add_theme_color(dpg.mvThemeCol_Border, border)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 8)
                dpg.add_theme_style(dpg.mvStyleVar_ChildBorderSize, border_size)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 8, 6)
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_Text, COL_CARD_INK)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBg, COL_NODE_FIELD)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgHovered, COL_NODE_FIELD_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgActive, COL_NODE_BTN)
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_NODE_BTN)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_NODE_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_NODE_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_PopupBg, COL_CARD_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Header, COL_NODE_TITLE_SEL)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderHovered, COL_NODE_HEADER_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderActive, COL_NODE_HEADER_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_Border, border)
                dpg.add_theme_color(dpg.mvThemeCol_TextSelectedBg, COL_NODE_TEXT_SEL)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4)
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, 6, 4)
        return theme

    def apply_theme(self):
        pass

    def destroy(self):
        if dpg.does_item_exist(f"{self.P}_handlers"):
            dpg.delete_item(f"{self.P}_handlers")

    # ------------------------------------------------------------------
    # LAYOUT
    # ------------------------------------------------------------------
    def _is_active(self):
        return self.editor.active_tab == self.KEY and self.editor.is_active()

    def pre_frame(self):
        """Per-frame work, only while the tab is visible."""
        if not self._is_active():
            return
        if self._dirty:
            self._dirty = False
            self.rebuild_cards()
            self.rebuild_initials()
        else:
            # The cards were drawn at least once: fit them to their content
            self._fit_cards()
        if self._want_hl != self._drawn_hl:
            self._drawn_hl = self._want_hl
            self.redraw_preview()
            self.refresh_detail()
        elif self._drawn_key != (self._draw_w, self._draw_h):
            # The preview box changed size: scale the circuit again
            self.redraw_preview()

    def layout_key(self):
        return ()

    def apply_metrics(self, scale, body_x, body_top, body_w, body_h, gap):
        self.margin, self.gap = body_x, gap
        self._body_top = body_top

        self._left_w = int(GuiUtils.clamp(body_w * 0.34, 210, 420 * scale))
        self._preview_h = int(GuiUtils.clamp(body_h * 0.36, 120, body_h - 220))
        self._init_h = int(GuiUtils.clamp(body_h * 0.34, 100, body_h - self._preview_h - 90 - 2 * gap))
        self._detail_h = max(80, body_h - self._preview_h - self._init_h - 2 * gap)
        self._cards_w = max(200, body_w - self._left_w - gap)
        self._cards_x = body_x + self._left_w + gap

        dpg.configure_item(f"{self.P}_preview", width=self._left_w,
                           height=self._preview_h)
        dpg.configure_item(f"{self.P}_init", width=self._left_w,
                           height=self._init_h)
        dpg.configure_item(f"{self.P}_detail", width=self._left_w,
                           height=self._detail_h)
        dpg.configure_item(f"{self.P}_cards", width=self._cards_w, height=body_h)
        wrap = max(120, self._left_w - int(36 * scale))
        dpg.configure_item(f"{self.P}_detail_text", wrap=wrap)
        dpg.configure_item(f"{self.P}_init_note", wrap=wrap)

        pad = int(20 * scale)
        draw_w = max(80, self._left_w - pad)
        draw_h = max(60, self._preview_h - pad)
        if (draw_w, draw_h) != (self._draw_w, self._draw_h):
            self._draw_w, self._draw_h = draw_w, draw_h
            dpg.configure_item(f"{self.P}_draw", width=draw_w, height=draw_h)
            self._drawn_key = None

        # Fixed card width, as many per row as fit
        self._card_w = int(self.BASE_CARD_W * scale)
        self._card_h = int(self.BASE_CARD_H * scale)
        self._custom_h = int(self.BASE_CUSTOM_H * scale)
        # Title bar = one measured text line + padding
        _, line_h = GuiUtils.get_size(f"{self.P}_detail_title")
        bar_h = int(max(22, (line_h or 18) + 8))
        if bar_h != self._bar_h:
            self._bar_h = bar_h
            self._dirty = True
        # -14: room for the column's scrollbar
        cols = max(1, int((self._cards_w - 14 + 8) // (self._card_w + 8)))
        if cols != self._cols:
            self._cols = cols
            self._dirty = True
        else:
            self._resize_cards()

    def reposition(self, parent_w, parent_h):
        GuiUtils.set_pos(f"{self.P}_preview", self.margin, self._body_top)
        GuiUtils.set_pos(f"{self.P}_init", self.margin,
                         self._body_top + self._preview_h + self.gap)
        GuiUtils.set_pos(f"{self.P}_detail", self.margin,
                         self._body_top + self._preview_h + self._init_h
                         + 2 * self.gap)
        GuiUtils.set_pos(f"{self.P}_cards", self._cards_x, self._body_top)

    def _card_params(self, node_tag):
        """Parameters of the card (e.g. n1, n2 of a binding), if needed."""
        rec = self.blackboard.nodes.get(node_tag)
        if rec is None:
            return []
        needed = set(self.blackboard.needed_params(node_tag))
        return [p for p in rec.spec.card_params if p in needed]

    def _card_height(self, node_tag, section):
        """Card height from what it holds, counted in rows (a card that is
        a few pixels short gets a scrollbar that hides the last field)."""
        rec = self.blackboard.nodes.get(node_tag)
        if rec is None:
            return self._card_h
        row = self._bar_h
        rows = 1 + (1 if rec.name else 0)      # title + species

        if section == "custom":
            return int(self._custom_h)
        if section == "supplies":
            rows += len(rec.spec.options)
            if set(getattr(rec.spec, "PENDING", ())) & set(rec.options.values()):
                rows += 2                      # warning, may wrap
            rows += len(self.blackboard.needed_params(node_tag)) or 1
        else:
            rows += len(rec.spec.options)
            rows += len(self._card_params(node_tag))
            if self.blackboard.needed_params(node_tag):
                rows += 2                      # "uses:" line, may wrap
        return int(rows * row + 26)

    def _resize_cards(self):
        for card, node_tag in self._card_node.items():
            if dpg.does_item_exist(card):
                dpg.configure_item(
                    card, width=self._card_w,
                    height=self._fit_h.get(card) or self._card_height(
                        node_tag, self._card_section.get(card)))

    # Card theme values (see _card_theme): padding and spacing in pixels
    CARD_PAD_Y = 6
    CARD_SPACING_Y = 4

    def _fit_cards(self):
        """Make every card exactly as tall as what it holds.

        _card_height() can only estimate (a text line, a field and a
        wrapped "uses:" line are not equally tall, and fonts scale), and a
        card a few pixels short gets an inner scrollbar. So the real
        content is measured on the last frame: from the top of the title
        bar to the bottom of the lowest field, plus the card padding.
        Child windows report no position, so the top is taken from the
        first item under the title bar.
        """
        for card, items in self._card_items.items():
            if not dpg.does_item_exist(card) or len(items) < 2:
                continue
            top, bottom = None, None
            for item in items[1:]:              # items[0] is the title bar
                if not dpg.does_item_exist(item) or not dpg.is_item_shown(item):
                    continue
                state = dpg.get_item_state(item)
                pos, size = state.get("rect_min"), state.get("rect_size")
                if not pos or not size or size[1] <= 0:
                    continue
                if top is None:
                    top = pos[1]
                bottom = max(bottom or 0, pos[1] + size[1])
            if top is None:
                continue                         # not drawn yet
            top -= self._bar_h + self.CARD_SPACING_Y
            height = int(round(bottom - top + 2 * self.CARD_PAD_Y + 4))
            # ImGui may still count a couple of pixels more (wrapped text):
            # whatever is left to scroll is kept as a small extra
            fitted = self._fit_h.get(card) or 0
            left = dpg.get_y_scroll_max(card) if fitted else 0.0
            if left > 0.5:
                self._fit_extra[card] = (self._fit_extra.get(card, 0)
                                         + int(math.ceil(left)))
            height += self._fit_extra.get(card, 0)
            if abs(height - fitted) > 1 or left > 0.5:
                self._fit_h[card] = height
                dpg.configure_item(card, height=height)

    # ------------------------------------------------------------------
    # LIFECYCLE
    # ------------------------------------------------------------------
    def on_open(self):
        self.mark_dirty()
        self._selected = None
        self._want_hl = None
        self._drawn_hl = "__none__"

    def on_show(self):
        """The tab just came to the front."""
        self.mark_dirty()
        if self._selected not in self.blackboard.nodes:
            self._selected = None
        self._want_hl = self._selected
        self._drawn_hl = "__none__"
        if self._selected is not None:
            self.editor.set_hint(user_data=self._hint_of(self._selected))
        self.redraw_preview()
        self.refresh_detail()

    # ------------------------------------------------------------------
    # SELECTION
    # ------------------------------------------------------------------
    def _hint_of(self, node_tag):
        """The node's own hint (if the user wrote one), else the catalog's."""
        rec = self.blackboard.nodes.get(node_tag)
        if rec is None:
            return ""
        return self.hoverable.get(node_tag) or rec.spec.hint

    def select(self, node_tag):
        if node_tag not in self.blackboard.nodes:
            node_tag = None
        self._selected = node_tag
        self._want_hl = node_tag
        self._paint_selection()
        self.editor.set_hint(user_data=self._hint_of(node_tag) if node_tag else "")

    def _paint_selection(self):
        for card, node_tag in self._card_node.items():
            if dpg.does_item_exist(card):
                dpg.bind_item_theme(card, self.card_selected_theme
                                    if node_tag == self._selected
                                    else self.card_theme)

    def _on_click(self, sender=None, app_data=None, user_data=None):
        if not self._is_active() or self.editor.busy():
            return
        card = self._card_under_mouse()
        if card is not None:
            if self._card_node[card] != self._selected:
                self.select(self._card_node[card])
        elif dpg.is_item_hovered(f"{self.P}_cards"):
            # Click on empty space of the card column
            self.select(None)

    def _on_escape(self, sender=None, app_data=None, user_data=None):
        if self._is_active() and self._selected is not None:
            self.select(None)

    # ------------------------------------------------------------------
    # PREVIEW
    # ------------------------------------------------------------------
    def _snapshot(self):
        """The circuit as the editor left it when leaving the board."""
        return self.editor.board_snapshot

    def redraw_preview(self):
        target = f"{self.P}_draw"
        if not dpg.does_item_exist(target):
            return
        dpg.delete_item(target, children_only=True)
        draw_circuit(target, self._snapshot(), self._draw_w, self._draw_h,
                     highlight=self._node_id(self._drawn_hl))
        self._drawn_key = (self._draw_w, self._draw_h)

    def _node_id(self, node_tag):
        """DPG tag -> node id in the exported graph."""
        rec = self.blackboard.nodes.get(node_tag) if node_tag else None
        return rec.index if rec is not None else None

    # ------------------------------------------------------------------
    # DETAIL PANEL
    # ------------------------------------------------------------------
    def refresh_detail(self):
        tag = f"{self.P}_detail_text"
        if not dpg.does_item_exist(tag):
            return

        node_tag = self._drawn_hl
        rec = self.blackboard.nodes.get(node_tag) if node_tag else None
        if rec is None:
            dpg.set_value(tag, DETAIL_EMPTY)
            dpg.configure_item(tag, color=COL_FAINT)
            dpg.set_value(f"{self.P}_detail_title", "Block detail")
            return

        bb = self.blackboard
        lines = [f"type: {rec.spec.label}"]
        if rec.name:
            where = rec.spec.compartment or "-"
            lines.append(f"species: {rec.name}  ({where})")

        incoming = [f"{pin} <- {bb._incoming_species(node_tag, pin)}"
                    for pin, _role in rec.spec.inputs
                    if bb._incoming_species(node_tag, pin)]
        if incoming:
            lines.append("")
            lines.extend(incoming)

        needed = bb.needed_params(node_tag)
        if needed:
            lines.append("")
            lines.append("parameters in the equation:")
            for pname in needed:
                lines.append(f"  {bb._param_label(node_tag, pname)} = "
                             f"{rec.params.get(pname)}")

        dpg.set_value(f"{self.P}_detail_title", rec.label)
        dpg.set_value(tag, "\n".join(lines))
        dpg.configure_item(tag, color=COL_DIM)

    # ------------------------------------------------------------------
    # INITIAL CONCENTRATIONS
    # ------------------------------------------------------------------
    def rebuild_initials(self):
        """One row per species: name on the left, value on the right.

        Species with a source (ext0 of an Extracellular block) take the
        value from their supply card and cannot be typed here.
        """
        parent = f"{self.P}_init_rows"
        if not dpg.does_item_exist(parent):
            return
        dpg.delete_item(parent, children_only=True)

        species = self.blackboard.species_list()
        if not species:
            dpg.add_text("No species on the board yet.", parent=parent,
                         color=COL_FAINT, wrap=max(120, self._left_w - 30))
            return

        with dpg.table(parent=parent, header_row=False,
                       policy=dpg.mvTable_SizingStretchProp, pad_outerX=False):
            dpg.add_table_column(init_width_or_weight=0.45)
            dpg.add_table_column(init_width_or_weight=0.55)
            for i, (name, compartment, has_source, role) in enumerate(species):
                with dpg.table_row():
                    with dpg.group(horizontal=True):
                        dpg.add_text(name, color=COL_TEXT)
                        if compartment == "external":
                            dpg.add_text("out", color=COL_FAINT)
                        if role == "total":
                            dpg.add_text("total", color=COL_FAINT)
                    if role == "complex":
                        dpg.add_text("from equilibrium", color=COL_FAINT)
                    elif has_source:
                        dpg.add_text("ext0 (supply card)", color=COL_FAINT)
                    else:
                        dpg.add_input_float(
                            tag=f"{self.P}_init_{i}", label=f"##{self.P}_init_{i}",
                            default_value=float(self.blackboard.initials.get(name, 0.0)),
                            width=-1, step=0, format="%.4g",
                            min_value=0.0, min_clamped=True,
                            callback=self._on_initial, user_data=name)

    def _on_initial(self, sender, app_data, user_data):
        self.blackboard.set_initial(user_data, app_data)

    # ------------------------------------------------------------------
    # CARDS
    # ------------------------------------------------------------------
    def _sections(self):
        """The three card groups, in order.

        A SOURCE is a block declaring an external species with no input pin:
        everything it gives comes from the environment, so its options and
        numbers go together in the first group. An Export also declares an
        external species but has an input (it is transport), so it goes to
        the options group.
        """
        nodes = self.blackboard.nodes
        supplies, customs, options = [], [], []
        for node_tag, rec in nodes.items():
            spec = rec.spec
            is_source = (spec.compartment == "external"
                         and not spec.inputs and spec.params)
            if is_source:
                supplies.append(node_tag)
            elif spec.options:
                options.append(node_tag)
            if spec.is_custom:
                customs.append(node_tag)
        return [
            ("supplies", "Extracellular supplies", supplies,
             "No extracellular species on the board."),
            ("custom", "Custom equations", customs,
             "No Custom blocks on the board."),
            ("options", "Blocks with options", options,
             "No block on the board has options to choose."),
        ]

    def rebuild_cards(self):
        parent = f"{self.P}_sections"
        if not dpg.does_item_exist(parent):
            return

        self._card_node.clear()
        self._card_section.clear()
        self._card_items.clear()
        self._fit_h.clear()
        self._fit_extra.clear()
        dpg.delete_item(parent, children_only=True)

        seq = 0
        for key, title, node_tags, empty in self._sections():
            header = dpg.add_collapsing_header(label=f"{title}  ({len(node_tags)})",
                                               tag=f"{self.P}_sec_{key}",
                                               parent=parent, default_open=True)
            if hasattr(self, "section_theme"):
                dpg.bind_item_theme(header, self.section_theme)

            if not node_tags:
                dpg.add_text(empty, parent=header, color=COL_FAINT,
                             wrap=max(180, self._cards_w - 30))
                continue

            row = None
            for i, node_tag in enumerate(node_tags):
                if i % max(1, self._cols) == 0:
                    row = dpg.add_group(parent=header, horizontal=True)
                seq += 1
                self._build_card(row, node_tag, key, seq)

        # Keep the selection across rebuilds
        if self._selected is not None and self._selected not in self.blackboard.nodes:
            self.select(None)
        self._paint_selection()

    def _build_card(self, parent, node_tag, section, seq):
        rec = self.blackboard.nodes.get(node_tag)
        if rec is None:
            return
        spec = rec.spec
        card = f"{self.P}_card_{seq}"
        tall = section == "custom"

        with dpg.child_window(tag=card, parent=parent, width=self._card_w,
                              height=self._card_height(node_tag, section),
                              border=True, no_scrollbar=True):
            # Title bar: the BLOCK name, as on the board
            bar = f"{card}_bar"
            with dpg.child_window(tag=bar, width=-1, height=self._bar_h,
                                  border=False, no_scrollbar=True):
                dpg.add_text(rec.label, tag=f"{card}_title")
            dpg.bind_item_theme(bar, self.card_title_theme)

            if rec.name:
                dpg.add_text(f"{spec.species_field or 'species'}: {rec.name}",
                             tag=f"{card}_species")

            inner = self._card_w - 24
            if section == "supplies":
                self._supply_fields(card, node_tag, rec, inner)
            elif section == "custom":
                self._equation_field(card, node_tag, rec, tall)
            else:
                self._option_fields(card, node_tag, rec, inner)

        dpg.bind_item_theme(card, self.card_theme)
        self._card_node[card] = node_tag
        self._card_section[card] = section
        self._card_items[card] = [it for it in
                                  (dpg.get_item_children(card, 1) or [])]

    def _supply_fields(self, card, node_tag, rec, inner):
        """Supply mode on top (it decides which fields make sense), then
        the numbers of that mode only."""
        for opt in rec.spec.options:
            dpg.add_combo(list(opt.choices), tag=f"{card}_o_{opt.key}",
                          default_value=rec.options.get(opt.key, opt.choices[0]),
                          width=-1, callback=self._on_option,
                          user_data=(node_tag, opt.key))

        names = self.blackboard.needed_params(node_tag)
        if not names:
            dpg.add_text("no supply parameters", color=COL_FAINT)
            return
        field_w = max(60, int(inner * 0.52))
        for pname in names:
            dpg.add_input_float(tag=f"{card}_p_{pname}", label=pname,
                                default_value=float(rec.params.get(pname, 0.0)),
                                width=field_w, step=0, format="%.4g",
                                callback=self._on_param,
                                user_data=(node_tag, pname))

    def _equation_field(self, card, node_tag, rec, tall):
        dpg.add_text("d[X]/dt +=", color=COL_NODE_INK_SOFT)
        dpg.add_input_text(tag=f"{card}_eq", width=-1,
                           height=max(60, self._custom_h - 110) if tall else 60,
                           multiline=True,
                           default_value=getattr(rec, "eq", "") or "",
                           callback=self._on_eq, user_data=node_tag)

    def _option_fields(self, card, node_tag, rec, inner):
        for opt in rec.spec.options:
            dpg.add_combo(list(opt.choices), tag=f"{card}_o_{opt.key}",
                          default_value=rec.options.get(opt.key, opt.choices[0]),
                          width=-1, callback=self._on_option,
                          user_data=(node_tag, opt.key))
        # Editable parameters of the card (stoichiometry of a binding).
        # Whole numbers, within the parameter's range.
        field_w = max(60, int(inner * 0.52))
        for pname in self._card_params(node_tag):
            lo, hi = rec.param_range(pname)
            dpg.add_input_int(tag=f"{card}_p_{pname}", label=pname,
                              default_value=int(round(rec.params.get(pname, lo))),
                              width=field_w, step=1,
                              min_value=int(lo), min_clamped=True,
                              max_value=int(hi), max_clamped=True,
                              callback=self._on_param,
                              user_data=(node_tag, pname))
        # Read-only list of the parameters the chosen mode uses
        names = self.blackboard.needed_params(node_tag)
        if names:
            dpg.add_text("uses: " + ", ".join(names), color=COL_NODE_INK_SOFT,
                         wrap=max(80, inner))

    # --- CALLBACKS -----------------------------------------------------
    # Never write the Block directly: the board setters keep the node
    # widgets in sync.
    def _on_param(self, sender, app_data, user_data):
        node_tag, pname = user_data
        self.blackboard.set_param(node_tag, pname, app_data)

    def _on_eq(self, sender, app_data, user_data):
        self.blackboard.set_eq(user_data, app_data)

    def _on_option(self, sender, app_data, user_data):
        node_tag, okey = user_data
        # set_option refreshes the sidebar, which marks this tab dirty
        self.blackboard.set_option(node_tag, okey, app_data)

    # ------------------------------------------------------------------
    # HOVER
    # ------------------------------------------------------------------
    def hover_target(self):
        """Hover hints are disabled on this tab: the hint panel follows the
        selected card instead (see select())."""
        from cGUI_EditorScreen import KEEP_HINT
        return KEEP_HINT

    def _card_under_mouse(self):
        """Card under the mouse. Its children are checked too: ImGui does
        not report a child window as hovered while the mouse is over one of
        its widgets."""
        for card, items in self._card_items.items():
            if not dpg.does_item_exist(card):
                continue
            if dpg.is_item_hovered(card):
                return card
            for item in items:
                if dpg.does_item_exist(item) and dpg.is_item_hovered(item):
                    return card
        return None
