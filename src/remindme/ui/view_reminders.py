"""View Reminders: Overdue, Upcoming and Completed, with Edit, Done, Reschedule and Delete.

Completed reminders are read-only apart from Reopen and Delete (D14). Delete offers Undo for
about 8 seconds. The window holds no rules: every action goes through `ReminderService`, and
the lists refresh on its `changed` signal. See docs/ARCHITECTURE.md section 10.
"""

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from remindme.domain.clock import Clock
from remindme.domain.errors import ReminderNotFound, RuleViolation
from remindme.domain.models import Reminder
from remindme.services.reminder_service import ReminderService
from remindme.ui.formatting import describe_overdue, format_when
from remindme.ui.reminder_dialog import ask_due_at, ask_title_and_due_at
from remindme.ui.reschedule_menu import PickDueAt, RescheduleMenu
from remindme.ui.window_utils import bring_to_front

UNDO_MS = 8000
REFRESH_MS = 30_000  # upcoming reminders move to Overdue as time passes
COMPLETED_PAGE = 200

# (parent, caption, title, due_at) -> (title, due_at), or None when cancelled
AskEdit = Callable[[QWidget | None, str, str, int], tuple[str, int] | None]

OVERDUE, UPCOMING, COMPLETED = range(3)


def _tree(headers: list[str]) -> QTreeWidget:
    tree = QTreeWidget()
    tree.setHeaderLabels(headers)
    tree.setRootIsDecorated(False)
    tree.setUniformRowHeights(True)
    tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    tree.header().setStretchLastSection(False)
    tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
    return tree


