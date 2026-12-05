"""Resource paths and fonts, shared by the simulator and the guide window."""

import sys
from pathlib import Path

import dearpygui.dearpygui as dpg

# --- Typography ---------------------------------------------------------
# Oversampling trick: fonts are loaded at SIZE * OVERSAMPLE and drawn at
# global scale 1/OVERSAMPLE, which gives sharper text at the same size.
FONT_OVERSAMPLE = 2

UI_FONT_SIZE = 19       # effective size of normal text, in pixels
HEADER_FONT_SIZE = 26   # screen titles and guide headings
TITLE_FONT_SIZE = 50    # menu title

BASE_FONT_SCALE = 1.0 / FONT_OVERSAMPLE

# Extra glyphs used by hints and the guide (bullets, dashes, arrows)
EXTRA_GLYPH_RANGES = ((0x2000, 0x206F), (0x2190, 0x21FF))


def resource_dir() -> Path:
    """Folder with the app resources (fonts/, docs/).

    Running from source it is the folder of this file, wherever the command
    is launched from. In a PyInstaller build it is the unpacked bundle.
    """
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def _add_font(path: Path, size: int, default=False):
    """Load a font, or return None if the file is missing (DPG then uses
    its built-in font, so the app still starts)."""
    if not path.exists():
        print(f"[fonts] not found, using the default font: {path}")
        return None
    with dpg.font(str(path), size, default_font=default) as font:
        dpg.add_font_range_hint(dpg.mvFontRangeHint_Default)
        for first, last in EXTRA_GLYPH_RANGES:
            dpg.add_font_range(first, last)
    return font


def load_fonts() -> dict:
    """Register the fonts and return {name: font id or None}.
    Must be called after create_context()."""
    base = resource_dir() / "fonts"
    general = base / "GEOSansLight" / "GeosansLight.ttf"
    title = base / "Lexend" / "Lexend-Medium.ttf"   # SIL OFL 1.1

    with dpg.font_registry():
        fonts = {
            "high_res_font": _add_font(general, UI_FONT_SIZE * FONT_OVERSAMPLE,
                                       default=True),
            "header_font": _add_font(general, HEADER_FONT_SIZE * FONT_OVERSAMPLE),
            "title_font": _add_font(title, TITLE_FONT_SIZE * FONT_OVERSAMPLE),
        }
    if fonts["high_res_font"]:
        dpg.bind_font(fonts["high_res_font"])
        dpg.set_global_font_scale(BASE_FONT_SCALE)
        return fonts
    # Built-in font: it is not oversampled, so no downscaling
    return {"high_res_font": None, "header_font": None, "title_font": None,
            "unscaled": True}


def base_font_scale(fonts: dict) -> float:
    return 1.0 if fonts.get("unscaled") else BASE_FONT_SCALE
