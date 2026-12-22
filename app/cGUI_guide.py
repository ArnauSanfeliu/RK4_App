"""The user guide: a separate window that renders docs/guide.md.

The guide runs as its own process (`main.py --guide`), so it is a real
second OS window that can sit next to the simulator or on another screen.
The text lives in docs/guide.md, plain Markdown that anyone can edit (and
that GitLab renders too); pictures go in docs/img/ and are referenced as
![caption](img/file.png).
"""

import subprocess
import sys
from pathlib import Path

GUIDE_FILE = Path("docs") / "guide.md"

_process = None


# ======================================================================
# LAUNCHER (called from the simulator; no DPG needed)
# ======================================================================
def open_guide():
    """Start the guide window. Returns None, or an error message.

    Only one guide window at a time: if it is already open nothing happens.
    """
    global _process
    if _process is not None and _process.poll() is None:
        return None
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--guide"]          # the .exe itself
    else:
        cmd = [sys.executable, str(Path(__file__).resolve().parent / "main.py"),
               "--guide"]
    try:
        _process = subprocess.Popen(cmd)
    except OSError as exc:
        return f"Could not open the guide: {exc}"
    return None


# ======================================================================
# VIEWER (runs in the guide process)
# ======================================================================
def run_viewer(path=None):
    import dearpygui.dearpygui as dpg

    import cRichText
    import cStyle as S
    from cResources import load_fonts, resource_dir

    path = Path(path) if path else resource_dir() / GUIDE_FILE

    dpg.create_context()
    fonts = load_fonts()
    rich_fonts = {"body": fonts.get("high_res_font"),
                  "heading": fonts.get("header_font")}
    # Theme font at its real pixel size (sharp); old fonts if none is set.
    # The guide is for reading: its text is a bit larger than the app's.
    text_scale = getattr(S, "GUIDE_TEXT_SCALE", 1.2)
    body_px = round(S.BODY_PX * text_scale)
    body = S.load_single(S.FONT_BODY, body_px)
    if body is not None:
        rich_fonts = {"body": body,
                      "heading": S.load_single(S.FONT_TITLE or S.FONT_BODY,
                                               round(body_px * 1.35))}
    else:
        dpg.set_global_font_scale(dpg.get_global_font_scale() * text_scale)

    state = {"width": None, "stable": 0, "anchors": []}

    def read_doc():
        try:
            return path.read_text(encoding="utf-8")
        except OSError as exc:
            return f"# Guide not found\n\nCould not read `{path}`:\n\n{exc}"

    def build():
        dpg.delete_item("guide_body", children_only=True)
        dpg.delete_item("guide_toc", children_only=True)
        state["anchors"] = []
        width = state["width"] - 48      # padding + scrollbar
        cRichText.render("guide_body", read_doc(), width, fonts=rich_fonts,
                         base_dir=str(path.parent), anchors=state["anchors"])
        dpg.add_spacer(height=40, parent="guide_body")
        # Table of contents: first- and second-level headings
        for level, title, item in state["anchors"]:
            if level > 2:
                continue
            dpg.add_button(label=("" if level == 1 else "   ") + title,
                           parent="guide_toc", width=-1,
                           callback=jump, user_data=item)

    def jump(sender, app_data, item):
        if not dpg.does_item_exist(item):
            return
        # Position of the anchor inside the scrolling window (content
        # coordinates, independent of the current scroll)
        pos = dpg.get_item_state(item).get("pos") or dpg.get_item_pos(item)
        dpg.set_y_scroll("guide_scroll", max(0.0, pos[1] - 8))

    def reload(*_):
        state["width"] = None           # forces build() on the next frames

    with dpg.window(tag="guide_main", no_title_bar=True, no_move=True,
                    no_resize=True, no_collapse=True, no_scrollbar=True):
        with dpg.group(horizontal=True):
            with dpg.child_window(tag="guide_side", width=270, border=False):
                dpg.add_text("Contents", color=cRichText.PALETTE["head"])
                dpg.add_separator()
                dpg.add_group(tag="guide_toc")
                dpg.add_spacer(height=10)
                dpg.add_button(label="Reload guide", width=-1, callback=reload)
                dpg.add_text("Edits to docs/guide.md show up after Reload.",
                             color=cRichText.PALETTE["dim"], wrap=250)
            with dpg.child_window(tag="guide_scroll", border=False):
                dpg.add_group(tag="guide_body")

    with dpg.theme() as theme:
        with dpg.theme_component(dpg.mvAll):
            dpg.add_theme_color(dpg.mvThemeCol_WindowBg, S.COL_GUIDE_BG)
            dpg.add_theme_color(dpg.mvThemeCol_ChildBg, S.COL_PANEL_BG)
            dpg.add_theme_color(dpg.mvThemeCol_Button, (0, 0, 0, 0))
            dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, S.COL_BTN_HOVER)
            dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, S.COL_BTN_ACTIVE)
            dpg.add_theme_color(dpg.mvThemeCol_Text, S.COL_TEXT)
            dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 16, 12)
            dpg.add_theme_style(dpg.mvStyleVar_ButtonTextAlign, 0.0, 0.5)
            dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4)
    dpg.bind_theme(theme)
    if body is not None:
        dpg.bind_font(body)

    viewport_kwargs = {}
    if sys.platform == "win32":
        icon_path = str(resource_dir() / "assets" / "rk4.ico")
        viewport_kwargs.update(small_icon=icon_path, large_icon=icon_path)

    dpg.create_viewport(title="RK4 solver - User guide",
                        width=880, height=760,
                        clear_color=S.COL_VIEWPORT_CLEAR,
                        **viewport_kwargs)
    dpg.set_viewport_min_width(500)
    dpg.set_viewport_min_height(300)
    dpg.set_primary_window("guide_main", True)
    dpg.setup_dearpygui()
    dpg.show_viewport()

    while dpg.is_dearpygui_running():
        # Text is laid out for a given width, so re-render after a resize
        # (once the width has been stable for a few frames).
        vh = dpg.get_viewport_client_height()
        dpg.configure_item("guide_side", height=vh - 24)
        dpg.configure_item("guide_scroll", height=vh - 24)
        width = dpg.get_item_rect_size("guide_scroll")[0]
        if width > 0 and width != state["width"]:
            state["stable"] += 1
            if state["stable"] >= 3:
                state["width"], state["stable"] = width, 0
                build()
        else:
            state["stable"] = 0
        dpg.render_dearpygui_frame()

    dpg.destroy_context()
