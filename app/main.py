"""Entry point.

    python main.py            the simulator
    python main.py --guide    only the user-guide window (the simulator
                              starts it this way, as a separate process)
"""


import sys
import dearpygui.dearpygui as dpg

from cResources import load_fonts, base_font_scale, resource_dir


def main():
    if "--guide" in sys.argv:
        from cGUI_guide import run_viewer
        run_viewer()
        return

    from cGUI_app import App

    dpg.create_context()
    fonts = load_fonts()

    app = App(font_id_repo=fonts, base_font_scale=base_font_scale(fonts))
    app.build_ui()

    viewport_kwargs = {}
    # The repository contains a Windows .ico. Dear PyGui's viewport icon
    # arguments are only passed on Windows; avoid using that .ico on macOS/Linux.
    if sys.platform == "win32":
        icon_path = str(resource_dir() / "assets" / "rk4.ico")
        viewport_kwargs.update(
            small_icon=icon_path,
            large_icon=icon_path,
        )

    dpg.create_viewport(
        title="RK4 solver",
        width=900,
        height=600,
        resizable=True,
        clear_color=(15, 17, 24),
        **viewport_kwargs,
    )

    # Below this size the layout stops making sense
    dpg.set_viewport_min_width(640)
    dpg.set_viewport_min_height(440)

    # The main window always follows the viewport size
    dpg.set_primary_window("main_window", True)

    dpg.setup_dearpygui()
    dpg.show_viewport()

    # Fonts are only usable once the viewport exists
    app.apply_fonts()

    while dpg.is_dearpygui_running():
        app.update()
        dpg.render_dearpygui_frame()

    dpg.destroy_context()


if __name__ == "__main__":
    main()
