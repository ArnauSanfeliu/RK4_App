"""The look of the whole app in ONE place: colours, fonts and sizes.

Switch the look by changing ACTIVE_THEME below (or the RK4_THEME
environment variable). Available: "default", "vinesys", "claude_dark".
To make a new look, copy one of the theme dicts, rename it, change the
values and add it to THEMES. Colours are (R, G, B) or (R, G, B, A), 0-255.

The GUI files only use the COL_* names, SERIES_COLORS and FontBank. The
colours of a few non-GUI modules (pin roles in cBlocks, block icons in
cBlockIcons, Markdown text in cRichText) are applied from here too, so
every colour lives in this file.

High resolution
---------------
Windows with display scaling (125 %, 150 %...) used to stretch the app as
a bitmap, which blurs it. Here the app is made DPI-aware and enlarges
itself instead: the window, the layout scale and the fonts are multiplied
by UI_ZOOM (= display scaling x USER_ZOOM), and the fonts are rasterised
at the exact pixel size they are drawn at (never scaled down), so text is
sharp at any size. See "SIZE AND SHARPNESS" at the end of the file.
"""

import os
import sys
from pathlib import Path


# <<< Change this line to switch the look >>>
ACTIVE_THEME = os.environ.get("RK4_THEME", "claude_dark")

# Extra zoom for everything, on top of Windows' display scaling.
# 1.0 = follow the display setting, 1.2 = 20 % bigger, 0.9 = 10 % smaller.
USER_ZOOM = float(os.environ.get("RK4_ZOOM", "1.0"))