class ViewRemindersWindow(QWidget):
    def __init__(
        self,
        service: ReminderService,
        clock: Clock,
        parent: QWidget | None = None,
        pick: PickDueAt = ask_due_at,
        ask_edit: AskEdit = ask_title_and_due_at,
    ):
        super().__init__(parent)
        self.setWindowTitle("View Reminders")
        self.resize(560, 420)
        self._service = service
        self._clock = clock
        self._pick = pick
        self._ask_edit = ask_edit
        self._completed_limit = COMPLETED_PAGE
        self._undo_id: int | None = None
        self._has_more_completed = False

        self.trees = [
            _tree(["Title", "Was due"]),
            _tree(["Title", "Due"]),
            _tree(["Title", "Completed"]),
        ]
        self.tabs = QTabWidget()
        for tree, name in zip(self.trees, ["Overdue", "Upcoming", "Completed"], strict=True):
            self.tabs.addTab(tree, name)
            tree.itemSelectionChanged.connect(self._update_buttons)
            tree.itemDoubleClicked.connect(lambda *_: self._on_double_click())
        self.tabs.currentChanged.connect(self._update_buttons)

        self.edit_button = QPushButton("Edit…")
        self.edit_button.clicked.connect(self.edit_selected)
        self.done_button = QPushButton("Done")
        self.done_button.clicked.connect(self.complete_selected)
        self.reschedule_button = QPushButton("Reschedule")
        self.reschedule_menu = RescheduleMenu(clock, self, pick)
        self.reschedule_menu.snoozed.connect(self._snooze_selected)
        self.reschedule_menu.rescheduled.connect(self._reschedule_selected)
        self.reschedule_button.setMenu(self.reschedule_menu)
        self.reopen_button = QPushButton("Reopen…")
        self.reopen_button.clicked.connect(self.reopen_selected)
        self.delete_button = QPushButton("Delete")
        self.delete_button.clicked.connect(self.delete_selected)
        self.show_more_button = QPushButton("Show more")
        self.show_more_button.clicked.connect(self._show_more)
        for button in self._buttons():
            button.setAutoDefault(False)

        actions = QHBoxLayout()
        for button in self._buttons():
            actions.addWidget(button)
        actions.addStretch(1)

        self.message = QLabel()
        self.message.setWordWrap(True)
        self.undo_label = QLabel()
        self.undo_button = QPushButton("Undo")
        self.undo_button.setAutoDefault(False)
        self.undo_button.clicked.connect(self.undo_delete)
        undo_row = QHBoxLayout()
        undo_row.addWidget(self.undo_label, 1)
        undo_row.addWidget(self.undo_button)
        self._undo_timer = QTimer(self)
        self._undo_timer.setSingleShot(True)
        self._undo_timer.setInterval(UNDO_MS)
        self._undo_timer.timeout.connect(self._hide_undo)

        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(actions)
        layout.addWidget(self.message)
        layout.addLayout(undo_row)
        self._hide_undo()

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(REFRESH_MS)
        self._refresh_timer.timeout.connect(self.refresh)

        service.changed.connect(lambda *_: self.refresh())
        self.refresh()

    def _buttons(self) -> list[QPushButton]:
        return [
            self.edit_button,
            self.done_button,
            self.reschedule_button,
            self.reopen_button,
            self.delete_button,
            self.show_more_button,
        ]

    # -- showing -----------------------------------------------------------------------------

    def open(self) -> None:
        """Show and focus: always opened by the user, so taking focus is expected."""
        self.refresh()
        if not self.isVisible():
            has_overdue = self.trees[OVERDUE].topLevelItemCount() > 0
            self.tabs.setCurrentIndex(OVERDUE if has_overdue else UPCOMING)
        bring_to_front(self)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._refresh_timer.start()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._refresh_timer.stop()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        if event.key() == Qt.Key.Key_Delete:
            self.delete_selected()
            return
        super().keyPressEvent(event)

    # -- lists -------------------------------------------------------------------------------

    def refresh(self) -> None:
        now = self._clock.now()
        overdue = self._service.list_overdue()
        upcoming = self._service.list_upcoming()
        completed = self._service.list_completed(self._completed_limit)

        self._fill(
            self.trees[OVERDUE],
            overdue,
            lambda r: f"{format_when(r.due_at, now)} · {describe_overdue(now - r.due_at)}",
        )
        self._fill(self.trees[UPCOMING], upcoming, lambda r: format_when(r.due_at, now))
        self._fill(
            self.trees[COMPLETED], completed, lambda r: format_when(r.completed_at or 0, now)
        )
        self.tabs.setTabText(OVERDUE, f"Overdue ({len(overdue)})" if overdue else "Overdue")
        self.tabs.setTabText(UPCOMING, f"Upcoming ({len(upcoming)})")
        self._has_more_completed = len(completed) >= self._completed_limit
        self._update_buttons()

    def _fill(self, tree: QTreeWidget, reminders: list[Reminder], when) -> None:
        selected = self._id_of(tree.currentItem())
        tree.clear()
        for reminder in reminders:
            item = QTreeWidgetItem([reminder.title, when(reminder)])
            item.setData(0, Qt.ItemDataRole.UserRole, reminder.id)
            item.setToolTip(0, reminder.title)
            tree.addTopLevelItem(item)
            if reminder.id == selected:
                tree.setCurrentItem(item)

    @staticmethod
    def _id_of(item: QTreeWidgetItem | None) -> int | None:
        return None if item is None else item.data(0, Qt.ItemDataRole.UserRole)

    def selected_id(self) -> int | None:
        tree = self.trees[self.tabs.currentIndex()]
        return self._id_of(tree.currentItem()) if tree.selectedItems() else None

    def select(self, tab: int, reminder_id: int) -> None:
        """Select a reminder's row (used by tests and after opening from elsewhere)."""
        self.tabs.setCurrentIndex(tab)
        tree = self.trees[tab]
        for i in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(i)
            if self._id_of(item) == reminder_id:
                tree.setCurrentItem(item)
                item.setSelected(True)

    def _update_buttons(self) -> None:
        tab = self.tabs.currentIndex()
        has_selection = self.selected_id() is not None
        pending = tab in (OVERDUE, UPCOMING)
        for button in (self.edit_button, self.done_button, self.reschedule_button):
            button.setVisible(pending)
            button.setEnabled(has_selection)
        self.reopen_button.setVisible(not pending)
        self.reopen_button.setEnabled(has_selection)
        self.delete_button.setEnabled(has_selection)
        self.show_more_button.setVisible(tab == COMPLETED and self._has_more_completed)

    def _show_more(self) -> None:
        self._completed_limit += COMPLETED_PAGE
        self.refresh()

    # -- actions -----------------------------------------------------------------------------

    def _act(self, action) -> bool:
        try:
            action()
        except (RuleViolation, ReminderNotFound) as exc:
            self.message.setText(str(exc))
            return False
        self.message.clear()
        return True

    def _on_double_click(self) -> None:
        if self.tabs.currentIndex() == COMPLETED:
            self.reopen_selected()
        else:
            self.edit_selected()

    def edit_selected(self) -> None:
        reminder_id = self.selected_id()
        if reminder_id is None or self.tabs.currentIndex() == COMPLETED:
            return
        current = self._service.get(reminder_id)
        answer = self._ask_edit(self, "Edit reminder", current.title, current.due_at)
        if answer is None:
            return
        title, due_at = answer
        # The dialog works in whole minutes: an untouched time means "keep the time", which
        # also lets an overdue reminder's title be fixed without choosing a new time.
        new_title = None if title == current.title else title
        new_due = None if due_at == current.due_at - current.due_at % 60 else due_at
        if new_title is None and new_due is None:
            return  # OK pressed without changes
        self._act(lambda: self._service.update(reminder_id, title=new_title, due_at=new_due))

    def complete_selected(self) -> None:
        reminder_id = self.selected_id()
        if reminder_id is not None:
            self._act(lambda: self._service.complete(reminder_id))

    def _snooze_selected(self, seconds: int) -> None:
        reminder_id = self.selected_id()
        if reminder_id is not None:
            self._act(lambda: self._service.snooze(reminder_id, seconds))

    def _reschedule_selected(self, due_at: int) -> None:
        reminder_id = self.selected_id()
        if reminder_id is not None:
            self._act(lambda: self._service.reschedule(reminder_id, due_at))

    def reopen_selected(self) -> None:
        reminder_id = self.selected_id()
        if reminder_id is None or self.tabs.currentIndex() != COMPLETED:
            return
        due_at = self._pick(self, "Reopen with a new time", self._clock.now() + 3600)
        if due_at is not None:
            self._act(lambda: self._service.reopen(reminder_id, due_at))

    def delete_selected(self) -> None:
        reminder_id = self.selected_id()
        if reminder_id is None:
            return
        title = self._service.get(reminder_id).title
        if self._act(lambda: self._service.delete(reminder_id)):
            self._undo_id = reminder_id
            self.undo_label.setText(f"Deleted “{title}”.")
            self.undo_label.show()
            self.undo_button.show()
            self._undo_timer.start()

    def undo_delete(self) -> None:
        if self._undo_id is not None:
            reminder_id = self._undo_id
            self._act(lambda: self._service.restore(reminder_id))
        self._hide_undo()

    def _hide_undo(self) -> None:
        self._undo_id = None
        self._undo_timer.stop()
        self.undo_label.hide()
        self.undo_button.hide()
