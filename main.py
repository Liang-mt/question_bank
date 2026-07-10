"""
智能题库生成软件 - 桌面客户端
使用 pywebview + 系统原生 Edge WebView2 引擎（Windows 10/11）
"""
import sys
import time
import threading
import webview

# ========== 路径 ==========
from pathlib import Path
BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR))


def run_flask(flask_app):
    """在后台线程中运行Flask服务器"""
    flask_app.run(host='127.0.0.1', port=5000, debug=False, use_reloader=False, threaded=True)


def wait_for_flask():
    """等待Flask服务器就绪"""
    import urllib.request
    for _ in range(50):
        try:
            urllib.request.urlopen('http://127.0.0.1:5000/', timeout=1)
            return True
        except:
            time.sleep(0.1)
    return False


def main():
    # 初始化数据库
    import database as db
    db.init_db()

    # 初始化OpenAI客户端
    import question_generator
    question_generator.init_client()

    # 清理上传文件夹
    import glob
    uploads = BASE_DIR / 'uploads'
    uploads.mkdir(exist_ok=True)
    for f in glob.glob(str(uploads / '*')):
        try:
            Path(f).unlink()
        except:
            pass

    # 创建Flask应用
    from app import create_app
    flask_app = create_app()

    # 启动Flask后台线程
    flask_thread = threading.Thread(target=run_flask, args=(flask_app,), daemon=True)
    flask_thread.start()

    # 等待Flask就绪
    print("正在启动服务...")
    if not wait_for_flask():
        print("服务启动超时！")
        sys.exit(1)
    print("服务已就绪")

    # 创建桌面窗口
    window = webview.create_window(
        title='智能题库生成软件',
        url='http://localhost:5000',
        width=1280,
        height=850,
        min_size=(960, 600),
        text_select=True,
        easy_drag=True,
    )

    # 启动桌面窗口（阻塞，直到窗口关闭）
    webview.start(debug=False)


if __name__ == '__main__':
    main()