# ======================================================================
# THEME: DEFAULT (the original dark-blue look)
# ======================================================================
DEFAULT = {
    # --- Fonts (paths relative to the app folder) ----------------------
    "FONT_BODY": "fonts/GEOSansLight/GeosansLight.ttf",
    "FONT_TITLE": "fonts/Lexend/Lexend-Medium.ttf",   # menu title, guide headings
    "BODY_PX": 19,           # body text at 100 % display and default window
    "TITLE_PX": 50,          # menu title, same conditions

    # --- Global look (applied to the whole app) --------------------------
    # None = ImGui's default
    "APP_BG": None,
    "APP_FRAME": None, "APP_FRAME_HOVER": None, "APP_FRAME_ACTIVE": None,
    "APP_POPUP_BG": None, "APP_BORDER": None,
    "APP_SCROLL_BG": None, "APP_SCROLL_GRAB": None,
    "APP_TITLE_BG": None, "APP_TITLE_BG_ACTIVE": None,
    "APP_TEXT": (242, 246, 255),
    "VIEWPORT_CLEAR": (15, 17, 24),
    # Rounding of the widgets that have none of their own (None = keep)
    "ROUNDING": None,

    # --- Panels and buttons --------------------------------------------
    "PANEL_BG": (26, 31, 44),
    "PANEL_BORDER": (58, 66, 88),
    "BAR_BG": (32, 37, 50),             # footer, input fields in panels
    "BTN": (38, 44, 60),
    "BTN_HOVER": (52, 60, 80),
    "BTN_ACTIVE": (62, 72, 96),         # also the selected circuit row
    "BTN_TEXT": (228, 232, 242),
    "CARD_EDGE": (40, 46, 62),          # soft border of the result cards
    "SUNKEN": (22, 26, 37),             # plot area

    # --- Accent (Play button, titles, check marks) ---------------------
    "ACCENT": (126, 205, 160),
    "ACCENT_HOVER": (146, 222, 180),
    "ACCENT_PRESS": (108, 186, 142),
    "ON_ACCENT": (16, 30, 23),

    # --- Text ----------------------------------------------------------
    "TEXT": (232, 238, 250),
    "TEXT_SOFT": (196, 204, 222),
    "DIM": (150, 158, 178),
    "FAINT": (110, 118, 138),
    "IDLE": (118, 126, 146),            # idle text of the hint panel
    "SEPARATOR": (140, 150, 170),       # the "·" between footer links
    "LINK": (178, 196, 232),
    "ERROR": (232, 120, 110),
    "ERROR_STRONG": (216, 84, 84),
    "WARN": (232, 186, 68),

    # Translucent hover/press layers over any background
    "OVERLAY_SOFT": (255, 255, 255, 12),
    "OVERLAY_HOVER": (255, 255, 255, 25),
    "OVERLAY_ACTIVE": (255, 255, 255, 45),

    # --- Editor tabs ---------------------------------------------------
    "TAB_ACTIVE_BG": (30, 35, 48),
    "TAB_ACTIVE_TEXT": (240, 244, 252),
    "TAB_IDLE_BG": (56, 63, 80),
    "TAB_IDLE_HOVER": (68, 76, 96),
    "TAB_IDLE_PRESS": (74, 83, 104),
    "TAB_IDLE_TEXT": (182, 190, 208),

    # --- Menu logo placeholder -----------------------------------------
    "LOGO_BG": (235, 236, 240),
    "LOGO_BORDER": (190, 195, 205),
    "LOGO_INK": (45, 50, 62),

    # --- Species list --------------------------------------------------
    "SPECIES": (120, 180, 255),
    "SPECIES_SHARED": (255, 196, 96),

    # --- Board (node editor), Environment cards and thumbnails ---------
    "GRID_BG": (24, 28, 40),
    "GRID_LINE": (44, 50, 68),
    "NODE_BG": (238, 240, 245),
    "NODE_BG_HOVER": (246, 248, 252),
    "NODE_BG_SEL": (255, 255, 255),
    "NODE_OUTLINE": (120, 130, 152),
    "NODE_TITLE": (214, 219, 230),
    "NODE_TITLE_HOVER": (226, 232, 244),
    "NODE_TITLE_SEL": (196, 214, 246),
    "NODE_INK": (30, 34, 48),           # text inside nodes and cards
    "NODE_INK_SOFT": (96, 104, 126),
    "NODE_FIELD": (206, 211, 222),
    "NODE_FIELD_HOVER": (194, 201, 216),
    "NODE_BTN": (184, 192, 212),
    "NODE_BTN_HOVER": (170, 180, 204),
    "NODE_BTN_ACTIVE": (156, 168, 196),
    "NODE_HEADER_HOVER": (214, 226, 250),
    "NODE_HEADER_ACTIVE": (180, 202, 244),
    "NODE_TEXT_SEL": (170, 196, 240),
    "NODE_SCROLL_BG": (226, 230, 238),
    "PIN": (72, 110, 205),
    "PIN_HOVER": (120, 160, 245),
    "WIRE": (86, 126, 224),
    "WIRE_HOVER": (130, 168, 250),
    "WIRE_SEL": (160, 195, 255),
    # Highlighted node / selected card (Environment tab)
    "NODE_HL_BG": (246, 216, 216),
    "NODE_HL_TITLE": (240, 176, 176),
    "NODE_HL_OUTLINE": (208, 72, 72),
    "CARD_TITLE": (182, 206, 246),
    "CARD_SEL_BG": (248, 228, 228),

    # --- Plots ---------------------------------------------------------
    "PLOT_GRID": (255, 255, 255, 16),
    "PLOT_CROSSHAIR": (255, 255, 255, 90),
    "PLOT_AXIS_HOVER": (255, 255, 255, 10),
    "PLOT_AXIS_ACTIVE": (255, 255, 255, 18),
    "PLOT_LEGEND_BG": (26, 31, 44, 230),
    "ANALYSIS_LINE": (198, 130, 220),
    "SERIES_COLORS": [
        (126, 205, 160), (232, 186, 68), (216, 84, 84), (86, 132, 224),
        (94, 196, 214), (198, 130, 220), (232, 140, 90), (150, 200, 120),
    ],

    # --- Pins of the blocks, by role (applied to cBlocks.PIN_ROLES) ------
    "PIN_ROLES": {
        "function": (232, 186, 68),    # amber - concentration
        "degrad":   (86, 190, 118),    # green - only into Degradation
        "extra":    (94, 196, 214),    # cyan  - extracellular species
        "repress":  (216, 84, 84),     # red   - Hill repression terminal
        "activate": (86, 190, 118),    # green - Hill activation terminal
        "species":  (86, 132, 224),    # blue  - species consumed or bound
        "target":   (86, 190, 118),    # green - accepts a 'degrad'
        "pass":     (150, 158, 178),   # grey  - passes through unchanged
    },

    # --- Block icons (applied to cBlockIcons) ----------------------------
    "ICON_INK": (30, 34, 48),
    "ICON_ACT": (46, 160, 86),          # activation arrow
    "ICON_REP": (200, 60, 60),          # repression bar
    "ICON_GENE": (214, 219, 230),       # gene box of Production
    "ICON_EXTRA": (94, 196, 214),       # extracellular dot

    # --- Markdown text: hints, diagnostics, guide (cRichText.PALETTE) --
    "RICH": {
        "text":   (196, 204, 222),
        "strong": (246, 248, 255),
        "em":     (170, 180, 204),
        "code":   (126, 205, 160),
        "link":   (130, 176, 250),
        "head":   (126, 205, 160),
        "quote":  (232, 186, 68),
        "dim":    (130, 138, 158),
        "rule":   (70, 78, 100),
    },

    # --- User guide window ---------------------------------------------
    "GUIDE_BG": (20, 23, 32),
}


