import webbrowser

import dearpygui.dearpygui as dpg

from cGuiUtils import GuiUtils
from cGUI_footer import FooterBar, COFFEE_URL
from cResources import resource_dir


from cStyle import *

# ======================================================================
# SCREEN: MENU
# ======================================================================
class MenuScreen:

    tag = "menu"
    SETTLE_FRAMES = 4

    def __init__(self, app):
        self.app = app

        # --- BASE design values (scale 1.0 = 900x600 window) ---
        self.base_logo_size = 95
        self.base_logo_gap = 18
        self.base_logo_font = 18

        self.base_buttons_w = 300
        self.base_buttons_h = 42
        self.base_buttons_gap = 12

        # Header top margin, as a fraction of the window height
        self.header_top_ratio = 0.075
        # Maximum button width, as a fraction of the window width
        self.buttons_max_ratio = 0.55

        # --- COMPUTED values ---
        self.logo_size = self.base_logo_size
        self.buttons_w = self.base_buttons_w
        self.buttons_h = self.base_buttons_h
        self.header_top = 45

        self._layout_key = None
        self._settle_frames = 0

        self.footer = FooterBar("menu")

        # --- Declarative content: (tag, label, callback) ---
        self.menu_items = [
            ("btn_enter_rk4", "Enter RK4 solver", self.go_blackboard),
            ("btn_coffee", "Buy us a coffee!", self.buy_coffee),
        ]

        self._button_spacers = []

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

            self.create_header()
            self.create_buttons()
            self.footer.create()

        self.apply_theme()

    def create_header(self):
        """Logo (placeholder) and title, side by side."""
        with dpg.group(tag="menu_header", horizontal=True):

            w, h, _, data = dpg.load_image(str(resource_dir() / "assets" / "rk4_icon_256.png"))
            with dpg.texture_registry():
                dpg.add_static_texture(w, h, data, tag="menu_logo_tex")
            with dpg.drawlist(tag="menu_logo",
                              width=self.base_logo_size,
                              height=self.base_logo_size):
                dpg.draw_image("menu_logo_tex", (0, 0),
                               (self.base_logo_size, self.base_logo_size),
                               tag="menu_logo_img")

            dpg.add_spacer(tag="menu_logo_spacer", width=self.base_logo_gap)

            with dpg.group(tag="menu_title_group"):
                dpg.add_spacer(tag="menu_title_spacer", height=1)
                dpg.add_text(" RK4 SOLVER ", tag="text_titol_menu")

    def create_buttons(self):
        self._button_spacers = []
        with dpg.group(tag="menu_buttons_group", horizontal=False):
            for i, (tag, label, callback) in enumerate(self.menu_items):
                dpg.add_button(tag=tag,
                               label=label,
                               width=self.base_buttons_w,
                               height=self.base_buttons_h,
                               callback=callback if callback else self.default_action)
                if i < len(self.menu_items) - 1:
                    spacer_tag = f"{tag}_spacer"
                    dpg.add_spacer(tag=spacer_tag, height=self.base_buttons_gap)
                    self._button_spacers.append(spacer_tag)

    # ------------------------------------------------------------------
    # STYLE
    # ------------------------------------------------------------------
    def apply_theme(self):
        with dpg.theme() as self.button_theme:
            with dpg.theme_component(dpg.mvButton):
                dpg.add_theme_color(dpg.mvThemeCol_Button, COL_BTN)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_Text, COL_BTN_TEXT)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 6)
        for tag, _, _ in self.menu_items:
            dpg.bind_item_theme(tag, self.button_theme)

    def apply_fonts(self):
        font = self.app.title_font()
        if font and dpg.does_item_exist("text_titol_menu"):
            dpg.bind_item_font("text_titol_menu", font)
        self.invalidate_layout()

    # ------------------------------------------------------------------
    # LAYOUT
    # ------------------------------------------------------------------
    def invalidate_layout(self):
        self._layout_key = None
        self._settle_frames = self.SETTLE_FRAMES

    def update_layout(self, scale=1.0):
        if not dpg.does_item_exist(self.tag):
            return

        parent_w, parent_h = GuiUtils.get_size(self.tag)
        if parent_w <= 0 or parent_h <= 0:
            return

        key = (scale, int(parent_w), int(parent_h))
        if key != self._layout_key:
            self._layout_key = key
            self._apply_metrics(scale, parent_w, parent_h)
            self._settle_frames = self.SETTLE_FRAMES

        if self._settle_frames > 0:
            self._reposition(parent_w, parent_h)
            self._settle_frames -= 1

    def _apply_metrics(self, scale, parent_w, parent_h):
        self.logo_size = int(max(45, self.base_logo_size * scale))

        dpg.configure_item("menu_logo", width=self.logo_size, height=self.logo_size)
        dpg.configure_item("menu_logo_img", pmin=(0, 0),
                           pmax=(self.logo_size, self.logo_size))
        dpg.configure_item("menu_logo_spacer",
                           width=int(max(8, self.base_logo_gap * scale)))

        self.header_top = int(max(15, parent_h * self.header_top_ratio))

        min_w = self._min_buttons_width()
        self.buttons_w = int(GuiUtils.clamp(self.base_buttons_w * scale,
                                            min_w,
                                            max(min_w, parent_w * self.buttons_max_ratio)))
        self.buttons_h = int(max(30, self.base_buttons_h * scale))
        buttons_gap = int(max(6, self.base_buttons_gap * scale))

        for tag, _, _ in self.menu_items:
            dpg.configure_item(tag, width=self.buttons_w, height=self.buttons_h)
        for spacer_tag in self._button_spacers:
            dpg.configure_item(spacer_tag, height=buttons_gap)

        self.footer.apply_metrics(scale)

    def _min_buttons_width(self):
        widest = 0.0
        for _, label, _ in self.menu_items:
            try:
                size = dpg.get_text_size(label)
            except Exception:
                size = None
            if size:
                widest = max(widest, size[0])
        return int(widest + 40) if widest > 0 else 210

    def _reposition(self, parent_w, parent_h):
        _, title_h = GuiUtils.get_size("text_titol_menu")
        if title_h > 0:
            spacer_h = int(max(1, round((self.logo_size - title_h) / 2)))
            if dpg.get_item_configuration("menu_title_spacer").get("height") != spacer_h:
                dpg.configure_item("menu_title_spacer", height=spacer_h)
        GuiUtils.center_horizontal(self.tag, "menu_header", y=self.header_top)

        _, header_h = GuiUtils.get_size("menu_header")
        band_top = self.header_top + max(header_h, self.logo_size)
        band_bottom = parent_h - self.footer.height
        GuiUtils.center_in_band(self.tag, "menu_buttons_group", band_top, band_bottom)

        self.footer.reposition(parent_w, parent_h)

    # ------------------------------------------------------------------
    # LIFECYCLE / ACTIONS
    # ------------------------------------------------------------------
    def initialize(self, params=None):
        pass

    def close(self):
        pass

    def default_action(self):
        pass

    def buy_coffee(self):
        webbrowser.open(COFFEE_URL)

    def go_blackboard(self):
        # Goes to the RESULTS screen; circuits are added there with "New".
        self.app.next_page(self)
