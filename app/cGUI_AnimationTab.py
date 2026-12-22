import dearpygui.dearpygui as dpg

from cGuiUtils import GuiUtils
from cCompiler import DEFAULT_SIM

from cStyle import *

SOLVERS = ("RK4", "Euler")
SPEEDS = ("1x (real)", "2x", "4x", "10x", "max")


# ======================================================================
# TAB: ANIMATION
# ======================================================================
class AnimationTab:
    """"Animation" tab of the EditorScreen: how the circuit is simulated.

        +--------------------------------+-----------------------------+
        |  Integration                   |  Coming soon                |
        |   method  (o) RK4  ( ) Euler   |                             |
        |   dt      [ 0.05 ]             |                             |
        |  Run                           |                             |
        |   start speed [1x (real)]      |                             |
        |   stop at t   [ 0 ]            |                             |
        +--------------------------------+-----------------------------+

    The values live in `blackboard.sim`, so they travel with the circuit in
    export_graph and the results screen applies them when loading it.
    Same contract as the other tabs: top-level items inside the editor's
    child window, absolutely positioned, with prefixed tags.
    """

    KEY = "animation"
    LABEL = "Animation"
    TITLE = "How the circuit is simulated: integration method, time step and run options."

    def __init__(self, editor):
        self.editor = editor
        self.app = editor.app
        self.P = f"{editor.prefix}_anim"
        self.margin = 14
        self.gap = 10
        self._body_top = 0
        self._left_w = 300
        self._right_x = 0

    @property
    def hoverable(self):
        return self.editor.hoverable

    @property
    def blackboard(self):
        return self.editor.blackboard

    @property
    def sim(self):
        return self.blackboard.sim

    @property
    def items(self):
        return [f"{self.P}_settings", f"{self.P}_future"]

    # ------------------------------------------------------------------
    # CONSTRUCTION
    # ------------------------------------------------------------------
    def create(self):
        """Called INSIDE the editor's child window."""
        P = self.P
        with dpg.child_window(tag=f"{P}_settings", border=True, show=False,
                              width=300, height=200):
            dpg.add_text("Integration", color=COL_ACCENT)
            dpg.add_separator()
            with dpg.table(header_row=False, policy=dpg.mvTable_SizingStretchProp,
                           pad_outerX=False):
                dpg.add_table_column(init_width_or_weight=0.4)
                dpg.add_table_column(init_width_or_weight=0.6)
                with dpg.table_row():
                    dpg.add_text("method", color=COL_DIM)
                    dpg.add_radio_button(list(SOLVERS), tag=f"{P}_solver",
                                         horizontal=True,
                                         default_value=DEFAULT_SIM["solver"],
                                         callback=self._on_solver)
                with dpg.table_row():
                    dpg.add_text("dt", color=COL_DIM)
                    dpg.add_input_float(tag=f"{P}_dt", label=f"##{P}_dt",
                                        default_value=DEFAULT_SIM["dt"],
                                        width=-1, step=0, format="%.4g",
                                        min_value=1e-4, min_clamped=True,
                                        max_value=5.0, max_clamped=True,
                                        callback=self._on_dt)
            dpg.add_text("", tag=f"{P}_dt_info", color=COL_FAINT, wrap=260)

            dpg.add_spacer(height=8)
            dpg.add_text("Run", color=COL_ACCENT)
            dpg.add_separator()
            with dpg.table(header_row=False, policy=dpg.mvTable_SizingStretchProp,
                           pad_outerX=False):
                dpg.add_table_column(init_width_or_weight=0.4)
                dpg.add_table_column(init_width_or_weight=0.6)
                with dpg.table_row():
                    dpg.add_text("start speed", color=COL_DIM)
                    dpg.add_combo(list(SPEEDS), tag=f"{P}_speed", width=-1,
                                  default_value=DEFAULT_SIM["speed"],
                                  callback=self._on_speed)
                with dpg.table_row():
                    dpg.add_text("stop at t", color=COL_DIM)
                    dpg.add_input_float(tag=f"{P}_tend", label=f"##{P}_tend",
                                        default_value=DEFAULT_SIM["t_end"],
                                        width=-1, step=0, format="%.4g",
                                        min_value=0.0, min_clamped=True,
                                        callback=self._on_tend)
            dpg.add_text("0 = never stop.", tag=f"{P}_tend_info",
                         color=COL_FAINT, wrap=260)

        with dpg.child_window(tag=f"{P}_future", border=True, show=False,
                              width=300, height=200):
            dpg.add_text("Coming soon", color=COL_ACCENT)
            dpg.add_separator()
            dpg.add_text("More animation and simulation settings will be "
                         "added here in the future: the live 2D plate "
                         "animation, adaptive time steps, more integration "
                         "methods and export of the simulated data.",
                         tag=f"{P}_future_text", color=COL_DIM, wrap=260)

        self.hoverable.update({
            f"{P}_solver": "**Integration method**\n"
                           "- **RK4**: accurate, the default.\n"
                           "- **Euler**: simpler; needs a much smaller `dt`.",
            f"{P}_dt": "**Time step** `dt`, in model time units.\n\n"
                       "Smaller is more accurate but slower.",
            f"{P}_speed": "**Start speed** of this circuit on the results "
                          "screen. `1x` is real time; it can be changed "
                          "there.",
            f"{P}_tend": "**Stop at t**: the run pauses at this time. "
                         "`0` = never.",
            f"{P}_future": "More simulation settings are on the way.",
        })

    def create_post(self):
        """Called OUTSIDE the child window: themes."""
        with dpg.theme() as panel_theme:
            with dpg.theme_component(dpg.mvChildWindow):
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, COL_PANEL_BG)
                dpg.add_theme_color(dpg.mvThemeCol_Border, COL_PANEL_BORDER)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 8)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 12, 10)
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_FrameBg, COL_BAR_BG)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgHovered, COL_BTN_HOVER)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgActive, COL_BTN_ACTIVE)
                dpg.add_theme_color(dpg.mvThemeCol_CheckMark, COL_ACCENT)
                dpg.add_theme_color(dpg.mvThemeCol_PopupBg, COL_PANEL_BG)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4)
        for tag in self.items:
            dpg.bind_item_theme(tag, panel_theme)

    def apply_theme(self):
        pass

    def destroy(self):
        pass

    # ------------------------------------------------------------------
    # LAYOUT
    # ------------------------------------------------------------------
    def pre_frame(self):
        pass

    def layout_key(self):
        return ()

    def apply_metrics(self, scale, body_x, body_top, body_w, body_h, gap):
        self.margin, self.gap, self._body_top = body_x, gap, body_top
        self._left_w = int(GuiUtils.clamp(body_w * 0.5, 240, 460 * scale))
        right_w = max(160, body_w - self._left_w - gap)
        self._right_x = body_x + self._left_w + gap
        dpg.configure_item(f"{self.P}_settings", width=self._left_w, height=body_h)
        dpg.configure_item(f"{self.P}_future", width=right_w, height=body_h)
        wrap_l = max(120, self._left_w - int(30 * scale))
        for tag in (f"{self.P}_dt_info", f"{self.P}_tend_info"):
            dpg.configure_item(tag, wrap=wrap_l)
        dpg.configure_item(f"{self.P}_future_text",
                           wrap=max(120, right_w - int(30 * scale)))

    def reposition(self, parent_w, parent_h):
        GuiUtils.set_pos(f"{self.P}_settings", self.margin, self._body_top)
        GuiUtils.set_pos(f"{self.P}_future", self._right_x, self._body_top)

    # ------------------------------------------------------------------
    # LIFECYCLE
    # ------------------------------------------------------------------
    def on_open(self):
        self.sync_from_sim()

    def on_show(self):
        self.sync_from_sim()

    def sync_from_sim(self):
        """Show the values stored in blackboard.sim."""
        P, sim = self.P, self.sim
        if not dpg.does_item_exist(f"{P}_solver"):
            return
        solver = sim.get("solver", DEFAULT_SIM["solver"])
        dpg.set_value(f"{P}_solver", solver if solver in SOLVERS else "RK4")
        dpg.set_value(f"{P}_dt", float(sim.get("dt", DEFAULT_SIM["dt"])))
        speed = sim.get("speed", DEFAULT_SIM["speed"])
        dpg.set_value(f"{P}_speed", speed if speed in SPEEDS else SPEEDS[0])
        dpg.set_value(f"{P}_tend", float(sim.get("t_end", 0.0) or 0.0))
        self._refresh_info()

    def _refresh_info(self):
        dt = float(self.sim.get("dt", DEFAULT_SIM["dt"]))
        dpg.set_value(f"{self.P}_dt_info",
                      f"{1.0 / dt:.0f} steps per second of model time.")
        t_end = float(self.sim.get("t_end", 0.0) or 0.0)
        dpg.set_value(f"{self.P}_tend_info",
                      "0 = never stop." if t_end <= 0
                      else f"Pauses at t = {t_end:g} "
                           f"({t_end / dt:.0f} steps).")

    # --- CALLBACKS -----------------------------------------------------
    def _changed(self):
        self._refresh_info()
        # Method and dt feed the warnings (Euler with a large dt)
        self.editor.refresh_diagnostics()

    def _on_solver(self, sender, app_data, user_data=None):
        self.sim["solver"] = app_data if app_data in SOLVERS else "RK4"
        self._changed()

    def _on_dt(self, sender, app_data, user_data=None):
        self.sim["dt"] = max(1e-4, float(app_data))
        self._changed()

    def _on_speed(self, sender, app_data, user_data=None):
        self.sim["speed"] = app_data
        self._changed()

    def _on_tend(self, sender, app_data, user_data=None):
        self.sim["t_end"] = max(0.0, float(app_data))
        self._changed()

    # ------------------------------------------------------------------
    # HOVER
    # ------------------------------------------------------------------
    def hover_target(self):
        for item in list(self.hoverable):
            if not item.startswith(self.P):
                continue
            if dpg.does_item_exist(item) and dpg.is_item_hovered(item):
                return item
        # Controls of the right column (editor buttons)
        for item in list(self.hoverable):
            if item.startswith(f"{self.editor.prefix}_btn_") or \
                    item.startswith(f"{self.editor.prefix}_tab_"):
                if dpg.does_item_exist(item) and dpg.is_item_hovered(item):
                    return item
        return None