# ======================================================================
# THEME: VINESYS (team wiki, 2026.igem.wiki/upf-barcelona)
# ======================================================================
# The wiki's off-white page, sage bars and vine greens, a bit more
# saturated for contrast; Montserrat. Light board with a green grid,
# white nodes with dark outlines and saturated green title bars.
VINESYS = dict(DEFAULT)
VINESYS.update({
    "FONT_BODY": "fonts/Montserrat/Montserrat-Regular.ttf",
    "FONT_TITLE": "fonts/Montserrat/Montserrat-Bold.ttf",
    "BODY_PX": 17,
    "TITLE_PX": 48,

    "APP_BG": (247, 250, 240),
    "APP_FRAME": (255, 255, 255),
    "APP_FRAME_HOVER": (236, 245, 222),
    "APP_FRAME_ACTIVE": (220, 236, 196),
    "APP_POPUP_BG": (252, 253, 248),
    "APP_BORDER": (150, 180, 110),
    "APP_SCROLL_BG": (0, 0, 0, 0),
    "APP_SCROLL_GRAB": (150, 188, 104),
    "APP_TITLE_BG": (206, 228, 170),
    "APP_TITLE_BG_ACTIVE": (180, 214, 130),
    "APP_TEXT": (18, 30, 16),
    "VIEWPORT_CLEAR": (247, 250, 240),
    "ROUNDING": 6,

    "PANEL_BG": (236, 245, 222),
    "PANEL_BORDER": (150, 182, 108),
    "BAR_BG": (216, 234, 186),
    "BTN": (204, 228, 166),
    "BTN_HOVER": (186, 218, 140),
    "BTN_ACTIVE": (170, 208, 118),
    "BTN_TEXT": (20, 48, 18),
    "CARD_EDGE": (170, 198, 130),
    "SUNKEN": (255, 255, 255),

    "ACCENT": (22, 112, 50),
    "ACCENT_HOVER": (30, 136, 64),
    "ACCENT_PRESS": (16, 92, 40),
    "ON_ACCENT": (255, 255, 255),

    "TEXT": (18, 30, 16),
    "TEXT_SOFT": (44, 62, 32),
    "DIM": (62, 84, 44),
    "FAINT": (100, 122, 78),
    "IDLE": (84, 106, 64),
    "SEPARATOR": (120, 150, 90),
    "LINK": (22, 112, 52),
    "ERROR": (198, 30, 30),
    "ERROR_STRONG": (198, 30, 30),
    "WARN": (176, 100, 0),

    "OVERLAY_SOFT": (26, 80, 30, 20),
    "OVERLAY_HOVER": (26, 80, 30, 36),
    "OVERLAY_ACTIVE": (26, 80, 30, 60),

    "TAB_ACTIVE_BG": (26, 74, 32),
    "TAB_ACTIVE_TEXT": (250, 252, 244),
    "TAB_IDLE_BG": (204, 228, 166),
    "TAB_IDLE_HOVER": (186, 218, 140),
    "TAB_IDLE_PRESS": (170, 208, 118),
    "TAB_IDLE_TEXT": (32, 60, 24),

    "LOGO_BG": (216, 234, 186),
    "LOGO_BORDER": (26, 74, 32),
    "LOGO_INK": (26, 74, 32),

    "SPECIES": (16, 104, 60),
    "SPECIES_SHARED": (190, 100, 0),

    "GRID_BG": (233, 242, 214),
    "GRID_LINE": (202, 221, 170),
    "NODE_BG": (255, 255, 255),
    "NODE_BG_HOVER": (252, 254, 246),
    "NODE_BG_SEL": (255, 255, 255),
    "NODE_OUTLINE": (52, 84, 34),
    "NODE_TITLE": (178, 216, 124),
    "NODE_TITLE_HOVER": (194, 226, 146),
    "NODE_TITLE_SEL": (140, 196, 80),
    "NODE_INK": (18, 30, 16),
    "NODE_INK_SOFT": (70, 90, 52),
    "NODE_FIELD": (230, 242, 210),
    "NODE_FIELD_HOVER": (216, 234, 186),
    "NODE_BTN": (196, 224, 152),
    "NODE_BTN_HOVER": (178, 214, 126),
    "NODE_BTN_ACTIVE": (158, 202, 100),
    "NODE_HEADER_HOVER": (210, 234, 170),
    "NODE_HEADER_ACTIVE": (170, 214, 110),
    "NODE_TEXT_SEL": (180, 220, 130),
    "NODE_SCROLL_BG": (236, 245, 222),
    "PIN": (26, 122, 58),
    "PIN_HOVER": (60, 170, 90),
    "WIRE": (34, 110, 50),
    "WIRE_HOVER": (60, 150, 74),
    "WIRE_SEL": (110, 190, 60),
    "NODE_HL_BG": (255, 228, 214),
    "NODE_HL_TITLE": (250, 178, 140),
    "NODE_HL_OUTLINE": (206, 70, 30),
    "CARD_TITLE": (178, 216, 124),
    "CARD_SEL_BG": (255, 234, 222),

    "PLOT_GRID": (26, 80, 30, 34),
    "PLOT_CROSSHAIR": (26, 80, 30, 140),
    "PLOT_AXIS_HOVER": (26, 80, 30, 14),
    "PLOT_AXIS_ACTIVE": (26, 80, 30, 26),
    "PLOT_LEGEND_BG": (252, 253, 248, 240),
    "ANALYSIS_LINE": (128, 50, 170),
    "SERIES_COLORS": [
        (26, 122, 58), (214, 128, 0), (206, 40, 40), (36, 96, 190),
        (0, 146, 150), (140, 60, 180), (230, 100, 30), (96, 150, 20),
    ],

    "PIN_ROLES": {
        "function": (214, 140, 0),
        "degrad":   (30, 150, 60),
        "extra":    (0, 150, 170),
        "repress":  (206, 40, 40),
        "activate": (30, 150, 60),
        "species":  (36, 96, 190),
        "target":   (30, 150, 60),
        "pass":     (120, 130, 110),
    },

    "ICON_INK": (18, 30, 16),
    "ICON_ACT": (24, 150, 60),
    "ICON_REP": (206, 40, 40),
    "ICON_GENE": (178, 216, 124),
    "ICON_EXTRA": (0, 170, 190),

    "RICH": {
        "text":   (32, 46, 26),
        "strong": (10, 20, 8),
        "em":     (60, 84, 44),
        "code":   (20, 116, 54),
        "link":   (12, 96, 150),
        "head":   (26, 100, 44),
        "quote":  (170, 100, 0),
        "dim":    (100, 122, 78),
        "rule":   (170, 198, 130),
    },

    "GUIDE_BG": (247, 250, 240),
})


