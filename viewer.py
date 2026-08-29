#!/usr/bin/env python3
"""电子元件库 - PyQt6 可视化查看器"""

import sqlite3, sys, os
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QGridLayout,
    QLabel, QVBoxLayout, QHBoxLayout, QComboBox, QPushButton, QFrame, QDialog,
    QScrollArea, QInputDialog, QMessageBox, QLineEdit, QFormLayout)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inventory.db")

def query(sql, params=()):
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cur = conn.execute(sql, params)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def execute(sql, params=()):
    conn = sqlite3.connect(DB)
    cur = conn.execute(sql, params)
    conn.commit()
    conn.close()

def write_log(comp_id, name, action, change, before, after, box, row, col, note=""):
    execute("""INSERT INTO logs (component_id, component_name, action, qty_change,
               qty_before, qty_after, box_id, row_pos, col_pos, note, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,datetime('now','localtime'))""",
            (comp_id, name, action, change, before, after, box, row, col, note))

class StockDialog(QDialog):
    """入库/出库数量输入弹窗"""
    def __init__(self, comp, mode, parent=None):
        super().__init__(parent)
        self.comp = comp
        self.mode = mode  # 'in' or 'out'
        self.setWindowTitle("入库" if mode == 'in' else "出库")
        self.setMinimumWidth(300)

        layout = QFormLayout(self)

        name_label = QLabel(f"{comp['name']}\n{comp.get('spec','')}")
        name_label.setFont(QFont("Microsoft YaHei", 11))
        layout.addRow("元件:", name_label)

        stock_label = QLabel(f"当前库存: {comp['qty']}" if comp['qty'] >= 0 else "当前库存: 未盘点")
        layout.addRow(stock_label)

        self.qty_input = QLineEdit("1")
        self.qty_input.setFont(QFont("Microsoft YaHei", 14))
        self.qty_input.selectAll()
        layout.addRow("数量:", self.qty_input)

        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText("用途/备注（可选）")
        layout.addRow("备注:", self.note_input)

        btn_layout = QHBoxLayout()
        confirm_btn = QPushButton("确认入库" if mode == 'in' else "确认出库")
        confirm_btn.clicked.connect(self.do_action)
        confirm_btn.setStyleSheet("QPushButton { background:#28a745; color:white; padding:6px 20px; border-radius:4px; }" if mode == 'in'
                                  else "QPushButton { background:#dc3545; color:white; padding:6px 20px; border-radius:4px; }")
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)

        btn_layout.addWidget(cancel_btn)
        btn_layout.addWidget(confirm_btn)
        layout.addRow(btn_layout)

    def do_action(self):
        try:
            qty = int(self.qty_input.text())
        except ValueError:
            QMessageBox.warning(self, "错误", "请输入有效数字")
            return
        if qty <= 0:
            QMessageBox.warning(self, "错误", "数量必须大于0")
            return

        note = self.note_input.text()
        base = self.comp['qty'] if self.comp['qty'] >= 0 else 0  # -1 未盘点按 0 计算
        change = qty if self.mode == 'in' else -qty
        new_qty = base + change

        if new_qty < 0:
            QMessageBox.warning(self, "错误", f"库存不足！当前: {self.comp['qty'] if self.comp['qty'] >= 0 else '未盘点'}，需要: {qty}")
            return

        execute("UPDATE components SET qty=?, updated_at=datetime('now','localtime') WHERE id=?",
                (new_qty, self.comp['id']))
        write_log(self.comp['id'], self.comp['name'], self.mode, change,
                  self.comp['qty'], new_qty, self.comp['box_id'],
                  self.comp['row_pos'], self.comp['col_pos'], note)

        self.comp['qty'] = new_qty
        self.accept()

