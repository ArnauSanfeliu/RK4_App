import dearpygui.dearpygui as dpg

from cGuiUtils import GuiUtils
from cGUI_EditorScreen import EditorScreen
from cGUI_result import ResultScreen
from cGUI_menu import MenuScreen

from cStyle import *
from cStyle import FontBank

# ======================================================================
# APPLICATION
# ======================================================================
class App():

    # Reference design size: every base value is meant for this resolution
    # and scaled proportionally from it.
    DESIGN_W = 900
    DESIGN_H = 600
    MIN_SCALE = 0.75
    MAX_SCALE = 2.0

    # Text scales within a much narrower range than the layout, so small
    # windows get a compact layout but still readable text.
    FONT_MIN_SCALE = 0.95
    FONT_MAX_SCALE = 1.40

    def __init__(self, font_id_repo, base_font_scale=0.5):
        self.font_repo = font_id_repo

        self.base_font_scale = base_font_scale
        self.scale = 1.0
        self._applied_font_scale = None
        # Theme fonts at every pixel size (sharp text); see cStyle
        self.fonts = FontBank()
        self._applied_font = None

        self.menu = MenuScreen(self)
        self.result = ResultScreen(self)

        # Fixed screens of the linear flow (next_page / prev_page)
        self.screens = [self.menu,
                        self.result,
                        ]

        # One EditorScreen per circuit, created on demand from the results
        # screen ("New circuit") and kept so it can be reopened.
        self.editors = []
        self._editor_seq = 0
        self._editors_to_destroy = []

        self.active_screen = None
        # Screen to return to when an editor closes
        self._editor_caller = None

    def all_screens(self):
        return self.screens + self.editors

    def apply_global_theme(self):
        """Base theme of the app; item themes take priority. Colours left
        as None in cStyle keep ImGui's default."""
        base = [
            (dpg.mvThemeCol_Text, COL_APP_TEXT),
            (dpg.mvThemeCol_WindowBg, COL_APP_BG),
            (dpg.mvThemeCol_ChildBg, (0, 0, 0, 0) if COL_APP_BG else None),
            (dpg.mvThemeCol_PopupBg, COL_APP_POPUP_BG),
            (dpg.mvThemeCol_Border, COL_APP_BORDER),
            (dpg.mvThemeCol_FrameBg, COL_APP_FRAME),
            (dpg.mvThemeCol_FrameBgHovered, COL_APP_FRAME_HOVER),
            (dpg.mvThemeCol_FrameBgActive, COL_APP_FRAME_ACTIVE),
            (dpg.mvThemeCol_TitleBg, COL_APP_TITLE_BG),
            (dpg.mvThemeCol_TitleBgActive, COL_APP_TITLE_BG_ACTIVE),
            (dpg.mvThemeCol_ScrollbarBg, COL_APP_SCROLL_BG),
            (dpg.mvThemeCol_ScrollbarGrab, COL_APP_SCROLL_GRAB),
            (dpg.mvThemeCol_Button, COL_APP_FRAME and COL_BTN),
            (dpg.mvThemeCol_ButtonHovered, COL_APP_FRAME and COL_BTN_HOVER),
            (dpg.mvThemeCol_ButtonActive, COL_APP_FRAME and COL_BTN_ACTIVE),
            (dpg.mvThemeCol_Header, COL_APP_FRAME and COL_BTN_HOVER),
            (dpg.mvThemeCol_HeaderHovered, COL_APP_FRAME and COL_BTN_HOVER),
            (dpg.mvThemeCol_HeaderActive, COL_APP_FRAME and COL_BTN_ACTIVE),
            (dpg.mvThemeCol_CheckMark, COL_APP_FRAME and COL_ACCENT),
            (dpg.mvThemeCol_TextSelectedBg, COL_APP_FRAME and COL_BTN_ACTIVE),
        ]
        with dpg.theme() as self.global_theme:
            with dpg.theme_component(dpg.mvAll):
                for target, colour in base:
                    if colour is not None:
                        dpg.add_theme_color(target, colour)
        dpg.bind_theme(self.global_theme)

    def build_ui(self):
        # Before setup_dearpygui(): fonts must be in the registry by then
        self.fonts.load(self.FONT_MIN_SCALE, self.FONT_MAX_SCALE)
        self.apply_global_theme()

        with dpg.window(
            tag="main_window",
            no_title_bar=True,
            no_move=True,
            no_resize=True,
            no_close=True,
            no_collapse=True,
            no_background=False,
            no_scrollbar=True,
            width=-1,
            height=-1
        ):
            for screen in self.screens:
                screen.create()

        self.select_screen(self.menu)

    # ------------------------------------------------------------------
    # MAIN LOOP
    # ------------------------------------------------------------------
    def update(self):
        """Called once per frame from the main loop in main.py."""
        self._flush_destroyed_editors()
        self.update_scale()

        if self.active_screen and hasattr(self.active_screen, "update_layout"):
            self.active_screen.update_layout(self.scale)

    def update_scale(self):
        """Recompute the scale factor from the current viewport size."""
        vp_w, vp_h = GuiUtils.get_viewport_size()
        if vp_w <= 0 or vp_h <= 0:
            return

        self.scale = GuiUtils.compute_scale(vp_w, vp_h,
                                            self.DESIGN_W, self.DESIGN_H,
                                            self.MIN_SCALE, self.MAX_SCALE)

        font_factor = GuiUtils.clamp(self.scale, self.FONT_MIN_SCALE, self.FONT_MAX_SCALE)

        if self.fonts.ok:
            # Sharp path: bind the font of the exact pixel size, never scale
            font = self.fonts.body_font(font_factor)
            if font == self._applied_font:
                return
            dpg.bind_font(font)
            if self._applied_font_scale != 1.0:
                dpg.set_global_font_scale(1.0)
                self._applied_font_scale = 1.0
            self._applied_font = font
            self._font_factor = font_factor
            for screen in self.all_screens():
                if hasattr(screen, "apply_fonts"):
                    screen.apply_fonts()
        else:
            # Old path (no theme font): one font scaled globally
            font_scale = round(self.base_font_scale * font_factor, 3)
            if font_scale == self._applied_font_scale:
                return
            dpg.set_global_font_scale(font_scale)
            self._applied_font_scale = font_scale

        # A new font size changes every measurement: relayout everything.
        GuiUtils.reset_pos_cache()
        for screen in self.all_screens():
            if hasattr(screen, "invalidate_layout"):
                screen.invalidate_layout()

    def title_font(self):
        """Font of the menu title: the theme's, at the current size, or the
        one from cResources."""
        if self.fonts.ok:
            return self.fonts.title_font(getattr(self, "_font_factor", 1.0))
        return (self.font_repo or {}).get('title_font')

    def apply_fonts(self):
        """Bind fonts on every screen. Call AFTER setup_dearpygui()/show_viewport()."""
        for screen in self.all_screens():
            if hasattr(screen, "apply_fonts"):
                screen.apply_fonts()

    # ------------------------------------------------------------------
    # NAVIGATION
    # ------------------------------------------------------------------
    def select_screen(self, screen, params=None):
        prev = self.active_screen
        if prev is not None and prev is not screen and hasattr(prev, "close"):
            prev.close()

        for s in self.all_screens():
            if dpg.does_item_exist(s.tag):
                dpg.configure_item(s.tag, show=False)

        if dpg.does_item_exist(screen.tag):
            dpg.configure_item(screen.tag, show=True)

        screen.initialize(params)
        self.active_screen = screen

        # The new screen recomputes its layout on the next frame
        if hasattr(screen, "invalidate_layout"):
            screen.invalidate_layout()

    def next_page(self, screen, params=None):
        index = self.screens.index(screen)
        next_screen = self.screens[index + 1]
        self.select_screen(next_screen, params)

    def prev_page(self, screen, params=None):
        index = self.screens.index(screen)
        prev_screen = self.screens[index - 1]
        self.select_screen(prev_screen, params)

    def home_page(self):
        self.select_screen(self.menu)

    # ------------------------------------------------------------------
    # CIRCUIT EDITORS
    # ------------------------------------------------------------------
    # Editors are screens, not modal windows, because the whole layout is
    # measured against `main_window`.
    def spawn_editor(self):
        """Create a hidden EditorScreen (e.g. to duplicate a circuit)."""
        self._editor_seq += 1
        editor = EditorScreen(self, self._editor_seq)
        editor.create()
        editor.apply_fonts()
        self.editors.append(editor)
        return editor

    def new_editor(self, caller=None):
        """Create an EditorScreen for a new circuit and open it."""
        editor = self.spawn_editor()
        self._editor_caller = caller or self.result
        self.select_screen(editor, {"new": True})
        return editor

    def open_editor(self, editor, caller=None):
        """Reopen an existing editor with its saved circuit."""
        if editor not in self.editors:
            return
        self._editor_caller = caller or self.result
        self.select_screen(editor, {"graph": editor.saved_graph})

    def close_editor(self, editor, graph=None):
        """Return to whoever opened the editor.

        - With `graph`: saved; the results screen gets {"editor", "graph"}.
        - Without: cancelled. An editor that was never saved is discarded.
        """
        target = self._editor_caller or self.result
        self._editor_caller = None

        params = None
        if graph is not None:
            params = {"editor": editor, "graph": graph}
        elif editor.saved_graph is None:
            self.discard_editor(editor)

        self.select_screen(target, params)

    def discard_editor(self, editor):
        """Remove the editor. The items are deleted on the next frame:
        deleting them from one of its own button callbacks can crash DPG."""
        if editor in self.editors:
            self.editors.remove(editor)
        if dpg.does_item_exist(editor.tag):
            dpg.configure_item(editor.tag, show=False)
        self._editors_to_destroy.append(editor)

    def _flush_destroyed_editors(self):
        while self._editors_to_destroy:
            self._editors_to_destroy.pop().destroy()

    def close_app(self):
        pass

    def com_default(self):
        pass