# ======================================================================
# THEME: CLAUDE DARK (in the spirit of claude.ai's dark mode)
# ======================================================================
# Warm charcoal greys instead of blue-greys, ivory text, one clay-orange
# accent. Inter for the interface, a serif (Source Serif 4) for titles.
CLAUDE_DARK = dict(DEFAULT)
CLAUDE_DARK.update({
    "FONT_BODY": "fonts/Inter/Inter-Regular.ttf",
    "FONT_TITLE": "fonts/SourceSerif4/SourceSerif4-Semibold.ttf",
    "BODY_PX": 16,
    "TITLE_PX": 50,

    "APP_BG": (38, 38, 36),                 # page
    "APP_FRAME": (31, 30, 29),
    "APP_FRAME_HOVER": (44, 44, 42),
    "APP_FRAME_ACTIVE": (52, 52, 49),
    "APP_POPUP_BG": (48, 48, 46),
    "APP_BORDER": (66, 65, 61),
    "APP_SCROLL_BG": (0, 0, 0, 0),
    "APP_SCROLL_GRAB": (74, 73, 69),
    "APP_TITLE_BG": (31, 30, 29),
    "APP_TITLE_BG_ACTIVE": (48, 48, 46),
    "APP_TEXT": (250, 249, 245),
    "VIEWPORT_CLEAR": (38, 38, 36),
    "ROUNDING": 8,

    "PANEL_BG": (31, 30, 29),               # sidebar-like surfaces
    "PANEL_BORDER": (58, 57, 53),
    "BAR_BG": (24, 24, 23),                 # footer, fields inside panels
    "BTN": (48, 48, 46),
    "BTN_HOVER": (60, 59, 56),
    "BTN_ACTIVE": (70, 69, 65),
    "BTN_TEXT": (250, 249, 245),
    "CARD_EDGE": (54, 53, 50),
    "SUNKEN": (26, 26, 25),

    "ACCENT": (217, 119, 87),               # clay orange
    "ACCENT_HOVER": (230, 136, 106),
    "ACCENT_PRESS": (196, 100, 70),
    "ON_ACCENT": (255, 255, 255),

    "TEXT": (250, 249, 245),
    "TEXT_SOFT": (194, 192, 182),
    "DIM": (156, 154, 146),
    "FAINT": (115, 114, 108),
    "IDLE": (130, 128, 121),
    "SEPARATOR": (100, 99, 94),
    "LINK": (217, 119, 87),
    "ERROR": (235, 110, 96),
    "ERROR_STRONG": (226, 92, 78),
    "WARN": (226, 178, 92),

    "OVERLAY_SOFT": (255, 255, 255, 10),
    "OVERLAY_HOVER": (255, 255, 255, 20),
    "OVERLAY_ACTIVE": (255, 255, 255, 36),

    "TAB_ACTIVE_BG": (58, 57, 53),
    "TAB_ACTIVE_TEXT": (250, 249, 245),
    "TAB_IDLE_BG": (31, 30, 29),
    "TAB_IDLE_HOVER": (44, 44, 42),
    "TAB_IDLE_PRESS": (52, 52, 49),
    "TAB_IDLE_TEXT": (156, 154, 146),

    "LOGO_BG": (217, 119, 87),
    "LOGO_BORDER": (217, 119, 87),
    "LOGO_INK": (255, 255, 255),

    "SPECIES": (226, 160, 128),
    "SPECIES_SHARED": (226, 178, 92),

    # Board: near-black canvas, dark cards, ivory text
    "GRID_BG": (24, 24, 23),
    "GRID_LINE": (38, 38, 36),
    "NODE_BG": (48, 48, 46),
    "NODE_BG_HOVER": (54, 54, 51),
    "NODE_BG_SEL": (56, 55, 52),
    "NODE_OUTLINE": (78, 77, 72),
    "NODE_TITLE": (62, 61, 57),
    "NODE_TITLE_HOVER": (70, 69, 65),
    "NODE_TITLE_SEL": (112, 70, 54),
    "NODE_INK": (250, 249, 245),
    "NODE_INK_SOFT": (156, 154, 146),
    "NODE_FIELD": (36, 36, 34),
    "NODE_FIELD_HOVER": (42, 42, 40),
    "NODE_BTN": (66, 65, 61),
    "NODE_BTN_HOVER": (78, 77, 72),
    "NODE_BTN_ACTIVE": (90, 88, 83),
    "NODE_HEADER_HOVER": (74, 73, 69),
    "NODE_HEADER_ACTIVE": (112, 70, 54),
    "NODE_TEXT_SEL": (120, 72, 56),
    "NODE_SCROLL_BG": (40, 40, 38),
    "PIN": (217, 119, 87),
    "PIN_HOVER": (240, 150, 120),
    "WIRE": (200, 112, 82),
    "WIRE_HOVER": (230, 140, 108),
    "WIRE_SEL": (250, 176, 146),
    "NODE_HL_BG": (70, 46, 38),
    "NODE_HL_TITLE": (112, 64, 48),
    "NODE_HL_OUTLINE": (217, 119, 87),
    "CARD_TITLE": (62, 61, 57),
    "CARD_SEL_BG": (64, 46, 39),

    "PLOT_GRID": (255, 255, 255, 14),
    "PLOT_CROSSHAIR": (255, 255, 255, 80),
    "PLOT_AXIS_HOVER": (255, 255, 255, 10),
    "PLOT_AXIS_ACTIVE": (255, 255, 255, 18),
    "PLOT_LEGEND_BG": (48, 48, 46, 235),
    "ANALYSIS_LINE": (190, 150, 220),
    "SERIES_COLORS": [
        (217, 119, 87), (106, 155, 204), (212, 162, 127), (121, 180, 110),
        (190, 140, 210), (226, 104, 92), (110, 190, 190), (235, 200, 120),
    ],

    "PIN_ROLES": {
        "function": (226, 178, 92),
        "degrad":   (121, 180, 110),
        "extra":    (110, 180, 210),
        "repress":  (232, 104, 92),
        "activate": (121, 180, 110),
        "species":  (140, 160, 235),
        "target":   (121, 180, 110),
        "pass":     (156, 154, 146),
    },

    "ICON_INK": (250, 249, 245),
    "ICON_ACT": (121, 180, 110),
    "ICON_REP": (232, 104, 92),
    "ICON_GENE": (90, 88, 83),
    "ICON_EXTRA": (110, 180, 210),

    "RICH": {
        "text":   (194, 192, 182),
        "strong": (250, 249, 245),
        "em":     (176, 174, 165),
        "code":   (232, 150, 120),
        "link":   (217, 119, 87),
        "head":   (250, 249, 245),
        "quote":  (226, 178, 92),
        "dim":    (130, 128, 121),
        "rule":   (66, 65, 61),
    },

    "GUIDE_BG": (38, 38, 36),
})


