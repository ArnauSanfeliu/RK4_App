"""Block icons for the designer (SBOL/SBGN-like glyphs drawn with DPG).

Every node shows one; it is the only thing left visible when a node is
collapsed.

This module is a LEAF of the dependency graph: it imports nothing from the
project. The registry maps the block key ("production") to a paint function,
so it does not need to know about BlockSpec. It is the only non-GUI module
that imports dearpygui, which keeps the engine chain (cBlocks -> cCompiler
-> cEngine) runnable without a window.

To add an icon: write `paint_<key>(parent, flags)` and register it in
ICON_PAINTERS. A block without a painter simply has no icon.

NOTE: `cGUI_result.py` temporarily replaces this module's `dpg` attribute
with a scaled pen (`_scaled_icons`) to draw small icons. The paint functions
must therefore keep calling `dpg.draw_*` through the module global.
"""

import dearpygui.dearpygui as dpg

# Icon canvas size (also used by the board and the result thumbnails)
ICON_W, ICON_H = 48, 30

ICON_INK = (30, 34, 48)
ICON_ACT = (46, 160, 86)     # activation, green
ICON_REP = (200, 60, 60)     # repression, red


# ======================================================================
# HELPERS
# ======================================================================
def _dotted(parent, x0, x1, y, color, step=3):
    """Horizontal dotted segment."""
    x = x0
    while x < x1:
        dpg.draw_line((x, y), (min(x + step * 0.6, x1), y),
                      color=color, thickness=1.6, parent=parent)
        x += step


# ======================================================================
# ONE PAINT FUNCTION PER BLOCK TYPE
# ======================================================================
# All share the signature (parent, flags) so draw_icon can dispatch blindly.

def paint_production(parent, flags):
    ink, th = ICON_INK, 1.8
    # Promoter: right-angle arrow, then the gene box
    dpg.draw_line((6, 24), (6, 11), color=ink, thickness=th, parent=parent)
    dpg.draw_arrow((17, 11), (6, 11), color=ink, thickness=th, size=4, parent=parent)
    dpg.draw_rectangle((19, 18), (43, 27), color=ink, thickness=th,
                       fill=(214, 219, 230), parent=parent)
    # Regulation: arrow (activation) or T-bar (repression) on the promoter
    if flags.get("act") and flags.get("rep"):
        dpg.draw_arrow((7,9), (7,1), color=ICON_ACT, thickness=th, size=4, parent=parent)
        dpg.draw_line((12, 1), (12, 8), color=ICON_REP, thickness=th, parent=parent)
        dpg.draw_line((10, 8), (16, 8), color=ICON_REP, thickness=th, parent=parent)

    elif flags.get("act"):
        dpg.draw_arrow((11, 9), (11, 1), color=ICON_ACT, thickness=th,
                       size=4, parent=parent)
    elif flags.get("rep"):
        dpg.draw_line((11, 1), (11, 8), color=ICON_REP, thickness=th, parent=parent)
        dpg.draw_line((6, 8), (16, 8), color=ICON_REP, thickness=th, parent=parent)
    


def paint_degradation(parent, flags):
    ink, th = ICON_INK, 1.8
    # Arrow into the empty set
    dpg.draw_arrow((22, 15), (3, 15), color=ink, thickness=th, size=4, parent=parent)
    dpg.draw_circle((34, 15), 8, color=ink, thickness=th, parent=parent)
    dpg.draw_line((28, 21), (40, 9), color=ink, thickness=th, parent=parent)


def paint_binding(parent, flags):
    ink, th = ICON_INK, 1.8
    # Two sources merging into one
    dpg.draw_line((4, 7), (21, 15), color=ink, thickness=th, parent=parent)
    dpg.draw_line((4, 23), (21, 15), color=ink, thickness=th, parent=parent)
    dpg.draw_arrow((44, 15), (21, 15), color=ink, thickness=th, size=4, parent=parent)


def paint_catalysis(parent, flags):
    ink, th = ICON_INK, 1.8
    # Arrow with the catalysis glyph (line ending in a circle) on top
    dpg.draw_arrow((44, 22), (4, 22), color=ink, thickness=th, size=4, parent=parent)
    dpg.draw_line((24, 21), (24, 10), color=ink, thickness=th, parent=parent)
    dpg.draw_circle((24, 7), 4, color=ink, thickness=th, parent=parent)


def paint_extracellular(parent, flags):
    ink, th = ICON_INK, 1.8
    # Species outside, membrane on the right
    dpg.draw_circle((11, 15), 5, color=ink, thickness=th,
                    fill=(94, 196, 214), parent=parent)
    dpg.draw_line((34, 3), (34, 27), color=ink, thickness=th, parent=parent)
    dpg.draw_line((39, 3), (39, 27), color=ink, thickness=th, parent=parent)


def _paint_membrane(parent, flags, into):
    """Shared icon of Cell entry and Export, mirrored by `into`."""
    ink, th = ICON_INK, 1.8
    # Arrow through the membrane; the part inside the membrane is dotted
    dpg.draw_line((3, 15), (14, 15), color=ink, thickness=th, parent=parent)
    _dotted(parent, 15, 31, 15, ink)
    if into:
        dpg.draw_arrow((45, 15), (32, 15), color=ink, thickness=th, size=4, parent=parent)
    else:
        dpg.draw_arrow((3, 15), (14, 15), color=ink, thickness=th, size=4, parent=parent)
        dpg.draw_line((32, 15), (45, 15), color=ink, thickness=th, parent=parent)
    dpg.draw_line((20, 2), (20, 28), color=ink, thickness=th, parent=parent)
    dpg.draw_line((26, 2), (26, 28), color=ink, thickness=th, parent=parent)


def paint_cell_entry(parent, flags):
    _paint_membrane(parent, flags, into=True)


def paint_export(parent, flags):
    _paint_membrane(parent, flags, into=False)


def paint_probe(parent, flags):
    ink, th = ICON_INK, 1.8
    dpg.draw_circle((19, 13), 8, color=ink, thickness=th, parent=parent)
    dpg.draw_line((25, 19), (36, 27), color=ink, thickness=th, parent=parent)


def paint_custom(parent, flags):
    dpg.draw_text((6, 6), "f(x)", color=ICON_INK, size=16, parent=parent)


# ======================================================================
# REGISTRY AND PUBLIC ENTRY POINTS
# ======================================================================
ICON_PAINTERS = {
    "production":    paint_production,
    "degradation":   paint_degradation,
    "binding":       paint_binding,
    "catalysis":     paint_catalysis,
    "extracellular": paint_extracellular,
    "cell_entry":    paint_cell_entry,
    "export":        paint_export,
    "probe":         paint_probe,
    "custom":        paint_custom,
}


def paint(key, parent, flags=None):
    """Paint the icon of block `key` into `parent` WITHOUT clearing it.

    Use it when the parent already holds something to keep (the icon
    following the cursor, the circuit thumbnail). `flags` marks active
    links ("act" / "rep"); only Production uses them.
    """
    painter = ICON_PAINTERS.get(key)
    if painter is not None:
        painter(parent, flags or {})


def draw_icon(key, parent, flags=None):
    """Redraw the icon of block `key`: clear `parent` and paint again."""
    if not dpg.does_item_exist(parent):
        return
    dpg.delete_item(parent, children_only=True)
    paint(key, parent, flags)
