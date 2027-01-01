# -*- coding: utf-8 -*-
"""编辑器状态：当前画布、选中项、撤销 / 重做历史、正在进行的连续编辑。

所有修改都经过这里，界面只负责把用户操作翻译成 mutator；这样撤销、快捷键、
属性栏输入、拖动模块的行为才能保持一致。
"""
from __future__ import annotations

import copy

from PySide6.QtCore import QObject, Signal

from . import model as M


class EditorStore(QObject):
    # reason: load / restore / structure / property / geometry / name / layer / all
    changed = Signal(str)
    selectionChanged = Signal()
    historyChanged = Signal()

    def __init__(self, doc: dict | None = None, parent=None):
        super().__init__(parent)
        self.doc = M.normalise_document(doc) if doc is not None else M.create_blank_document()
        self.selection: list[str] = []
        # v1.14.0：组内“单独编辑”模式。仅此成员进入普通单选状态，可单独改属性/拖动/缩放；
        # groupId 保留。普通 set_selection / 新建编辑都会清除该状态并恢复整组选择。
        self.solo_group_member: str | None = None
        self.past: list[dict] = []
        self.future: list[dict] = []
        self.active_edit: dict | None = None
        self.project_id: str | None = None
        self.dirty: bool = False
        self.save_status: str = "new"
        self.history_limit = 100

    # ------------------------------------------------------------------ 生命周期
    def load(self, doc: dict, project_id: str | None = None, dirty: bool = False, save_status: str = "new") -> None:
        self.doc = M.normalise_document(copy.deepcopy(doc))
        self.selection = []
        self.solo_group_member = None
        self.past = []
        self.future = []
        self.active_edit = None
        self.project_id = project_id
        self.dirty = dirty
        self.save_status = save_status
        self.changed.emit("load")
        self.selectionChanged.emit()
        self.historyChanged.emit()

    def _valid_ids(self, ids) -> list[str]:
        existing = {n["id"] for n in self.doc["nodes"]}
        out = []
        for node_id in ids or []:
            if node_id in existing and node_id not in out:
                out.append(node_id)
        # 组合是选择单位：点中/框选/粘贴到任一成员时，选区自动补上同组全部成员。
        return M.expand_group_ids(self.doc, out)

    def set_selection(self, ids, emit: bool = True) -> bool:
        was_solo = self.solo_group_member is not None
        self.solo_group_member = None
        clean = self._valid_ids(ids)
        if clean == self.selection:
            if was_solo and emit:
                self.selectionChanged.emit()
            return False
        self.selection = clean
        if emit:
            self.selectionChanged.emit()
        return True

    def edit_group_member(self, node_id: str) -> bool:
        """进入组合成员的单独编辑：只选该成员，不拆组、不改 groupId。"""
        node = self.node(node_id)
        if node is None or not node.get("groupId"):
            return False
        if self.solo_group_member == node_id and self.selection == [node_id]:
            return False
        self.finish_edit()
        self.solo_group_member = node_id
        self.selection = [node_id]
        self.selectionChanged.emit()
        return True

    def exit_group_member_edit(self) -> bool:
        """结束单独编辑并选回完整组合；若成员已不存在，则回退到有效选区。"""
        if self.solo_group_member is None:
            return False
        self.finish_edit()
        node_id = self.solo_group_member
        self.solo_group_member = None
        if self.node(node_id) is None:
            self.selection = []
            self.selectionChanged.emit()
            return True
        if self._valid_ids([node_id]) == self.selection:
            self.selectionChanged.emit()
        else:
            self.set_selection([node_id])
        return True

    def toggle_selection(self, node_id: str) -> None:
        node = self.node(node_id)
        members = {item["id"] for item in M.group_members(self.doc, node.get("groupId", ""))} if node else set()
        if not members:
            members = {node_id}
        if members.issubset(set(self.selection)):
            self.set_selection([i for i in self.selection if i not in members])
        else:
            self.set_selection(self.selection + [node_id])

    def selected_nodes(self) -> list[dict]:
        wanted = set(self.selection)
        return [n for n in self.doc["nodes"] if n["id"] in wanted]

    def node(self, node_id: str):
        return M.get_node(self.doc, node_id)

    def snapshot(self) -> dict:
        return M.snapshot(self.doc)

    # ------------------------------------------------------------------ 历史
    def _push(self, doc, selection, label: str) -> None:
        self.past.append({"doc": doc, "selection": list(selection), "label": label})
        if len(self.past) > self.history_limit:
            self.past = self.past[-self.history_limit:]
        self.future = []
        self.historyChanged.emit()

    def begin_edit(self, key: str, label: str) -> None:
        if self.active_edit and self.active_edit["key"] == key:
            return
        if self.active_edit:
            self.finish_edit()
        self.active_edit = {
            "key": key,
            "label": label,
            "before": self.snapshot(),
            "selection": list(self.selection),
            # v1.9.2：本次连续编辑中途是否发过变化；回到起点时文档等于 before，
            # live_edit 仍必须发出 changed 让最后一帧重绘，否则画面停在上一格直到点击。
            "changed": False,
        }

    def live_edit(self, mutator, *, key: str | None = None, label: str = "编辑属性", reason: str = "property") -> bool:
        """连续编辑中的一次修改（打字、拖动、滑杆…），不逐次写历史。"""
        if key is not None:
            self.begin_edit(key, label)
        elif self.active_edit is None:
            self.begin_edit("auto", label)
        before = self.active_edit["before"]
        mutator(self.doc)
        if self.doc == before:
            # 滚下去再滚回原位置、把模块拖回原位、滑杆拉回起点时，状态已从上一帧
            # 回到基线。文档无需新历史，但必须通知画布重绘最后一帧。连续同值调用不重复通知。
            if not self.active_edit["changed"]:
                return False
            self.active_edit["changed"] = False
            self.changed.emit(reason)
            return True
        self.active_edit["changed"] = True
        self.dirty = True
        self.changed.emit(reason)
        return True

    def finish_edit(self) -> bool:
        active = self.active_edit
        if not active:
            return False
        self.active_edit = None
        if self.doc != active["before"]:
            self._push(active["before"], active["selection"], active["label"])
            return True
        return False

    def mutate(self, mutator, label: str, *, selection=None, reason: str = "property") -> bool:
        """一次性原子修改：自动记录一步撤销。返回是否有变化。"""
        self.finish_edit()
        before = self.snapshot()
        before_sel = list(self.selection)
        mutator(self.doc)
        if self.doc == before:
            return False
        sel_changed = False
        was_solo = self.solo_group_member is not None
        if selection is not None:
            self.solo_group_member = None
            wanted = self._valid_ids(selection)
            sel_changed = wanted != self.selection or was_solo
            self.selection = wanted
        self._push(before, before_sel, label)
        self.dirty = True
        self.changed.emit(reason)
        if sel_changed:
            self.selectionChanged.emit()
        return True

    @property
    def can_undo(self) -> bool:
        return bool(self.past)

    @property
    def can_redo(self) -> bool:
        return bool(self.future)

    @property
    def undo_label(self) -> str:
        """下一步「撤销」会撤掉的动作名；没有历史时为空串。"""
        return str(self.past[-1].get("label", "")) if self.past else ""

    @property
    def redo_label(self) -> str:
        """下一步「重做」会恢复的动作名；没有历史时为空串。"""
        return str(self.future[-1].get("label", "")) if self.future else ""

    def undo(self) -> bool:
        self.finish_edit()
        if not self.past:
            return False
        entry = self.past.pop()
        old_selection = list(self.selection)
        was_solo = self.solo_group_member is not None
        self.future.append({"doc": self.snapshot(), "selection": old_selection, "label": entry["label"]})
        self.doc = entry["doc"]
        self.solo_group_member = None
        self.selection = self._valid_ids(entry["selection"])
        self.active_edit = None
        self.dirty = True
        self.changed.emit("restore")
        # 只有选择真的变了才发 selectionChanged：否则右侧属性栏会因 restore + selectionChanged
        # 被重建两遍，图层列表也会无意义地销毁重建，用户能看到一闪而过的重绘。
        if self.selection != old_selection or was_solo:
            self.selectionChanged.emit()
        self.historyChanged.emit()
        return True

    def redo(self) -> bool:
        self.finish_edit()
        if not self.future:
            return False
        entry = self.future.pop()
        old_selection = list(self.selection)
        was_solo = self.solo_group_member is not None
        self.past.append({"doc": self.snapshot(), "selection": old_selection, "label": entry["label"]})
        self.doc = entry["doc"]
        self.solo_group_member = None
        self.selection = self._valid_ids(entry["selection"])
        self.active_edit = None
        self.dirty = True
        self.changed.emit("restore")
        if self.selection != old_selection or was_solo:
            self.selectionChanged.emit()
        self.historyChanged.emit()
        return True

    # ------------------------------------------------------------------ 保存状态
    def set_persistence(self, *, project_id=..., dirty=..., save_status: str | None = None) -> None:
        if project_id is not ...:
            self.project_id = project_id
        if dirty is not ...:
            self.dirty = bool(dirty)
        if save_status is not None:
            self.save_status = save_status

    def set_updated_at(self, stamp: str) -> None:
        self.doc["meta"]["updatedAt"] = stamp