THEMES = {"default": DEFAULT, "vinesys": VINESYS, "claude_dark": CLAUDE_DARK}


# ======================================================================
# EXPORTED NAMES (do not edit: edit the dicts above)
# ======================================================================
THEME = THEMES.get(ACTIVE_THEME, DEFAULT)

_PLAIN_KEYS = ("FONT_BODY", "FONT_TITLE", "BODY_PX", "TITLE_PX", "ROUNDING",
               "SERIES_COLORS", "PIN_ROLES", "RICH")
for _k, _v in THEME.items():
    if _k in _PLAIN_KEYS:
        globals()[_k] = _v
    else:
        globals()[f"COL_{_k}"] = _v

# Aliases used by the Environment cards
COL_CARD_BG = COL_NODE_BG                  # noqa: F821
COL_CARD_INK = COL_NODE_INK                # noqa: F821
COL_CARD_BORDER = COL_NODE_OUTLINE         # noqa: F821
COL_CARD_SEL_BORDER = COL_NODE_HL_OUTLINE  # noqa: F821

__all__ = sorted(n for n in globals()
                 if n.startswith("COL_") or n == "SERIES_COLORS")


# ======================================================================
# SIZE AND SHARPNESS
# ======================================================================
DESIGN_W, DESIGN_H = 900, 600      # the app's reference window (cGUI_app)


