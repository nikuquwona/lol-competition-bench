"""Optional real-browser dashboard acceptance test (requires Chrome + websockets)."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
import websockets


async def execute(url, path, screenshots=None):
    async with websockets.connect(url, max_size=32 * 1024 * 1024) as ws:
        counter = 0
        errors = []

        async def command(method, params=None):
            nonlocal counter
            counter += 1
            n = counter
            await ws.send(json.dumps({"id": n, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("method") == "Runtime.exceptionThrown":
                    errors.append(msg["params"]["exceptionDetails"])
                if msg.get("id") == n:
                    if "error" in msg:
                        raise RuntimeError(msg["error"])
                    return msg["result"]

        async def js(expression):
            result = await command("Runtime.evaluate", {"expression": expression, "returnByValue": True})
            assert not result.get("exceptionDetails"), result
            return result["result"].get("value")

        await command("Runtime.enable")
        await command("Page.enable")
        await command("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        await command("Page.navigate", {"url": path.as_uri()})
        for _ in range(100):
            if await js("document.readyState === 'complete' && !!document.querySelector('.metric, #cases .case')"):
                break
            await asyncio.sleep(.1)
        if await js("!!document.querySelector('#cases .case')"):
            assert await js("document.querySelectorAll('#cases .case').length === 5")
            assert await js("document.querySelectorAll('#metrics .card').length === 4")
            if screenshots:
                import base64
                data = await command("Page.captureScreenshot")
                (screenshots / "offline.png").write_bytes(base64.b64decode(data["data"]))
            for i in range(5):
                await js(f"document.querySelectorAll('#cases .case')[{i}].click()")
                assert await js("document.querySelectorAll('.case.active').length === 1")
                for j in range(await js("document.querySelectorAll('#tabs button').length")):
                    await js(f"document.querySelectorAll('#tabs button')[{j}].click()")
                    assert await js("document.querySelector('#detail').textContent.length > 0")
                    if await js("document.querySelector('#tabs .on').textContent.includes('ATIF')"):
                        assert await js("document.querySelectorAll('details').length > 0")
                        await js("document.querySelector('summary').click()")
                await js("document.querySelector('#tabs button').click()")
            if await js("document.querySelector('#agent').options.length > 1"):
                await js("const picker=document.querySelector('#agent');picker.selectedIndex=1;picker.dispatchEvent(new Event('change'))")
                assert await js("document.querySelectorAll('#detail .team').length === 8")
            await command("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True})
            assert await js("document.documentElement.scrollWidth <= innerWidth + 1")
            assert not errors, errors
            return
        assert await js("document.querySelectorAll('.metric').length === 5")
        assert await js("document.querySelectorAll('#matrix .question-btn').length > 0")
        assert await js("document.querySelectorAll('#phase-chart .dataset').length > 0")
        assert await js("document.querySelectorAll('#subject-chart .dataset').length > 0")
        assert await js("document.documentElement.scrollWidth <= innerWidth")
        await js("document.querySelector('#score-view').value='diagnostic';document.querySelector('#score-view').dispatchEvent(new Event('change'))")
        assert await js("document.querySelector('#notice').textContent.includes('Diagnostic view')")
        assert await js("document.querySelector('#kpis').textContent.includes('Raw diagnostic')")
        await js("document.querySelector('#score-view').value='eligible';document.querySelector('#score-view').dispatchEvent(new Event('change'))")
        assert await js("document.querySelector('#kpis').textContent.includes('Eligible scores')")
        if screenshots:
            import base64
            def save(name, data):
                (screenshots / name).write_bytes(base64.b64decode(data["data"]))
            save("overview.png", await command("Page.captureScreenshot"))
        await js("document.querySelector('#matrix .question-btn').click()")
        assert await js("document.querySelector('#drawer').classList.contains('open')")
        await js("document.querySelector('#close').click()")
        assert await js("!document.querySelector('#drawer').classList.contains('open')")
        if await js("!!document.querySelector('[data-run]')"):
            await js("document.querySelector('[data-run]').click()")
            assert await js("!!document.querySelector('.timeline-step')")
            assert await js("document.querySelector('#drawer').classList.contains('open')")
            await asyncio.sleep(.3)
            if screenshots:
                save("trajectory.png", await command("Page.captureScreenshot"))
            await js("document.querySelector('#close').click()")
        await asyncio.sleep(.3)
        await command("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True})
        await asyncio.sleep(.2)
        assert await js("document.documentElement.scrollWidth <= innerWidth + 1")
        if screenshots:
            save("mobile.png", await command("Page.captureScreenshot"))
        assert not errors, errors


def main():
    chrome, file, *options = sys.argv[1:]
    path = Path(file).resolve()
    screenshots = Path(options[0]).resolve() if options else None
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lolbench-browser-") as tmp:
        process = subprocess.Popen([chrome, "--headless", "--no-first-run", "--no-default-browser-check", "--disable-gpu",
                                    "--remote-debugging-port=0", "--user-data-dir=" + tmp, "about:blank"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            port_file = Path(tmp) / "DevToolsActivePort"
            for _ in range(100):
                if port_file.exists():
                    break
                time.sleep(.1)
            port = port_file.read_text().splitlines()[0]
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as response:
                targets = json.load(response)
            tab = next(t for t in targets if t["type"] == "page")
            asyncio.run(execute(tab["webSocketDebuggerUrl"], path, screenshots))
        finally:
            process.terminate()
            process.wait(timeout=10)
    print("Browser smoke passed")


if __name__ == "__main__":
    main()
