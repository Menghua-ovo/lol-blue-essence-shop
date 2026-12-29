"""一键发布脚本

用法：
    python build_release.py 2.7.6

做这些事：
    1. 改版本号（ui/main_window.py、使用说明.txt、README.md）
    2. PyInstaller 打包 + 瘦身
    3. 把 exe 改名成「精粹商店助手-v2.7.6.exe」
    4. 压缩包内部用中文文件夹「精粹商店助手」
    5. 复制到 D:\\精粹商店助手\\
"""
import os
import re
import shutil
import subprocess
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = r"D:\精粹商店助手"
APP_CN = "精粹商店助手"

PY = sys.executable


def sh(cmd, **kw):
    print("+", " ".join(cmd) if isinstance(cmd, list) else cmd, flush=True)
    return subprocess.run(cmd, cwd=ROOT, **kw)


def main():
    if len(sys.argv) < 2:
        print("用法: python build_release.py <版本号>  例: 2.7.6")
        return 1
    ver = sys.argv[1].lstrip("v")
    tag = f"v{ver}"
    exe_name = f"{APP_CN}-v{ver}"
    zip_ascii = f"ChromaShopHelper-v{ver}-win64.zip"
    zip_cn = f"{APP_CN}-v{ver}-win64.zip"

    print(f"=== 打包 {tag} ===", flush=True)

    # ---------- 1. 改版本号 ----------
    p = os.path.join(ROOT, "ui", "main_window.py")
    s = open(p, encoding="utf-8").read()
    s = re.sub(r"(APP_TITLE\} v)\d+(?:\.\d+)*(\s+frozen=)", rf"\g<1>{ver}\g<2>", s)
    open(p, "w", encoding="utf-8").write(s)
    print(f"  main_window 版本 -> v{ver}")

    for fn in ("使用说明.txt", "README.md"):
        fp = os.path.join(ROOT, fn)
        if not os.path.exists(fp):
            continue
        t = open(fp, encoding="utf-8").read()
        t = re.sub(r"精粹商店助手\s+v\d+(?:\.\d+)*", f"精粹商店助手  v{ver}", t)
        t = re.sub(r"精粹商店助手-v\d+(?:\.\d+)*\.exe", f"{exe_name}.exe", t)
        t = re.sub(r"ChromaShopHelper-v\d+(?:\.\d+)*-win64\.zip", zip_ascii, t)
        t = re.sub(r"/releases/download/v\d+(?:\.\d+)*/",
                   f"/releases/download/{tag}/", t)
        open(fp, "w", encoding="utf-8").write(t)
        print(f"  {fn} 已更新")

    # ---------- 2. 打包 ----------
    dist = os.path.join(ROOT, "dist")
    if os.path.isdir(dist):
        shutil.rmtree(dist, ignore_errors=True)

    pyi = [
        PY, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--onedir", "--windowed",
        "--name", APP_CN,
        "--icon", os.path.join("assets", "app.ico"),
        "--add-data", "assets;assets",
        "--collect-all", "websocket",
        "--hidden-import", "psutil",
    ]
    for m in ("tkinter", "numpy", "pandas", "matplotlib", "PIL", "xdis",
              "setuptools", "webview", "pythonnet", "clr_loader", "bottle",
              "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtNetwork",
              "PySide6.QtPdf", "PySide6.QtSvg", "PySide6.QtOpenGL",
              "PySide6.QtDBus", "PySide6.QtSql", "PySide6.QtTest"):
        pyi += ["--exclude-module", m]
    pyi += ["--noupx", "main.py"]
    if sh(pyi).returncode != 0:
        print("!! PyInstaller 失败")
        return 1

    sh([PY, "slim.py"])

    # ---------- 3. 改 exe 名（带版本号）----------
    app_dir = os.path.join(dist, APP_CN)
    old_exe = os.path.join(app_dir, f"{APP_CN}.exe")
    new_exe = os.path.join(app_dir, f"{exe_name}.exe")
    if os.path.exists(old_exe):
        os.replace(old_exe, new_exe)
        print(f"  exe -> {exe_name}.exe")
    else:
        print("!! 找不到 exe")
        return 1

    # ---------- 4. 放说明书 ----------
    guide = os.path.join(ROOT, "使用说明.txt")
    if os.path.exists(guide):
        shutil.copy2(guide, os.path.join(app_dir, "使用说明.txt"))

    for f in os.listdir(app_dir):
        if f.endswith(".log"):
            try:
                os.remove(os.path.join(app_dir, f))
            except Exception:
                pass

    # ---------- 5. 压缩（内部中文文件夹）----------
    tmp = os.path.join(ROOT, "_pkg_tmp")
    if os.path.isdir(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
    inner = os.path.join(tmp, APP_CN)
    shutil.copytree(app_dir, inner)

    zpath = os.path.join(ROOT, zip_ascii)
    if os.path.exists(zpath):
        os.remove(zpath)
    shutil.make_archive(zpath[:-4], "zip", tmp, APP_CN)
    shutil.rmtree(tmp, ignore_errors=True)
    size = os.path.getsize(zpath) / 1048576
    print(f"  压缩包 {zip_ascii}  {size:.2f} MB")

    # ---------- 6. 复制到成品目录 ----------
    os.makedirs(OUT_DIR, exist_ok=True)
    prog = os.path.join(OUT_DIR, "程序")
    if os.path.isdir(prog):
        shutil.rmtree(prog, ignore_errors=True)
    shutil.copytree(app_dir, prog)
    shutil.copy2(zpath, os.path.join(OUT_DIR, zip_ascii))
    shutil.copy2(zpath, os.path.join(OUT_DIR, zip_cn))
    if os.path.exists(guide):
        shutil.copy2(guide, os.path.join(OUT_DIR, "使用说明.txt"))
    print(f"  已复制到 {OUT_DIR}")

    # ---------- 7. 同步上传脚本版本号（避免传错包）----------
    try:
        up = os.path.join(ROOT, "tools", "upload_release.py")
        if os.path.exists(up):
            u = open(up, encoding="utf-8").read()
            u = re.sub(r'TAG = "v[\d.]+"', 'TAG = "' + tag + '"', u)
            u = re.sub(r'ChromaShopHelper-v[\d.]+-win64\.zip', zip_ascii, u)
            open(up, "w", encoding="utf-8").write(u)
            print("  上传脚本已同步到 " + tag)
    except Exception as e:
        print("  上传脚本同步失败：" + str(e))

    print(f"\n完成：{tag}")
    print(f"  {OUT_DIR}\\{zip_cn}")
    print(f"  {OUT_DIR}\\程序\\{exe_name}.exe")
    return 0


if __name__ == "__main__":
    sys.exit(main())
