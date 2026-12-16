import json
import logging
import os
import stat
import tempfile


def qt_is_deleted(obj):
    """Check whether a Qt object's C++ instance has been deleted."""
    if obj is None:
        return True
    from shiboken6 import isValid

    return not isValid(obj)


def write_json_atomic(file_path, data):
    """Write JSON to a temp file beside file_path, then swap it into place."""
    destination = os.path.realpath(file_path)
    try:
        existing_mode = stat.S_IMODE(os.stat(destination).st_mode)
    except FileNotFoundError:
        existing_mode = None
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=os.path.dirname(destination),
            prefix=f".{os.path.basename(destination)}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary_path = stream.name
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        if existing_mode is not None:
            os.chmod(temporary_path, existing_mode)
        os.replace(temporary_path, destination)
        temporary_path = None
    finally:
        if temporary_path is not None:
            try:
                os.unlink(temporary_path)
            except OSError as e:
                logging.warning(
                    "Removing temporary project file %s failed: %s", temporary_path, e
                )


def get_main_window(scene):
    """Helper to get the main window from a scene."""
    if not scene:
        return None
    views = scene.views()
    if views:
        # The view's window() method returns the top-level window
        return views[0].window()
    return None


def show_carbon_state(scene):
    """Return (show_all_carbons, exception_atom_ids) for the Show C toggle.

    The ids are the carbons that disagree with the scene-wide setting: the ones
    labelled while Show C is off, or the ones kept bare while it is on.
    """
    if scene is None:
        return False, frozenset()
    ids = getattr(scene, "_rs_show_carbon_ids", None)
    return bool(getattr(scene, "_rs_show_carbon", False)), ids or frozenset()


def is_carbon_shown(atom):
    """True when the sketcher should label this skeletal carbon.

    Pressing Show C with carbons selected only changes those carbons, so each
    one can disagree with the scene-wide setting.
    """
    if getattr(atom, "symbol", "") != "C":
        return False
    try:
        scene = atom.scene()
    except (RuntimeError, AttributeError):
        return False
    show_all, ids = show_carbon_state(scene)
    return show_all != (getattr(atom, "atom_id", None) in ids)


def _control_point(item_data):
    """Local control point for a curved item rebuilt with start_p at the origin.

    cp_dx/cp_dy are the offset from the start point, which is what the local
    coordinate becomes after the loader re-origins the item. Files written
    before 3.4.2 only carry cp_x/cp_y in the *old* local frame, which matches
    only while the old start_p was the origin — the best that data allows.
    """
    from PySide6.QtCore import QPointF

    if "cp_dx" in item_data and "cp_dy" in item_data:
        return QPointF(item_data["cp_dx"], item_data["cp_dy"])
    if "cp_x" in item_data and "cp_y" in item_data:
        return QPointF(item_data["cp_x"], item_data["cp_y"])
    return None