def enable_dpi_awareness():
    """Windows: the app draws at real pixels instead of being stretched
    as a bitmap by the display scaling. Must run before the window exists."""
    if sys.platform != "win32":
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)    # system DPI
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def system_dpi_scale():
    """Display scaling of the system (1.0 = 100 %, 1.5 = 150 %)."""
    if sys.platform != "win32":
        return 1.0
    import ctypes
    try:
        return max(1.0, ctypes.windll.user32.GetDpiForSystem() / 96.0)
    except Exception:
        try:
            hdc = ctypes.windll.user32.GetDC(0)
            dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)   # LOGPIXELSX
            ctypes.windll.user32.ReleaseDC(0, hdc)
            return max(1.0, dpi / 96.0)
        except Exception:
            return 1.0


enable_dpi_awareness()
DPI_SCALE = system_dpi_scale()

# Screen pixels per design pixel
UI_ZOOM = DPI_SCALE * USER_ZOOM


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _app_dir():
    try:
        from cResources import resource_dir
        return Path(resource_dir())
    except Exception:
        return Path(__file__).resolve().parent


def font_path(rel):
    """Absolute path of a theme font, or None if unset or missing."""
    if not rel:
        return None
    path = Path(rel)
    if not path.is_absolute():
        path = _app_dir() / rel
    if not path.exists():
        print(f"[cStyle] font not found: {path} (using the old fonts)")
        return None
    return path


def _glyph_ranges():
    try:
        from cResources import EXTRA_GLYPH_RANGES
        return EXTRA_GLYPH_RANGES
    except Exception:
        return ((0x2000, 0x206F), (0x2190, 0x21FF))


def _add_font(path, px):
    """One font at one pixel size. Call inside a font_registry."""
    import dearpygui.dearpygui as dpg
    with dpg.font(str(path), px) as font:
        # DPG 2.x loads every glyph by itself (ranges are a no-op there);
        # older versions need them for bullets and arrows
        if _dpg_major() < 2:
            dpg.add_font_range_hint(dpg.mvFontRangeHint_Default)
            for first, last in _glyph_ranges():
                dpg.add_font_range(first, last)
    return font


def _dpg_major():
    try:
        from importlib.metadata import version
        return int(version("dearpygui").split(".")[0])
    except Exception:
        return 1