class DetailDialog(QDialog):
    """元件详情弹窗"""
    def __init__(self, comp, parent=None):
        super().__init__(parent)
        self.setWindowTitle(comp['name'])
        self.setStyleSheet("QDialog { background:white; }")

        layout = QVBoxLayout(self)

        name = QLabel(comp['name'])
        name.setFont(QFont("Microsoft YaHei", 16, QFont.Weight.Bold))
        layout.addWidget(name)

        lines = [
            ("规格", comp.get('spec', '')),
            ("封装", comp.get('package', '')),
            ("数量", f"{comp['qty']}" if comp['qty'] >= 0 else "未盘点"),
            ("分类", comp.get('cat', '')),
        ]
        for label, value in lines:
            if value:
                row = QHBoxLayout()
                lbl = QLabel(f"{label}: ")
                lbl.setStyleSheet("color:#666;")
                val = QLabel(value)
                val.setStyleSheet("color:#333;")
                row.addWidget(lbl)
                row.addWidget(val)
                row.addStretch()
                layout.addLayout(row)

        if comp.get('desc'):
            desc = QLabel(comp['desc'])
            desc.setWordWrap(True)
            desc.setStyleSheet("color:#666; font-size:10pt; margin-top:4px;")
            layout.addWidget(desc)

        btn = QPushButton("关闭")
        btn.clicked.connect(self.close)
        layout.addWidget(btn)

        self.adjustSize()