def load_handler_core(main_window, reaction_items):
    """
    Core function to load reaction items from a list of dictionaries.
    Moved here to avoid circular imports between __init__.py and patcher.py.
    """
    from .items import (
        ReactionArrowItem,
        ReactionResonanceArrowItem,
        ReactionEquilibriumArrowItem,
        ReactionRetroArrowItem,
        ReactionNoArrowItem,
        ReactionCurvedArrowItem,
        ReactionDashedArrowItem,
        ReactionLineItem,
        ReactionCurvedLineItem,
        ReactionFreehandItem,
        ReactionPlusItem,
        ReactionMinusItem,
        ReactionBracketItem,
        ReactionCircleItem,
        ReactionTextItem,
    )
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor

    created_items = []
    if not reaction_items:
        return created_items

    for item_data in reaction_items:
        item_type = item_data.get("type", None)
        item = None

        if item_type in ["arrow", "arrow_res", "arrow_eq", "arrow_retro", "arrow_no"]:
            dx = item_data["end_x"] - item_data["start_x"]
            dy = item_data["end_y"] - item_data["start_y"]
            if item_type == "arrow":
                item = ReactionArrowItem(QPointF(0, 0), QPointF(dx, dy))
            elif item_type == "arrow_res":
                item = ReactionResonanceArrowItem(QPointF(0, 0), QPointF(dx, dy))
            elif item_type == "arrow_eq":
                item = ReactionEquilibriumArrowItem(QPointF(0, 0), QPointF(dx, dy))
            elif item_type == "arrow_retro":
                item = ReactionRetroArrowItem(QPointF(0, 0), QPointF(dx, dy))
            elif item_type == "arrow_no":
                item = ReactionNoArrowItem(QPointF(0, 0), QPointF(dx, dy))

            if item:
                item.setPos(item_data["start_x"], item_data["start_y"])
                if "color" in item_data:
                    item.pen_color = QColor(item_data["color"])
                if "width" in item_data:
                    item.pen_width = item_data["width"]
                if "head_size" in item_data:
                    item.head_size = item_data["head_size"]
                if "head_angle" in item_data:
                    item.head_angle = item_data["head_angle"]
                if "head_concavity" in item_data and hasattr(item, "head_concavity"):
                    item.head_concavity = item_data["head_concavity"]
                if "negation_style" in item_data and hasattr(item, "negation_style"):
                    item.negation_style = item_data["negation_style"]
                if "head_style" in item_data and hasattr(item, "head_style"):
                    item.head_style = item_data["head_style"]
                if "head_side" in item_data and hasattr(item, "head_side"):
                    item.head_side = item_data["head_side"]
                if "double_arrow_offset" in item_data and hasattr(
                    item, "double_arrow_offset"
                ):
                    item.double_arrow_offset = item_data["double_arrow_offset"]
                if "cross_size" in item_data and hasattr(item, "cross_size"):
                    item.cross_size = item_data["cross_size"]
                item.sync_handles()  # Ensure handles match loaded data

        elif item_type in ["curved_double", "curved_fish", "curved_single"]:
            dx = item_data["end_x"] - item_data["start_x"]
            dy = item_data["end_y"] - item_data["start_y"]
            is_fish = item_type in ["curved_fish", "curved_single"]
            item = ReactionCurvedArrowItem(
                QPointF(0, 0), QPointF(dx, dy), is_fish_hook=is_fish
            )
            item.setPos(item_data["start_x"], item_data["start_y"])
            control_p = _control_point(item_data)
            if control_p is not None:
                item.control_p = control_p
                item.sync_handles()
            if "color" in item_data:
                item.pen_color = QColor(item_data["color"])
            if "width" in item_data:
                item.pen_width = item_data["width"]
            if "head_size" in item_data:
                item.head_size = item_data["head_size"]
            if "head_angle" in item_data:
                item.head_angle = item_data["head_angle"]
            if "head_style" in item_data:
                item.head_style = item_data["head_style"]
            if "head_concavity" in item_data and hasattr(item, "head_concavity"):
                item.head_concavity = item_data["head_concavity"]
            if "head_side" in item_data and hasattr(item, "head_side"):
                item.head_side = item_data["head_side"]
            if "head_at" in item_data and hasattr(item, "head_at"):
                item.head_at = item_data["head_at"]
            if "curvature" in item_data:
                item.curvature = item_data["curvature"]
            item.sync_handles()

        elif item_type == "arrow_dashed":
            dx = item_data["end_x"] - item_data["start_x"]
            dy = item_data["end_y"] - item_data["start_y"]
            item = ReactionDashedArrowItem(QPointF(0, 0), QPointF(dx, dy))
            item.setPos(item_data["start_x"], item_data["start_y"])
            if "color" in item_data:
                item.pen_color = QColor(item_data["color"])
            if "width" in item_data:
                item.pen_width = item_data["width"]
            if "head_style" in item_data:
                item.head_style = item_data["head_style"]
            if "head_size" in item_data:
                item.head_size = item_data["head_size"]
            if "head_angle" in item_data:
                item.head_angle = item_data["head_angle"]
            if "head_concavity" in item_data and hasattr(item, "head_concavity"):
                item.head_concavity = item_data["head_concavity"]
            if "head_side" in item_data and hasattr(item, "head_side"):
                item.head_side = item_data["head_side"]
            item.sync_handles()

        elif item_type == "line":
            dx = item_data["end_x"] - item_data["start_x"]
            dy = item_data["end_y"] - item_data["start_y"]
            item = ReactionLineItem(QPointF(0, 0), QPointF(dx, dy))
            item.setPos(item_data["start_x"], item_data["start_y"])
            if "color" in item_data:
                item.pen_color = QColor(item_data["color"])
            if "width" in item_data:
                item.pen_width = item_data["width"]
            if "line_style" in item_data:
                item.line_style = item_data["line_style"]
            item.sync_handles()

        elif item_type == "line_curved":
            dx = item_data["end_x"] - item_data["start_x"]
            dy = item_data["end_y"] - item_data["start_y"]
            item = ReactionCurvedLineItem(QPointF(0, 0), QPointF(dx, dy))
            item.setPos(item_data["start_x"], item_data["start_y"])
            if "color" in item_data:
                item.pen_color = QColor(item_data["color"])
            if "width" in item_data:
                item.pen_width = item_data["width"]
            if "line_style" in item_data:
                item.line_style = item_data["line_style"]
            control_p = _control_point(item_data)
            if control_p is not None:
                item.control_p = control_p
            if "curvature" in item_data:
                item.curvature = item_data["curvature"]
            item.sync_handles()

        elif item_type == "freehand":
            item = ReactionFreehandItem(QPointF(0, 0))
            item.setPos(item_data["x"], item_data["y"])
            if "color" in item_data:
                item.pen_color = QColor(item_data["color"])
            if "width" in item_data:
                item.pen_width = item_data["width"]

            raw_points = item_data.get("points", [])
            points = [QPointF(p[0], p[1]) for p in raw_points]
            item.set_points(points)

        elif item_type == "plus":
            item = ReactionPlusItem(QPointF(item_data["x"], item_data["y"]))
            if "color" in item_data:
                item.pen_color = QColor(item_data["color"])
            if "width" in item_data:
                item.pen_width = item_data["width"]
            if "size" in item_data:
                item.set_size(item_data["size"])

        elif item_type == "minus":
            item = ReactionMinusItem(QPointF(item_data["x"], item_data["y"]))
            if "color" in item_data:
                item.pen_color = QColor(item_data["color"])
            if "width" in item_data:
                item.pen_width = item_data["width"]
            if "size" in item_data:
                item.set_size(item_data["size"])

        elif item_type == "bracket":
            item = ReactionBracketItem(
                QPointF(item_data["x"], item_data["y"]),
                QPointF(
                    item_data["x"] + item_data["w"], item_data["y"] + item_data["h"]
                ),
            )
            if "color" in item_data:
                item.pen_color = QColor(item_data["color"])
            if "width" in item_data:
                item.pen_width = item_data["width"]
            if "bracket_type" in item_data:
                item.bracket_type = item_data["bracket_type"]
            if "line_style" in item_data:
                item.line_style = item_data["line_style"]

        elif item_type == "circle":
            item = ReactionCircleItem(
                QPointF(item_data["x"], item_data["y"]),
                QPointF(
                    item_data["x"] + item_data["w"], item_data["y"] + item_data["h"]
                ),
            )
            if "color" in item_data:
                item.pen_color = QColor(item_data["color"])
            if "width" in item_data:
                item.pen_width = item_data["width"]
            if "shape_type" in item_data:
                item.shape_type = item_data["shape_type"]
            if "line_style" in item_data:
                item.line_style = item_data["line_style"]
            if item_data.get("fill_color") is not None:
                item.fill_color = QColor(item_data["fill_color"])

        elif item_type == "text":
            item = ReactionTextItem(
                item_data["text"], QPointF(item_data["x"], item_data["y"])
            )
            if "html" in item_data:
                item.setHtml(item_data["html"])
            if "color" in item_data:
                item.setDefaultTextColor(QColor(item_data["color"]))
            if (
                "font_family" in item_data
            ):  # Apply font regardless of HTML to ensure defaults
                f = item.font()
                f.setFamily(item_data["font_family"])
                f.setPointSize(int(item_data.get("font_size", 14)))
                f.setBold(item_data.get("bold", False))
                f.setItalic(item_data.get("italic", False))
                f.setUnderline(item_data.get("underline", False))
                item.setFont(f)

        if item:
            if "rotation" in item_data:
                item.setRotation(item_data["rotation"])
            if "group_id" in item_data:
                item.group_id = item_data["group_id"]
            main_window.scene.addItem(item)
            created_items.append(item)

    return created_items
