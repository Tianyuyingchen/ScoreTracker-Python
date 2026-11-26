# -*- coding: utf-8 -*-
"""
ScoreTracker - 个人成绩追踪分析工具（Python + Flet 桌面版）

运行：
    pip install -r requirements.txt
    python main.py

说明：
    * 界面用 Flet 原生 LineChart 实现「悬浮 Tooltip + 左键点击节点」交互；
    * PNG / PDF 导出用 Plotly（配色与 UI 完全一致）；
    * 数据全部保存在本地 sqlite（score.db），全程无网络请求。
"""

from __future__ import annotations

import os
import sqlite3
import sys
import threading
import traceback
from datetime import datetime
from io import BytesIO
from pathlib import Path

import flet as ft
import pandas as pd
import plotly.graph_objects as go
from reportlab.lib import colors as rl_colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

# ----------------------------------------------------------------------------
# 基础路径
#   源码运行：数据放 main.py 所在目录
#   打包运行（PyInstaller 单文件）：数据放 exe 所在目录（不能用 _MEIPASS 临时目录）
# ----------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("SCORETRACKER_DB") or (APP_DIR / "score.db"))
EXPORT_DIR = APP_DIR / "export"

APP_TITLE = "ScoreTracker · 成绩追踪分析"

# ----------------------------------------------------------------------------
# 科目定义（顺序固定：语数英物化生）
# ----------------------------------------------------------------------------
SUBJECTS = [
    {"key": "chinese", "name": "语文", "full": 150, "has_raw": False},
    {"key": "math", "name": "数学", "full": 150, "has_raw": False},
    {"key": "english", "name": "英语", "full": 150, "has_raw": False},
    {"key": "physics", "name": "物理", "full": 100, "has_raw": False},
    {"key": "chem", "name": "化学", "full": 100, "has_raw": True},
    {"key": "bio", "name": "生物", "full": 100, "has_raw": True},
]
SUBJECT_BY_KEY = {s["key"]: s for s in SUBJECTS}
FULL_TOTAL_FINAL = sum(s["full"] for s in SUBJECTS)  # 750

# ----------------------------------------------------------------------------
# 配色（严格取自 B:\ScoreTracker\docs\UI配色基准.md）
# ----------------------------------------------------------------------------
LIGHT = {
    "bg": "#F7F8FA", "surface1": "#FFFFFF", "surface2": "#F2F3F6",
    "text": "#2D333F", "text2": "#646B79", "placeholder": "#9AA0AC",
    "primary": "#5B86C2", "primary_hover": "#4A74B0", "sidebar_hover": "#E8EBF2",
    "border": "#E1E4EB", "danger": "#D47B7B",
    "charts": {"chinese": "#5B86C2", "math": "#66A89A", "english": "#B89667",
               "physics": "#917BBE", "chem": "#D48A7B", "bio": "#689E7B"},
}
DARK = {
    "bg": "#1A1D24", "surface1": "#242831", "surface2": "#2C303A",
    "text": "#E5E7EB", "text2": "#A8AEB8", "placeholder": "#787E8A",
    "primary": "#6B97D4", "primary_hover": "#7CA4DB", "sidebar_hover": "#353A47",
    "border": "#383D48", "danger": "#C97070",
    "charts": {"chinese": "#6B97D4", "math": "#72B8A9", "english": "#C7A474",
               "physics": "#9E89CC", "chem": "#DD9789", "bio": "#74AD88"},
}


def with_alpha(hex_color: str, opacity: float) -> str:
    return ft.Colors.with_opacity(opacity, hex_color)


def tidy_num(v, digits: int = 2):
    """把数值规整为 int（整数值）或保留至多 digits 位的小数"""
    try:
        f = round(float(v), digits)
    except (TypeError, ValueError):
        return v
    return int(f) if abs(f - round(f)) < 1e-9 else f


def fmt_num(v, digits: int = 2) -> str:
    """展示用数值格式：整数不带小数点，小数去掉末尾多余的 0"""
    if v is None:
        return "—"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if abs(f - round(f)) < 1e-9:
        return str(int(round(f)))
    return f"{f:.{digits}f}".rstrip("0").rstrip(".")


def icon(name: str, fallback=None):
    return getattr(ft.Icons, name, fallback or ft.Icons.CIRCLE)

# ----------------------------------------------------------------------------
# 图表定义（顺序不可变）
# ----------------------------------------------------------------------------
SCORE_CHARTS = [
    {"key": "all_final", "short": "六科最终得分",
     "title": "六科最终得分合并折线（语数英物化生·赋后分）",
     "hint": "6 条折线同画布，可对比各科强弱",
     "y_max": 150, "rank": False,
     "series": [("语文", "chinese", "chinese"), ("数学", "math", "math"),
                ("英语", "english", "english"), ("物理", "physics", "physics"),
                ("化学", "chem", "chem_final"), ("生物", "bio", "bio_final")]},
    {"key": "total_final", "short": "赋后总成绩",
     "title": "赋后总成绩（最终总分）折线",
     "hint": "六科最终分之和，满分 750",
     "y_max": FULL_TOTAL_FINAL, "rank": False,
     "series": [("赋后总分", "primary", "total_final")]},
    {"key": "total_raw", "short": "赋前总成绩",
     "title": "赋前总成绩（原始总分）折线",
     "hint": "化学生物取原始分计算",
     "y_max": FULL_TOTAL_FINAL, "rank": False,
     "series": [("赋前总分", "primary", "total_raw")]},
    {"key": "chinese", "short": "语文",
     "title": "语文 最终得分折线", "hint": "满分 150",
     "y_max": 150, "rank": False, "series": [("语文", "chinese", "chinese")]},
    {"key": "math", "short": "数学",
     "title": "数学 最终得分折线", "hint": "满分 150",
     "y_max": 150, "rank": False, "series": [("数学", "math", "math")]},
    {"key": "english", "short": "英语",
     "title": "英语 最终得分折线", "hint": "满分 150",
     "y_max": 150, "rank": False, "series": [("英语", "english", "english")]},
    {"key": "physics", "short": "物理",
     "title": "物理 最终得分折线", "hint": "满分 100",
     "y_max": 100, "rank": False, "series": [("物理", "physics", "physics")]},
    {"key": "chem_final", "short": "化学·赋后",
     "title": "化学 最终得分（赋后）折线", "hint": "赋分后的最终分",
     "y_max": 100, "rank": False, "series": [("化学（赋后）", "chem", "chem_final")]},
    {"key": "bio_final", "short": "生物·赋后",
     "title": "生物 最终得分（赋后）折线", "hint": "赋分后的最终分",
     "y_max": 100, "rank": False, "series": [("生物（赋后）", "bio", "bio_final")]},
    {"key": "chem_raw", "short": "化学·原始",
     "title": "化学 赋分前原始分折线", "hint": "赋分前的卷面原始分",
     "y_max": 100, "rank": False, "series": [("化学（原始）", "chem", "chem_raw")]},
    {"key": "bio_raw", "short": "生物·原始",
     "title": "生物 赋分前原始分折线", "hint": "赋分前的卷面原始分",
     "y_max": 100, "rank": False, "series": [("生物（原始）", "bio", "bio_raw")]},
]

RANK_CHARTS = [
    {"key": "all_rank", "short": "六科排名",
     "title": "六科单科排名合并折线（语数英物化生）",
     "hint": "排名数值越小代表成绩越好（图中越高越好）",
     "rank": True,
     "series": [("语文", "chinese", "chinese_rank"), ("数学", "math", "math_rank"),
                ("英语", "english", "english_rank"), ("物理", "physics", "physics_rank"),
                ("化学", "chem", "chem_rank"), ("生物", "bio", "bio_rank")]},
    {"key": "chinese_rank", "short": "语文排名",
     "title": "语文 单科排名折线", "hint": "排名数值越小代表成绩越好（图中越高越好）",
     "rank": True, "series": [("语文", "chinese", "chinese_rank")]},
    {"key": "math_rank", "short": "数学排名",
     "title": "数学 单科排名折线", "hint": "排名数值越小代表成绩越好（图中越高越好）",
     "rank": True, "series": [("数学", "math", "math_rank")]},
    {"key": "english_rank", "short": "英语排名",
     "title": "英语 单科排名折线", "hint": "排名数值越小代表成绩越好（图中越高越好）",
     "rank": True, "series": [("英语", "english", "english_rank")]},
    {"key": "physics_rank", "short": "物理排名",
     "title": "物理 单科排名折线", "hint": "排名数值越小代表成绩越好（图中越高越好）",
     "rank": True, "series": [("物理", "physics", "physics_rank")]},
    {"key": "chem_rank", "short": "化学排名",
     "title": "化学 单科排名折线", "hint": "排名数值越小代表成绩越好（图中越高越好）",
     "rank": True, "series": [("化学", "chem", "chem_rank")]},
    {"key": "bio_rank", "short": "生物排名",
     "title": "生物 单科排名折线", "hint": "排名数值越小代表成绩越好（图中越高越好）",
     "rank": True, "series": [("生物", "bio", "bio_rank")]},
]

DB_COLUMNS = ["id", "exam_name", "exam_date", "remark",
              "chinese", "chinese_rank", "math", "math_rank",
              "english", "english_rank", "physics", "physics_rank",
              "chem_raw", "chem_final", "chem_rank",
              "bio_raw", "bio_final", "bio_rank",
              "total_raw", "total_final", "total_rank"]

