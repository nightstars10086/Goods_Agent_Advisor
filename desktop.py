"""Windows desktop host. Keep the browser bridge on its registered loopback port."""
import os, sys, time, threading, ctypes, socket, logging
from pathlib import Path

def main():
    import webview, uvicorn, pystray
    from PIL import Image
    from backend.app.core.config import Settings
    from backend.app.main import create_app
    from uvicorn.config import LOGGING_CONFIG
    import winreg
    base=Path(__file__).resolve().parent
    frozen=getattr(sys,"frozen",False)
    home=Path(os.environ["LOCALAPPDATA"])/"GoodsAgentAdvisor" if frozen else base/"backend"
    home.mkdir(exist_ok=True,parents=True)
    window_test="--window-smoke" in sys.argv
    smoke=window_test or "--smoke" in sys.argv
    port=18746 if smoke else 8000
    if smoke:
        import tempfile
        home=Path(tempfile.mkdtemp(prefix="gaa-smoke-"))
    env=home/".env"
    if not env.exists():
        env.write_text("DEEPSEEK_API_KEY=\nLANGSMITH_TRACING=false\n",encoding="utf8")
    logging.basicConfig(filename=home/"desktop.log",level=logging.INFO)
    user=ctypes.windll.user32
    mutex=ctypes.windll.kernel32.CreateMutexW(None,False,"Local\\GoodsAdvisorApp"+str(port))
    if ctypes.windll.kernel32.GetLastError()==183:
        ctypes.windll.kernel32.OpenEventW.restype=ctypes.c_void_p
        event=ctypes.windll.kernel32.OpenEventW(2,False,"Local\\GoodsAdvisorShow"+str(port) if smoke else "Local\\GoodsAdvisorShow")
        if event:
            ctypes.windll.kernel32.SetEvent(ctypes.c_void_p(event))
        return
    ctypes.windll.kernel32.CreateEventW.restype=ctypes.c_void_p
    signal=ctypes.c_void_p(ctypes.windll.kernel32.CreateEventW(None,False,False,"Local\\GoodsAdvisorShow"+str(port) if smoke else "Local\\GoodsAdvisorShow"))
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1",port))
        except OSError:
            user.MessageBoxW(None,"端口 8000 已被使用。请先退出之前的网页版服务，再打开桌面应用。","Goods Agent Advisor",48)
            return
    app=create_app(Settings(_env_file=env,data_dir=home/"data",frontend_dist=base/"frontend"/"dist"))
    server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,log_config=None,access_log=False,loop="asyncio",http="h11",ws="websockets-sansio",lifespan="on"))
    thread=threading.Thread(target=server.run,daemon=True)
    thread.start()
    for _ in range(200):
        if server.started or not thread.is_alive():
            break
        time.sleep(.1)
    if not server.started:
        raise RuntimeError("本地服务启动失败，请检查 desktop.log 和端口 8000")
    win=webview.create_window("Goods Agent Advisor",f"http://127.0.0.1:{port}/",hidden=smoke and not window_test,minimized=window_test,width=1320,height=840,min_size=(840,590))
    exiting=threading.Event()
    def closing():
        if not exiting.is_set():
            win.hide()
            return False
    def show():
        win.show()
        win.restore()
    def quit_app():
        exiting.set()
        win.destroy()
    def configure():
        show()
        win.evaluate_js("window.dispatchEvent(new Event('open-model-settings'))")
    def toggle():
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            if enabled(None):
                winreg.DeleteValue(key,"GoodsAgentAdvisor")
            else:
                cmd='"'+sys.executable+'"'+('' if frozen else ' "'+str(Path(__file__).resolve())+'"')
                winreg.SetValueEx(key,"GoodsAgentAdvisor",0,winreg.REG_SZ,cmd)
    def enabled(_):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                return bool(winreg.QueryValueEx(key,"GoodsAgentAdvisor")[0])
        except OSError:
            return False
    win.events.closing+=closing
    image=Image.open(base/"frontend/dist/assets/goods.png").convert("RGBA")
    item_icon=base/"assets/goods.ico"
    item=pystray.MenuItem
    tray=pystray.Icon("GoodsAdvisor",image,"Goods Agent Advisor",pystray.Menu(
        item("显示主窗口",show,default=True),item("模型服务与 API 密钥",configure),
        item("开机启动",toggle,checked=enabled),item("退出应用",quit_app)))
    def ready():
        if smoke:
            try:
                if window_test:
                    threading.Thread(target=tray.run,daemon=True).start()
                    assert win.events.shown.wait(12), "Window not shown"
                assert win.events.loaded.wait(20), "WebView failed to load"
                import urllib.request
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/watches",timeout=4) as response:
                    assert response.read()==b"[]"
                assert win.evaluate_js("!!document.querySelector('.rail')"), "Vue unavailable"
                win.evaluate_js("document.querySelectorAll('.rail button')[4].click()")
                time.sleep(.5)
                assert win.evaluate_js("!!document.querySelector('.board')"), "Tasks unavailable"
                win.evaluate_js("window.dispatchEvent(new Event('open-model-settings'))")
                time.sleep(.8)
                assert win.evaluate_js("!!document.querySelector('#model input[type=password]')"), "model settings unavailable"
                (Path(os.environ["TEMP"])/"goods-smoke.log").write_text("PASS",encoding="utf8")
            except Exception:
                import traceback
                (Path(os.environ["TEMP"])/"goods-smoke.log").write_text(traceback.format_exc(),encoding="utf8")
            finally:
                quit_app()
            return
        threading.Thread(target=tray.run,daemon=True).start()
        while not exiting.is_set():
            if ctypes.windll.kernel32.WaitForSingleObject(signal,500)==0:
                show()
    try:
        webview.start(ready,gui="edgechromium",private_mode=True,icon=str(item_icon))
    finally:
        exiting.set()
        if not smoke or window_test:
            tray.stop()
        server.should_exit=True
        thread.join(12)

if __name__=="__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    try:
        main()
    except Exception as error:
        import traceback
        path=Path(os.environ["TEMP"])/"goods-startup.log"
        path.write_text(traceback.format_exc(),encoding="utf8")
        if "--smoke" in sys.argv or "--window-smoke" in sys.argv:
            sys.exit(1)
        ctypes.windll.user32.MessageBoxW(None,f"启动失败 · {type(error).__name__}\n{path}","Goods Agent Advisor",16)

