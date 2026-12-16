"""
tests/test_v410_bugfixes.py -- regression tests for the 4.1.0 fixes.

Each test pins observable state (what the undo stack, an item or a dialog ends
up holding), because the Qt stubs accept any call and would let a test that
only checks "was called" pass against the old behaviour.
"""

from unittest.mock import MagicMock

from PySide6.QtCore import QPointF

import reaction_sketcher.patcher as patcher_mod
from reaction_sketcher.items import (
    ReactionArrowItem,
    ReactionDashedArrowItem,
    ReactionEquilibriumArrowItem,
    ReactionPlusItem,
    ReactionResonanceArrowItem,
    ReactionRetroArrowItem,
)
from reaction_sketcher.items import ReactionTextItem
from reaction_sketcher.mode_manager import ModeManager
from reaction_sketcher.patcher import apply_core_patches
from tests.rs_fakes import FakeAppState, FakeAtomItem, FakeBondItem, FakeMainWindow


def make_mm(with_toolbar=False):
    mw = FakeMainWindow()
    mw.edit_actions_manager.clean_up_2d_structure = MagicMock()
    context = MagicMock()
    mgr = ModeManager(mw, context)
    if with_toolbar:
        mgr.setup_toolbar()
    return mgr, mw, context


def add_arrow(mw, cls=ReactionArrowItem):
    item = cls(QPointF(0, 0), QPointF(50, 0))
    mw.scene.addItem(item)
    item.setSelected(True)
    return item


def add_text(mw):
    item = ReactionTextItem("Hello", QPointF(0, 0))
    mw.scene.addItem(item)
    item.setSelected(True)
    return item


def make_mw_with_atoms():
    mw = FakeMainWindow()
    a1 = FakeAtomItem(1, "C")
    a2 = FakeAtomItem(2, "O")
    a1.setPos(QPointF(0, 0))
    a2.setPos(QPointF(10, 0))
    bond = FakeBondItem(a1, a2, order=1)
    for it in (a1, a2, bond):
        mw.scene.addItem(it)
    mw.scene.atom_items = {1: a1, 2: a2}
    mw.scene.bond_items = {(1, 2): bond}
    mw.scene._next_atom_id = 3
    mw.state_manager.data.atoms = {
        1: {"symbol": "C", "pos": [0, 0], "charge": 0, "radical": 0},
        2: {"symbol": "O", "pos": [10, 0], "charge": 0, "radical": 0},
    }
    mw.state_manager.data.bonds = {(1, 2): {"order": 1, "stereo": 0}}
    mw.state_manager.data.next_atom_id = 3
    return mw, a1, a2, bond


def apply_patches_ctx(mw, context=None):
    apply_core_patches(mw, context=context)
    return mw


def _record_groups_on_push(mw, items):
    """Make push_undo_state record each item's group_id at the moment it runs."""
    seen = []

    def push():
        seen.append([getattr(i, "group_id", None) for i in items])

    mw.edit_actions_manager.push_undo_state = push
    return seen


# ---------------------------------------------------------------------------
# Undo is recorded after the change, not before it
# ---------------------------------------------------------------------------


class TestUndoRecordedAfterChange:
    def test_group_pushes_the_grouped_state(self):
        mgr, mw, ctx = make_mm(with_toolbar=True)
        mgr.interaction_handler = MagicMock()
        a1, a2 = FakeAtomItem(1), FakeAtomItem(2)
        for a in (a1, a2):
            mw.scene.addItem(a)
            a.setSelected(True)
        seen = _record_groups_on_push(mw, [a1, a2])
        mgr.group_selected_items()
        assert seen and seen[-1][0] is not None
        assert seen[-1][0] == seen[-1][1]

    def test_ungroup_pushes_the_ungrouped_state(self):
        mgr, mw, ctx = make_mm(with_toolbar=True)
        mgr.interaction_handler = MagicMock()
        a1, a2 = FakeAtomItem(1), FakeAtomItem(2)
        for a in (a1, a2):
            mw.scene.addItem(a)
            a.setSelected(True)
        mgr.group_selected_items()
        seen = _record_groups_on_push(mw, [a1, a2])
        mgr.ungroup_selected_items()
        assert seen and seen[-1] == [None, None]

    def test_sign_size_change_prepares_geometry(self, monkeypatch):
        mgr, mw, ctx = make_mm(with_toolbar=True)
        plus = ReactionPlusItem(QPointF(0, 0))
        mw.scene.addItem(plus)
        plus.setSelected(True)
        sizes_when_prepared = []
        monkeypatch.setattr(
            plus,
            "prepareGeometryChange",
            lambda: sizes_when_prepared.append(plus.size),
            raising=False,
        )
        old = plus.size
        mgr.set_sign_size(old + 12)
        assert sizes_when_prepared == [old]
        assert plus.size == old + 12