CSV_HEADER_CN = {
    "id": "ID", "exam_name": "考试名称", "exam_date": "考试日期", "remark": "备注",
    "chinese": "语文", "chinese_rank": "语文排名",
    "math": "数学", "math_rank": "数学排名",
    "english": "英语", "english_rank": "英语排名",
    "physics": "物理", "physics_rank": "物理排名",
    "chem_raw": "化学原始分", "chem_final": "化学赋后分", "chem_rank": "化学排名",
    "bio_raw": "生物原始分", "bio_final": "生物赋后分", "bio_rank": "生物排名",
    "total_raw": "赋前总分", "total_final": "赋后总分", "total_rank": "总成绩排名",
}

# ----------------------------------------------------------------------------
# 数据库层
# ----------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS exam_record (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_name TEXT NOT NULL,
    exam_date TEXT NOT NULL,
    remark TEXT,
    chinese REAL,
    chinese_rank INTEGER,
    math REAL,
    math_rank INTEGER,
    english REAL,
    english_rank INTEGER,
    physics REAL,
    physics_rank INTEGER,
    chem_raw REAL,
    chem_final REAL,
    chem_rank INTEGER,
    bio_raw REAL,
    bio_final REAL,
    bio_rank INTEGER,
    total_raw REAL,
    total_final REAL,
    total_rank INTEGER
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)


def fetch_records() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM exam_record ORDER BY exam_date ASC, id ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def insert_record(data: dict) -> int:
    payload = {k: data.get(k) for k in DB_COLUMNS if k != "id"}
    payload["remark"] = payload.get("remark") or ""
    cols = ",".join(payload.keys())
    marks = ",".join("?" for _ in payload)
    with connect() as conn:
        cur = conn.execute(f"INSERT INTO exam_record ({cols}) VALUES ({marks})",
                           list(payload.values()))
        return int(cur.lastrowid)


def update_record(record_id: int, data: dict) -> None:
    payload = {k: data.get(k) for k in DB_COLUMNS if k != "id"}
    sets = ",".join(f"{k}=?" for k in payload)
    with connect() as conn:
        conn.execute(f"UPDATE exam_record SET {sets} WHERE id=?", list(payload.values()) + [record_id])


