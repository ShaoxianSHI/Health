"""首次启动 / 更换 API Key 的引导页：桌面双栏欢迎布局（品牌说明在左，连接表单在右）。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QSizePolicy, QWidget

from health.controller import HealthController, HealthUiState
from health.ui.pages.base import ScrollPage, centered_page
from health.ui.theme import current_palette
from health.ui.widgets import (
    Button,
    Card,
    IconButton,
    IconLabel,
    LogoMark,
    hbox,
    hline,
    make_label,
    vbox,
)

MAX_API_KEY_INPUT_LENGTH = 512


class OnboardingPage(ScrollPage):
    """粘贴 Garmin Personal API Key → 验证并同步。"""

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(controller, parent)
        self._api_key_text = ""
        self._masked = True
        self._show_guide = False
        self._paste_hint: str | None = None
        self._state = HealthUiState()
        self._input: QLineEdit | None = None
        self._input_card: Card | None = None
        self._hint_label = None
        self._hint_holder = None
        self._connect_button: Button | None = None
        self._eye: IconButton | None = None

    # ------------------------------------------------------------------ 渲染

    def build(self, state: HealthUiState) -> QWidget:
        self._state = state
        palette = current_palette()
        outer, column = centered_page(900, pad_x=24, pad_top=24, pad_bottom=24)
        replacing = state.onboarding_can_dismiss
        connecting = state.onboarding_connecting

        column.addStretch(1)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addStretch(1)

        # ---- 左：品牌与说明 ----
        left = QWidget()
        left.setFixedWidth(300)
        left_col = vbox(0)
        left.setLayout(left_col)
        left_col.addWidget(LogoMark(68))
        left_col.addSpacing(16)
        left_col.addWidget(make_label("健康", "headlineLarge"))
        left_col.addSpacing(4)
        left_col.addWidget(make_label("Garmin Connect 只读同步", "bodyMedium", "variant"))
        left_col.addSpacing(26)
        for icon_name, tint, text in (
            ("lock", palette.primary, "凭据保存在 macOS 钥匙串"),
            ("sync", palette.primary, "只读同步，不修改 Garmin 数据"),
            ("info", palette.on_surface_variant, "与 Garmin 无关联，不构成医疗建议"),
        ):
            feature = hbox(8)
            feature.setAlignment(Qt.AlignmentFlag.AlignVCenter)
            feature.addWidget(IconLabel(icon_name, tint, 15), 0, Qt.AlignmentFlag.AlignVCenter)
            feature.addWidget(make_label(text, "bodySmall", "variant", wrap=True), 1)
            left_col.addLayout(feature)
            left_col.addSpacing(10)
        left_col.addStretch(1)
        body.addWidget(left, 0, Qt.AlignmentFlag.AlignTop)
        body.addSpacing(44)

        # ---- 右：连接表单卡 ----
        form_card = Card(padding=0, margins=(22, 20, 22, 20), spacing=0)
        form_card.setFixedWidth(410)
        title_row = hbox(8)
        title_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title_row.addWidget(
            make_label(
                "更换 API Key" if replacing else "连接 Garmin", "headlineSmall", size=20, weight=700
            ),
            1,
            Qt.AlignmentFlag.AlignVCenter,
        )
        if replacing:
            dismiss = IconButton("close", "取消更换 API Key", size=28, icon_size=18)
            dismiss.clicked.connect(self.controller.cancel_onboarding)
            title_row.addWidget(dismiss, 0, Qt.AlignmentFlag.AlignVCenter)
        form_card.body.addLayout(title_row)
        if state.onboarding_notice:
            form_card.body.addSpacing(10)
            notice_row = hbox(6)
            notice_row.setAlignment(Qt.AlignmentFlag.AlignTop)
            notice_row.addWidget(
                IconLabel("info", palette.primary, 14), 0, Qt.AlignmentFlag.AlignTop
            )
            notice_row.addWidget(
                make_label(state.onboarding_notice, "bodySmall", "variant", wrap=True), 1
            )
            form_card.body.addLayout(notice_row)
        form_card.body.addSpacing(16)

        form_card.body.addWidget(make_label("Personal API Key", "labelMedium", "variant"))
        form_card.body.addSpacing(5)

        input_card = Card(padding=0, margins=(10, 2, 4, 2), spacing=2, horizontal=True)
        input_card.setFixedHeight(40)
        if state.onboarding_error:
            input_card.setProperty("error", "true")
        input_edit = QLineEdit()
        input_edit.setObjectName("bare")
        input_edit.setPlaceholderText("GCDC_…")
        input_edit.setMaxLength(MAX_API_KEY_INPUT_LENGTH)
        input_edit.setEchoMode(
            QLineEdit.EchoMode.Password if self._masked else QLineEdit.EchoMode.Normal
        )
        input_edit.setText(self._api_key_text)
        input_edit.setEnabled(not connecting)
        input_edit.setAccessibleName("Personal API Key")
        input_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        input_edit.textChanged.connect(self._on_text_changed)
        input_edit.returnPressed.connect(self._on_return_pressed)
        input_edit.installEventFilter(self)
        input_card.body.addWidget(input_edit, 1, Qt.AlignmentFlag.AlignVCenter)

        paste_button = IconButton(
            "content_paste", "从剪贴板粘贴 API Key", size=28, icon_size=16, role="variant"
        )
        paste_button.setEnabled(not connecting)
        paste_button.clicked.connect(self._paste_from_clipboard)
        input_card.body.addWidget(paste_button, 0, Qt.AlignmentFlag.AlignVCenter)

        masked = self._masked
        eye = IconButton(
            "visibility" if masked else "visibility_off",
            "显示 API Key" if masked else "隐藏 API Key",
            size=28,
            icon_size=16,
            role="variant",
        )
        eye.setEnabled(not connecting)
        eye.clicked.connect(self._toggle_mask)
        input_card.body.addWidget(eye, 0, Qt.AlignmentFlag.AlignVCenter)
        form_card.body.addWidget(input_card)

        hint_row = hbox(5, (2, 5, 0, 0))
        hint_row.addWidget(
            IconLabel("content_paste", palette.on_surface_variant, 13),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        hint_label = make_label("", "bodySmall", "variant")
        hint_row.addWidget(hint_label, 0, Qt.AlignmentFlag.AlignVCenter)
        hint_holder = QWidget()
        hint_holder.setLayout(hint_row)
        hint_holder.setVisible(bool(self._paste_hint))
        hint_label.setText(self._paste_hint or "")
        form_card.body.addWidget(hint_holder)

        if state.onboarding_error:
            form_card.body.addSpacing(7)
            error_row = hbox(6, (2, 0, 0, 0))
            error_row.setAlignment(Qt.AlignmentFlag.AlignTop)
            error_row.addWidget(
                IconLabel("error_outline", palette.error, 14), 0, Qt.AlignmentFlag.AlignTop
            )
            error_label = make_label(state.onboarding_error, "bodySmall", "error", wrap=True)
            error_row.addWidget(error_label, 1)
            form_card.body.addLayout(error_row)

        form_card.body.addSpacing(14)
        connect_button = Button(
            "连接中…" if connecting else "连接并同步",
            kind="primary",
            height=38,
            expand=True,
            text_role="labelLarge",
        )
        connect_button.set_loading(connecting)
        connect_button.setEnabled(bool(self._api_key_text.strip()) and not connecting)
        connect_button.clicked.connect(self._connect)
        form_card.body.addWidget(connect_button)

        form_card.body.addSpacing(12)
        guide_card = Card(padding=0, margins=(10, 8, 10, 8), clickable=True)
        guide_row = hbox(8)
        guide_row.addWidget(
            IconLabel("key", palette.tertiary, 16), 0, Qt.AlignmentFlag.AlignVCenter
        )
        guide_row.addWidget(
            make_label("获取 API Key", "bodyMedium"), 1, Qt.AlignmentFlag.AlignVCenter
        )
        guide_row.addWidget(
            IconLabel(
                "expand_less" if self._show_guide else "expand_more",
                palette.on_surface_variant,
                18,
            ),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        guide_card.body.addLayout(guide_row)
        if self._show_guide:
            guide_card.body.addSpacing(8)
            guide_card.body.addWidget(hline())
            guide_card.body.addSpacing(8)
            for number, text in (
                (1, "登录 connect.garmin.com"),
                (2, "帐户设置 › Personal API Key"),
                (3, "创建并复制 Key（只显示一次）"),
                (4, "回到这里粘贴并连接"),
            ):
                step = hbox(0, (0, 0, 0, 6))
                number_label = make_label(str(number), "bodySmall", "primary", weight=600)
                number_label.setFixedWidth(18)
                step.addWidget(number_label)
                step.addWidget(make_label(text, "bodySmall", "variant", wrap=True), 1)
                guide_card.body.addLayout(step)
            guide_card.body.addWidget(
                make_label("仅支持 Garmin 国际区账号", "bodySmall", "variant")
            )
        guide_card.clicked.connect(self._toggle_guide)
        guide_card.setAccessibleName("获取 API Key 指南")
        form_card.body.addWidget(guide_card)

        body.addWidget(form_card, 0, Qt.AlignmentFlag.AlignTop)
        body.addStretch(1)
        column.addLayout(body)
        column.addStretch(1)

        self._input = input_edit
        self._input_card = input_card
        self._hint_label = hint_label
        self._hint_holder = hint_holder
        self._connect_button = connect_button
        self._eye = eye
        return outer

    # ------------------------------------------------------------------ 交互

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if (
            watched is self._input
            and event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut)
            and self._input_card is not None
        ):
            self._input_card.setProperty(
                "focused", "true" if event.type() == QEvent.Type.FocusIn else "false"
            )
            style = self._input_card.style()
            style.unpolish(self._input_card)
            style.polish(self._input_card)
            self._input_card.update()
        return super().eventFilter(watched, event)

    def _on_text_changed(self, text: str) -> None:
        self._api_key_text = text
        self._paste_hint = None
        if self._hint_holder is not None:
            self._hint_holder.setVisible(False)
        self._update_connect_enabled()

    def _update_connect_enabled(self) -> None:
        if self._connect_button is not None:
            self._connect_button.setEnabled(
                bool(self._api_key_text.strip()) and not self._state.onboarding_connecting
            )

    def _paste_from_clipboard(self) -> None:
        clipboard = QGuiApplication.clipboard()
        raw = clipboard.text() if clipboard is not None else ""
        clean = "".join(raw.split())[:MAX_API_KEY_INPUT_LENGTH]
        if clean:
            self._api_key_text = clean
            if self._input is not None:
                self._input.setText(clean)
            self._paste_hint = f"已粘贴 {len(clean)} 个字符"
        else:
            self._paste_hint = "剪贴板为空"
        if self._hint_label is not None:
            self._hint_label.setText(self._paste_hint)
        if self._hint_holder is not None:
            self._hint_holder.setVisible(True)
        self._update_connect_enabled()

    def _toggle_mask(self) -> None:
        self._masked = not self._masked
        if self._input is not None:
            self._input.setEchoMode(
                QLineEdit.EchoMode.Password if self._masked else QLineEdit.EchoMode.Normal
            )
        if self._eye is not None:
            icon_name = "visibility" if self._masked else "visibility_off"
            tooltip = "显示 API Key" if self._masked else "隐藏 API Key"
            self._eye.set_icon(icon_name)
            self._eye.setToolTip(tooltip)
            self._eye.setAccessibleName(tooltip)

    def _toggle_guide(self) -> None:
        self._show_guide = not self._show_guide
        self.render(self.controller.state)

    def _on_return_pressed(self) -> None:
        self._connect()

    def _connect(self) -> None:
        if self._state.onboarding_connecting or not self._api_key_text.strip():
            return
        self.controller.connect(self._api_key_text)


__all__ = ["MAX_API_KEY_INPUT_LENGTH", "OnboardingPage"]
