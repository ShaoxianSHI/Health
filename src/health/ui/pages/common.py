"""桌面端面板里复用的无卡片排版组件：键值行、键值网格、曲线区块。

设计上避免「卡片套卡片」：详情内容用 11px 小标题、细分隔线、label / value 行以及直接
画在面板上的图表组织，而不是把 Android 的小卡片再次塞进桌面卡片。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import tzinfo

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from health.core.format import format_clock_ms
from health.ui.charts import CurveChart
from health.ui.widgets import hbox, hline, make_label, vbox

FACT_VALUE_SIZE = 15
FACT_LABEL_SIZE = 11
SECTION_LABEL_SIZE = 11


def section_label(text: str) -> QWidget:
    """面板内的小节标签（11px、半粗、次要色）。"""
    label = make_label(text, "labelMedium", "variant", size=SECTION_LABEL_SIZE, weight=600)
    label.setProperty("designRole", "sectionLabel")
    return label


class FactRows(QWidget):
    """label 左 / value 右的键值行；行均分可用高度，用 1px 细线分隔。"""

    def __init__(
        self,
        rows: Sequence[tuple[str, str]],
        *,
        dividers: bool = True,
        stretch_rows: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("designRole", "facts")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for index, (label_text, value_text) in enumerate(rows):
            if index and dividers:
                divider = QHBoxLayout()
                divider.setContentsMargins(0, 0, 0, 0)
                divider.addWidget(hline())
                layout.addLayout(divider)
            row = QWidget()
            row.setMinimumHeight(30)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(12)
            name_label = make_label(label_text, "bodyMedium", "variant")
            value_label = make_label(
                value_text,
                "titleSmall",
                size=FACT_VALUE_SIZE,
                weight=600,
                tabular=True,
                align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            )
            name_label.setProperty("designRole", "factLabel")
            value_label.setProperty("designRole", "factValue")
            row_layout.addWidget(name_label, 0, Qt.AlignmentFlag.AlignVCenter)
            row_layout.addStretch(1)
            row_layout.addWidget(value_label, 0, Qt.AlignmentFlag.AlignVCenter)
            row.setLayout(row_layout)
            if stretch_rows:
                layout.addWidget(row, 1)
            else:
                row.setFixedHeight(34)
                layout.addWidget(row, 0)


class FactGrid(QWidget):
    """无边框的 label / value 小网格（多列），用于详情面板里的次级统计。"""

    def __init__(
        self,
        items: Sequence[tuple[str, str]],
        columns: int = 2,
        *,
        value_size: int = FACT_VALUE_SIZE,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("designRole", "factGrid")
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        columns = max(1, int(columns))
        rows = max(1, (len(items) + columns - 1) // columns)
        for index, (label_text, value_text) in enumerate(items):
            row, column = divmod(index, columns)
            cell = QWidget()
            cell.setSizePolicy(
                cell.sizePolicy().horizontalPolicy(), cell.sizePolicy().verticalPolicy()
            )
            cell_layout = vbox(0)
            cell_layout.addStretch(1)
            value_label = make_label(
                value_text,
                "titleSmall",
                size=value_size,
                weight=600,
                tabular=True,
            )
            name_label = make_label(label_text, "labelMedium", "variant", size=FACT_LABEL_SIZE)
            value_label.setProperty("designRole", "factGridValue")
            cell_layout.addWidget(value_label)
            cell_layout.addWidget(name_label)
            cell_layout.addSpacing(2)
            cell_layout.addStretch(1)
            cell.setLayout(cell_layout)
            cell.setAccessibleName(f"{label_text} {value_text}".strip())
            grid.addWidget(cell, row, column)
        for column in range(columns):
            grid.setColumnStretch(column, 1)
        for row in range(rows):
            grid.setRowStretch(row, 1)


class CurveSection(QWidget):
    """面板内的日内曲线区块：小标题 + 概要（悬停时显示采样点）+ 曲线 + 首中尾时间轴。"""

    def __init__(
        self,
        title: str,
        samples: Sequence[tuple[int, float]],
        x_start_millis: int,
        x_end_millis: int,
        x_labels: Sequence[str],
        color: QColor,
        *,
        gap_ms: int,
        zone: tzinfo | None,
        formatter: Callable[[float], str],
        unit: str = "",
        header_summary: str | None = None,
        empty_text: str = "暂无曲线数据",
        fixed_min: float | None = None,
        fixed_max: float | None = None,
        min_chart_height: int = 90,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("designRole", "curveSection")
        self._zone = zone
        self._formatter = formatter
        self._unit = unit
        self._samples = sorted(samples, key=lambda item: item[0])
        self._default_summary = header_summary or ""
        self._chart: CurveChart | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = hbox(8)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title_label = make_label(title, "labelMedium", "variant", weight=600)
        header.addWidget(title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        self._summary = make_label(
            self._default_summary,
            "labelMedium",
            "variant",
            tabular=True,
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        self._summary.setProperty("designRole", "curveSummary")
        header.addWidget(self._summary, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)
        layout.addSpacing(6)

        if not self._samples:
            empty = make_label(
                empty_text, "bodySmall", "variant", align=Qt.AlignmentFlag.AlignCenter
            )
            layout.addWidget(empty, 1)
        else:
            chart = CurveChart(
                self._samples,
                x_start_millis,
                x_end_millis,
                color,
                gap_ms=gap_ms,
                fixed_min=fixed_min,
                fixed_max=fixed_max,
            )
            chart.setMinimumHeight(min_chart_height)
            chart.hovered.connect(self._on_hovered)
            self._chart = chart
            layout.addWidget(chart, 1)
        layout.addSpacing(4)
        axis = QHBoxLayout()
        axis.setContentsMargins(0, 0, 0, 0)
        axis.setSpacing(0)
        labels = list(x_labels)
        if labels:
            axis.addWidget(make_label(labels[0], "labelSmall", "variant", tabular=True))
            axis.addStretch(1)
            if len(labels) > 2:
                axis.addWidget(make_label(labels[1], "labelSmall", "variant", tabular=True))
                axis.addStretch(1)
            axis.addWidget(make_label(labels[-1], "labelSmall", "variant", tabular=True))
        layout.addLayout(axis)

    def _on_hovered(self, index: int) -> None:
        if index < 0 or index >= len(self._samples):
            return
        timestamp, value = self._samples[index]
        clock = format_clock_ms(timestamp, self._zone)
        text = f"{clock} · {self._formatter(value)} {self._unit}".strip()
        self._summary.setText(text)

    def reset_summary(self) -> None:
        self._summary.setText(self._default_summary)


__all__ = [
    "SECTION_LABEL_SIZE",
    "CurveSection",
    "FactGrid",
    "FactRows",
    "section_label",
]
