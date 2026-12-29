"""Start Streamlit on a free loopback port and open the default browser."""
from pathlib import Path
import socket
import sys

from streamlit.web import cli


def main():
    headless = "--headless" in sys.argv
    for port in range(8501, 8551):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            break
    else:
        raise SystemExit("8501–8550 端口均被占用，请先关闭不用的实验室窗口。")
    sys.argv = ["streamlit", "run", str(Path(__file__).with_name("app.py")),
                "--server.address=127.0.0.1", f"--server.port={port}",
                f"--server.headless={str(headless).lower()}", "--browser.serverAddress=127.0.0.1",
                "--server.fileWatcherType=none"]
    cli.main()


if __name__ == "__main__":
    main()
