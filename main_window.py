"""
ITGeeker Gold Widget - 主窗口 Widget
开发者: 技术奇客ITGeeker.net
网址: https://www.itgeeker.net
版本: v1.3.5.0
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QSizeGrip, QApplication, QMenu, QComboBox
)
from PySide6.QtCore import (
    Qt, QTimer, QPoint, QSize
)
from PySide6.QtGui import (
    QPainter, QColor, QFont, QCursor, QAction,
    QPainterPath, QLinearGradient
)

from config import (
    APP_NAME, APP_VERSION, APP_EMOJI, APP_URL, APP_DEVELOPER,
    display_refresh_seconds, save_config, set_auto_start,
)
from gold_api import CGB_MARKET, QUOTE_MARKETS, XAU_MARKET, GoldPriceData
from quote_poller import QuotePoller
import webbrowser


# ---------------------------------------------------------------------------
# 主 Widget 窗口
# ---------------------------------------------------------------------------
class GoldWidget(QWidget):

    def __init__(self, cfg: dict, tray=None):
        super().__init__()
        self.cfg = cfg
        self.tray = tray
        self._drag_pos = None
        saved_market = cfg.get("quote_market")
        self._market = XAU_MARKET
        if isinstance(saved_market, str) and saved_market in QUOTE_MARKETS:
            self._market = saved_market
        self.cfg["quote_market"] = self._market
        self._quote_poller = QuotePoller(self._market, self)

        self._setup_window()
        self._setup_ui()
        self._display_timer = QTimer(self)
        self._display_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._display_timer.timeout.connect(self.refresh_display)
        self._show_selected_market()
        self._restart_display_timer()
        self._quote_poller.start()

    # ------------------------------------------------------------------
    # 窗口基础设置
    # ------------------------------------------------------------------
    def _setup_window(self):
        self.setWindowTitle(APP_NAME)
        # 无边框 + 工具窗口（不出现在任务栏alt-tab中，但配合main.py的setWindowIcon已足够）
        flags = Qt.FramelessWindowHint
        if self.cfg.get("always_on_top"):
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        # 恢复上次窗口位置和大小
        x = self.cfg.get("window_x", 100)
        y = self.cfg.get("window_y", 100)
        w = self.cfg.get("window_width", 220)
        h = self.cfg.get("window_height", 175)
        self.setGeometry(x, y, w, h)
        self.setMinimumSize(210, 135)

    # ------------------------------------------------------------------
    # UI 布局
    # ------------------------------------------------------------------
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 8)
        layout.setSpacing(2)

        # --- 标题行：Emoji + 软件名（左）+ 版本号小字（右）---
        title_row = QHBoxLayout()
        self.lbl_icon = QLabel(APP_EMOJI)
        self.lbl_icon.setStyleSheet("font-size: 18px; background: transparent;")
        self.lbl_title = QLabel(APP_NAME)
        self._apply_label_style(self.lbl_title, size=11, bold=True, alpha=180)

        # 右侧：版本号（小字，半透明）
        self.lbl_version = QLabel(APP_VERSION)
        self._apply_label_style(self.lbl_version, size=8, alpha=90)
        self.lbl_version.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        title_row.addWidget(self.lbl_icon)
        title_row.addWidget(self.lbl_title)
        title_row.addStretch()
        title_row.addWidget(self.lbl_version)
        layout.addLayout(title_row)

        # --- 价格行 ---
        price_row = QHBoxLayout()
        price_row.setSpacing(6)
        self.lbl_price = QLabel("--")
        self.lbl_unit = QLabel()
        font_size = self.cfg.get("font_size", 14)
        self._apply_label_style(self.lbl_price, size=font_size + 10, bold=True)
        self._apply_label_style(self.lbl_unit, size=11, alpha=180)
        price_row.addWidget(self.lbl_price)
        price_row.addWidget(self.lbl_unit)
        price_row.addStretch()
        layout.addLayout(price_row)

        # --- 涨跌行 ---
        change_row = QHBoxLayout()
        change_row.setSpacing(4)
        self.lbl_change = QLabel("--")
        self._apply_label_style(self.lbl_change, size=font_size + 2, bold=True)
        self.lbl_change_pct = QLabel("(--%)")
        self._apply_label_style(self.lbl_change_pct, size=font_size + 2)

        change_row.addWidget(self.lbl_change)
        change_row.addWidget(self.lbl_change_pct)
        change_row.addStretch()
        self.combo_market = QComboBox()
        self.combo_market.setAccessibleName("行情品种")
        self.combo_market.setToolTip("切换国际金价和广发银行积存金")
        self.combo_market.setStyleSheet("""
            QComboBox {
                color: #ffffff; background: #292943; padding: 2px 6px;
                border: 1px solid #62627c; border-radius: 5px; font-size: 12px;
            }
            QComboBox QAbstractItemView {
                color: #ffffff; background: #292943; selection-background-color: #515171;
            }
        """)
        for market, definition in QUOTE_MARKETS.items():
            self.combo_market.addItem(definition.label, market)
        self.combo_market.setCurrentIndex(self.combo_market.findData(self._market))
        self.combo_market.currentIndexChanged.connect(self._select_market)
        change_row.addWidget(self.combo_market)
        layout.addLayout(change_row)

        # --- 详细行（开/高/低）---
        detail_row = QHBoxLayout()
        detail_row.setSpacing(8)
        self.lbl_open = QLabel("开: --")
        self.lbl_high = QLabel("高: --")
        self.lbl_low = QLabel("低: --")
        for lbl in (self.lbl_open, self.lbl_high, self.lbl_low):
            self._apply_label_style(lbl, size=font_size - 1, alpha=160)
            size_policy = lbl.sizePolicy()
            size_policy.setRetainSizeWhenHidden(True)
            lbl.setSizePolicy(size_policy)
            detail_row.addWidget(lbl)
        detail_row.addStretch()
        layout.addLayout(detail_row)

        # --- 底部行（时间 左 | 数据来源 右 | SizeGrip）---
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(4)
        bottom_row.setContentsMargins(0, 0, 0, 0)

        # 左：更新时间
        self.lbl_time = QLabel("")
        self._apply_label_style(self.lbl_time, size=9, alpha=110)
        bottom_row.addWidget(self.lbl_time)

        bottom_row.addStretch()

        # 右：数据来源（10px，半透明）
        self.lbl_source = QLabel("")
        self._apply_label_style(self.lbl_source, size=10, alpha=100)
        self.lbl_source.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        bottom_row.addWidget(self.lbl_source)

        # 右下角 SizeGrip
        size_grip = QSizeGrip(self)
        size_grip.setStyleSheet("background: transparent;")
        bottom_row.addWidget(size_grip, 0, Qt.AlignBottom | Qt.AlignRight)
        layout.addLayout(bottom_row)

    def _apply_label_style(self, lbl: QLabel, size=12, bold=False, alpha=255):
        color = self.cfg.get("text_color", "#ffffff")
        weight = "bold" if bold else "normal"
        lbl.setStyleSheet(
            f"color: {color}; font-size: {size}px; font-weight: {weight}; "
            f"background: transparent; opacity: {alpha/255:.2f};"
        )
        lbl.setAttribute(Qt.WA_TranslucentBackground, True)

    # ------------------------------------------------------------------
    # 行情切换与浮窗刷新
    # ------------------------------------------------------------------
    def _select_market(self, index: int):
        market = self.combo_market.itemData(index)
        if market not in QUOTE_MARKETS or market == self._market:
            return
        self._market = market
        self.cfg["quote_market"] = market
        self._quote_poller.select_market(market)
        self._show_selected_market()
        self._restart_display_timer()
        save_config(self.cfg)

    def _show_selected_market(self):
        self.lbl_unit.setText(QUOTE_MARKETS[self._market].unit)
        for label in (self.lbl_change, self.lbl_change_pct, self.lbl_open, self.lbl_high, self.lbl_low):
            label.setVisible(self._market == CGB_MARKET)
        self.refresh_display()

    def _restart_display_timer(self):
        interval = display_refresh_seconds(self.cfg.get("refresh_interval"))
        self._display_timer.start(interval * 1000)

    def refresh_display(self):
        snapshot = self._quote_poller.snapshot(self._market)
        if snapshot.error:
            status = "获取失败 · 缓存" if snapshot.cached else "获取失败"
        elif snapshot.cached:
            status = "缓存报价"
        elif snapshot.quote is None:
            status = "获取中…"
        else:
            status = ""
        self._update_ui(snapshot.quote, status, snapshot.error)

    def stop_polling(self):
        self._display_timer.stop()
        self._quote_poller.stop()

    # ------------------------------------------------------------------
    # 更新 UI 显示
    # ------------------------------------------------------------------
    def _update_ui(self, data: GoldPriceData | None, status: str = "", error: str = ""):
        market = QUOTE_MARKETS[self._market]
        for label, name, value in (
            (self.lbl_open, "开", data.open_price if data is not None else None),
            (self.lbl_high, "高", data.high if data is not None else None),
            (self.lbl_low, "低", data.low if data is not None else None),
        ):
            value_text = f"{value:.2f}" if value is not None else "--"
            label.setText(f"{name}: {value_text}")

        if data is None or data.price is None:
            self.lbl_price.setText("--")
            self.lbl_change.setText("--")
            self.lbl_change_pct.setText("(--%)")
            self.lbl_time.clear()
            self.lbl_time.setToolTip("")
            self.lbl_source.setText(status)
            self.lbl_source.setToolTip(f"{market.source}\n{error}" if error else market.source)
            if self.tray:
                self.tray.setToolTip(f"{APP_EMOJI} {APP_NAME}\n{market.label} · {status}")
            return

        price_text = f"{market.currency_symbol} {data.price:.2f}"
        self.lbl_price.setText(price_text)

        direction = data.change if data.change is not None else data.change_pct
        color = self.cfg.get("text_color", "#ffffff")
        if direction is not None:
            color = "#ff4d4f" if direction >= 0 else "#52c41a"
        arrow = "▲" if direction is None or direction >= 0 else "▼"
        change_text = f"{arrow} {data.change:+.3f}" if data.change is not None else "--"
        pct_text = f"({data.change_pct:+.2f}%)" if data.change_pct is not None else "(--%)"
        font_size = self.cfg.get("font_size", 14) + 2
        self.lbl_change.setText(change_text)
        self.lbl_change.setStyleSheet(
            f"color: {color}; font-size: {font_size}px; font-weight: bold; background: transparent;"
        )
        self.lbl_change_pct.setText(pct_text)
        self.lbl_change_pct.setStyleSheet(
            f"color: {color}; font-size: {font_size}px; background: transparent;"
        )

        fetched_at = data.timestamp.astimezone()
        fetched_label = f"上次成功获取 {fetched_at:%Y-%m-%d %H:%M:%S}"
        shown_at = data.quoted_at.astimezone() if data.quoted_at is not None else fetched_at
        time_label = f"报价时间 {shown_at:%Y-%m-%d %H:%M:%S}" if data.quoted_at is not None else fetched_label
        time_format = "%m-%d %H:%M" if status or shown_at.date() != fetched_at.date() else "%H:%M:%S"
        self.lbl_time.setText(shown_at.strftime(time_format))
        self.lbl_time.setToolTip(time_label)
        self.lbl_source.setText(status or market.source)
        source_details = [market.source, fetched_label]
        if data.quoted_at is not None:
            source_details.append(time_label)
        if error:
            source_details.append(error)
        self.lbl_source.setToolTip("\n".join(source_details))
        if self.tray:
            movement = f"涨跌: {change_text} {pct_text}\n" if self._market == CGB_MARKET else ""
            tray_status = f"\n{status}" if status else ""
            self.tray.setToolTip(
                f"{APP_EMOJI} {APP_NAME}\n"
                f"版本: {APP_VERSION}\n"
                f"{market.label}: {price_text} {market.unit}\n"
                f"{movement}{time_label}{tray_status}"
            )

    # ------------------------------------------------------------------
    # 绘制背景
    # ------------------------------------------------------------------
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        bg_color = QColor(self.cfg.get("bg_color", "#1a1a2e"))
        bg_color.setAlpha(self.cfg.get("bg_opacity", 160))

        path = QPainterPath()
        path.addRoundedRect(0, 0, self.width(), self.height(), 14, 14)

        painter.fillPath(path, bg_color)

        # 微妙的顶部高光渐变
        grad = QLinearGradient(0, 0, 0, 40)
        grad.setColorAt(0, QColor(255, 255, 255, 18))
        grad.setColorAt(1, QColor(255, 255, 255, 0))
        painter.fillPath(path, grad)

        # 边框
        border_color = QColor(255, 255, 255, 30)
        painter.setPen(border_color)
        painter.drawPath(path)

    # ------------------------------------------------------------------
    # 鼠标拖拽移动窗口
    # ------------------------------------------------------------------
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.LeftButton and self._drag_pos:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        self._save_geometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._save_geometry()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._save_geometry()

    def _save_geometry(self):
        self.cfg["window_x"] = self.x()
        self.cfg["window_y"] = self.y()
        self.cfg["window_width"] = self.width()
        self.cfg["window_height"] = self.height()
        save_config(self.cfg)

    # ------------------------------------------------------------------
    # 右键菜单
    # ------------------------------------------------------------------
    def contextMenuEvent(self, event):
        self._show_context_menu(event.globalPos())

    def _show_context_menu(self, pos: QPoint):
        menu = QMenu(self)
        menu.setStyleSheet(self._menu_style())

        act_refresh = QAction("🔄 立即刷新", self)
        act_refresh.triggered.connect(self.refresh_display)
        menu.addAction(act_refresh)

        menu.addSeparator()

        # 置顶菜单：文本随状态动态变化
        is_on_top = self.cfg.get("always_on_top", False)
        act_top = QAction("🔓 取消置顶" if is_on_top else "📌 窗口置顶", self)
        act_top.setCheckable(True)
        act_top.setChecked(is_on_top)
        act_top.triggered.connect(self._toggle_always_on_top)
        menu.addAction(act_top)

        act_settings = QAction("⚙️ 设置", self)
        act_settings.triggered.connect(self._open_settings)
        menu.addAction(act_settings)

        menu.addSeparator()

        act_url = QAction("🌐 访问官网", self)
        act_url.triggered.connect(lambda: webbrowser.open(APP_URL))
        menu.addAction(act_url)

        act_about = QAction(f"ℹ️ 关于  {APP_VERSION}", self)
        act_about.triggered.connect(self._show_about)
        menu.addAction(act_about)

        menu.addSeparator()

        act_quit = QAction("❌ 退出", self)
        act_quit.triggered.connect(QApplication.quit)
        menu.addAction(act_quit)

        menu.exec(pos)

    def _menu_style(self):
        bg = self.cfg.get("bg_color", "#1a1a2e")
        return f"""
            QMenu {{
                background-color: {bg};
                color: {self.cfg.get('text_color','#ffffff')};
                border: 1px solid rgba(255,255,255,0.15);
                border-radius: 8px;
                padding: 4px;
                font-size: 13px;
            }}
            QMenu::item {{
                padding: 6px 18px;
                border-radius: 5px;
            }}
            QMenu::item:selected {{
                background-color: rgba(255,255,255,0.12);
            }}
            QMenu::separator {{
                height: 1px;
                background: rgba(255,255,255,0.1);
                margin: 3px 8px;
            }}
        """

    # ------------------------------------------------------------------
    # 菜单动作
    # ------------------------------------------------------------------
    def _toggle_always_on_top(self, checked: bool):
        self.cfg["always_on_top"] = checked
        flags = Qt.FramelessWindowHint
        if checked:
            flags |= Qt.WindowStaysOnTopHint
        # 先隐藏再设置标志，避免 setWindowFlags 失效
        self.hide()
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.show()
        save_config(self.cfg)

    def _open_settings(self):
        from settings_dialog import SettingsDialog
        dlg = SettingsDialog(self.cfg, parent=self)
        if dlg.exec():
            new_cfg = dlg.get_config()
            self.cfg.update(new_cfg)
            save_config(self.cfg)
            self._apply_config()

    def _apply_config(self):
        """配置变更后重新应用"""
        # 更新置顶
        flags = Qt.FramelessWindowHint
        if self.cfg.get("always_on_top"):
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        # 更新字体大小
        font_size = self.cfg.get("font_size", 14)
        self.lbl_price.setStyleSheet(
            f"color: {self.cfg.get('text_color','#ffffff')}; "
            f"font-size: {font_size+10}px; font-weight: bold; background: transparent;"
        )

        # 更新自启动设置
        auto_start = self.cfg.get("auto_start", False)
        set_auto_start(auto_start)

        self._restart_display_timer()
        self.show()
        self.update()
        self.refresh_display()

    def _show_about(self):
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setWindowTitle(f"关于 {APP_NAME}")
        box.setText(
            f"<b>{APP_EMOJI} {APP_NAME}</b><br>"
            f"版本: {APP_VERSION}<br>"
            f"开发者: {APP_DEVELOPER}<br>"
            f"<a href='{APP_URL}'>{APP_URL}</a>"
        )
        box.setIcon(QMessageBox.Information)
        box.exec()
