"""生成 ScoreTracker 应用图标（ICO + PNG 预览）
配色取自 docs/UI配色基准.md：白底网格 + 蓝色上升折线
"""
from pathlib import Path

from PIL import Image, ImageDraw

ASSETS = Path(__file__).resolve().parent
S = 4096          # 超采样画布
SCALE = S / 1024  # 设计稿按 1024 绘制

WHITE = (255, 255, 255, 255)
GRID = (225, 228, 235, 255)      # #E1E4EB
GRID_STRONG = (214, 218, 227, 255)
BLUE = (91, 134, 194, 255)       # #5B86C2


def px(v):
    return int(round(v * SCALE))


def make() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # 圆角白底
    box = (px(30), px(30), px(994), px(994))
    d.rounded_rectangle(box, radius=px(150), fill=WHITE,
                        outline=(226, 229, 236, 255), width=px(5))

    # 网格区域（近似正方形，占据图标中部）
    x0, y0, x1, y1 = px(128), px(160), px(896), px(864)
    d.rectangle((x0, y0, x1, y1), outline=GRID_STRONG, width=px(4))
    cols, rows = 5, 4
    for i in range(1, cols):
        x = x0 + (x1 - x0) * i / cols
        d.line([(x, y0), (x, y1)], fill=GRID, width=px(3))
    for j in range(1, rows):
        y = y0 + (y1 - y0) * j / rows
        d.line([(x0, y), (x1, y)], fill=GRID, width=px(3))

    # 蓝色上升折线（起点终点都完整落在网格内）
    pts = [(x0 + px(44), y1 - px(38)),
           (x0 + px(214), y0 + px(322)),
           (x0 + px(356), y0 + px(360)),
           (x0 + px(536), y0 + px(184)),
           (x1 - px(78), y0 + px(72))]
    d.line(pts, fill=BLUE, width=px(34), joint="curve")

    # 节点小圆点
    r, ring = px(10), px(7)
    for x, y in pts[1:-1]:
        d.ellipse((x - r - ring, y - r - ring, x + r + ring, y + r + ring),
                  fill=WHITE, outline=BLUE, width=ring)

    return img.resize((1024, 1024), Image.LANCZOS)


def main():
    big = make()
    big.save(ASSETS / "app_preview_1024.png")
    big.resize((256, 256), Image.LANCZOS).save(ASSETS / "app_preview_256.png")
    big.save(ASSETS / "app.ico",
             sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    print("生成完成：", ASSETS / "app.ico")


if __name__ == "__main__":
    main()