# ---------------------------------------------------------------------------
# Converting an arrow's type keeps where it is and which group it is in
# ---------------------------------------------------------------------------


class TestHeadStyleConversion:
    def test_conversion_keeps_position_rotation_and_group(self):
        mgr, mw, ctx = make_mm(with_toolbar=True)
        mgr.interaction_handler = MagicMock()
        arrow = add_arrow(mw, cls=ReactionArrowItem)
        arrow.setPos(QPointF(30, 40))
        arrow.setRotation(15)
        arrow.group_id = "g1"
        mgr.set_head_style("arrow_dashed", "triangle")
        converted = [
            i for i in mw.scene.items() if isinstance(i, ReactionDashedArrowItem)
        ]
        assert len(converted) == 1
        new = converted[0]
        assert (new.pos().x(), new.pos().y()) == (30, 40)
        assert new.rotation() == 15
        assert new.group_id == "g1"
        assert arrow not in mw.scene.items()


# ---------------------------------------------------------------------------
# Ctrl+G / Ctrl+U
# ---------------------------------------------------------------------------


class TestGroupShortcuts:
    def test_ctrl_g_does_nothing_outside_reaction_mode(self, monkeypatch):
        mgr, mw, ctx = make_mm()
        mgr.is_reaction_mode = False
        calls = []
        monkeypatch.setattr(mgr, "group_selected_items", lambda: calls.append(1))
        mgr._on_group_shortcut()
        assert calls == []

    def test_ctrl_g_groups_in_reaction_mode(self, monkeypatch):
        mgr, mw, ctx = make_mm()
        mgr.is_reaction_mode = True
        calls = []
        monkeypatch.setattr(mgr, "group_selected_items", lambda: calls.append(1))
        mgr._on_group_shortcut()
        assert calls == [1]

    def test_ctrl_u_ungroups_when_not_editing_text(self, monkeypatch):
        mgr, mw, ctx = make_mm()
        mgr.is_reaction_mode = True
        calls = []
        monkeypatch.setattr(mgr, "_editing_text_item", lambda: None)
        monkeypatch.setattr(
            mgr, "ungroup_selected_items", lambda: calls.append("ungroup")
        )
        monkeypatch.setattr(mgr, "apply_text_style", lambda s: calls.append(s))
        mgr._on_ungroup_shortcut()
        assert calls == ["ungroup"]

    def test_ctrl_u_underlines_while_editing_text(self, monkeypatch):
        mgr, mw, ctx = make_mm()
        mgr.is_reaction_mode = True
        calls = []
        monkeypatch.setattr(mgr, "_editing_text_item", lambda: object())
        monkeypatch.setattr(
            mgr, "ungroup_selected_items", lambda: calls.append("ungroup")
        )
        monkeypatch.setattr(mgr, "apply_text_style", lambda s: calls.append(s))
        mgr._on_ungroup_shortcut()
        assert calls == ["underline"]

    def test_ctrl_u_does_nothing_outside_reaction_mode(self, monkeypatch):
        mgr, mw, ctx = make_mm()
        mgr.is_reaction_mode = False
        calls = []
        monkeypatch.setattr(mgr, "_editing_text_item", lambda: None)
        monkeypatch.setattr(
            mgr, "ungroup_selected_items", lambda: calls.append("ungroup")
        )
        mgr._on_ungroup_shortcut()
        assert calls == []


# ---------------------------------------------------------------------------
# Advanced settings and defaults
# ---------------------------------------------------------------------------


class TestAdvancedSettings:
    def test_no_selection_tells_the_user(self):
        mgr, mw, ctx = make_mm()
        mw.scene.clearSelection()
        mgr.open_advanced_settings()
        messages = [c.args[0] for c in ctx.show_status_message.call_args_list]
        assert any("Select an item" in m for m in messages)


# ---------------------------------------------------------------------------
# Patched push_undo_state
# ---------------------------------------------------------------------------


class TestPushUndoState:
    def test_core_restoring_flag_skips(self):
        mw, *_ = make_mw_with_atoms()
        apply_patches_ctx(mw)
        mw.edit_actions_manager.is_restoring_state = True
        mw.edit_actions_manager.push_undo_state()
        assert mw.edit_actions_manager.undo_stack == []

    def test_undo_stack_is_capped(self):
        mw, *_ = make_mw_with_atoms()
        apply_patches_ctx(mw)
        cap = patcher_mod._UNDO_STACK_MAX_DEPTH
        mw.edit_actions_manager.undo_stack = [{"n": i} for i in range(cap)]
        mw.edit_actions_manager.push_undo_state()
        stack = mw.edit_actions_manager.undo_stack
        assert len(stack) == cap
        assert stack[0] == {"n": 1}

    def test_atom_rs_change_is_not_deduplicated(self):
        mw, *_ = make_mw_with_atoms()
        apply_patches_ctx(mw)
        mw.edit_actions_manager.push_undo_state()
        atoms = mw.state_manager.data.atoms
        atoms[1] = {**atoms[1], "rs": {"color": "#ff0000"}}
        mw.edit_actions_manager.push_undo_state()
        assert len(mw.edit_actions_manager.undo_stack) == 2