class FontBank:
    """The theme fonts loaded at every pixel size the UI needs.

    Text is never scaled with set_global_font_scale (that is what blurs
    it): the app binds the font of the exact size it wants. The size
    follows the window (like the layout) and the display scaling.
    """

    TITLE_STEP = 2

    def __init__(self):
        self.body = {}            # px -> font id
        self.title = {}
        self.ok = False
        self._lo, self._hi = 0.95, 1.40

    def load(self, min_factor, max_factor):
        """Called by the app once, BEFORE setup_dearpygui(). Also applies
        the style to the rest of the app (see apply_app_patches)."""
        apply_app_patches()
        import dearpygui.dearpygui as dpg

        self._lo, self._hi = min_factor, max_factor
        body = font_path(FONT_BODY)        # noqa: F821
        if body is None:
            return False
        title = font_path(FONT_TITLE) or body   # noqa: F821

        lo, hi = self._range(BODY_PX)      # noqa: F821
        tlo, thi = self._range(TITLE_PX)   # noqa: F821
        with dpg.font_registry():
            for px in range(lo, hi + 1):
                self.body[px] = _add_font(body, px)
            for px in range(tlo, thi + self.TITLE_STEP, self.TITLE_STEP):
                self.title[px] = _add_font(title, px)
        self.ok = True
        return True

    def _range(self, base):
        return (int(round(base * UI_ZOOM * self._lo)),
                int(round(base * UI_ZOOM * self._hi)))

    def _factor(self):
        """Text scale from the window size, measured in design pixels."""
        try:
            import dearpygui.dearpygui as dpg
            w = dpg.get_viewport_client_width() / UI_ZOOM
            h = dpg.get_viewport_client_height() / UI_ZOOM
            if w <= 0 or h <= 0:
                raise ValueError
            return _clamp(min(w / DESIGN_W, h / DESIGN_H), self._lo, self._hi)
        except Exception:
            return 1.0

    @staticmethod
    def _nearest(fonts, px):
        return fonts[min(fonts, key=lambda k: abs(k - px))] if fonts else None

    def body_font(self, _factor=None):
        return self._nearest(self.body, BODY_PX * UI_ZOOM * self._factor())   # noqa: F821

    def title_font(self, _factor=None):
        return self._nearest(self.title, TITLE_PX * UI_ZOOM * self._factor())  # noqa: F821


def load_single(rel, px):
    """One theme font at one design size (guide window). None if unset."""
    apply_app_patches()
    import dearpygui.dearpygui as dpg
    path = font_path(rel)
    if path is None:
        return None
    with dpg.font_registry():
        font = _add_font(path, int(round(px * UI_ZOOM)))
    # The font has its real size: drawing must not scale it
    dpg.set_global_font_scale(1.0)
    return font


# ======================================================================
# APPLYING THE STYLE TO THE REST OF THE APP
# ======================================================================
# Called once (from FontBank.load / load_single), when every module is
# already imported. Everything here only reads the theme above.
_patched = False


def apply_app_patches():
    global _patched
    if _patched:
        return
    _patched = True
    _patch_colours()
    _patch_window()
    _patch_layout_scale()
    _patch_global_theme()
    if UI_ZOOM != 1.0:
        _patch_saved_positions()


def _patch_colours():
    """Pins, icons and Markdown text take the theme's colours."""
    try:
        import cBlocks
        cBlocks.PIN_ROLES.update(PIN_ROLES)        # noqa: F821
    except Exception:
        pass
    try:
        import cRichText
        cRichText.PALETTE.update(RICH)             # noqa: F821
    except Exception:
        pass
    try:
        import cBlockIcons as icons
    except Exception:
        return
    remap = {
        tuple(icons.ICON_INK): COL_ICON_INK,       # noqa: F821
        tuple(icons.ICON_ACT): COL_ICON_ACT,       # noqa: F821
        tuple(icons.ICON_REP): COL_ICON_REP,       # noqa: F821
        (214, 219, 230): COL_ICON_GENE,            # noqa: F821
        (94, 196, 214): COL_ICON_EXTRA,            # noqa: F821
    }
    icons.ICON_INK, icons.ICON_ACT, icons.ICON_REP = (
        COL_ICON_INK, COL_ICON_ACT, COL_ICON_REP)  # noqa: F821

    def recolour(painter):
        def wrapped(parent, flags):
            real = icons.dpg
            icons.dpg = _RecolourPen(real, remap)
            try:
                painter(parent, flags)
            finally:
                icons.dpg = real
        return wrapped

    for key, painter in list(icons.ICON_PAINTERS.items()):
        icons.ICON_PAINTERS[key] = recolour(painter)


