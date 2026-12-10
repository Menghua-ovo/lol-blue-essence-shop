"""打包后精简：删除运行用不到的大文件

构建一次后执行，把 110MB 压到 ~75MB。

删除项及理由：
    opengl32sw.dll   19.7MB  Qt 的软件 OpenGL 兜底。有显卡的机器用不到，
                              Qt 会走系统 opengl32.dll / D3D11。
    translations/*   6.8MB   只保留 qtbase_zh_CN.qm，其余 90+ 语言包全删。
    cryptography     9.8MB   urllib3 带进来的，我们只用标准 ssl。
    Qt6Network.dll   1.7MB   网络全走 requests，不用 Qt 网络。
    Qt6Svg.dll       0.6MB   没有 SVG 资源。
    plugins 里的多余驱动（sqldrivers / 部分 imageformats 等）
"""
import os
import shutil
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "dist", "精粹商店助手")
INNER = os.path.join(ROOT, "_internal")

if not os.path.isdir(INNER):
    print("找不到打包目录:", INNER)
    sys.exit(1)


def sz_mb(p):
    if os.path.isfile(p):
        return os.path.getsize(p) / 1024 / 1024
    t = 0
    for r, _, fs in os.walk(p):
        for f in fs:
            try:
                t += os.path.getsize(os.path.join(r, f))
            except Exception:
                pass
    return t / 1024 / 1024


def rm(path, label=""):
    if not os.path.exists(path):
        return 0.0
    m = sz_mb(path)
    try:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        else:
            os.remove(path)
        print(f"  - 删除 {label or os.path.basename(path):32} {m:7.2f} MB")
        return m
    except Exception as e:
        print(f"  ! 删除失败 {path}: {e}")
        return 0.0


before = sz_mb(ROOT)
print(f"精简前: {before:.2f} MB\n")
saved = 0.0

q = os.path.join(INNER, "PySide6")

# 1) 软件 OpenGL 兜底
saved += rm(os.path.join(q, "opengl32sw.dll"), "opengl32sw.dll")

# 2) 语言包：只留中文
tr = os.path.join(q, "translations")
if os.path.isdir(tr):
    keep = {"qtbase_zh_CN.qm"}
    for f in os.listdir(tr):
        if f not in keep:
            saved += rm(os.path.join(tr, f), f"translations/{f}")

# 3) cryptography（urllib3 的 pyopenssl 后端带进来的，用不到）
saved += rm(os.path.join(INNER, "cryptography"), "cryptography/")
for f in os.listdir(INNER):
    if f.startswith("cryptography-") or f.startswith("_rust") or f == "_rust.pyd":
        saved += rm(os.path.join(INNER, f), f)

# 4) Qt 网络 / SVG（我们不用）
for name in ("Qt6Network.dll", "Qt6Svg.dll", "QtSvg.pyd"):
    saved += rm(os.path.join(q, name), name)

# 5) plugins 里用不到的
pl = os.path.join(q, "plugins")
drop_dirs = ("sqldrivers", "networkinformation", "tls",
             "qmltooling", "designer", "renderers")
for d in drop_dirs:
    saved += rm(os.path.join(pl, d), f"plugins/{d}/")

# imageformats 只留 png/jpeg/ico
imf = os.path.join(pl, "imageformats")
if os.path.isdir(imf):
    keep_img = {"qjpeg.dll", "qico.dll", "qgif.dll", "qsvg.dll"}
    for f in os.listdir(imf):
        if f.lower() not in keep_img:
            saved += rm(os.path.join(imf, f), f"imageformats/{f}")


# 6) 第二轮：平台插件只留 qwindows，图片只留 ico/jpeg
pl2 = os.path.join(q, "plugins", "platforms")
if os.path.isdir(pl2):
    for f in os.listdir(pl2):
        if f.lower() != "qwindows.dll":
            saved += rm(os.path.join(pl2, f), f"platforms/{f}")
for d in ("generic", "iconengines"):
    saved += rm(os.path.join(q, "plugins", d), f"plugins/{d}/")

imf2 = os.path.join(q, "plugins", "imageformats")
if os.path.isdir(imf2):
    for f in os.listdir(imf2):
        if f.lower() not in ("qico.dll", "qjpeg.dll"):
            saved += rm(os.path.join(imf2, f), f"imageformats/{f}")

# 7) 重复的 C++ 运行库（PySide6 目录已有一份）
saved += rm(os.path.join(INNER, "shiboken6", "MSVCP140.dll"), "shiboken6/MSVCP140.dll")



# 8) 第三方库的多余文件（测试/缓存）
saved += rm(os.path.join(INNER, "websocket", "tests"), "websocket/tests/")
saved += rm(os.path.join(INNER, "websocket", "_wsdump.py"), "websocket/_wsdump.py")
for r, ds, fs in os.walk(INNER):
    for d in list(ds):
        if d == "__pycache__":
            saved += rm(os.path.join(r, d), d)


after = sz_mb(ROOT)
print(f"\n精简后: {after:.2f} MB  (省了 {before - after:.2f} MB)")