class SlotCell(QFrame):
    """单个元件槽位"""
    def __init__(self, comp=None, parent=None):
        super().__init__(parent)
        self.comp = comp
        self.setFrameStyle(QFrame.Shape.Box)
        self.setLineWidth(1)
        self.setMinimumSize(110, 80)
        self.setMaximumSize(150, 100)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(3, 2, 3, 2)
        layout.setSpacing(1)

        self.name_label = QLabel()
        self.name_label.setWordWrap(True)
        self.name_label.setFont(QFont("Microsoft YaHei", 7))
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name_label.setToolTip("点击查看详情")

        self.qty_label = QLabel()
        self.qty_label.setFont(QFont("Microsoft YaHei", 9, QFont.Weight.Bold))
        self.qty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(self.name_label)
        layout.addWidget(self.qty_label)

        # +/- 按钮
        if comp is not None:
            btn_layout = QHBoxLayout()
            btn_layout.setSpacing(2)

            btn_in = QPushButton("+")
            btn_in.setFixedSize(28, 20)
            btn_in.setFont(QFont("Microsoft YaHei", 10, QFont.Weight.Bold))
            btn_in.setStyleSheet("QPushButton { background:#28a745; color:white; border-radius:3px; padding:0; } QPushButton:hover { background:#218838; }")
            btn_in.setToolTip("入库")
            btn_in.clicked.connect(self.stock_in)

            btn_out = QPushButton("-")
            btn_out.setFixedSize(28, 20)
            btn_out.setFont(QFont("Microsoft YaHei", 10, QFont.Weight.Bold))
            btn_out.setStyleSheet("QPushButton { background:#dc3545; color:white; border-radius:3px; padding:0; } QPushButton:hover { background:#c82333; }")
            btn_out.setToolTip("出库")
            btn_out.clicked.connect(self.stock_out)

            btn_layout.addStretch()
            btn_layout.addWidget(btn_in)
            btn_layout.addWidget(btn_out)
            btn_layout.addStretch()
            layout.addLayout(btn_layout)

        self.update_display()

    def update_display(self):
        comp = self.comp
        if comp is None:
            self.setStyleSheet("SlotCell { background:#e8e8e8; border:1px solid #ccc; }")
            self.name_label.setText("空")
            self.name_label.setStyleSheet("color:#999;")
            self.qty_label.setText("")
        elif comp['qty'] == -1:
            self.setStyleSheet("SlotCell { background:#fff3cd; border:1px solid #ffc107; }")
            self.name_label.setText(comp['name'])
            self.name_label.setStyleSheet("color:#856404;")
            self.qty_label.setText("未盘点")
            self.qty_label.setStyleSheet("color:#856404; font-size:7pt;")
        elif comp['qty'] == 0:
            self.setStyleSheet("SlotCell { background:#f8d7da; border:1px solid #dc3545; }")
            self.name_label.setText(comp['name'])
            self.name_label.setStyleSheet("color:#721c24;")
            self.qty_label.setText("0")
            self.qty_label.setStyleSheet("color:#721c24;")
        else:
            self.setStyleSheet("SlotCell { background:#d4edda; border:1px solid #28a745; }")
            self.name_label.setText(comp['name'])
            self.name_label.setStyleSheet("color:#155724;")
            self.qty_label.setText(f"x{comp['qty']}")
            self.qty_label.setStyleSheet("color:#155724;")

    def stock_in(self):
        dlg = StockDialog(self.comp, 'in', self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.update_display()

    def stock_out(self):
        dlg = StockDialog(self.comp, 'out', self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.update_display()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            # 如果点在底部按钮区域(下20px)，不做弹窗
            if pos.y() < self.height() - 24:
                if self.comp:
                    DetailDialog(self.comp, self).exec()

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("电子元件库")
        self.resize(1200, 700)
        self.boxes = query("SELECT * FROM boxes ORDER BY id")
        self.build_ui()
        self.switch_box(0)

    def build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setSpacing(12)
        main_layout.setContentsMargins(16, 12, 16, 12)

        top = QHBoxLayout()
        title = QLabel("电子元件库")
        title.setFont(QFont("Microsoft YaHei", 18, QFont.Weight.Bold))
        top.addWidget(title)
        top.addStretch()

        self.box_selector = QComboBox()
        self.box_selector.setMinimumWidth(200)
        self.box_selector.setFont(QFont("Microsoft YaHei", 11))
        for i, b in enumerate(self.boxes):
            used = query("SELECT COUNT(*) AS n FROM components WHERE box_id=?", (b['id'],))[0]['n']
            total = b['rows'] * b['cols']
            self.box_selector.addItem(f"{b['name']} ({used}/{total})")
        self.box_selector.currentIndexChanged.connect(self.switch_box)
        top.addWidget(self.box_selector)

        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(lambda: self.switch_box(self.box_selector.currentIndex()))
        top.addWidget(refresh_btn)

        main_layout.addLayout(top)

        legend = QHBoxLayout()
        legend.addWidget(self._legend("有库存", "#d4edda", "#155724"))
        legend.addWidget(self._legend("未盘点", "#fff3cd", "#856404"))
        legend.addWidget(self._legend("用完", "#f8d7da", "#721c24"))
        legend.addWidget(self._legend("空位", "#e8e8e8", "#999"))
        legend.addStretch()
        main_layout.addLayout(legend)

        self.desc_label = QLabel()
        self.desc_label.setWordWrap(True)
        self.desc_label.setStyleSheet("color:#666; font-size:10pt; padding:4px;")
        self.desc_label.setFont(QFont("Microsoft YaHei", 9))
        main_layout.addWidget(self.desc_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.grid_widget = QWidget()
        self.grid_layout = QGridLayout(self.grid_widget)
        self.grid_layout.setSpacing(6)
        self.grid_layout.setContentsMargins(8, 8, 8, 8)
        scroll.setWidget(self.grid_widget)
        main_layout.addWidget(scroll)

    def _legend(self, text, bg, fg):
        lbl = QLabel(f"  {text}  ")
        lbl.setStyleSheet(f"background:{bg}; color:{fg}; border:1px solid #ccc; border-radius:4px; padding:2px 6px;")
        lbl.setFont(QFont("Microsoft YaHei", 9))
        return lbl

    def switch_box(self, idx):
        if idx < 0 or idx >= len(self.boxes):
            return
        box = self.boxes[idx]

        self.desc_label.setText(box.get('desc', ''))

        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        comps = query("""
            SELECT c.*, cat.name AS cat
            FROM components c JOIN categories cat ON c.category_id=cat.id
            WHERE c.box_id=? ORDER BY c.row_pos, c.col_pos
        """, (box['id'],))
        comp_map = {}
        for c in comps:
            comp_map[(c['row_pos'], c['col_pos'])] = c

        rows, cols = box['rows'], box['cols']

        for c in range(1, cols + 1):
            lbl = QLabel(f"列{c}")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setFont(QFont("Microsoft YaHei", 9, QFont.Weight.Bold))
            lbl.setStyleSheet("color:#666;")
            self.grid_layout.addWidget(lbl, 0, c)

        for r in range(1, rows + 1):
            lbl = QLabel(f"行{r}")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setFont(QFont("Microsoft YaHei", 9, QFont.Weight.Bold))
            lbl.setStyleSheet("color:#666;")
            self.grid_layout.addWidget(lbl, r, 0)

            for c in range(1, cols + 1):
                comp = comp_map.get((r, c))
                cell = SlotCell(comp)
                self.grid_layout.addWidget(cell, r, c)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei", 10))
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
