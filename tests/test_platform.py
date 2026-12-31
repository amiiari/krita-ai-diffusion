import asyncio
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PyQt5.QtCore import QUrl
from PyQt5.QtGui import QDesktopServices

from ai_diffusion import platform_tools
from ai_diffusion.platform_tools import ZipFile, create_process, get_cuda_devices
from ai_diffusion.util import ensure


def test_create_process():
    async def main():
        process = await create_process(sys.executable, "--version")
        output = await ensure(process.stdout).read()
        assert output.decode().startswith("Python")
        await process.wait()
        assert process.returncode == 0

    asyncio.run(main())


def test_links_open_in_brave(qtapp, monkeypatch):
    opened = []
    monkeypatch.setattr(platform_tools, "is_windows", True)
    monkeypatch.setattr(platform_tools, "brave", Path(sys.executable))
    monkeypatch.setattr(platform_tools.subprocess, "Popen", opened.append)
    platform_tools.open_links_in_brave()
    try:
        for url in ("http://127.0.0.1:7861", "https://example.com/a%20b?c=1&d=2"):
            assert QDesktopServices.openUrl(QUrl(url))
            assert opened.pop() == [sys.executable, url]
    finally:
        for scheme in ("http", "https"):
            QDesktopServices.unsetUrlHandler(scheme)


def test_long_path_zip_file():
    with TemporaryDirectory() as dir:
        file = Path(dir) / "test.zip"
        with ZipFile(file, "w") as zip:
            zip.writestr("test.txt", "test")
            zip.writestr("test2.txt", "test2")
        long_path = Path(dir) / ("l" + "o" * 150 + "ng") / ("l" + "o" * 150 + "ng")
        with ZipFile(file, "r") as zip:
            zip.extractall(long_path)
        assert (long_path / "test.txt").read_text() == "test"
        assert (long_path / "test2.txt").read_text() == "test2"


def test_cuda_devices():
    devices = get_cuda_devices()
    assert len(devices) == 0 or devices[0][0] >= 3
