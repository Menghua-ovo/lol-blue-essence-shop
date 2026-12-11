"""精粹商店助手 —— 程序入口

作者：Github@menghua-ovo

这里做三件事，确保任何异常都能留下证据、而不是静默崩溃：
    1. faulthandler  —— 段错误/abort 时把 C 层栈写进 crash.log
    2. sys.excepthook —— 主线程未捕获异常写进 crash.log
    3. threading.excepthook —— 子线程未捕获异常写进 crash.log
"""
import os
import sys
import threading
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _log_dir() -> str:
    root = (os.environ.get("LOCALAPPDATA")
            or os.path.expanduser("~"))
    d = os.path.join(root, "ChromaShopHelper")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = os.path.dirname(os.path.abspath(__file__))
    return d


def _install_crash_handlers():
    d = _log_dir()
    crash_path = os.path.join(d, "crash.log")
    # 永久副本：任何清理都不会删它，确保崩溃证据不丢
    history_path = os.path.join(d, "crash_history.log")

    # 1) 段错误 / abort / 栈溢出 → 写 C 层栈
    try:
        import faulthandler
        f = open(crash_path, "a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=f, all_threads=True)
        # 再开一份永久副本
        try:
            fh = open(history_path, "a", encoding="utf-8", buffering=1)
            faulthandler.enable(file=fh, all_threads=True)
        except Exception:
            fh = None
        # Windows 上额外捕获 Ctrl+C 之外的致命信号
        try:
            import signal
            for sig in (getattr(signal, "SIGABRT", None),
                        getattr(signal, "SIGFPE", None),
                        getattr(signal, "SIGSEGV", None),
                        getattr(signal, "SIGILL", None)):
                if sig is not None:
                    try:
                        faulthandler.register(sig, file=f, all_threads=True)
                    except Exception:
                        pass
        except Exception:
            pass
    except Exception:
        pass

    # 2) 主线程未捕获异常
    def _excepthook(etype, value, tb):
        try:
            with open(crash_path, "a", encoding="utf-8") as f:
                f.write("\n" + "=" * 60 + "\n")
                f.write("[主线程未捕获异常]\n")
                traceback.print_exception(etype, value, tb, file=f)
        except Exception:
            pass
        # 仍然打印到 stderr，方便直接运行时看到
        traceback.print_exception(etype, value, tb)

    sys.excepthook = _excepthook

    # 3) 子线程未捕获异常
    def _thread_hook(args):
        try:
            with open(crash_path, "a", encoding="utf-8") as f:
                f.write("\n" + "=" * 60 + "\n")
                f.write(f"[子线程未捕获异常] thread={args.thread.name if args.thread else '?'}\n")
                traceback.print_exception(args.exc_type, args.exc_value,
                                          args.exc_traceback, file=f)
        except Exception:
            pass

    try:
        threading.excepthook = _thread_hook
    except Exception:
        pass


_install_crash_handlers()

from ui.main_window import main

if __name__ == "__main__":
    main()
