import dearpygui.dearpygui as dpg

from cGuiUtils import GuiUtils

from cStyle import *


# Team links, shared by every screen. None = shown but not linked yet.
TEAM_TEXT = "Vinesys iGEM team · UPF 2026"
TEAM_LINKS = [
    ("Contact us", "https://www.instagram.com/igemupf/"),
    ("Feedback", "https://forms.gle/5N4Yy9Rg84djtUqA6"),
    ("Team wiki", "https://2026.igem.wiki/upf-barcelona/index.html"),
]
COFFEE_URL = "https://giving.upf.edu/vinesys"


# ======================================================================
# REUSABLE COMPONENT: BOTTOM BAR
# ======================================================================
class FooterBar:
    """Bottom bar shared by every screen.

    Each instance gets its own `prefix` because DPG tags are global.
    """

    def __init__(self, prefix, text=TEAM_TEXT, links=None):
        self.prefix = prefix
        self.text = text
        self.links = links or list(TEAM_LINKS)

        self.base_height = 34
        self.base_margin = 16
        self.height = self.base_height
        self.margin = self.base_margin

    # Tags derived from the prefix
    @property
    def tag(self):
        return f"{self.prefix}_footer"

    @property
    def left_tag(self):
        return f"{self.prefix}_footer_left"

    @property
    def links_tag(self):
        return f"{self.prefix}_footer_links"

    def create(self):
        with dpg.child_window(tag=self.tag,
                              width=-1,
                              height=self.base_height,
                              border=False,
                              no_scrollbar=True):

            with dpg.group(tag=self.left_tag, horizontal=True):
                dpg.add_text(self.text, color=COL_TEXT_SOFT)

            with dpg.group(tag=self.links_tag, horizontal=True):
                for i, (label, url) in enumerate(self.links):
                    GuiUtils.add_hyperlink(label=label,
                                           tag=f"{self.prefix}_link_{i}",
                                           url=url)
                    if i < len(self.links) - 1:
                        # A button too, not a text: ImGui lines up a text
                        # after a button differently, which left the first
                        # link a few pixels higher than the rest.
                        dot = dpg.add_button(label="·", small=True)
                        dpg.bind_item_theme(dot, self._separator_theme())

        with dpg.theme() as theme_id:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, COL_BAR_BG)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 0, 0)
        dpg.bind_item_theme(self.tag, theme_id)

    _sep_theme = None

    @classmethod
    def _separator_theme(cls):
        """Same metrics as a link, but inert: no background, no hover."""
        if cls._sep_theme is None:
            with dpg.theme() as theme:
                with dpg.theme_component(dpg.mvButton):
                    for col in (dpg.mvThemeCol_Button, dpg.mvThemeCol_ButtonHovered,
                                dpg.mvThemeCol_ButtonActive):
                        dpg.add_theme_color(col, (0, 0, 0, 0))
                    dpg.add_theme_color(dpg.mvThemeCol_Text, COL_SEPARATOR)
                    dpg.add_theme_style(dpg.mvStyleVar_FramePadding, 4, 2)
            cls._sep_theme = theme
        return cls._sep_theme

    def apply_metrics(self, scale):
        self.height = int(max(24, self.base_height * scale))
        self.margin = int(max(8, self.base_margin * scale))
        dpg.configure_item(self.tag, height=self.height)

    def reposition(self, parent_w, parent_h):
        GuiUtils.set_pos(self.tag, 0, max(0, parent_h - self.height))

        footer_w, _ = GuiUtils.get_size(self.tag)
        if footer_w <= 0:
            footer_w = parent_w

        _, left_h = GuiUtils.get_size(self.left_tag)
        GuiUtils.set_pos(self.left_tag, self.margin,
                         GuiUtils.center_vertical_in(self.height, left_h))

        links_w, links_h = GuiUtils.get_size(self.links_tag)
        GuiUtils.set_pos(self.links_tag,
                         max(0, footer_w - links_w - self.margin),
                         GuiUtils.center_vertical_in(self.height, links_h))

    def set_url(self, index, url):
        GuiUtils.set_hyperlink_url(f"{self.prefix}_link_{index}", url)