def update_remark(record_id: int, remark: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE exam_record SET remark=? WHERE id=?", (remark, record_id))


def delete_record(record_id: int) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM exam_record WHERE id=?", (record_id,))


def calc_totals(data: dict) -> tuple[int | float | None, int | float | None]:
    """返回 (赋前总分, 赋后总分)，缺字段则为 None；支持小数分"""
    def val(key):
        v = data.get(key)
        return None if v is None else float(v)

    finals = [val("chinese"), val("math"), val("english"), val("physics")]
    if any(v is None for v in finals):
        return None, None
    total_final = sum(finals)
    total_raw = total_final

    chem_f, bio_f = val("chem_final"), val("bio_final")
    total_final = None if (chem_f is None or bio_f is None) else total_final + chem_f + bio_f
    chem_r, bio_r = val("chem_raw"), val("bio_raw")
    total_raw = None if (chem_r is None or bio_r is None) else total_raw + chem_r + bio_r

    return tidy_num(total_raw), tidy_num(total_final)

# ----------------------------------------------------------------------------
# Plotly 图表（用于 PNG / PDF 导出，配色与 UI 一致）
# ----------------------------------------------------------------------------
def series_color(pal: dict, color_key: str) -> str:
    if color_key == "primary":
        return pal["primary"]
    return pal["charts"].get(color_key, pal["primary"])


def full_score_of(field: str):
    """字段对应的满分：总分 750，语数英 150，物化生 100"""
    if field in ("total_final", "total_raw"):
        return FULL_TOTAL_FINAL
    for s in SUBJECTS:
        if field == s["key"] or field in (s["key"] + "_raw", s["key"] + "_final"):
            return s["full"]
    return None


def tooltip_value_line(spec: dict, label: str, val, field: str | None = None) -> str:
    """悬浮提示里的数值行：分数显示本次成绩，排名显示本次排名"""
    v = fmt_num(val)
    if spec["rank"]:
        return f"排名：{v}"
    if len(spec["series"]) > 1:
        return f"{label}：{v}"
    return f"分数：{v}"


def tooltip_rate_line(spec: dict, val, field: str | None) -> str | None:
    """悬浮提示里的得分率行：得分 / 满分；排名图不显示"""
    if spec["rank"] or not field:
        return None
    full = full_score_of(field)
    if not full:
        return None
    try:
        rate = float(val) / full * 100
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return f"得分率：{rate:.1f}%（{fmt_num(val)}/{fmt_num(full)}）"


def plotly_figure(records: list[dict], spec: dict, pal: dict) -> go.Figure:
    fig = go.Figure()
    y_max = 0
    for label, color_key, field in spec["series"]:
        xs, ys, custom = [], [], []
        for i, rec in enumerate(records, start=1):
            val = rec.get(field)
            if val is None:
                continue
            xs.append(i)
            ys.append(float(val))
            lines = [f"{rec['exam_name']} | {rec['exam_date']}",
                     tooltip_value_line(spec, label, val, field)]
            rate = tooltip_rate_line(spec, val, field)
            if rate:
                lines.append(rate)
            custom.append("<br>".join(lines))
            y_max = max(y_max, float(val))
        color = series_color(pal, color_key)
        fig.add_trace(go.Scatter(
            x=xs, y=ys, mode="lines+markers", name=label,
            line=dict(color=color, width=2, shape="spline", smoothing=0.65),
            marker=dict(size=6, color=color, line=dict(width=0)),
            customdata=custom,
            hovertemplate="%{customdata}<extra></extra>",
        ))
    fig.update_layout(
        paper_bgcolor=pal["surface1"], plot_bgcolor=pal["surface1"],
        font=dict(family="Microsoft YaHei, PingFang SC, sans-serif", size=13, color=pal["text"]),
        margin=dict(l=64, r=24, t=44, b=44),
        hovermode="closest",
        hoverlabel=dict(bgcolor=pal["surface1"], bordercolor=pal["border"],
                        font=dict(color=pal["text"], size=12)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0,
                    bgcolor="rgba(0,0,0,0)", font=dict(size=11)),
        showlegend=len(spec["series"]) > 1,
    )
    fig.update_xaxes(title_text="考试次序", dtick=1, showgrid=False,
                     linecolor=pal["border"], tickfont=dict(size=11, color=pal["text2"]),
                     title_font=dict(size=12, color=pal["text2"]))
    fig.update_yaxes(title_text="排名（越小越好）" if spec["rank"] else "分数",
                     gridcolor=pal["border"], zeroline=False,
                     tickfont=dict(size=11, color=pal["text2"]),
                     title_font=dict(size=12, color=pal["text2"]))
    if spec["rank"]:
        top = max(1, int(y_max)) + 1
        fig.update_yaxes(autorange="reversed", range=[top, 0])
    else:
        fig.update_yaxes(range=[0, spec.get("y_max") or (y_max * 1.15 or 100)])
    return fig


def figure_to_png_bytes(fig: go.Figure, width: int = 1500, height: int = 760) -> BytesIO:
    buf = BytesIO()
    fig.write_image(buf, format="png", width=width, height=height, scale=1)
    buf.seek(0)
    return buf

# ----------------------------------------------------------------------------
# Flet 自绘控件（柔和小按钮 / 图标按钮 / 卡片）
# ----------------------------------------------------------------------------
class SoftButton(ft.Container):
    def __init__(self, text, on_click, pal, kind="normal", icon_name=None,
                 width=None, height=36, expand=None):
        self.pal = pal
        self.kind = kind
        if kind == "primary":
            bg, fg = pal["primary"], "#FFFFFF"
            hover = pal["primary_hover"]
        elif kind == "danger":
            bg, fg = with_alpha(pal["danger"], 0.10), pal["danger"]
            hover = with_alpha(pal["danger"], 0.20)
        elif kind == "ghost":
            bg, fg = "transparent", pal["text2"]
            hover = pal["surface2"]
        else:
            bg, fg = pal["surface2"], pal["text"]
            hover = with_alpha(pal["primary"], 0.16)
        row = ft.Row(spacing=6, alignment=ft.MainAxisAlignment.CENTER, tight=True)
        if icon_name:
            row.controls.append(ft.Icon(icon_name, size=16, color=fg))
        if text:
            row.controls.append(ft.Text(text, size=13, color=fg))
        super().__init__(
            content=row, width=width, height=height, expand=expand,
            bgcolor=bg, border_radius=8, alignment=ft.alignment.center,
            padding=ft.padding.symmetric(horizontal=14, vertical=6),
            on_hover=lambda e: self._on_hover(e, hover, bg),
            on_click=on_click, animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
            ink=False,
        )

    def _on_hover(self, e, hover, bg):
        self.bgcolor = hover if e.data == "true" else bg
        self.update()


class SoftIconButton(ft.Container):
    def __init__(self, icon_name, on_click, pal, size=32, color=None, tooltip=None,
                 radius=8):
        self.pal = pal
        self.base_color = color or pal["text2"]
        super().__init__(
            content=ft.Icon(icon_name, size=16, color=self.base_color),
            width=size, height=size, border_radius=radius,
            alignment=ft.alignment.center,
            on_hover=self._hover,
            on_click=on_click,
            tooltip=tooltip,
            animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
            ink=False,
        )

    def _hover(self, e):
        self.bgcolor = self.pal["sidebar_hover"] if e.data == "true" else "transparent"
        self.update()


def section_title(text, pal, size=12):
    return ft.Text(text, size=size, color=pal["text2"], weight=ft.FontWeight.W_500)

# ----------------------------------------------------------------------------
# 主应用
# ----------------------------------------------------------------------------
class ScoreTrackerApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.pal = dict(LIGHT)
        self.dark_mode = False

        self.records: list[dict] = []
        self.main_kind = "score"          # score | rank
        self.score_index = 0
        self.rank_index = 0

        self.table_open = False
        self.current_chart_key = SCORE_CHARTS[0]["key"]
        self.panel_open = False
        self.panel_record_id = None
        self.remark_field: ft.TextField | None = None
        self.remark_save_btn = None

        self.chart_width = 900
        self.chart_height = 440

        self.file_picker = ft.FilePicker(on_result=self._on_import_file)
        self.detail_panel = ft.Container()
        self.table_area = None
        self.tabs_area = None
        self.main_area = None
        self.sidebar = None
        self.header = None
        self.body_backdrop = None
        self.theme_slot = None
        self.nav_slot = None

    # ------------------------------------------------------------------ 启动
    def build(self):
        page = self.page
        page.title = APP_TITLE
        page.bgcolor = self.pal["bg"]
        page.padding = 0
        page.spacing = 0
        try:
            page.window.width = 1360
            page.window.height = 880
            page.window.min_width = 1120
            page.window.min_height = 720
            page.window.center()
        except Exception:
            page.window_width = 1360
            page.window_height = 880
        page.overlay.append(self.file_picker)
        page.on_resize = self._on_resize

        self._apply_theme()
        self.records = fetch_records()

        page.add(
            ft.Row(
                controls=[self._build_sidebar(),
                          ft.Column([self._build_header(), self._build_main_area()],
                                    spacing=0, expand=True)],
                spacing=0, expand=True,
            )
        )
        self._rebuild_content()

    def _apply_theme(self):
        pal = DARK if self.dark_mode else LIGHT
        # 原地更新调色板：所有已创建控件保存的是同一个 dict 引用，切换后自动取到新色值
        self.pal.clear()
        self.pal.update(pal)
        self.page.theme_mode = ft.ThemeMode.DARK if self.dark_mode else ft.ThemeMode.LIGHT
        scheme = ft.ColorScheme(
            primary=pal["primary"], on_primary="#FFFFFF",
            surface=pal["surface1"], on_surface=pal["text"],
            background=pal["bg"], on_background=pal["text"],
            outline=pal["border"], error=pal["danger"],
        )
        theme = ft.Theme(color_scheme=scheme, font_family="Microsoft YaHei")
        self.page.theme = theme
        self.page.dark_theme = theme
        self.page.bgcolor = pal["bg"]
        self.page.update()

    def _toggle_theme(self, e=None):
        self.dark_mode = not self.dark_mode
        self._apply_theme()
        self._rebuild_content()
        if self.panel_open and self.panel_record_id:
            rec = self._record_by_id(self.panel_record_id)
            if rec:
                self._render_detail(rec, animate=False)

    # ------------------------------------------------------------------ 左侧栏
    def _build_sidebar(self):
        self.sidebar = ft.Container(width=214, bgcolor=self.pal["surface2"],
                                    content=ft.Column(controls=self._sidebar_controls(), spacing=0))
        return self.sidebar

    def _sidebar_items(self):
        return [
            ("添加成绩", "ADD", self.open_add_dialog),
            ("导出成绩数据为CSV", "DOWNLOAD", self.export_csv),
            ("保存当前图表为PNG", "IMAGE", self.save_png),
            ("导出全部图表+成绩为PDF", "PICTURE_AS_PDF", self.export_pdf),
            ("导入CSV成绩数据", "UPLOAD_FILE", self.open_import),
        ]

    def _sidebar_controls(self):
        pal = self.pal
        return [
            ft.Container(
                padding=ft.padding.only(left=20, top=24, bottom=18),
                content=ft.Column(spacing=2, controls=[
                    ft.Text("ScoreTracker", size=17, weight=ft.FontWeight.BOLD,
                            color=pal["text"]),
                    ft.Text("成绩追踪分析", size=11, color=pal["text2"]),
                ]),
            ),
            ft.Column(spacing=4, controls=[self._sidebar_item(t, i, cb)
                                           for t, i, cb in self._sidebar_items()]),
        ]

    def _refresh_sidebar(self):
        """主题切换时重建侧栏（背景 + 文字/图标颜色 + hover 色）"""
        if getattr(self, "sidebar", None) is None:
            return
        self.sidebar.bgcolor = self.pal["surface2"]
        self.sidebar.content = ft.Column(controls=self._sidebar_controls(), spacing=0)

    def _sidebar_item(self, text, icon_name, on_click):
        pal = self.pal
        return ft.Container(
            height=42, border_radius=8, margin=ft.margin.symmetric(horizontal=10),
            padding=ft.padding.symmetric(horizontal=12),
            content=ft.Row(spacing=10, controls=[
                ft.Icon(icon(icon_name), size=17, color=pal["text2"]),
                ft.Text(text, size=13, color=pal["text"]),
            ]),
            on_hover=self._sidebar_hover,
            on_click=on_click,
            animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
            ink=False,
        )

    def _sidebar_hover(self, e):
        e.control.bgcolor = self.pal["sidebar_hover"] if e.data == "true" else None
        e.control.update()

    # ------------------------------------------------------------------ 顶栏
    def _build_header(self):
        self.header = ft.Container(height=58, padding=ft.padding.only(left=22, right=18))
        self._refresh_header()
        return self.header

    def _refresh_header(self):
        pal = self.pal
        if getattr(self, "header", None) is None:
            return
        self.header.bgcolor = pal["surface1"]
        self.header.border = ft.border.only(bottom=ft.BorderSide(1, pal["border"]))
        self.nav_slot = ft.Row(spacing=6, controls=[])
        self.theme_slot = ft.Row(spacing=4, controls=[])
        self._refresh_nav()
        self._refresh_theme_switch()
        self.header.content = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[self.nav_slot,
                      ft.Row(spacing=10, controls=[self._table_toggle_btn(), self.theme_slot])],
        )

    def _refresh_nav(self):
        pal = self.pal
        tabs = [("查看成绩数据", "score"), ("排名分析", "rank")]
        self.nav_slot.controls = [self._nav_button(text, kind) for text, kind in tabs]

    def _nav_button(self, text, kind):
        pal = self.pal
        active = self.main_kind == kind
        return ft.Container(
            padding=ft.padding.symmetric(horizontal=14, vertical=8),
            border_radius=8,
            bgcolor=with_alpha(pal["primary"], 0.10) if active else "transparent",
            on_click=lambda e, k=kind: self._switch_main(k),
            on_hover=lambda e, a=active: self._nav_hover(e, a),
            animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
            content=ft.Text(text, size=14,
                            color=pal["primary"] if active else pal["text2"],
                            weight=ft.FontWeight.W_600 if active else ft.FontWeight.W_400),
            ink=False,
        )

    def _nav_hover(self, e, active=False):
        if active:
            return
        e.control.bgcolor = with_alpha(self.pal["primary"], 0.07) if e.data == "true" else "transparent"
        e.control.update()

    def _switch_main(self, kind):
        if self.main_kind == kind:
            return
        self.main_kind = kind
        self._refresh_nav()
        try:
            self._rebuild_content()
        except Exception as ex:
            # 任一页面构建失败时回退，避免界面卡死且状态与画面不一致
            self.main_kind = "score" if kind == "rank" else "rank"
            self._refresh_nav()
            self._toast(f"切换失败：{ex}")
            self.page.update()

    def _table_toggle_btn(self):
        return SoftIconButton(icon("TABLE_CHART"), self._toggle_table, self.pal,
                              size=34, tooltip="成绩数据表（编辑 / 删除记录）")

    def _refresh_theme_switch(self):
        pal = self.pal
        btn = ft.Container(
            width=34, height=30, border_radius=8, alignment=ft.alignment.center,
            bgcolor=with_alpha(pal["primary"], 0.14) if self.dark_mode else pal["surface1"],
            on_click=self._toggle_theme, tooltip="切换亮色 / 暗色",
            on_hover=lambda e: self._theme_hover(e),
            animate=ft.Animation(220, ft.AnimationCurve.EASE_OUT),
            content=ft.Row(spacing=0, alignment=ft.MainAxisAlignment.CENTER, controls=[
                ft.Container(width=16, height=22, alignment=ft.alignment.center,
                             content=ft.Icon(icon("LIGHT_MODE"), size=14,
                                             color=pal["primary"] if not self.dark_mode else pal["text2"])),
                ft.Container(width=16, height=22, alignment=ft.alignment.center,
                             content=ft.Icon(icon("DARK_MODE"), size=14,
                                             color=pal["primary"] if self.dark_mode else pal["text2"])),
            ]),
        )
        wrapper = ft.Container(border_radius=10, bgcolor=pal["surface2"],
                               padding=2, content=btn)
        self.theme_slot.controls = [wrapper]

    def _theme_hover(self, e):
        e.control.opacity = 0.88 if e.data == "true" else 1
        e.control.update()

    # ------------------------------------------------------------------ 主区
    def _build_main_area(self):
        pal = self.pal
        self.table_area = ft.Container(
            height=0, bgcolor=pal["surface1"], clip_behavior=ft.ClipBehavior.HARD_EDGE,
            animate=ft.Animation(260, ft.AnimationCurve.EASE_OUT), content=None,
        )
        self.tabs_area = ft.Container(expand=True, content=None)
        self.detail_panel = ft.Container(
            width=400, top=0, bottom=0, right=0, bgcolor=pal["surface1"],
            offset=ft.Offset(1.1, 0),
            animate_offset=ft.Animation(280, ft.AnimationCurve.EASE_OUT),
            shadow=ft.BoxShadow(blur_radius=28, spread_radius=0,
                                color=with_alpha("#000000", 0.14), offset=ft.Offset(-3, 0)),
            border=ft.border.only(left=ft.BorderSide(1, pal["border"]),
                                  top=ft.BorderSide(1, pal["border"])),
            content=None,
        )
        body = ft.Container(
            left=0, top=0, right=0, bottom=0, bgcolor=pal["bg"],
            content=ft.Column([self.tabs_area, self.table_area], spacing=0, expand=True),
        )
        self.body_backdrop = body
        self.main_area = ft.Stack(controls=[body, self.detail_panel], expand=True)
        return self.main_area

    def _on_resize(self, e):
        self._update_chart_size()
        self._rebuild_content()

    def _update_chart_size(self):
        w = (self.page.width or 1360)
        h = (self.page.height or 880)
        self.chart_width = max(520, int(w - 214 - 100))
        base = int(h - 58 - 150)
        self.chart_height = max(240, base - (300 if self.table_open else 0))

    def _rebuild_content(self):
        """重建标签页 + 表格 + 侧栏 / 顶栏（数据或主题变化时调用）"""
        self._update_chart_size()
        self.records = fetch_records()
        self._refresh_sidebar()
        self._refresh_header()
        self.page.bgcolor = self.pal["bg"]
        if getattr(self, "body_backdrop", None) is not None:
            self.body_backdrop.bgcolor = self.pal["bg"]
        if self.tabs_area is not None:
            self.tabs_area.content = self._build_tabs()
        if self.table_area is not None:
            self.table_area.bgcolor = self.pal["surface1"]
            if self.table_open:
                self.table_area.height = 300
                self.table_area.content = self._build_table()
            else:
                self.table_area.height = 0
                self.table_area.content = None
        if self.panel_open and self.panel_record_id:
            rec = self._record_by_id(self.panel_record_id)
            if rec:
                self._render_detail(rec, animate=False)
            else:
                self._close_detail()
        self.page.update()

    def _build_tabs(self):
        pal = self.pal
        if self.main_kind == "score":
            charts, index = SCORE_CHARTS, self.score_index
        else:
            charts, index = RANK_CHARTS, self.rank_index
        tabs = []
        for i, spec in enumerate(charts):
            tabs.append(ft.Tab(
                text=spec["short"],
                content=ft.Container(
                    padding=ft.padding.only(left=20, right=20, top=12, bottom=14),
                    content=self._build_chart_page(spec),
                ),
            ))
        index = min(index, len(tabs) - 1)
        return ft.Tabs(
            selected_index=index, tabs=tabs, expand=True, animation_duration=200,
            scrollable=True, indicator_color=pal["primary"],
            label_color=pal["text"], unselected_label_color=pal["text2"],
            divider_color=pal["border"],
            on_change=self._on_tab_change,
        )

    def _on_tab_change(self, e):
        idx = e.control.selected_index or 0
        if self.main_kind == "score":
            self.score_index = idx
            self.current_chart_key = SCORE_CHARTS[idx]["key"]
        else:
            self.rank_index = idx
            self.current_chart_key = RANK_CHARTS[idx]["key"]

    def _empty_page(self, header, title, hint_text):
        pal = self.pal
        empty = ft.Container(
            expand=True, alignment=ft.alignment.center,
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8,
                alignment=ft.MainAxisAlignment.CENTER,
                controls=[
                    ft.Icon(icon("INSIGHTS"), size=42, color=with_alpha(pal["text2"], 0.55)),
                    ft.Text(title, size=14, color=pal["text2"]),
                    ft.Text(hint_text, size=11.5, color=pal["placeholder"]),
                ],
            ),
        )
        return ft.Column([header, empty], expand=True, spacing=10)

    def _legend_row(self, spec: dict):
        """多序列图表的自绘图例（Flet LineChart 无原生图例）"""
        pal = self.pal
        items = []
        for label, color_key, _field in spec["series"]:
            items.append(ft.Row(spacing=6, tight=True, controls=[
                ft.Container(width=9, height=9, border_radius=5,
                             bgcolor=series_color(pal, color_key)),
                ft.Text(label, size=11.5, color=pal["text"]),
            ]))
        return ft.Row(spacing=16, wrap=True, run_spacing=6,
                      vertical_alignment=ft.CrossAxisAlignment.CENTER,
                      controls=items)

    def _build_chart_page(self, spec: dict):
        pal = self.pal
        header = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Column(spacing=2, controls=[
                    ft.Text(spec["title"], size=15, weight=ft.FontWeight.W_600, color=pal["text"]),
                    ft.Text(spec["hint"], size=11.5, color=pal["text2"]),
                ]),
                ft.Text(f"共 {len(self.records)} 条记录", size=11.5, color=pal["text2"]),
            ],
        )
        if len(self.records) < 2:
            return self._empty_page(header, "记录不足 2 条，无法生成趋势图",
                                    "点击左侧「添加成绩」录入考试记录，或导入 CSV")

        data = self._chart_data_for(spec)
        if len(data) < 2:
            if spec["rank"]:
                title = "这张排名图暂无可绘制的数据"
                hint = "单科排名为选填，在「添加成绩」里填写对应排名后即可生成折线"
            else:
                title = "这张图暂无可绘制的数据"
                hint = "请检查对应科目的分数是否已填写完整"
            return self._empty_page(header, title, hint)

        body = ft.Container(expand=True, alignment=ft.alignment.center,
                            content=self._build_flet_chart(spec))
        blocks = [header]
        if len(spec["series"]) > 1:
            blocks.append(self._legend_row(spec))
        blocks.append(body)
        return ft.Column(blocks, expand=True, spacing=10)


    # ------------------------------------------------------------------ Flet 折线图
    def _chart_data_for(self, spec: dict) -> list[dict]:
        fields = [s[2] for s in spec["series"]]
        return [r for r in self.records
                if all(r.get(f) is not None for f in fields)]

    def _build_flet_chart(self, spec: dict):
        pal = self.pal
        data = self._chart_data_for(spec)
        if not data:
            # 防御：无有效数据时不要进入坐标轴计算（rank 图 max() 会抛异常）
            return ft.Container(height=self.chart_height)
        bottom_labels = [ft.ChartAxisLabel(
            value=i, label=ft.Text(str(i), size=10, color=pal["text2"])) for i in range(1, len(data) + 1)]

        series = []
        for label, color_key, field in spec["series"]:
            color = series_color(pal, color_key)
            points, customs = [], []
            for i, rec in enumerate(data, start=1):
                val = rec[field]
                y = float(val) * (-1 if spec["rank"] else 1)
                tooltip = f"{rec['exam_name']} | {rec['exam_date']}\n{tooltip_value_line(spec, label, val, field)}"
                rate = tooltip_rate_line(spec, val, field)
                if rate:
                    tooltip += f"\n{rate}"
                points.append(ft.LineChartDataPoint(
                    x=i, y=y, tooltip=tooltip, show_tooltip=True,
                    point=ft.ChartCirclePoint(radius=3, color=color),
                    selected_point=ft.ChartCirclePoint(radius=5.5, color=color),
                ))
                customs.append(rec)
            series.append(ft.LineChartData(
                data_points=points, color=color, stroke_width=2, curved=True,
                prevent_curve_over_shooting=True, point=True,
                selected_point=ft.ChartCirclePoint(radius=5.5, color=color),
            ))

        if spec["rank"]:
            top = max(int(r[s[2]]) for r in data for s in spec["series"]) + 1
            step = max(1, top // 6)
            tick_values = list(range(1, top + 0, step)) or [1]
            left_labels = [ft.ChartAxisLabel(
                value=-v, label=ft.Text(str(v), size=10, color=pal["text2"])) for v in tick_values]
            min_y, max_y = -top, -0.5
            left_title = ft.Text("排名（越小越好）", size=10, color=pal["text2"])
        else:
            left_labels = None
            min_y, max_y = 0, spec.get("y_max") or 100
            left_title = ft.Text("分数", size=10, color=pal["text2"])

        return ft.LineChart(
            data_series=series,
            width=self.chart_width, height=self.chart_height,
            min_x=0.4, max_x=len(data) + 0.6,
            min_y=min_y, max_y=max_y,
            border=ft.border.all(0, "transparent"),
            bgcolor=pal["surface1"],
            tooltip_bgcolor=pal["surface2"],
            tooltip_rounded_radius=6,
            tooltip_max_content_width=290,
            tooltip_margin=10, tooltip_padding=10,
            tooltip_show_on_top_of_chart_box_area=False,
            left_axis=ft.ChartAxis(show_labels=True, labels=left_labels,
                                   labels_size=34, title=left_title, title_size=10),
            bottom_axis=ft.ChartAxis(labels=bottom_labels, labels_size=26,
                                     title=ft.Text("考试次序", size=10, color=pal["text2"]),
                                     title_size=10),
            horizontal_grid_lines=ft.ChartGridLines(color=pal["border"], width=1, dash_pattern=[4, 6]),
            vertical_grid_lines=ft.ChartGridLines(color=with_alpha(pal["border"], 0.55), width=1),
            on_chart_event=lambda e: self._on_chart_event(e, data),
        )

    def _on_chart_event(self, e, data):
        try:
            if getattr(e, "type", "") not in ("tap", "long_press"):
                return
            spots = getattr(e, "spots", None)
            if not spots:
                return
            idx = spots[0].bar_index
            if 0 <= idx < len(data):
                self._render_detail(data[idx])
        except Exception:
            pass

    # ------------------------------------------------------------------ 右侧详情面板
    def _record_by_id(self, rid):
        for r in self.records:
            if r["id"] == rid:
                return r
        return None

    def _render_detail(self, record: dict, animate: bool = True):
        pal = self.pal
        self.panel_record_id = record["id"]
        self.panel_open = True
        self.detail_panel.bgcolor = pal["surface1"]
        self.detail_panel.border = ft.border.only(
            left=ft.BorderSide(1, pal["border"]), top=ft.BorderSide(1, pal["border"]))
        self.detail_panel.content = self._build_panel(record)

        if animate:
            self.detail_panel.offset = ft.Offset(0, 0)
        else:
            self.detail_panel.animate_offset = None
            self.detail_panel.offset = ft.Offset(0, 0)
            self.page.update()
            self.detail_panel.animate_offset = ft.Animation(280, ft.AnimationCurve.EASE_OUT)
            return
        self.page.update()

    def _close_detail(self, e=None):
        self.panel_open = False
        self.detail_panel.offset = ft.Offset(1.1, 0)
        self.page.update()

    def _kv_row(self, label, value, pal, value_color=None):
        return ft.Row(spacing=8, controls=[
            ft.Text(label, size=12, color=pal["text2"], width=78),
            ft.Text(str(value), size=13, color=value_color or pal["text"],
                    weight=ft.FontWeight.W_500),
        ])

    def _build_panel(self, rec: dict):
        pal = self.pal

        def fmt(v):
            return fmt_num(v)

        rows = [
            ft.Text("考试详情", size=16, weight=ft.FontWeight.W_600, color=pal["text"]),
            ft.Container(height=1, bgcolor=pal["border"]),
            self._kv_row("考试名称", rec["exam_name"], pal),
            self._kv_row("考试日期", rec["exam_date"], pal),
            ft.Text("六科成绩", size=12, color=pal["text2"], weight=ft.FontWeight.W_500),
        ]
        for s in SUBJECTS:
            if s["has_raw"]:
                rows.append(self._kv_row(
                    f"{s['name']}（赋后）",
                    f"{fmt(rec[s['key'] + '_final'])}  / 满分 {s['full']}", pal))
                rows.append(self._kv_row(
                    f"{s['name']}（赋前）", fmt(rec[s["key"] + "_raw"]), pal,
                    value_color=pal["text2"]))
            else:
                rows.append(self._kv_row(s["name"], f"{fmt(rec[s['key']])}  / 满分 {s['full']}", pal))
        rows.append(ft.Container(height=1, bgcolor=pal["border"]))
        rows.append(self._kv_row("赋后总分", fmt(rec["total_final"]), pal, value_color=pal["primary"]))
        rows.append(self._kv_row("赋前总分", fmt(rec["total_raw"]), pal))
        rows.append(ft.Container(height=1, bgcolor=pal["border"]))
        rows.append(ft.Text("排名", size=12, color=pal["text2"], weight=ft.FontWeight.W_500))
        rank_items = []
        for s in SUBJECTS:
            rank_items.append(ft.Container(
                width=104, padding=4,
                content=ft.Column(spacing=0, controls=[
                    ft.Text(s["name"], size=11, color=pal["text2"]),
                    ft.Text(fmt(rec[s["key"] + "_rank"]), size=14, color=pal["text"],
                            weight=ft.FontWeight.W_600),
                ])))
        rank_items.append(ft.Container(
            width=104, padding=4,
            content=ft.Column(spacing=0, controls=[
                ft.Text("总成绩", size=11, color=pal["text2"]),
                ft.Text(fmt(rec["total_rank"]), size=14, color=pal["primary"],
                        weight=ft.FontWeight.W_600),
            ])))
        rows.append(ft.Row(controls=rank_items, wrap=True, spacing=0, run_spacing=6))
        rows.append(ft.Container(height=1, bgcolor=pal["border"]))

        # 备注：只读展示 → 点击进入编辑
        remark = ft.TextField(
            value=rec.get("remark") or "",
            multiline=True, min_lines=3, max_lines=5,
            read_only=True, text_size=12.5,
            hint_text="点击此处可编辑备注",
            border_radius=8, border_color=pal["border"], focused_border_color=pal["primary"],
            bgcolor=pal["surface2"], color=pal["text"],
            content_padding=10,
            on_focus=lambda e: self._enter_remark_edit(),
        )
        self.remark_field = remark
        save_btn = SoftButton("保存", lambda e: self._save_remark(), pal,
                              kind="primary", height=32, width=84)
        save_btn.visible = False
        self.remark_save_btn = save_btn

        rows.append(ft.Row(spacing=6, controls=[
            ft.Text("备注", size=12, color=pal["text2"]),
            ft.Text("（点击文本框可编辑）", size=10.5, color=pal["placeholder"]),
        ]))
        rows.append(remark)

        close_btn = SoftIconButton(icon("CLOSE"), self._close_detail, pal, size=30,
                                   tooltip="收起面板")
        header = ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[ft.Text("考试详情", size=15, weight=ft.FontWeight.W_600,
                                          color=pal["text"]), close_btn])
        rows[0] = header

        return ft.Container(
            padding=ft.padding.only(left=20, right=20, top=14, bottom=16),
            content=ft.Column(
                expand=True, spacing=10, scroll=ft.ScrollMode.AUTO,
                controls=[
                    header,
                    ft.Container(height=1, bgcolor=pal["border"]),
                    *rows[2:],
                    ft.Row(alignment=ft.MainAxisAlignment.END, controls=[save_btn]),
                ],
            ),
        )

    def _enter_remark_edit(self):
        if not self.remark_field or not self.remark_field.read_only:
            return
        self.remark_field.read_only = False
        self.remark_field.bgcolor = self.pal["surface1"]
        self.remark_field.border_color = self.pal["primary"]
        if self.remark_save_btn:
            self.remark_save_btn.visible = True
        self.page.update()

    def _save_remark(self):
        if not self.panel_record_id or not self.remark_field:
            return
        update_remark(self.panel_record_id, self.remark_field.value or "")
        self._toast("备注已保存")
        self._rebuild_content()
        rec = self._record_by_id(self.panel_record_id)
        if rec:
            self._render_detail(rec, animate=False)

    # ------------------------------------------------------------------ 数据表格
    def _toggle_table(self, e=None):
        self.table_open = not self.table_open
        self._rebuild_content()

    def _build_table(self):
        pal = self.pal
        cols = ["考试名称", "考试日期"]
        for s in SUBJECTS:
            if s["has_raw"]:
                cols.append(f"{s['name']}原始")
                cols.append(f"{s['name']}赋后")
            else:
                cols.append(s["name"])
        cols += ["赋前总分", "赋后总分", "总排名", "备注", "操作"]

        def cell(v, color=None, weight=None, width=64):
            return ft.DataCell(ft.Container(
                width=width, alignment=ft.alignment.center,
                content=ft.Text(fmt_num(v), size=11.5,
                                color=color or pal["text2"], weight=weight,
                                text_align=ft.TextAlign.CENTER)))

        rows = []
        for rec in self.records:
            cells = [
                ft.DataCell(ft.Container(width=150, content=ft.Text(
                    rec["exam_name"], size=11.5, color=pal["text"],
                    overflow=ft.TextOverflow.ELLIPSIS, max_lines=1))),
                ft.DataCell(ft.Container(width=92, content=ft.Text(
                    rec["exam_date"], size=11.5, color=pal["text2"]))),
            ]
            for s in SUBJECTS:
                if s["has_raw"]:
                    cells.append(cell(rec[s["key"] + "_raw"]))
                    cells.append(cell(rec[s["key"] + "_final"], pal["text"]))
                else:
                    cells.append(cell(rec[s["key"]], pal["text"]))
            cells.append(cell(rec["total_raw"]))
            cells.append(cell(rec["total_final"], pal["primary"], ft.FontWeight.W_600))
            cells.append(cell(rec["total_rank"]))
            cells.append(ft.DataCell(ft.Container(width=160, content=ft.Text(
                rec.get("remark") or "", size=11, color=pal["text2"],
                overflow=ft.TextOverflow.ELLIPSIS, max_lines=1))))
            cells.append(ft.DataCell(ft.Row(spacing=4, tight=True, controls=[
                SoftButton("编辑", lambda e, r=rec: self.open_add_dialog(edit_record=r),
                           pal, kind="ghost", height=28, width=52),
                SoftButton("删除", lambda e, r=rec: self._confirm_delete(r),
                           pal, kind="danger", height=28, width=52),
            ])))
            rows.append(ft.DataRow(cells=cells))

        table = ft.DataTable(
            columns=[ft.DataColumn(ft.Text(c, size=11.5, color=pal["text2"],
                                           weight=ft.FontWeight.W_600)) for c in cols],
            rows=rows,
            heading_row_color=pal["surface2"],
            heading_row_height=38, data_row_min_height=42, data_row_max_height=42,
            divider_thickness=0.5, horizontal_lines=ft.BorderSide(0.5, pal["border"]),
            horizontal_margin=8, column_spacing=12,
            bgcolor=pal["surface1"],
        )
        head = ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
            ft.Text(f"成绩数据表 · 共 {len(self.records)} 条", size=13,
                    weight=ft.FontWeight.W_600, color=pal["text"]),
            ft.Row(spacing=6, controls=[
                SoftButton("新增", lambda e: self.open_add_dialog(), pal,
                           icon_name=icon("ADD"), kind="ghost", height=28),
                SoftIconButton(icon("CLOSE"), self._toggle_table, pal, size=28,
                               tooltip="收起数据表"),
            ]),
        ])
        return ft.Column(spacing=6, controls=[
            ft.Container(padding=ft.padding.only(left=18, right=12, top=8), content=head),
            ft.Container(expand=True,
                         border=ft.border.only(top=ft.BorderSide(1, pal["border"])),
                         content=ft.Row([table], scroll=ft.ScrollMode.ALWAYS, expand=True)),
        ])

    def _confirm_delete(self, rec):
        pal = self.pal

        def do_delete(e):
            delete_record(rec["id"])
            self.page.close(dlg)
            if self.panel_record_id == rec["id"]:
                self._close_detail()
            self._toast(f"已删除：{rec['exam_name']}")
            self._rebuild_content()

        dlg = ft.AlertDialog(
            modal=True, bgcolor=pal["surface1"],
            title=ft.Text("删除记录", size=15, color=pal["text"]),
            content=ft.Text(f"确定删除「{rec['exam_name']}（{rec['exam_date']}）」这条记录吗？此操作不可恢复。",
                            size=13, color=pal["text2"]),
            actions=[
                SoftButton("取消", lambda e: self.page.close(dlg), pal, kind="ghost"),
                SoftButton("删除", do_delete, pal, kind="danger"),
            ],
        )
        self.page.open(dlg)

    # ------------------------------------------------------------------ 录入 / 编辑弹窗
    def open_add_dialog(self, e=None, edit_record=None):
        pal = self.pal
        is_edit = edit_record is not None
        fields: dict[str, ft.TextField] = {}

        # 表单可用宽度（弹窗 760 - 左右各 24 的 content padding）
        FORM_W = 712

        def make_field(key, label, width=None, hint=None, read_only=False, max_lines=1,
                       expand=False):
            f = ft.TextField(
                label=label, value="" if edit_record is None or edit_record.get(key) is None
                else str(edit_record.get(key)),
                width=width, expand=expand, dense=True, text_size=12.5, read_only=read_only,
                hint_text=hint, border_radius=8,
                border_color=pal["border"], focused_border_color=pal["primary"],
                color=pal["text"], label_style=ft.TextStyle(size=11.5, color=pal["text2"]),
                multiline=max_lines > 1, min_lines=max_lines, max_lines=max_lines,
                content_padding=8,
                bgcolor=pal["surface1"] if not read_only else pal["surface2"],
            )
            fields[key] = f
            return f

        # --- 基本信息
        name_f = make_field("exam_name", "考试名称", expand=True)
        date_f = make_field("exam_date", "考试日期（YYYY-MM-DD）", expand=True)
        if edit_record:
            date_f.value = edit_record["exam_date"]

        def open_date_picker(e):
            dp = ft.DatePicker(
                first_date=datetime(2000, 1, 1), last_date=datetime(2100, 12, 31),
                value=self._parse_date(date_f.value) or datetime.now(),
                on_change=lambda ev: self._pick_date(ev, date_f),
            )
            self.page.open(dp)

        info_row = ft.Row(
            spacing=14, vertical_alignment=ft.CrossAxisAlignment.START,
            controls=[
                name_f,
                ft.Row(spacing=6, expand=True, vertical_alignment=ft.CrossAxisAlignment.START,
                       controls=[date_f, SoftIconButton(icon("CALENDAR_TODAY"),
                                                        open_date_picker, pal, size=38,
                                                        tooltip="选择日期")]),
            ],
        )

        # --- 语数英物（两列，每列一个科目的「分数 + 排名」，宽度自适应）
        subject_blocks = []
        for s in SUBJECTS:
            if s["has_raw"]:
                continue
            score_f = make_field(s["key"], f"{s['name']} 最终分", hint=f"0~{s['full']}",
                                 expand=True)
            rank_f = make_field(s["key"] + "_rank", "单科排名", width=104)
            score_f.on_change = lambda e: self._refresh_totals(fields)
            subject_blocks.append(ft.Column(spacing=6, controls=[
                section_title(f"{s['name']}（满分 {s['full']}）", pal, size=11.5),
                ft.Row(spacing=8, vertical_alignment=ft.CrossAxisAlignment.START,
                       controls=[score_f, rank_f]),
            ]))

        subjects_grid = ft.Row(
            spacing=24, vertical_alignment=ft.CrossAxisAlignment.START,
            controls=[ft.Column(spacing=14, expand=True, controls=subject_blocks[:2]),
                      ft.Column(spacing=14, expand=True, controls=subject_blocks[2:])],
        )

        # --- 化生（赋前 / 赋后 / 排名，同一行三等分）
        def raw_block(prefix, name):
            return ft.Column(expand=True, spacing=6, controls=[
                section_title(f"{name}（满分 100，区分赋前/赋后）", pal, size=11.5),
                ft.Row(spacing=8, vertical_alignment=ft.CrossAxisAlignment.START,
                       controls=[make_field(f"{prefix}_raw", "赋分前原始分", hint="0~100",
                                            expand=True),
                                 make_field(f"{prefix}_final", "赋分后最终分", hint="0~100",
                                            expand=True),
                                 make_field(f"{prefix}_rank", "排名", width=84)]),
            ])

        chem_bio_row = ft.Row(
            spacing=24, vertical_alignment=ft.CrossAxisAlignment.START,
            controls=[raw_block("chem", "化学"), raw_block("bio", "生物")],
        )
        for key in ("chem_raw", "chem_final", "bio_raw", "bio_final"):
            fields[key].on_change = lambda e: self._refresh_totals(fields)

        # --- 总分
        total_row = ft.Row(
            spacing=10, vertical_alignment=ft.CrossAxisAlignment.START,
            controls=[
                make_field("total_raw", "赋前总分（自动）", read_only=True, expand=True),
                make_field("total_final", "赋后总分（自动）", read_only=True, expand=True),
                make_field("total_rank", "总成绩全校排名", width=168),
            ],
        )
        self._refresh_totals(fields)

        remark_f = make_field("remark", "备注", width=FORM_W, max_lines=3)

        form = ft.Column(spacing=14, controls=[
            info_row,
            ft.Container(height=1, bgcolor=pal["border"]),
            subjects_grid,
            ft.Container(height=1, bgcolor=pal["border"]),
            chem_bio_row,
            ft.Container(height=1, bgcolor=pal["border"]),
            ft.Column(spacing=6, controls=[
                section_title("总分（程序自动计算，不可手动输入）", pal, size=11.5),
                total_row,
            ]),
            ft.Container(height=1, bgcolor=pal["border"]),
            remark_f,
        ])

        def submit(e):
            for f in fields.values():
                if f.error_text:
                    f.error_text = ""
            data, errors = self._collect_form(fields)
            if errors:
                for key, msg in errors.items():
                    if key in fields:
                        fields[key].error_text = msg
                self.page.update()
                self._toast("请检查标红的输入项")
                return
            if edit_record:
                update_record(edit_record["id"], data)
                self._toast("记录已更新")
            else:
                insert_record(data)
                self._toast("成绩已添加")
            self.page.close(dlg)
            self._rebuild_content()

        action_row = ft.Row(
            spacing=10, alignment=ft.MainAxisAlignment.END,
            controls=[
                SoftButton("取消", lambda e: self.page.close(dlg), pal, kind="ghost", width=96),
                SoftButton("保存", submit, pal, kind="primary", width=112),
            ],
        )
        dlg = ft.AlertDialog(
            modal=True, bgcolor=pal["surface1"],
            title=ft.Text("编辑成绩" if is_edit else "添加成绩", size=16, color=pal["text"]),
            content=ft.Container(width=760, content=form),
            actions=[action_row],
            actions_padding=ft.padding.only(left=20, right=20, bottom=16, top=2),
        )
        self.page.open(dlg)

    def _parse_date(self, text):
        for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
            try:
                return datetime.strptime((text or "").strip(), fmt)
            except Exception:
                continue
        return None

    def _pick_date(self, e, date_field):
        val = e.control.value
        if val:
            date_field.value = val.strftime("%Y-%m-%d")
        date_field.update()
        self.page.close(e.control)

    def _refresh_totals(self, fields):
        data = {}
        for key in ("chinese", "math", "english", "physics", "chem_raw", "chem_final",
                    "bio_raw", "bio_final"):
            if key in fields:
                try:
                    raw_val = str(fields[key].value).strip()
                    data[key] = float(raw_val) if raw_val else None
                except Exception:
                    data[key] = None
        raw, final = calc_totals(data)
        if "total_raw" in fields:
            fields["total_raw"].value = "" if raw is None else fmt_num(raw)
        if "total_final" in fields:
            fields["total_final"].value = "" if final is None else fmt_num(final)
        try:
            for k in ("total_raw", "total_final"):
                if k in fields:
                    fields[k].update()
        except Exception:
            pass

    def _collect_form(self, fields):
        errors = {}

        def text(key):
            f = fields.get(key)
            return (f.value or "").strip() if f else ""

        name = text("exam_name")
        if not name:
            errors["exam_name"] = "考试名称不能为空"

        date_text = text("exam_date")
        if not date_text:
            errors["exam_date"] = "请选择考试日期"
        elif self._parse_date(date_text) is None:
            errors["exam_date"] = "日期格式应为 YYYY-MM-DD"
        else:
            date_text = self._parse_date(date_text).strftime("%Y-%m-%d")

        data = {"exam_name": name, "exam_date": date_text,
                "remark": (fields["remark"].value or "").strip()}

        required_scores = {s["key"]: s["full"] for s in SUBJECTS if not s["has_raw"]}
        for key, full in required_scores.items():
            val = text(key)
            if not val:
                errors[key] = "必填"
                continue
            try:
                n = float(val)
            except ValueError:
                errors[key] = "需为数字（可含小数）"
                continue
            if n < 0:
                errors[key] = "不能小于 0"
            elif n > full:
                errors[key] = f"不能超过 {full}"
            else:
                data[key] = tidy_num(n)

        for key, full in (("chem_raw", 100), ("chem_final", 100),
                          ("bio_raw", 100), ("bio_final", 100)):
            val = text(key)
            if not val:
                errors[key] = "必填"
                continue
            try:
                n = float(val)
            except ValueError:
                errors[key] = "需为数字（可含小数）"
                continue
            if n < 0:
                errors[key] = "不能小于 0"
            elif n > full:
                errors[key] = f"不能超过 {full}"
            else:
                data[key] = tidy_num(n)

        for s in SUBJECTS:
            key = s["key"] + "_rank"
            val = text(key)
            if val:
                try:
                    n = int(val)
                    if n < 0:
                        errors[key] = "不能小于 0"
                    else:
                        data[key] = n
                except ValueError:
                    errors[key] = "需为整数"
            else:
                data[key] = None

        val = text("total_rank")
        if not val:
            errors["total_rank"] = "总成绩排名必填"
        else:
            try:
                n = int(val)
                if n < 0:
                    errors["total_rank"] = "不能小于 0"
                else:
                    data["total_rank"] = n
            except ValueError:
                errors["total_rank"] = "需为整数"

        if not errors:
            raw, final = calc_totals(data)
            data["total_raw"] = raw
            data["total_final"] = final
        return data, errors

    # ------------------------------------------------------------------ 导入 / 导出
    def _ensure_export_dir(self) -> Path:
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        return EXPORT_DIR

    def export_csv(self, e=None):
        if not self.records:
            self._toast("还没有成绩记录")
            return
        path = self._ensure_export_dir() / f"ScoreTracker_成绩_{datetime.now():%Y%m%d_%H%M%S}.csv"
        df = pd.DataFrame(self.records, columns=DB_COLUMNS)
        df = df.rename(columns=CSV_HEADER_CN)
        df.to_csv(path, index=False, encoding="utf-8-sig")
        self._toast(f"已导出 CSV：{path.name}")

    def _current_spec(self):
        if self.main_kind == "score":
            return SCORE_CHARTS[min(self.score_index, len(SCORE_CHARTS) - 1)]
        return RANK_CHARTS[min(self.rank_index, len(RANK_CHARTS) - 1)]

    def save_png(self, e=None):
        if len(self.records) < 2:
            self._toast("记录不足 2 条，无法导出图表")
            return
        spec = self._current_spec()
        data = self._chart_data_for(spec)
        if len(data) < 2:
            reason = "该科排名尚未填写" if spec["rank"] else "对应分数未填写完整"
            self._toast(f"「{spec['short']}」有效数据不足 2 条（{reason}）")
            return
        try:
            fig = plotly_figure(data, spec, self.pal)
            name = f"图表_{spec['short']}_{datetime.now():%Y%m%d_%H%M%S}.png"
            path = self._ensure_export_dir() / name
            fig.write_image(str(path), width=1500, height=760, scale=1)
            self._toast(f"已保存 PNG：{name}")
        except Exception as ex:
            self._toast(f"导出失败：{ex}")

    def export_pdf(self, e=None):
        if len(self.records) < 2:
            self._toast("记录不足 2 条，无法导出 PDF")
            return
        self._toast("正在生成 PDF，请稍候…")
        self.page.run_thread(self._pdf_worker)

    def _pdf_worker(self):
        try:
            path = self._pdf_build()
            self._toast(f"已导出 PDF：{path.name}")
        except Exception as ex:
            traceback.print_exc()
            self._toast(f"PDF 导出失败：{ex}")

    def _pdf_build(self) -> Path:
        font_name = self._register_pdf_font()
        out = self._ensure_export_dir() / f"ScoreTracker_成绩报表_{datetime.now():%Y%m%d_%H%M%S}.pdf"
        doc = SimpleDocTemplate(str(out), pagesize=landscape(A4),
                                leftMargin=14 * mm, rightMargin=14 * mm,
                                topMargin=12 * mm, bottomMargin=12 * mm,
                                title="ScoreTracker 成绩报表")
        styles = getSampleStyleSheet()
        base = ParagraphStyle("cn", parent=styles["Normal"], fontName=font_name or "Helvetica",
                              fontSize=9, leading=13, textColor=rl_colors.HexColor(LIGHT["text"]))
        h1 = ParagraphStyle("cn_h1", parent=base, fontSize=18, leading=24,
                            textColor=rl_colors.HexColor(LIGHT["primary"]), spaceAfter=10)
        h2 = ParagraphStyle("cn_h2", parent=base, fontSize=12, leading=18,
                            textColor=rl_colors.HexColor(LIGHT["text"]), spaceBefore=6, spaceAfter=6)

        flow = [Paragraph("ScoreTracker 成绩报表", h1),
                Paragraph(f"生成时间：{datetime.now():%Y-%m-%d %H:%M}　｜　共 {len(self.records)} 条考试记录", base),
                Spacer(1, 6 * mm)]

        # ---- 成绩明细表
        head = ["考试名称", "日期", "语文", "数学", "英语", "物理",
                "化学(原始)", "化学(赋后)", "生物(原始)", "生物(赋后)",
                "赋前总分", "赋后总分", "总排名"]
        data_rows = [head]
        for r in self.records:
            data_rows.append([
                r["exam_name"], r["exam_date"],
                str(r["chinese"]), str(r["math"]), str(r["english"]), str(r["physics"]),
                str(r["chem_raw"]), str(r["chem_final"]), str(r["bio_raw"]), str(r["bio_final"]),
                str(r["total_raw"]), str(r["total_final"]), str(r["total_rank"]),
            ])
        table = Table(data_rows, repeatRows=1, colWidths=[52 * mm, 24 * mm] + [17 * mm] * 11)
        table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), font_name or "Helvetica"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("TEXTCOLOR", (0, 0), (-1, -1), rl_colors.HexColor("#2D333F")),
            ("BACKGROUND", (0, 0), (-1, 0), rl_colors.HexColor("#F2F3F6")),
            ("TEXTCOLOR", (0, 0), (-1, 0), rl_colors.HexColor("#5B86C2")),
            ("GRID", (0, 0), (-1, -1), 0.25, rl_colors.HexColor("#E1E4EB")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (2, 1), (-1, -1), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        flow += [table, Spacer(1, 4 * mm),
                 Paragraph("注：化学、生物同时记录赋分前原始分与赋分后最终分；总分按赋后分计算。", base)]

        # ---- 全部图表（浅色配色，打印更清晰）
        chart_width = 250 * mm
        chart_height = chart_width * 0.46
        for group, charts in (("一、成绩趋势（查看成绩数据）", SCORE_CHARTS),
                              ("二、排名分析", RANK_CHARTS)):
            flow.append(PageBreak())
            flow.append(Paragraph(group, h2))
            for spec in charts:
                data = self._chart_data_for(spec)
                if len(data) < 2:
                    flow.append(Paragraph(f"{spec['title']}：记录不足 2 条，未生成图表。", base))
                    continue
                fig = plotly_figure(data, spec, LIGHT)
                buf = figure_to_png_bytes(fig, width=1500, height=690)
                flow.append(Paragraph(spec["title"], base))
                flow.append(RLImage(buf, width=chart_width, height=chart_height))
                flow.append(Spacer(1, 3 * mm))

        doc.build(flow)
        return out

    def _register_pdf_font(self):
        candidates = [
            ("MSYH", r"C:\Windows\Fonts\msyh.ttc", 0),
            ("MSYHBD", r"C:\Windows\Fonts\msyhbd.ttc", 0),
            ("SIMHEI", r"C:\Windows\Fonts\simhei.ttf", None),
            ("SIMSUN", r"C:\Windows\Fonts\simsun.ttc", 0),
        ]
        for name, path, idx in candidates:
            if not os.path.exists(path):
                continue
            try:
                if idx is None:
                    pdfmetrics.registerFont(TTFont(name, path))
                else:
                    pdfmetrics.registerFont(TTFont(name, path, subfontIndex=idx))
                return name
            except Exception:
                continue
        return None

    # ------------------------------------------------------------------ CSV 导入
    def open_import(self, e=None):
        self.file_picker.pick_files(allow_multiple=False, allowed_extensions=["csv"],
                                    dialog_title="选择要导入的 CSV 成绩文件")

    def _on_import_file(self, e: ft.FilePickerResultEvent):
        if not e.files:
            return
        path = e.files[0].path
        try:
            df = pd.read_csv(path, encoding="utf-8-sig")
        except Exception:
            try:
                df = pd.read_csv(path, encoding="gbk")
            except Exception as ex:
                self._toast(f"读取失败：{ex}")
                return
        df.columns = [str(c).strip() for c in df.columns]

        cn2key = {v: k for k, v in CSV_HEADER_CN.items()}
        df = df.rename(columns={c: cn2key.get(c, c) for c in df.columns})

        required = ["exam_name", "exam_date", "chinese", "math", "english", "physics",
                    "chem_raw", "chem_final", "bio_raw", "bio_final"]
        missing = [CSV_HEADER_CN[k] for k in required if k not in df.columns]
        if missing:
            self._toast("CSV 缺少必要列：" + "、".join(missing))
            return

        rows = []
        skipped = 0
        for _, r in df.iterrows():
            raw, final = calc_totals({k: self._num(r.get(k)) for k in
                                      ("chinese", "math", "english", "physics",
                                       "chem_raw", "chem_final", "bio_raw", "bio_final")})
            rec = {
                "exam_name": str(r.get("exam_name") or "").strip(),
                "exam_date": str(r.get("exam_date") or "").strip()[:10],
                "remark": "" if pd.isna(r.get("remark")) else str(r.get("remark")),
                "total_raw": raw, "total_final": final,
                "total_rank": self._num(r.get("total_rank")),
            }
            for s in SUBJECTS:
                rec[s["key"]] = self._num(r.get(s["key"]))
                rec[s["key"] + "_rank"] = self._num(r.get(s["key"] + "_rank"))
            for k in ("chem_raw", "chem_final", "bio_raw", "bio_final"):
                rec[k] = self._num(r.get(k))
            if not rec["exam_name"] or not rec["exam_date"]:
                skipped += 1
                continue
            rows.append(rec)

        if not rows:
            self._toast("CSV 中没有可导入的有效记录")
            return

        existing_names = {r["exam_name"] for r in self.records}
        dup = [r for r in rows if r["exam_name"] in existing_names]
        if dup:
            self._ask_duplicates(rows, len(dup), skipped)
        else:
            self._do_import(rows, "skip")
            if skipped:
                self._toast(f"已导入 {len(rows)} 条记录，跳过 {skipped} 条无效行")
            else:
                self._toast(f"已导入 {len(rows)} 条记录")

    @staticmethod
    def _num(v):
        try:
            if v is None or (isinstance(v, float) and pd.isna(v)):
                return None
            if isinstance(v, str) and not v.strip():
                return None
            return tidy_num(v)
        except Exception:
            return None

    def _ask_duplicates(self, rows, dup_count, skipped):
        pal = self.pal

        def choose(mode):
            def handler(e):
                self.page.close(dlg)
                self._do_import(rows, mode)
                msg = f"导入完成（跳过 {skipped} 条无效行）" if skipped else "导入完成"
                self._toast(msg)
            return handler

        dlg = ft.AlertDialog(
            modal=True, bgcolor=pal["surface1"],
            title=ft.Text("发现重复考试名称", size=15, color=pal["text"]),
            content=ft.Text(f"本次导入有 {dup_count} 条记录的考试名称与已有记录重复，"
                            f"请选择处理方式：\n\n覆盖：用新数据替换同名旧记录\n跳过：保留旧记录，只导入不重复的部分",
                            size=12.5, color=pal["text2"]),
            actions=[
                SoftButton("取消", lambda e: self.page.close(dlg), pal, kind="ghost"),
                SoftButton("跳过重复", choose("skip"), pal),
                SoftButton("覆盖同名", choose("overwrite"), pal, kind="primary"),
            ],
        )
        self.page.open(dlg)

    def _do_import(self, rows, mode):
        names = {r["exam_name"] for r in self.records}
        if mode == "overwrite":
            for rec in rows:
                existing = next((r for r in self.records if r["exam_name"] == rec["exam_name"]), None)
                if existing:
                    update_record(existing["id"], rec)
                else:
                    insert_record(rec)
                    names.add(rec["exam_name"])
        else:
            for rec in rows:
                if rec["exam_name"] in names:
                    continue
                insert_record(rec)
                names.add(rec["exam_name"])
        self._rebuild_content()

    # ------------------------------------------------------------------ 提示
    def _toast(self, message: str):
        pal = self.pal
        try:
            snack = ft.SnackBar(
                content=ft.Text(message, size=12.5, color=pal["text"]),
                bgcolor=pal["surface2"],
                behavior=ft.SnackBarBehavior.FLOATING,
                duration=2600, show_close_icon=False,
            )
            self.page.open(snack)
        except Exception:
            pass
        print(f"[ScoreTracker] {message}")


# ----------------------------------------------------------------------------
# 自检（python main.py --selftest）
# ----------------------------------------------------------------------------
def _selftest():
    """不弹窗的环境自检，结果同时写入 selftest.log（打包成 exe 后也能验证）"""
    lines = []

    def log(msg=""):
        text = str(msg)
        print(text)
        lines.append(text)

    ok = False
    try:
        log("== ScoreTracker 自检 ==")
        init_db()
        sample = [
            {"exam_name": "高一上第一次月考", "exam_date": "2026-09-10", "remark": "数学粗心",
             "chinese": 112, "chinese_rank": 21, "math": 126, "math_rank": 8,
             "english": 118, "english_rank": 30, "physics": 78, "physics_rank": 45,
             "chem_raw": 72, "chem_final": 82, "chem_rank": 18,
             "bio_raw": 75, "bio_final": 80, "bio_rank": 33, "total_rank": 22},
            {"exam_name": "高一上期中考试", "exam_date": "2026-11-05", "remark": "",
             "chinese": 108, "chinese_rank": 26, "math": 134, "math_rank": 5,
             "english": 121, "english_rank": 22, "physics": 82, "physics_rank": 38,
             "chem_raw": 78, "chem_final": 85, "chem_rank": 14,
             "bio_raw": 70, "bio_final": 77, "bio_rank": 40, "total_rank": 17},
            {"exam_name": "高一上第二次月考", "exam_date": "2026-12-12", "remark": "",
             "chinese": 116, "chinese_rank": 15, "math": 131, "math_rank": 9,
             "english": 124, "english_rank": 18, "physics": 85, "physics_rank": 30,
             "chem_raw": 80, "chem_final": 88, "chem_rank": 10,
             "bio_raw": 77, "bio_final": 83, "bio_rank": 25, "total_rank": 12},
        ]
        for s in sample:
            s["total_raw"], s["total_final"] = calc_totals(s)
            insert_record(s)
        recs = fetch_records()
        log(f"数据库：{DB_PATH}")
        log(f"导出目录：{EXPORT_DIR}")
        log(f"记录数：{len(recs)}")
        log(f"赋前/赋后：{fmt_num(recs[0]['total_raw'])}/{fmt_num(recs[0]['total_final'])}")

        for spec in SCORE_CHARTS + RANK_CHARTS:
            data = [r for r in recs if all(r.get(s[2]) is not None for s in spec["series"])]
            fig = plotly_figure(data, spec, LIGHT)
            assert len(fig.data) == len(spec["series"]), spec["key"]
        log("18 张图表构建 OK")

        r1 = tooltip_rate_line(SCORE_CHARTS[3], 112.5, "chinese")
        r2 = tooltip_rate_line(SCORE_CHARTS[1], 596, "total_final")
        assert r1 == "得分率：75.0%（112.5/150）", r1
        assert r2 == "得分率：79.5%（596/750）", r2
        assert tooltip_rate_line(RANK_CHARTS[0], 28, "chinese_rank") is None
        log(f"得分率计算 OK：{r1}｜{r2}")

        # Flet 控件层也要自检：图表 API 参数写错会在运行时才炸，这里提前暴露
        ui = ScoreTrackerApp.__new__(ScoreTrackerApp)
        ui.pal = dict(LIGHT)
        ui.records = recs
        ui.chart_width, ui.chart_height = 900, 420
        for spec in SCORE_CHARTS + RANK_CHARTS:
            chart = ui._build_flet_chart(spec)
            assert isinstance(chart, ft.LineChart), spec["key"]
        log("18 张 Flet 折线图控件实例化 OK")

        # 标签页 / 数据表 / 缺排名数据的分支也要能构建（历史 bug：DataTable 参数、rank 图空数据）
        ui.main_kind, ui.score_index, ui.rank_index = "score", 0, 0
        for kind in ("score", "rank"):
            ui.main_kind = kind
            ui._build_tabs()
        ui.main_kind = "score"
        ui._build_table()
        no_rank = [{**r, "chinese_rank": None, "math_rank": None, "english_rank": None,
                    "physics_rank": None, "chem_rank": None, "bio_rank": None}
                   for r in recs]
        ui.records, ui.main_kind = no_rank, "rank"
        ui._build_tabs()
        ui.records, ui.main_kind = recs, "score"
        page_ctrl = ui._build_chart_page(SCORE_CHARTS[0])
        legend = [c for c in page_ctrl.controls
                  if isinstance(c, ft.Row) and len(getattr(c, "controls", [])) == 6]
        assert legend, "图例缺失"
        log("标签页 / 数据表 / 无排名数据分支 / 六科图例 构建 OK")

        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        png = EXPORT_DIR / "_selftest.png"
        fig = plotly_figure(recs, SCORE_CHARTS[0], LIGHT)
        fig.write_image(str(png), width=1200, height=600)
        log(f"PNG 导出 OK {png.stat().st_size} bytes")

        app = ScoreTrackerApp.__new__(ScoreTrackerApp)
        app.records = recs
        pdf = app._pdf_build()
        log(f"PDF 导出 OK {pdf.name} {pdf.stat().st_size} bytes")
        png.unlink(missing_ok=True)
        pdf.unlink(missing_ok=True)
        log("== 自检通过 ==")
        ok = True
    except Exception as ex:
        log("== 自检失败 ==")
        log(repr(ex))
        detail = traceback.format_exc()
        lines.append(detail)
        print(detail)
    try:
        (APP_DIR / "selftest.log").write_text("\n".join(lines), encoding="utf-8")
    except Exception:
        pass
    return 0 if ok else 1


def main(page: ft.Page):
    app = ScoreTrackerApp(page)
    app.build()


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    else:
        init_db()
        ft.app(target=main)
