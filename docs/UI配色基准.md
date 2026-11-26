# UI配色基准

> 设计原则：低饱和、柔和、不刺眼；区块用邻近色区分；按钮、hover过渡自然；容器直角、按钮圆角；图表配色和UI主色调统一；色值使用 `rgb()` / `hex`，前端CSS、Flet theme都可以直接复用。 命名说明：
>
> - bg：背景
> - surface：卡片/面板/弹窗容器
> - text：文字
> - border：分隔（弱边框，尽量少用）
> - primary：主色（按钮、强调元素）
> - hover：悬浮态
> - chart：图表系列色（6科固定，浅色/深色两套）

## ✅ Light 浅色模式（日间）

```
--bg-main: #F7F8FA;          /* 页面全局背景，最底层 */
--surface-1: #FFFFFF;        /* 主卡片、弹窗、右侧详情面板、表格容器 */
--surface-2: #F2F3F6;        /* 次级区块、侧边栏背景、Tab栏背景（邻近色区分，不突兀） */
--text-primary: #2D333F;     /* 主要正文文字 */
--text-secondary: #646B79;   /* 次要说明文字、提示、备注 */
--text-placeholder: #9AA0AC; /* 输入框占位文字 */
--primary: #5B86C2;          /* 主色：确认按钮、高亮、主题强调色（低饱和蓝） */
--primary-hover: #4A74B0;    /* 主按钮hover加深，平滑过渡 */
--sidebar-item-hover: #E8EBF2;/* 左侧侧边按钮悬浮背景（同色系浅灰蓝，无框） */
--border-weak: #E1E4EB;      /* 极弱分割线，按需使用，尽量少画硬边框 */
--danger: #D47B7B;           /* 删除、警告（低饱和红，不刺眼） */
```

Light 图表6科固定折线色（柔和区分，不撞色）

```
chart-1-chinese: #5B86C2
chart-2-math: #66A89A
chart-3-english: #B89667
chart-4-physics: #917BBE
chart-5-chem: #D48A7B
chart-6-bio: #689E7B
```

## ✅ Dark 深色模式（夜间）

> 深色不是纯黑，使用深灰基底，降低视觉疲劳；文字对比度合规，不发灰刺眼

```
--bg-main: #1A1D24;          /* 全局底层背景，不是纯黑#000 */
--surface-1: #242831;        /* 卡片、弹窗、右侧面板 */
--surface-2: #2C303A;        /* 侧边栏、Tab栏次级容器 */
--text-primary: #E5E7EB;     /* 主文字 */
--text-secondary: #A8AEB8;   /* 次要文字 */
--text-placeholder: #787E8A; /* 占位文字 */
--primary: #6B97D4;          /* 主色，深色下适当提亮，保持柔和 */
--primary-hover: #7CA4DB;    /* 按钮hover */
--sidebar-item-hover: #353A47;/* 侧边按钮悬浮背景 */
--border-weak: #383D48;      /* 弱分隔线 */
--danger: #C97070;           /* 警告/删除色 */
```

Dark 图表6科固定折线色（和浅色一一对应，明度提升，饱和度压低）

```
chart-1-chinese: #6B97D4
chart-2-math: #72B8A9
chart-3-english: #C7A474
chart-4-physics: #9E89CC
chart-5-chem: #DD9789
chart-6-bio: #74AD88
```

# 📌 使用规则（给Agent的强制说明）

1. **容器区分逻辑**：优先靠 `surface-1` / `surface-2` 的深浅区分区块，**尽量避免粗边框**，符合“颜色过渡柔和、相近色识别”的要求；
2. 左侧侧边按钮：常态透明，无border；hover只填充 `sidebar-item-hover`，加 200ms 过渡动画；
3. 所有按钮圆角 8px；面板、卡片、弹窗容器直角；
4. 图表Tooltip样式跟随主题：
   - Light：surface-1白底 + text-primary文字
   - Dark：surface-1深色底 + text-primary浅色文字
5. 排名图表复用上面6套chart色，保持整套软件视觉统一；
6. 禁止使用高饱和荧光色、纯黑纯白强对比；
7. 导出PNG/PDF时图表自动适配当前主题色；PDF导出固定使用浅色图表配色（打印更清晰）。

# 📌 Flet 版本适配提示

Flet里可以把这套色值写进 `theme` / `theme.dark` 的 `color_scheme`，自定义颜色变量，全局引用。

# 📌 Tauri前端适配提示

直接放到 `:root` CSS变量，JS切换dark/light class，ECharts监听变量同步更新图表颜色。