# ---------------------------------------------------------------------------
# New/Open with a sketch that has no atoms
# ---------------------------------------------------------------------------


class TestCheckUnsavedChanges:
    def _install(self, monkeypatch):
        original_calls = []

        def check_unsaved_changes(self):
            original_calls.append(self)
            return True

        monkeypatch.setattr(
            FakeAppState, "check_unsaved_changes", check_unsaved_changes, raising=False
        )
        return original_calls

    def test_reaction_only_sketch_asks_before_discarding(self, monkeypatch):
        original_calls = self._install(monkeypatch)
        mw, *_ = make_mw_with_atoms()
        apply_patches_ctx(mw)
        try:
            mw.state_manager.data.atoms = {}
            mw.state_manager.has_unsaved_changes = True
            mw.scene.addItem(ReactionArrowItem(QPointF(0, 0), QPointF(40, 0)))
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.question.reset_mock()
            QMessageBox.question.return_value = QMessageBox.StandardButton.Cancel
            assert mw.state_manager.check_unsaved_changes() is False
            assert QMessageBox.question.called
            assert original_calls == []
        finally:
            patcher_mod.revert_core_patches()

    def test_molecule_uses_the_core_check(self, monkeypatch):
        original_calls = self._install(monkeypatch)
        mw, *_ = make_mw_with_atoms()
        apply_patches_ctx(mw)
        try:
            mw.state_manager.has_unsaved_changes = True
            assert mw.state_manager.check_unsaved_changes() is True
            assert original_calls == [mw.state_manager]
        finally:
            patcher_mod.revert_core_patches()


# ---------------------------------------------------------------------------
# Item-level fixes
# ---------------------------------------------------------------------------


class TestItemFixes:
    def test_resonance_harpoon_flip_moves_the_barb(self):
        item = ReactionResonanceArrowItem(QPointF(0, 0), QPointF(100, 0))
        item.head_style = "harpoon"
        item.head_side = -1
        item.sync_handles()
        before = item.h_head.pos()
        item.head_side = 1
        item.sync_handles()
        after = item.h_head.pos()
        assert abs(before.y() + after.y()) < 1e-9
        assert before.y() != 0

    def test_retro_arrow_concavity_handle_changes_concavity(self):
        item = ReactionRetroArrowItem(QPointF(0, 0), QPointF(100, 0))
        item.head_size = 20.0
        item.head_concavity = 1.0
        item.h_concavity.setPos(QPointF(90, 0))  # 10 px behind the tip
        item.on_handle_moved(item.h_concavity)
        assert abs(item.head_concavity - 0.5) < 1e-9

    def test_equilibrium_handles_follow_its_own_defaults(self):
        item = ReactionEquilibriumArrowItem(QPointF(0, 0), QPointF(100, 0))
        placed = item.h_head.pos()
        item.sync_handles()
        assert (placed.x(), placed.y()) == (
            item.h_head.pos().x(),
            item.h_head.pos().y(),
        )

    def test_flip_barb_records_an_undo_step(self, monkeypatch):
        import PySide6.QtWidgets as qtw

        item = ReactionArrowItem(QPointF(0, 0), QPointF(50, 0))
        item.head_style = "harpoon"
        item.head_side = 1
        action = MagicMock()
        menu = MagicMock()
        menu.addAction.return_value = action
        menu.exec.return_value = action
        monkeypatch.setattr(qtw, "QMenu", MagicMock(return_value=menu))
        mw = MagicMock()
        view = MagicMock()
        view.window.return_value = mw
        scene = MagicMock()
        scene.views.return_value = [view]
        item.scene = lambda: scene
        item.contextMenuEvent(MagicMock())
        assert item.head_side == -1
        assert mw.edit_actions_manager.push_undo_state.call_count == 1


class TestTextStyle:
    def test_text_style_pushes_after_the_change(self, monkeypatch):
        mgr, mw, ctx = make_mm(with_toolbar=True)
        text = add_text(mw)
        order = []
        monkeypatch.setattr(
            mw.edit_actions_manager,
            "push_undo_state",
            lambda: order.append("push"),
        )
        real_set = text.setTextCursor

        def set_cursor(cursor):
            order.append("format")
            real_set(cursor)

        monkeypatch.setattr(text, "setTextCursor", set_cursor, raising=False)
        mgr.apply_text_style("bold")
        assert order == ["format", "push"]
