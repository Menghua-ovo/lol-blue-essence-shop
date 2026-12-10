"""从用户提供的图片生成应用图标 app.ico（多尺寸）。"""
import os
import shutil

from PIL import Image, ImageDraw

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "assets")
os.makedirs(OUT, exist_ok=True)

SRC = r"C:\Users\Administrator\.dsh\attachments\v1\objects\1a\1a97b715422d73a9308da291e745111001e8a21ce3b68da63d29c9fb53e9f899"
KEEP = os.path.join(OUT, "icon_src.jpg")

# 1) 备份原图
shutil.copyfile(SRC, KEEP)

# 2) 打开、居中裁成正方形
img = Image.open(KEEP).convert("RGBA")
w, h = img.size
side = min(w, h)
left = (w - side) // 2
top = (h - side) // 2
img = img.crop((left, top, left + side, top + side))

MASTER = 1024
img = img.resize((MASTER, MASTER), Image.LANCZOS)

# 3) 轻微圆角（Windows 图标习惯，太方会显得突兀；圆角留 14%）
def rounded(im: Image.Image, ratio: float) -> Image.Image:
    size = im.size[0]
    r = int(size * ratio)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1],
                                           radius=r, fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(im, (0, 0), mask)
    return out


icon_img = rounded(img, 0.16)

ico = os.path.join(OUT, "app.ico")
icon_img.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48),
                          (64, 64), (128, 128), (256, 256)])
icon_img.resize((256, 256), Image.LANCZOS).save(os.path.join(OUT, "app.png"))
print("saved", ico, os.path.getsize(ico), "bytes")
