import os

import dearpygui.dearpygui as dpg

from cGuiUtils import GuiUtils
from cGUI_footer import FooterBar
from cGUI_BlackboardTab import BlackboardTab, native_open_dialog
from cCompiler import read_circuit
from cGUI_EnvironmentTab import EnvironmentTab
from cGUI_AnimationTab import AnimationTab
from cGUI_ExportMenu import ExportMenu
from cRichText import RichTextBox

from cStyle import *

# Hint panel text when nothing is hovered or selected (Markdown)
IDLE_HINT = ("Hover over anything to see its hint here.\n\n"
             "**Add a block**: click it in *Blocks* (or press its letter), "
             "then click on the board. `Esc` or right click cancels.\n\n"
             "**Quick wiring**: drag a wire into empty space to add the block "
             "for its other end.\n\n"
             "**Delete**: select blocks or links and press `Supr` or "
             "`Backspace`.")


# Returned by a tab's `hover_target()` to leave the hint untouched (e.g.
# while a block is armed, or on tabs that use selection instead of hover).
# None means "nothing under the mouse": show the idle text.
KEEP_HINT = object()


# ======================================================================
# SCREEN: CIRCUIT EDITOR
# ======================================================================
class EditorScreen:
    """Editor of ONE circuit (one instance per circuit).

    Created by "New circuit" on the results screen and kept, so "Edit
    circuit" reopens the same one.

        +-----------------------------------------------+----------+
        | [Circuit] [Environment] [Animation]           |          |
        | title of the active tab                       | Prev/Next|
        +-----------------------------------------------+ hints    |
        | body of the active tab                        | diagnost.|
        |                                               | Save     |
        |                                               | ...      |
        +-----------------------------------------------+----------+
        | footer                                                   |
        +----------------------------------------------------------+

    The right column belongs to the EDITOR: one hint panel and one
    diagnostics panel for every tab. A tab only registers its items in
    `self.hoverable` and says, in `hover_target()`, which one is under the
    mouse. Buttons are per tab (see CONTROLS).

    Several editors can exist at once, so every tag derives from `prefix`.
    """

    SETTLE_FRAMES = 4
    # Frames to wait before measuring the board when saving
    CAPTURE_FRAMES = 3

    def __init__(self, app, uid):
        self.app = app
        self.uid = uid
        self.prefix = f"ed{uid}"
        self.tag = f"editor_{uid}"

        # Circuit name (asked on "Save & close") and last saved graph
        self.circuit_name = None
        self.saved_graph = None

        # --- BASE design values ---
        self.base_margin = 14
        self.base_gap = 10
        self.base_header_h = 24
        self.base_tab_h = 30
        self.base_ctrl_w = 170
        self.base_btn_h = 26

        self.margin = self.base_margin
        self.gap = self.base_gap
        self.header_h = self.base_header_h
        self.tab_h = self.base_tab_h
        self.ctrl_w = self.base_ctrl_w
        self.btn_h = self.base_btn_h

        self._layout_key = None
        self._settle_frames = 0
        self._capture = None

        # Last folders used by the file dialogs
        self._last_import_dir = None

        # SHARED map tag -> hint text (Markdown), filled by every tab
        self.hoverable = {}
        self._errors = []
        self._warnings = []

        self.footer = FooterBar(self.prefix)

        self.blackboard = BlackboardTab(self)
        self.environment = EnvironmentTab(self)
        self.animation = AnimationTab(self)
        self.tabs = [self.blackboard, self.environment, self.animation]
        self.active_tab = self.blackboard.KEY

        # Snapshot of the board taken when leaving the Circuit tab: node
        # geometry can only be measured while the nodes are visible.
        self.board_snapshot = None

        # --- Control column -------------------------------------------
        # (suffix, label, callback, tabs where it shows). None = all tabs.
        self.CONTROLS = [
            ("prev",   "Previous tab",   self.go_prev,          None),
            ("next",   "Next tab",       self.go_next,          None),
            ("save",   "Save & close",   self.save_and_close,   None),
            ("export", "Export...", self.export_circuit,
             (self.environment.KEY,)),
            # On the Circuit tab: one row "Import | Export" (see IO_ROW)
            ("import", "Import", self.import_circuit,
             (self.blackboard.KEY,)),
            ("clear",  "Clear board",    self.clear_board,
             (self.blackboard.KEY,)),
            ("cancel", "Cancel",         self.cancel_and_close, None),
        ]
        self.CONTROL_HINTS = {
            "prev":   "Back to the previous tab.",
            "next":   "Go to the next tab.",
            "save":   "**Save & close**: name the circuit and go back to the "
                      "results. Shortcut: `Ctrl+S`.",
            "export": "**Export** the circuit as:\n"
                      "- **Circuit JSON**: the board, to reopen here.\n"
                      "- **SBML**: the equations, for other simulators "
                      "(COPASI, Tellurium...). It also reopens here.\n\n"
                      "*Current parameter values* keeps every parameter as "
                      "it is now; untick it to export the blocks' defaults.",
            "import": "**Import** a circuit: a `.json`, or an SBML file "
                      "(exported by this program or by another tool such as "
                      "COPASI). It *replaces* the current board.",
            "clear":  "**Clear** every block and link (`Ctrl+Z` undoes it).",
            "cancel": "Close without saving.",
        }

        # The control that shares its row with Export on the Circuit tab,
        # like Previous / Next
        self.IO_ROW = "import"

        self.export_menu = ExportMenu(self.prefix, self._on_exported)

    def t(self, name):
        return f"{self.prefix}_{name}"

    def _tab(self, key):
        return next((tab for tab in self.tabs if tab.KEY == key), None)

    def is_active(self):
        return self.app.active_screen is self

    def busy(self):
        """Name dialog open or saving in progress: no shortcut may act."""
        dlg = self.t("name_dlg")
        return (self._capture is not None
                or (dpg.does_item_exist(dlg) and dpg.is_item_shown(dlg)))

    def _control_visible(self, tabs):
        return tabs is None or self.active_tab in tabs

    def _visible_controls(self):
        return [c for c in self.CONTROLS if self._control_visible(c[3])]

    # ------------------------------------------------------------------
    # CONSTRUCTION
    # ------------------------------------------------------------------
    def create(self):
        with dpg.child_window(tag=self.tag,
                              show=False,
                              parent="main_window",
                              width=-1,
                              height=-1,
                              no_scrollbar=True,
                              border=False):
            self.create_tabbar()
            self.create_header()
            for tab in self.tabs:
                tab.create()
            self.create_controls()
            self.footer.create()

        for tab in self.tabs:
            tab.create_post()
        self.create_name_dialog()
        self.export_menu.create()
        self.create_import_dialog()
        self.create_handlers()
        self.apply_theme()
        self.switch_tab(user_data=self.blackboard.KEY)

    def create_handlers(self):
        """Ctrl+S and the hint-panel hover, for the whole editor."""
        with dpg.handler_registry(tag=self.t("handlers")):
            dpg.add_key_press_handler(key=dpg.mvKey_S, callback=self._on_ctrl_s)
            # One hover handler for the editor; each tab decides what is
            # under the mouse in `hover_target()`.
            dpg.add_mouse_move_handler(callback=self._on_hover)

    def _on_ctrl_s(self, sender=None, app_data=None, user_data=None):
        if not self.is_active() or self.busy():
            return
        if not self.blackboard._ctrl_down():
            return
        self.save_and_close()

    def _on_hover(self, sender=None, app_data=None, user_data=None):
        if not self.is_active():
            return
        tab = self._tab(self.active_tab)
        target = tab.hover_target() if tab is not None else None
        if target is KEEP_HINT:
            return
        self.set_hint(sender=target)

    def destroy(self):
        """Delete everything this editor owns. Only from the main loop,
        never from a callback of one of its own items."""
        for tab in self.tabs:
            tab.destroy()
        self.export_menu.destroy()
        for tag in (self.t("handlers"), self.t("name_dlg"),
                    self.t("json_open_dlg"), self.tag):
            if dpg.does_item_exist(tag):
                dpg.delete_item(tag)

    def create_tabbar(self):
        """Own tab buttons (not an mvTabBar): the tab bodies are positioned
        absolutely inside self.tag."""
        with dpg.group(tag=self.t("tabbar"), horizontal=True):
            for tab in self.tabs:
                tag = self.t(f"tab_{tab.KEY}")
                dpg.add_button(tag=tag, label=tab.LABEL,
                               width=self._tab_width(tab.LABEL, 1.0),
                               height=self.base_tab_h,
                               callback=self.switch_tab, user_data=tab.KEY)
                self.hoverable[tag] = f"**{tab.LABEL}** tab."

    @staticmethod
    def _tab_width(label, scale):
        return int(max(70, (30 + 8.2 * len(label)) * scale))

    def create_header(self):
        with dpg.group(tag=self.t("header")):
            dpg.add_text(self.tabs[0].TITLE, tag=self.t("title"),
                         color=COL_TEXT)

    # --- CONTROL COLUMN -----------------------------------------------
    def create_controls(self):
        """Right column, shared by every tab.

        Optional buttons are all created once and only shown/hidden:
        rebuilding the group from a button callback would delete the very
        button being clicked. Each button has a spacer before it that is
        shown and hidden with it.
        """
        with dpg.group(tag=self.t("controls")):
            # Navigation: one or two buttons depending on the tab (_sync_nav)
            with dpg.group(tag=self.t("navrow"), horizontal=True):
                dpg.add_button(tag=self.t("btn_prev"), label="Previous tab",
                               width=self.base_ctrl_w, height=self.base_btn_h,
                               callback=self.go_prev, show=False)
                dpg.add_spacer(tag=self.t("gap_nav"), width=self.base_gap,
                               show=False)
                dpg.add_button(tag=self.t("btn_next"), label="Next tab",
                               width=self.base_ctrl_w, height=self.base_btn_h,
                               callback=self.go_next)
            dpg.add_spacer(tag=self.t("gap_hint"), height=self.base_gap)

            # Hint panel (scrolls if a hint is long)
            with dpg.child_window(tag=self.t("hintpanel"), border=True,
                                  width=self.base_ctrl_w, height=150,
                                  autosize_x=False, no_scrollbar=False):
                dpg.add_group(tag=self.t("hint_body"))

            dpg.add_spacer(tag=self.t("gap_errors"), height=self.base_gap)

            # Diagnostics: kept apart from the hints because an error must
            # stay visible while the user fixes the graph.
            with dpg.child_window(tag=self.t("errors"), border=True,
                                  width=self.base_ctrl_w, height=120,
                                  autosize_x=False, no_scrollbar=False):
                dpg.add_text("Diagnostics", tag=self.t("errors_title"),
                             color=COL_ACCENT)
                dpg.add_separator()
                dpg.add_group(tag=self.t("errors_body"))
                dpg.add_group(tag=self.t("warn_body"))

            for suffix, label, callback, tabs in self.CONTROLS:
                if suffix in ("next", "prev"):
                    continue
                dpg.add_spacer(tag=self.t(f"gap_{suffix}"), height=self.base_gap)
                if suffix == self.IO_ROW:
                    # Two halves, like Previous / Next
                    with dpg.group(tag=self.t(f"row_{suffix}"), horizontal=True):
                        dpg.add_button(tag=self.t(f"btn_{suffix}"), label=label,
                                       width=self.base_ctrl_w // 2,
                                       height=self.base_btn_h, callback=callback)
                        dpg.add_spacer(tag=self.t("gap_io"), width=self.base_gap)
                        dpg.add_button(tag=self.t("btn_io_export"), label="Export",
                                       width=self.base_ctrl_w // 2,
                                       height=self.base_btn_h,
                                       callback=self.export_circuit)
                    continue
                dpg.add_button(tag=self.t(f"btn_{suffix}"), label=label,
                               width=self.base_ctrl_w, height=self.base_btn_h,
                               callback=callback)

        for suffix, _label, _cb, _tabs in self.CONTROLS:
            self.hoverable[self.t(f"btn_{suffix}")] = self.CONTROL_HINTS[suffix]
        self.hoverable[self.t("btn_io_export")] = self.CONTROL_HINTS["export"]

        wrap = self.base_ctrl_w - 24
        self.hint_box = RichTextBox(self.t("hint_body"), wrap)
        self.errors_box = RichTextBox(self.t("errors_body"), wrap,
                                      color=COL_ERROR)
        self.warn_box = RichTextBox(self.t("warn_body"), wrap, color=COL_WARN)
        self.set_hint(user_data="")
        self._paint_diagnostics()

    def _sync_nav(self):
        """Previous / Next depending on the tab; both share the row width."""
        keys = [tab.KEY for tab in self.tabs]
        i = keys.index(self.active_tab) if self.active_tab in keys else 0
        has_prev, has_next = i > 0, i < len(keys) - 1
        w = getattr(self, "ctrl_w", self.base_ctrl_w)
        gap = getattr(self, "gap", self.base_gap)
        half = int((w - gap) / 2)
        both = has_prev and has_next
        dpg.configure_item(self.t("btn_prev"), show=has_prev,
                           width=half if both else w,
                           label="Previous" if both else "Previous tab")
        dpg.configure_item(self.t("btn_next"), show=has_next,
                           width=w - gap - half if both else w,
                           label="Next" if both else "Next tab")
        dpg.configure_item(self.t("gap_nav"), show=both, width=gap)

    def _sync_controls(self):
        """Show only the buttons of the active tab."""
        self._sync_nav()
        for suffix, _label, _cb, tabs in self.CONTROLS:
            if suffix in ("next", "prev"):
                continue
            show = self._control_visible(tabs)
            for tag in (self.t(f"btn_{suffix}"), self.t(f"gap_{suffix}"),
                        self.t(f"row_{suffix}")):
                if dpg.does_item_exist(tag):
                    dpg.configure_item(tag, show=show)

    # --- HINT PANEL ---------------------------------------------------
    def set_hint(self, sender=None, user_data=None):
        """Write the hint panel (Markdown).

        - `user_data`: explicit text (has priority). "" shows the idle text.
        - `sender`: tag of an item registered in `self.hoverable`.
        """
        box = getattr(self, "hint_box", None)
        if box is None:
            return
        text = user_data if user_data is not None else self.hoverable.get(sender, "")
        if text:
            box.set(text, color=COL_DIM)
        else:
            box.set(IDLE_HINT, color=COL_IDLE)

    # --- DIAGNOSTICS --------------------------------------------------
    def set_errors(self, messages=None):
        """Errors (red). Empty or None -> no errors. Warnings (yellow) are
        rebuilt by `refresh_diagnostics` on every change of the graph."""
        self._errors = list(messages or [])
        self._paint_diagnostics()

    def set_warnings(self, messages=None):
        self._warnings = list(messages or [])
        self._paint_diagnostics()

    def refresh_diagnostics(self):
        """Warnings are always live. Errors are re-validated only if some
        are already shown, so they disappear once fixed but do not pop up
        while the circuit is still being built."""
        bb = getattr(self, "blackboard", None)
        if bb is None:
            return
        if self._errors:
            self._errors = bb.validate_graph() if bb.nodes else []
        self._warnings = bb.validate_warnings() if bb.nodes else []
        self._paint_diagnostics()

    @staticmethod
    def _as_list(messages):
        return "\n".join(f"- {m}" for m in messages)

    def _paint_diagnostics(self):
        if not hasattr(self, "errors_box") or not dpg.does_item_exist(self.t("errors_title")):
            return
        errors, warnings = self._errors, self._warnings
        if errors:
            self.errors_box.set(self._as_list(errors), color=COL_ERROR)
        elif warnings:
            self.errors_box.set("")
        else:
            self.errors_box.set("No errors.", color=COL_DIM)
        self.warn_box.set(self._as_list(warnings), color=COL_WARN)
        title = "Diagnostics"
        if errors or warnings:
            parts = []
            if errors:
                parts.append(f"{len(errors)} error{'s' if len(errors) > 1 else ''}")
            if warnings:
                parts.append(f"{len(warnings)} warning{'s' if len(warnings) > 1 else ''}")
            title += "  (" + ", ".join(parts) + ")"
        dpg.set_value(self.t("errors_title"), title)

    def create_name_dialog(self):
        """Modal dialog that asks for the circuit name when saving."""
        with dpg.window(tag=self.t("name_dlg"), label="Save circuit",
                        modal=True, show=False, no_resize=True,
                        no_collapse=True, no_saved_settings=True,
                        width=300, height=130):
            dpg.add_text("Circuit name:", color=COL_ACCENT)
            dpg.add_input_text(tag=self.t("name_input"), width=-1,
                               hint="e.g. Toggle switch", on_enter=True,
                               callback=self._on_name_confirmed)
            dpg.add_text("", tag=self.t("name_error"), color=COL_ERROR,
                         show=False)
            with dpg.group(horizontal=True):
                dpg.add_button(label="Save", width=90,
                               callback=self._on_name_confirmed)
                dpg.add_button(label="Cancel", width=90,
                               callback=self._on_name_cancelled)

    # ------------------------------------------------------------------
    # STYLE
    # ------------------------------------------------------------------
    def apply_theme(self):
        # Dark Chrome style: the ACTIVE tab is the dark one
        with dpg.theme() as self.tab_active_theme:
            with dpg.theme_component(dpg.mvButton):
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_TAB_ACTIVE_BG)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_TAB_ACTIVE_BG)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_TAB_ACTIVE_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Text, COL_TAB_ACTIVE_TEXT)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 9)
                dpg.add_theme_style(dpg.mvStyleVar_FrameBorderSize, 0)

        with dpg.theme() as self.tab_idle_theme:
            with dpg.theme_component(dpg.mvButton):
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_TAB_IDLE_BG)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_TAB_IDLE_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_TAB_IDLE_PRESS)
                dpg.add_theme_color(dpg.mvThemeCol_Text, COL_TAB_IDLE_TEXT)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 9)
                dpg.add_theme_style(dpg.mvStyleVar_FrameBorderSize, 0)

        with dpg.theme() as tabbar_theme:
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, 4, 0)
        dpg.bind_item_theme(self.t("tabbar"), tabbar_theme)

        # --- Control column ---
        with dpg.theme() as panel_theme:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, COL_PANEL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_PANEL_BORDER)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 8)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 10, 8)
        for tag in (self.t("hintpanel"), self.t("errors")):
            dpg.bind_item_theme(tag, panel_theme)

        with dpg.theme() as self.button_theme:
            with dpg.theme_component(dpg.mvButton):
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_BTN)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_PANEL_BORDER)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4)
                dpg.add_theme_style(dpg.mvStyleVar_FrameBorderSize, 1)
                dpg.add_theme_style(dpg.mvStyleVar_FramePadding, 8, 3)
        for suffix, _label, _cb, _tabs in self.CONTROLS:
            dpg.bind_item_theme(self.t(f"btn_{suffix}"), self.button_theme)
        dpg.bind_item_theme(self.t("btn_io_export"), self.button_theme)

        # Zero spacing in the control column: only the explicit spacers count
        with dpg.theme() as tight_theme:
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, 0, 0)
        dpg.bind_item_theme(self.t("controls"), tight_theme)

        with dpg.theme() as dialog_theme:
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_WindowBg, COL_PANEL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_TitleBgActive, COL_BAR_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_PANEL_BORDER)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBg, COL_BAR_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_BTN)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_BTN_ACTIVE)
                dpg.add_theme_style(dpg.mvStyleVar_WindowRounding, 8)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4)
        dpg.bind_item_theme(self.t("name_dlg"), dialog_theme)

        for tab in self.tabs:
            if hasattr(tab, "apply_theme"):
                tab.apply_theme()

    def apply_fonts(self):
        self.invalidate_layout()

    # ------------------------------------------------------------------
    # TABS
    # ------------------------------------------------------------------
    def capture_board(self):
        """Snapshot of the circuit as it looks NOW on the board.

        Only possible with the Circuit tab visible (DPG does not know the
        size of a node it has not drawn), so it is taken when LEAVING it.
        """
        bb = self.blackboard
        try:
            graph = bb.export_graph()
            graph["layout"] = bb.export_layout()
        except Exception:
            return
        self.board_snapshot = graph

    def switch_tab(self, sender=None, app_data=None, user_data=None):
        """Change the visible tab (only toggles `show`)."""
        target = self._tab(user_data)
        if target is None:
            return

        # Leaving the board: take the snapshot BEFORE hiding it
        if self.active_tab == self.blackboard.KEY and target is not self.blackboard:
            self.capture_board()

        self.active_tab = target.KEY
        if target is not self.blackboard:
            self.blackboard.disarm()

        for tab in self.tabs:
            for tag in tab.items:
                if dpg.does_item_exist(tag):
                    dpg.configure_item(tag, show=(tab is target))
            btn = self.t(f"tab_{tab.KEY}")
            if dpg.does_item_exist(btn) and hasattr(self, "tab_active_theme"):
                dpg.bind_item_theme(btn, self.tab_active_theme
                                    if tab is target else self.tab_idle_theme)

        self._sync_controls()
        if dpg.does_item_exist(self.t("title")):
            dpg.set_value(self.t("title"), target.TITLE)
        self.set_hint(user_data="")
        if hasattr(target, "on_show"):
            target.on_show()
        self.invalidate_layout()

    def go_next(self):
        keys = [tab.KEY for tab in self.tabs]
        i = keys.index(self.active_tab) if self.active_tab in keys else 0
        if i < len(keys) - 1:
            self.switch_tab(user_data=keys[i + 1])

    def go_prev(self):
        keys = [tab.KEY for tab in self.tabs]
        i = keys.index(self.active_tab) if self.active_tab in keys else 0
        if i > 0:
            self.switch_tab(user_data=keys[i - 1])

    def clear_board(self):
        self.blackboard.clear_board()

    # ------------------------------------------------------------------
    # LAYOUT
    # ------------------------------------------------------------------
    def invalidate_layout(self):
        self._layout_key = None
        self._settle_frames = self.SETTLE_FRAMES

    def update_layout(self, scale=1.0):
        for tab in self.tabs:
            tab.pre_frame()

        if self._capture is not None:
            self._step_capture()

        if not dpg.does_item_exist(self.tag):
            return

        parent_w, parent_h = GuiUtils.get_size(self.tag)
        if parent_w <= 0 or parent_h <= 0:
            return

        key = (scale, int(parent_w), int(parent_h), self.active_tab,
               tuple(tab.layout_key() for tab in self.tabs))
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
        self.header_h = int(max(20, self.base_header_h * scale))
        self.tab_h = int(max(24, self.base_tab_h * scale))
        self.ctrl_w = int(GuiUtils.clamp(self.base_ctrl_w * scale, 130,
                                         parent_w * 0.26))
        self.btn_h = int(max(30, self.base_btn_h * scale))

        self.footer.apply_metrics(scale)

        # Vertical order: tab bar -> title -> body
        self._tab_top = self.margin
        self._title_top = self._tab_top + self.tab_h + int(self.gap * 0.6)
        body_top = self._title_top + self.header_h + int(self.gap * 0.6)
        body_bottom = parent_h - self.footer.height - self.gap
        body_h = max(120, body_bottom - body_top)

        self._body_top = body_top
        self._ctrl_x = parent_w - self.margin - self.ctrl_w

        # --- Control column ---
        # The two panels get what the VISIBLE buttons leave (the number of
        # buttons changes with the tab). Previous/Next share one row.
        n_btn = len([c for c in self._visible_controls()
                     if c[0] not in ("next", "prev")]) + 1
        n_gap = n_btn + 1
        panels_h = max(140, body_h - n_btn * self.btn_h - n_gap * self.gap)
        errors_h = int(GuiUtils.clamp(panels_h * 0.34, 80, 200))
        hint_h = max(70, panels_h - errors_h)

        for suffix, _label, _cb, _tabs in self.CONTROLS:
            dpg.configure_item(self.t(f"btn_{suffix}"),
                               width=self.ctrl_w, height=self.btn_h)
            tag = self.t(f"gap_{suffix}")
            if dpg.does_item_exist(tag):
                dpg.configure_item(tag, height=self.gap)
        for tag in (self.t("gap_hint"), self.t("gap_errors")):
            dpg.configure_item(tag, height=self.gap)
        # Import | Export share their row (same split as Previous / Next)
        half = int((self.ctrl_w - self.gap) / 2)
        dpg.configure_item(self.t(f"btn_{self.IO_ROW}"), width=half)
        dpg.configure_item(self.t("gap_io"), width=self.gap)
        dpg.configure_item(self.t("btn_io_export"), width=self.ctrl_w - self.gap - half,
                           height=self.btn_h)

        dpg.configure_item(self.t("hintpanel"), width=self.ctrl_w, height=hint_h)
        dpg.configure_item(self.t("errors"), width=self.ctrl_w, height=errors_h)
        # Text width: panel minus padding and scrollbar
        wrap = self.ctrl_w - int(32 * scale)
        for box in (self.hint_box, self.errors_box, self.warn_box):
            box.set_width(wrap)
        self._sync_nav()

        # --- Body: everything but the control column ---
        body_w = max(200, parent_w - 2 * self.margin - self.ctrl_w - self.gap)
        self._body_w = body_w

        for tab in self.tabs:
            btn = self.t(f"tab_{tab.KEY}")
            if dpg.does_item_exist(btn):
                dpg.configure_item(btn, width=self._tab_width(tab.LABEL, scale),
                                   height=self.tab_h)
            # Hidden tabs are measured too, so they are ready when shown
            tab.apply_metrics(scale, self.margin, body_top, body_w, body_h,
                              self.gap)

    def _reposition(self, parent_w, parent_h):
        GuiUtils.set_pos(self.t("tabbar"), self.margin, self._tab_top)
        GuiUtils.set_pos(self.t("header"), self.margin, self._title_top)
        GuiUtils.set_pos(self.t("controls"), self._ctrl_x, self._body_top)
        for tab in self.tabs:
            tab.reposition(parent_w, parent_h)
        self.footer.reposition(parent_w, parent_h)

    # ------------------------------------------------------------------
    # LIFECYCLE
    # ------------------------------------------------------------------
    def initialize(self, params=None):
        """- {"new": True}  -> empty board.
        - {"graph": g}      -> rebuild the saved circuit `g` (always from the
                               saved graph, so a cancelled edit leaves no
                               half-made changes and the slider values set
                               on the results screen are kept).
        """
        params = params or {}
        if params.get("new"):
            self.blackboard.reset_board()
            self.board_snapshot = None
            self.switch_tab(user_data=self.blackboard.KEY)
        elif params.get("graph") is not None:
            self.blackboard.load_graph(params["graph"])
            self.board_snapshot = None
            self.switch_tab(user_data=self.blackboard.KEY)
        for tab in self.tabs:
            tab.on_open()
        self.invalidate_layout()

    def close(self):
        self.blackboard.disarm()
        self.export_menu.close()
        for tag in (self.t("name_dlg"), self.t("json_open_dlg")):
            if dpg.does_item_exist(tag):
                dpg.configure_item(tag, show=False)

    # ------------------------------------------------------------------
    # EXPORT AND IMPORT (Circuit JSON or SBML)
    # ------------------------------------------------------------------
    def export_circuit(self, sender=None, app_data=None, user_data=None):
        """"Export" buttons: validate, then the shared "Export as" menu
        (format + current parameter values or defaults)."""
        errors = self.blackboard.validate_graph()
        self.set_errors(errors)
        if errors:
            self.set_hint(user_data="Fix the **diagnostics** before exporting.")
            return
        self.export_menu.open(self._graph_for_export,
                              name=self.circuit_name or f"circuit_{self.uid}")

    def _graph_for_export(self):
        """The board as it is now, with its geometry (positions, collapse),
        so importing restores it. No pixel measurements: the export button
        may live on another tab, where they would be wrong."""
        bb = self.blackboard
        graph = bb.export_graph()
        graph["layout"] = bb.export_layout(measured=False)
        return graph

    def _on_exported(self, ok, message):
        if ok:
            self.set_hint(user_data=message)
        else:
            self.set_errors([message])

    # What "Import..." accepts (the reader detects the format by content)
    IMPORT_TYPES = (("Circuit JSON or SBML", "*.json *.xml *.sbml"),
                    ("Circuit JSON", "*.json"), ("SBML model", "*.xml *.sbml"),
                    ("All files", "*.*"))

    def create_import_dialog(self):
        """Fallback file dialog for "Import..."."""
        with dpg.file_dialog(tag=self.t("json_open_dlg"),
                             label="Import circuit",
                             directory_selector=False,
                             show=False, modal=True,
                             width=560, height=380,
                             callback=self._on_import_path,
                             cancel_callback=lambda *a: None):
            dpg.add_file_extension("Circuit or SBML (*.json *.xml *.sbml){.json,.xml,.sbml}",
                                   color=COL_ACCENT)
            dpg.add_file_extension(".json", color=COL_ACCENT)
            dpg.add_file_extension(".xml", color=COL_ACCENT)
            dpg.add_file_extension(".*")

    def import_circuit(self, sender=None, app_data=None, user_data=None):
        """"Import..." button: ask for a .json or SBML file and load it.
        The format is detected from the file content."""
        path = native_open_dialog(title="Import circuit (JSON or SBML)",
                                  initial_dir=self._last_import_dir
                                  or self.export_menu._last_dir,
                                  filetypes=self.IMPORT_TYPES)
        if path is not None:
            if path:
                self._load_file(path)
            return

        if dpg.does_item_exist(self.t("json_open_dlg")):
            dpg.configure_item(self.t("json_open_dlg"), show=True)
        else:
            self.set_errors(["No file dialog available in this environment."])

    def _on_import_path(self, sender=None, app_data=None, user_data=None):
        """Result of the DPG fallback dialog."""
        path = (app_data or {}).get("file_path_name")
        if path:
            self._load_file(path)

    def _load_file(self, path):
        """Read a .json or SBML circuit and put it on the board. On error
        the board is left untouched and the message goes to the diagnostics."""
        try:
            graph = read_circuit(path)
        except (OSError, ValueError) as exc:
            self.set_errors([f"Could not import {os.path.basename(path)}: {exc}"])
            self.set_hint(user_data="The file is not a circuit this version "
                                    "can read. The board is unchanged.")
            return

        self.blackboard.load_graph(graph)      # resets the board itself
        # What a general SBML import left out goes to the diagnostics
        self.blackboard.import_warnings = list(graph.get("import_warnings") or [])

        # Importing starts a new editing session (no undo to the old board)
        self.blackboard.clear_history()
        self.board_snapshot = None

        # The circuit takes the file name if it has none
        name = graph.get("name")
        if not name:
            name = os.path.splitext(os.path.basename(path))[0]
        self.circuit_name = name

        self._last_import_dir = os.path.dirname(path)

        self.switch_tab(user_data=self.blackboard.KEY)
        for tab in self.tabs:
            tab.on_open()
        self.invalidate_layout()

        self.set_errors(self.blackboard.validate_graph())
        self.refresh_diagnostics()
        n = len(graph.get("nodes", []))
        skipped = len(self.blackboard.import_warnings)
        note = (f" {skipped} warning{'s' if skipped != 1 else ''} about what "
                f"could not be imported: see the **diagnostics**." if skipped else "")
        self.set_hint(user_data=f"Imported `{os.path.basename(path)}`: "
                                f"{n} block{'s' if n != 1 else ''}.{note}")

    # ------------------------------------------------------------------
    # SAVE / CANCEL
    # ------------------------------------------------------------------
    def save_and_close(self):
        """Validate and, if all is well, ask for the circuit name."""
        if self._capture is not None:
            return
        errors = self.blackboard.validate_graph()
        self.set_errors(errors)
        if errors:
            # Errors are fixed on the board: go there
            self.switch_tab(user_data=self.blackboard.KEY)
            return

        # The name is only asked the first time
        if self.circuit_name:
            self._save(self.circuit_name)
            return

        default = f"Circuit {self.uid}"
        dpg.set_value(self.t("name_input"), default)
        dpg.configure_item(self.t("name_error"), show=False)
        vp_w, vp_h = GuiUtils.get_viewport_size()
        dpg.configure_item(self.t("name_dlg"), show=True,
                           pos=[max(0, (vp_w - 300) // 2),
                                max(0, (vp_h - 130) // 2)])
        dpg.focus_item(self.t("name_input"))

    def _on_name_confirmed(self, sender=None, app_data=None, user_data=None):
        name = (dpg.get_value(self.t("name_input")) or "").strip()
        if not name:
            dpg.set_value(self.t("name_error"), "The circuit needs a name.")
            dpg.configure_item(self.t("name_error"), show=True)
            return
        dpg.configure_item(self.t("name_dlg"), show=False)
        self._save(name)

    def _save(self, name):
        """Saving measures the board, and DPG only knows the size of nodes
        it has just drawn: go back to the board, wait a few frames
        (`_step_capture`, from the main loop) and measure then."""
        self.circuit_name = name
        self.blackboard.disarm()
        self.switch_tab(user_data=self.blackboard.KEY)
        self._capture = {"name": name, "frames": self.CAPTURE_FRAMES}

    def _on_name_cancelled(self, sender=None, app_data=None, user_data=None):
        dpg.configure_item(self.t("name_dlg"), show=False)

    def _step_capture(self):
        cap = self._capture
        cap["frames"] -= 1
        if cap["frames"] > 0:
            return
        self._capture = None

        bb = self.blackboard
        graph = bb.export_graph()
        graph["name"] = cap["name"]
        # Geometry as seen, used to rebuild the board and by the previews
        graph["layout"] = bb.export_layout()

        # Saving ends the editing session: no more undo/redo
        bb.clear_history()
        self.saved_graph = graph
        self.board_snapshot = graph
        self.app.close_editor(self, graph)

    def cancel_and_close(self):
        if self._capture is not None:
            return
        self.blackboard.clear_history()
        self.app.close_editor(self, None)
