#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["PyQt6", "rich"]
# ///
"""Show tabular data in a read-only desktop window.

Costs the calling conversation almost nothing: the table is drawn on screen by
this process, so nothing has to be echoed back through the agent's context.
Accepts the same inputs as table.py.
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from table import numeric_columns, parse_input  # noqa: E402

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QFont, QGuiApplication, QKeySequence, QShortcut  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QAbstractItemView, QApplication, QHeaderView, QLabel, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

def stylesheet(pt: int) -> str:
    """Scale the whole window off one font size, so zooming stays coherent."""
    return STYLESHEET_TEMPLATE.format(
        base=pt, title=round(pt * 1.6), hint=max(9, pt - 3),
        cell_pad=max(6, round(pt * 0.6)), head_pad=max(8, round(pt * 0.75)))


STYLESHEET_TEMPLATE = """
QWidget {{ background: #1e1f22; color: #e6e6e6; font-size: {base}pt; }}
QLabel#title {{ font-size: {title}pt; font-weight: 600;
                padding: 14px 16px 8px 16px; }}
QLabel#hint  {{ color: #8a8f98; font-size: {hint}pt;
                padding: 6px 16px 10px 16px; }}
QTableWidget {{
    background: #1e1f22;
    alternate-background-color: #24262a;
    gridline-color: #3a3d43;
    border: none;
    selection-background-color: #2f5d8a;
    selection-color: #ffffff;
}}
QHeaderView::section {{
    background: #2b2d31;
    color: #cfd3da;
    font-weight: 600;
    font-size: {base}pt;
    padding: {head_pad}px;
    border: none;
    border-right: 1px solid #3a3d43;
    border-bottom: 2px solid #4a4e56;
}}
QTableView::item {{ padding: {cell_pad}px {head_pad}px; }}
QScrollBar:vertical, QScrollBar:horizontal {{ background: #1e1f22;
                                              width: 12px; height: 12px; }}
QScrollBar::handle {{ background: #4a4e56; border-radius: 5px;
                      min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
"""


def build(headers, rows, title, wrap, pt):
    numeric = numeric_columns(headers, rows)

    page = QWidget()
    page.setWindowTitle(title or "Table")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)

    if title:
        label = QLabel(title)
        label.setObjectName("title")
        layout.addWidget(label)

    table = QTableWidget(len(rows), len(headers))
    table.setHorizontalHeaderLabels(headers)

    # Read-only by intent: this is a viewer, so nothing should look editable.
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
    table.setAlternatingRowColors(True)
    table.setShowGrid(True)
    table.setWordWrap(wrap)
    table.setSortingEnabled(False)  # enabled after fill, else it fights the fill
    table.verticalHeader().setVisible(False)

    mono = QFont("monospace")
    mono.setStyleHint(QFont.StyleHint.Monospace)
    mono.setPointSize(pt)

    for r, row in enumerate(rows):
        for c in range(len(headers)):
            value = row[c] if c < len(row) else ""
            item = QTableWidgetItem(value)
            if c in numeric:
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                      | Qt.AlignmentFlag.AlignVCenter)
                item.setFont(mono)
            else:
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft
                                      | Qt.AlignmentFlag.AlignTop)
            table.setItem(r, c, item)

    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    table.resizeColumnsToContents()
    # Keep any single column from eating the window; the rest stays readable.
    screen = QGuiApplication.primaryScreen().availableGeometry()
    cap = int(screen.width() * 0.45)
    for c in range(len(headers)):
        if table.columnWidth(c) > cap:
            table.setColumnWidth(c, cap)
    header.setStretchLastSection(True)
    if wrap:
        table.resizeRowsToContents()

    table.setSortingEnabled(True)
    layout.addWidget(table)

    hint = QLabel("click a header to sort · ctrl +/- resizes text · "
                  "ctrl+c copies selection as TSV · esc closes")
    hint.setObjectName("hint")
    layout.addWidget(hint)

    # Zoom, because the right font size depends on the display and the viewer's
    # eyes, not on anything this script can work out in advance.
    size = {"pt": pt}

    def zoom(delta: int) -> None:
        size["pt"] = max(7, min(32, size["pt"] + delta))
        page.setStyleSheet(stylesheet(size["pt"]))
        mono.setPointSize(size["pt"])
        for r in range(len(rows)):
            for c in numeric:
                if cell := table.item(r, c):
                    cell.setFont(mono)
        table.resizeColumnsToContents()
        for c in range(len(headers)):
            if table.columnWidth(c) > cap:
                table.setColumnWidth(c, cap)
        if wrap:
            table.resizeRowsToContents()

    for keys, delta in (("Ctrl+=", 1), ("Ctrl++", 1), ("Ctrl+-", -1)):
        QShortcut(QKeySequence(keys), page, lambda d=delta: zoom(d))

    def copy_selection() -> None:
        picked = table.selectedItems()
        if not picked:
            return
        by_row: dict[int, dict[int, str]] = {}
        for item in picked:
            by_row.setdefault(item.row(), {})[item.column()] = item.text()
        lines = ["\t".join(cols[c] for c in sorted(cols))
                 for _, cols in sorted(by_row.items())]
        QGuiApplication.clipboard().setText("\n".join(lines))

    QShortcut(QKeySequence.StandardKey.Copy, table, copy_selection)
    QShortcut(QKeySequence("Esc"), page, page.close)
    QShortcut(QKeySequence("Ctrl+W"), page, page.close)

    # Fit the window to the content, then to the screen, whichever is smaller.
    wanted = sum(table.columnWidth(c) for c in range(len(headers))) + 40
    rows_h = sum(table.rowHeight(r) for r in range(len(rows)))
    page.resize(min(wanted, int(screen.width() * 0.9)),
                min(rows_h + 190, int(screen.height() * 0.85)))
    return page


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", nargs="?", default="-")
    p.add_argument("--title")
    p.add_argument("--no-wrap", dest="wrap", action="store_false",
                   help="keep every row one line tall")
    p.add_argument("--font-size", type=int, default=16,
                   help="base point size; everything else scales off it "
                        "(default: 16, confirmed readable on a 40-row table)")
    args = p.parse_args()

    text = sys.stdin.read() if args.input == "-" else open(args.input).read()
    headers, rows, title = parse_input(text)
    if not rows:
        print("table_qt.py: no rows to show", file=sys.stderr)
        return 2

    app = QApplication(sys.argv)
    app.setStyleSheet(stylesheet(args.font_size))
    page = build(headers, rows, args.title or title, args.wrap, args.font_size)
    page.show()
    print(f"table_qt.py: showing {len(rows)} rows x {len(headers)} columns",
          flush=True)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
