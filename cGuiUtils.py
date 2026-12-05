import webbrowser

import dearpygui.dearpygui as dpg

from cStyle import COL_LINK, COL_OVERLAY_HOVER, COL_OVERLAY_ACTIVE


class GuiUtils:
    """Measuring, positioning, scaling and reusable widgets."""

    # Theme cache (created once, on demand)
    _link_themes = {}

    # Last position written for each item (anti-jitter)
    _pos_cache = {}

    # ------------------------------------------------------------------
    # MEASURING
    # ------------------------------------------------------------------
    @staticmethod
    def get_size(item_id: str | int) -> tuple[float, float]:
        """Real (width, height) of an item.

        Groups, texts and auto-sized containers report 0/None/-1 as their
        configured size, so the rect DPG computed in the last frame is tried
        first and the configuration only afterwards.
        """
        if not dpg.does_item_exist(item_id):
            return (0.0, 0.0)

        rect = dpg.get_item_rect_size(item_id) or [0, 0]
        w, h = float(rect[0]), float(rect[1])

        if w <= 0 or h <= 0:
            cfg = dpg.get_item_configuration(item_id)
            if w <= 0:
                w = max(0.0, float(cfg.get("width") or 0))
            if h <= 0:
                h = max(0.0, float(cfg.get("height") or 0))

        return (w, h)

    @staticmethod
    def get_viewport_size() -> tuple[int, int]:
        """Usable viewport size (client area, without the window frame)."""
        try:
            return (dpg.get_viewport_client_width(), dpg.get_viewport_client_height())
        except Exception:
            return (dpg.get_viewport_width(), dpg.get_viewport_height())

    # ------------------------------------------------------------------
    # RESPONSIVE SCALING
    # ------------------------------------------------------------------
    @staticmethod
    def compute_scale(current_w: float, current_h: float,
                      design_w: float, design_h: float,
                      min_scale: float = 0.8, max_scale: float = 1.75) -> float:
        """Uniform scale factor relative to a reference design size.

        The smaller of the two axes is used so the UI never overflows.
        """
        if design_w <= 0 or design_h <= 0:
            return 1.0
        scale = min(current_w / design_w, current_h / design_h)
        return round(max(min_scale, min(max_scale, scale)), 3)

    @staticmethod
    def clamp(value: float, minimum: float, maximum: float) -> float:
        return max(minimum, min(maximum, value))

    # ------------------------------------------------------------------
    # POSITIONING
    # ------------------------------------------------------------------
    @staticmethod
    def set_pos(item_id: str | int, x: float, y: float, deadband: float = 1.0):
        """Write a position as integers, and only if it changed enough.

        Fractional positions make ImGui round the item rect, which changes
        the measured size on the next frame and causes a +-1 px oscillation
        (jitter). Rounding plus a dead band stops it.
        """
        if not dpg.does_item_exist(item_id):
            return

        x, y = int(round(x)), int(round(y))
        last = GuiUtils._pos_cache.get(item_id)
        if last is not None and abs(last[0] - x) <= deadband and abs(last[1] - y) <= deadband:
            return

        GuiUtils._pos_cache[item_id] = (x, y)
        dpg.configure_item(item_id, pos=[x, y])

    @staticmethod
    def reset_pos_cache(item_id: str | int | None = None):
        """Forget the cached position (forces the next write)."""
        if item_id is None:
            GuiUtils._pos_cache.clear()
        else:
            GuiUtils._pos_cache.pop(item_id, None)

    @staticmethod
    def center_item(parent_id: str | int, item_id: str | int,
                    item_width: float | None = None, item_height: float | None = None):
        """Center an item (or group) inside its parent."""
        if not dpg.does_item_exist(parent_id) or not dpg.does_item_exist(item_id):
            return

        parent_w, parent_h = GuiUtils.get_size(parent_id)
        if item_width is None or item_height is None:
            auto_w, auto_h = GuiUtils.get_size(item_id)
            item_width = auto_w if item_width is None else item_width
            item_height = auto_h if item_height is None else item_height

        pos_x = max(0.0, (parent_w - item_width) / 2)
        pos_y = max(0.0, (parent_h - item_height) / 2)

        GuiUtils.set_pos(item_id, pos_x, pos_y)

    @staticmethod
    def center_horizontal(parent_id: str | int, item_id: str | int, y: float | None = None):
        """Center an item horizontally. With `y` None the current Y is kept."""
        if not dpg.does_item_exist(parent_id) or not dpg.does_item_exist(item_id):
            return

        parent_w, _ = GuiUtils.get_size(parent_id)
        item_w, _ = GuiUtils.get_size(item_id)
        pos_x = max(0.0, (parent_w - item_w) / 2)

        if y is None:
            current_pos = dpg.get_item_configuration(item_id).get("pos") or [0, 0]
            y = current_pos[1]

        GuiUtils.set_pos(item_id, pos_x, y)

    @staticmethod
    def center_in_band(parent_id: str | int, item_id: str | int,
                       top: float, bottom: float):
        """Center an item horizontally, and vertically inside a band of the
        parent (e.g. the free space between header and footer)."""
        if not dpg.does_item_exist(parent_id) or not dpg.does_item_exist(item_id):
            return

        parent_w, _ = GuiUtils.get_size(parent_id)
        item_w, item_h = GuiUtils.get_size(item_id)

        pos_x = max(0.0, (parent_w - item_w) / 2)
        pos_y = max(top, top + (bottom - top - item_h) / 2)

        GuiUtils.set_pos(item_id, pos_x, pos_y)

    @staticmethod
    def align_right(parent_id: str | int, item_id: str | int,
                    margin_x: float = 0, y: float | None = None):
        """Anchor an item to the right edge of its parent."""
        if not dpg.does_item_exist(parent_id) or not dpg.does_item_exist(item_id):
            return

        parent_w, _ = GuiUtils.get_size(parent_id)
        item_w, _ = GuiUtils.get_size(item_id)
        pos_x = max(0.0, parent_w - item_w - margin_x)

        if y is None:
            current_pos = dpg.get_item_configuration(item_id).get("pos") or [0, 0]
            y = current_pos[1]

        GuiUtils.set_pos(item_id, pos_x, y)

    @staticmethod
    def center_vertical_in(container_height: float, item_height: float) -> float:
        """Y that vertically centers an item inside a given height."""
        return max(0.0, (container_height - item_height) / 2)

    @staticmethod
    def rel_positioning(parent_id: str | int, item_id: str | int, rel_x: float, rel_y: float):
        """Place an item at relative coordinates (0.0 - 1.0) of its parent."""
        if not dpg.does_item_exist(parent_id) or not dpg.does_item_exist(item_id):
            return

        parent_w, parent_h = GuiUtils.get_size(parent_id)
        GuiUtils.set_pos(item_id, parent_w * rel_x, parent_h * rel_y)

    # ------------------------------------------------------------------
    # REUSABLE WIDGETS
    # ------------------------------------------------------------------
    @staticmethod
    def get_link_theme(color: tuple | None = None):
        """'Link' look: button without background, coloured text, subtle hover."""
        color = color or COL_LINK
        key = tuple(color)
        if key not in GuiUtils._link_themes:
            with dpg.theme() as theme_id:
                with dpg.theme_component(dpg.mvButton):
                    dpg.add_theme_color(dpg.mvThemeCol_Button, (0, 0, 0, 0))
                    dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, COL_OVERLAY_HOVER)
                    dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, COL_OVERLAY_ACTIVE)
                    dpg.add_theme_color(dpg.mvThemeCol_Text, color)
                    dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 3)
                    dpg.add_theme_style(dpg.mvStyleVar_FramePadding, 4, 2)
            GuiUtils._link_themes[key] = theme_id
        return GuiUtils._link_themes[key]

    @staticmethod
    def add_hyperlink(label: str, tag: str | int | None = None, url: str | None = None,
                      callback=None, parent: str | int | None = None,
                      color: tuple | None = None):
        """Button that looks like a hyperlink.

        - `url`: opened in the default browser on click.
        - `callback`: takes priority over the url.
        - Neither: the widget exists but does nothing.
        """
        def _on_click(sender, app_data, user_data):
            # The url is read from user_data (not the closure) so that
            # set_hyperlink_url can change it later.
            if callback is not None:
                callback(sender, app_data, user_data)
            elif user_data:
                webbrowser.open(user_data)

        kwargs = {}
        if tag is not None:
            kwargs["tag"] = tag
        if parent is not None:
            kwargs["parent"] = parent

        item = dpg.add_button(label=label, small=True, callback=_on_click,
                              user_data=url, **kwargs)
        dpg.bind_item_theme(item, GuiUtils.get_link_theme(color))
        return item

    @staticmethod
    def set_hyperlink_url(item_id: str | int, url: str):
        """Set (or change) the url of a link made with `add_hyperlink`."""
        if dpg.does_item_exist(item_id):
            dpg.set_item_user_data(item_id, url)
