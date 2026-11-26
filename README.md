# ScoreTracker · 成绩追踪分析工具（Python 版）

> **Python 版**（Flet + SQLite + Plotly）。本仓库是 ScoreTracker 的 Python 实现，非其他语言版本。

一个纯本地运行的高中成绩追踪与分析桌面工具：录入每次考试的各科分数与排名，用 18 张折线图观察成绩走势与排名变化，支持 CSV 导入导出、PNG / PDF 报告导出，单文件 exe 分发，无需联网、无需账号。

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Flet](https://img.shields.io/badge/UI-Flet%200.28-00A0FF)
![SQLite](https://img.shields.io/badge/Storage-SQLite%20(local)-003B57?logo=sqlite)
![Platform](https://img.shields.io/badge/Platform-Windows%20desktop-5B86C2)

## 功能一览

- **六科成绩录入**：语文 / 数学 / 英语（满分 150）、物理 / 化学 / 生物（满分 100）；分数支持小数（最多两位）。化学、生物区分「赋前原始分」与「赋后最终分」，总分同时给出赋前、赋后两种口径。
- **11 张成绩图**：六科最终得分合并对比、赋后总分、赋前总分、单科 6 张、化学赋前/赋后对比、生物赋前/赋后对比。
- **7 张排名图**：总排名、语文、数学、英语、物理、化学、生物排名（纵轴反向，越小越靠上）。
- **交互查看**：鼠标悬浮折线节点显示「考试名称 | 考试日期」和数值（成绩图显示分数、单科/总分显示「分数：N」、排名图显示「排名：N」），成绩图另附**得分率**（如 `得分率：75.0%（112.5/150）`，单科按本科满分、总分按 750）；点击节点从右侧滑出详情面板，面板内只允许修改备注。
- **数据表**：一键展开成绩数据表，支持编辑、删除记录。
- **导入导出**：CSV 导出 / 导入（同名考试询问「覆盖 / 跳过」）、当前图表 PNG、全部图表 + 成绩汇总 PDF。
- **亮 / 暗双主题**：右上角一键切换，全部界面（侧栏、顶栏、图表、表格、详情面板）同步换色，切换 200ms 过渡。
- **单文件分发**：PyInstaller 打包为单文件 exe，双击即用，数据落在 exe 同级目录。

## 界面配色

所有 UI 严格遵循 [`docs/UI配色基准.md`](docs/UI配色基准.md)：低饱和、容器直角、按钮 8px 圆角、侧栏按钮无边框仅 hover 填充、禁止纯黑纯白与高饱和色。六科折线各有固定色值（亮 / 暗两套）。

| 用途 | 亮色 | 暗色 |
| --- | --- | --- |
| 页面底色 | `#F7F8FA` | `#1A1D24` |
| 卡片 / 面板 | `#FFFFFF` | `#242831` |
| 次级面 | `#F2F3F6` | `#2C303A` |
| 主色 | `#5B86C2` | `#6B97D4` |
| 正文 / 次要文字 | `#2D333F` / `#646B79` | `#E5E7EB` / `#A8AEB8` |
| 分隔线 | `#E1E4EB` | `#383D48` |

## 环境与运行

```bash
cd python
python -m pip install -r requirements.txt
python main.py            # 启动图形界面
python main.py --selftest # 无界面自检：建表、造 3 条样例、构建 18 张图、导出 PNG/PDF
```

依赖固定在 `flet==0.28.3`（0.28 才有 `LineChart` 等图表控件，1.x 已移除）；PNG / PDF 导出使用 Plotly + kaleido（kaleido ≥ 1.0 需要本机装有 Chrome / Edge 内核浏览器）。

## 打包（PyInstaller 单文件）

```bash
cd python
flet pack main.py -y -n "ScoreTracker_v1.0" --icon "assets\app.ico" \
  --product-name "ScoreTracker" --file-description "ScoreTracker 成绩追踪分析工具 v1.0" \
  --product-version "1.0.0" --file-version "1.0.0.0" --company-name "ScoreTracker"
```

产物在 `dist\ScoreTracker_v1.0.exe`（约 115 MB，内含 Flet 桌面客户端，首次启动需解压数秒）。
程序用 `sys.frozen` 判断运行形态，`score.db` 与 `export\` 始终落在 exe 同级目录。

图标由 [`python/assets/make_icon.py`](python/assets/make_icon.py) 用 PIL 绘制（白底网格 + 蓝色上升折线），输出 16–256 多尺寸 `.ico`。

## 目录结构

```
ScoreTracker/
├─ docs/
│  └─ UI配色基准.md          # 视觉规范（配色、圆角、过渡、禁用色）
└─ python/                   # Python 版实现
   ├─ main.py                # 单文件应用：配色 / DB / 图表 / 控件 / 导入导出 / 自检
   ├─ requirements.txt
   ├─ README.md              # 实现要点与开发说明
   ├─ 使用手册.md             # 面向使用者的完整操作手册（十三章）
   ├─ assets/
   │  ├─ app.ico            # 应用图标（多尺寸）
   │  └─ make_icon.py       # 图标生成脚本
   ├─ export/               # 导出目录（运行时生成，已在 .gitignore 中忽略）
   └─ release/              # 打包产物目录（exe 体积超 GitHub 单文件限制，不上传仓库）
```

## 使用手册

完整操作说明（界面总览、录入字段与校验、18 张图说明、鼠标交互、备注编辑、数据表增删改、导入导出、主题、数据备份、FAQ）见 [`python/使用手册.md`](python/使用手册.md)。

## 数据说明

- 纯本地存储，SQLite 单文件 `score.db`，不联网、不上传任何数据。
- `score.db` 与 `export/` 属于个人数据，已加入 `.gitignore`，不会进入仓库。
- 备份：直接复制 `score.db`（或整个发布目录）即可。

## 版本

- **v1.1.1**：修复折线图无法显示、重启后弹出 `ChartAxis.__init__() got an unexpected keyword argument 'show_labels_if_they_fit'` 报错的问题——该参数在 Flet 0.28.3 的 `ChartAxis` 中不存在，图表在「记录 ≥ 2 条」时才构建，因此表现为录完第二条后界面空白、重启才看到报错。自检中已加入「18 张 Flet 折线图控件实例化」检查，避免同类运行时错误再次漏过。同版本另修复：排名分析栏因单科排名为空导致 `max()` 崩溃、成绩数据表 `DataTable` 使用了不支持的 `divider_color`、六科合并图缺图例；并新增悬浮提示的得分率显示（得分/满分）。
- **v1.1**：修复「添加成绩面板填完所有字段仍提示请检查标红的输入项」的保存阻塞问题（化学、生物误用 `chem`/`bio` 键参与必填校验）；分数输入支持小数（最多两位），总分、图表、表格、详情与 CSV/PNG/PDF 导出统一按小数展示。
- v1.0：六科成绩 + 排名追踪、18 张图表、CSV 导入导出、PNG / PDF 报告、亮暗主题、单文件打包。