class _RecolourPen:
    """Stands in for `dpg` inside cBlockIcons and swaps the hard-coded
    colours of the icon painters for the theme's."""

    def __init__(self, real, remap):
        self._real, self._remap = real, remap

    def __getattr__(self, name):
        attr = getattr(self._real, name)
        if not name.startswith("draw_"):
            return attr

        def call(*args, **kw):
            for k in ("color", "fill"):
                if k in kw and tuple(kw[k]) in self._remap:
                    kw[k] = self._remap[tuple(kw[k])]
            return attr(*args, **kw)
        return call


def _patch_window():
    """The window is created in design pixels: enlarge it by UI_ZOOM and
    give it the theme's background."""
    import dearpygui.dearpygui as dpg

    create, min_w, min_h = (dpg.create_viewport, dpg.set_viewport_min_width,
                            dpg.set_viewport_min_height)

    def create_viewport(*args, **kw):
        for k in ("width", "height"):
            if k in kw:
                kw[k] = int(round(kw[k] * UI_ZOOM))
        kw["clear_color"] = COL_VIEWPORT_CLEAR     # noqa: F821
        return create(*args, **kw)

    dpg.create_viewport = create_viewport
    dpg.set_viewport_min_width = lambda v, *a, **k: min_w(int(round(v * UI_ZOOM)), *a, **k)
    dpg.set_viewport_min_height = lambda v, *a, **k: min_h(int(round(v * UI_ZOOM)), *a, **k)


def _patch_layout_scale():
    """The layout scale is measured in design pixels and multiplied by
    UI_ZOOM, so on a 150 % display everything is 1.5x, as before, but
    drawn at full resolution."""
    utils = sys.modules.get("cGuiUtils")              # not in the guide window
    if utils is None:
        return
    GuiUtils = utils.GuiUtils
    original = GuiUtils.compute_scale

    def compute_scale(current_w, current_h, design_w, design_h,
                      min_scale=0.8, max_scale=1.75):
        logical = original(current_w / UI_ZOOM, current_h / UI_ZOOM,
                           design_w, design_h, min_scale, max_scale)
        return round(logical * UI_ZOOM, 3)

    GuiUtils.compute_scale = staticmethod(compute_scale)


def _patch_global_theme():
    """Add to every app-wide theme what can only be set there: the board
    grid colours (DPG ignores them in item themes) and the rounding of the
    widgets that have none of their own."""
    import dearpygui.dearpygui as dpg
    bind = dpg.bind_theme

    def bind_theme(theme, *args, **kw):
        try:
            comps = dpg.get_item_children(theme, 1) or []
            if comps:
                parent = comps[0]
                for name, colour in (("mvNodeCol_GridBackground", COL_GRID_BG),   # noqa: F821
                                     ("mvNodeCol_GridLine", COL_GRID_LINE)):     # noqa: F821
                    const = getattr(dpg, name, None)
                    if const is not None:
                        dpg.add_theme_color(const, colour, parent=parent,
                                            category=dpg.mvThemeCat_Nodes)
                if ROUNDING is not None:                                          # noqa: F821
                    for var in ("mvStyleVar_FrameRounding", "mvStyleVar_WindowRounding",
                                "mvStyleVar_ChildRounding", "mvStyleVar_PopupRounding",
                                "mvStyleVar_ScrollbarRounding", "mvStyleVar_GrabRounding"):
                        dpg.add_theme_style(getattr(dpg, var), ROUNDING, parent=parent)  # noqa: F821
        except Exception:
            pass
        return bind(theme, *args, **kw)

    dpg.bind_theme = bind_theme


def _patch_saved_positions():
    """Circuit files keep node positions in design pixels, so a circuit
    drawn at 100 % does not overlap itself on a 150 % display."""
    board = sys.modules.get("cGUI_BlackboardTab")    # not in the guide window
    if board is None:
        return
    import copy
    BlackboardTab = board.BlackboardTab
    load, export = BlackboardTab.load_graph, BlackboardTab.export_layout

    def load_graph(self, graph):
        graph = copy.deepcopy(graph) if graph else graph
        for lay in ((graph or {}).get("layout") or {}).get("nodes", {}).values():
            if lay.get("pos"):
                lay["pos"] = [v * UI_ZOOM for v in lay["pos"]]
        return load(self, graph)

    def export_layout(self, *args, **kw):
        out = export(self, *args, **kw)
        for lay in out.get("nodes", {}).values():
            if lay.get("pos"):
                lay["pos"] = [int(round(v / UI_ZOOM)) for v in lay["pos"]]
        return out

    BlackboardTab.load_graph = load_graph
    BlackboardTab.export_layout = export_layout
