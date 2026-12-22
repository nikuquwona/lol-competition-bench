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
            if await js("document.readyState === 'complete' && !!document.querySelector('.metric, #runs')"):
                break
            await asyncio.sleep(.1)
        if await js("!!document.querySelector('#runs')"):
            async def snapshot(name):
                if screenshots:
                    import base64
                    await asyncio.sleep(.15)
                    data = await command("Page.captureScreenshot")
                    (screenshots / name).write_bytes(base64.b64decode(data["data"]))

            async def page(name):
                await js(f"document.querySelector('nav [href=\"#{name}\"]').click()")
                for _ in range(40):
                    if await js(f"state.page==='{name}'"):
                        return
                    await asyncio.sleep(.05)
                raise AssertionError(name)

            assert await js("state.page===document.body.dataset.start"), errors
            await page('overview')
            await snapshot('overview.png')
            count = await js("run().cases.length")
            assert count > 0 and await js("document.querySelectorAll('[data-case]').length===run().cases.length")
            assert await js("new Set(run().cases.map(matchName)).size===run().cases.length")
            assert await js("document.querySelectorAll('tbody tr').length===runs.length")
            await js("$('rules').click()")
            assert await js("$('help').open")
            await js("$('close').click()")
            if await js("runs.length>1"):
                await js("document.querySelector('[data-agent=\"1\"] button').click()")
                assert await js("state.run===1")
                await js("$('agent').value=0;$('agent').dispatchEvent(new Event('change',{bubbles:true}))")
                assert await js("state.run===0")
            for i in range(count):
                await js(f"document.querySelector('[data-case=\"{i}\"]').click()")
                await asyncio.sleep(.09)
                assert await js(f"state.page==='review' && state.q==={i}"), errors
                assert await js("!!document.querySelector('#detail .prose h1')")
                if i == 0:
                    await snapshot('review.png')
                await js("document.querySelector('[data-action=source]').click()")
                assert await js("document.querySelector('#detail .raw').textContent===question().instruction")
                await js("document.querySelector('[data-action=source]').click()")
                for key in await js("Array.from(document.querySelectorAll('[data-tab]'),b=>b.dataset.tab)"):
                    await js(f"document.querySelector('[data-tab=\"{key}\"]').click()")
                    assert await js("$('detail').textContent.length>0")
                    if key == 'brief' and i == 0:
                        await snapshot('brief.png')
                    if key == 'votes' and await js("!!question().review"):
                        assert await js("document.querySelectorAll('.vote').length===15")
                if await js("available(question())"):
                    await page('trace')
                    if i == 0:
                        await snapshot('ATIF.png')
                    assert await js("!!document.querySelector('.inspectBody .prose h1')")
                    assert await js(r"""question().trace.steps.every(s=>{
                        const button=document.querySelector('[data-step="'+s.id+'"]');
                        if(!button)return false;
                        button.click();
                        if(s.message && !document.querySelector('.inspectBody .prose'))return false;
                        return s.tools.every((tool,i)=>{
                            if(s.tools.length>1)document.querySelector('[data-tool="'+i+'"]').click();
                            const raw=document.querySelector('.more pre');
                            return raw && raw.textContent.endsWith(tool.output) &&
                                Array.from(document.querySelectorAll('.code span'),l=>l.textContent).join('\n')===toolText(tool);
                        });
                    })""")
                    await js("document.querySelector('[data-filter=fail]').click()")
                    assert await js("document.querySelectorAll('[data-step]').length===question().trace.steps.filter(failed).length")
                    await js("document.querySelector('[data-filter=all]').click();$('search').value='prediction.json';$('search').dispatchEvent(new Event('input',{bubbles:true}))")
                    assert await js("!!document.querySelector('[data-step]')")
                    if i == 0:
                        await js("reset();draw();document.querySelector('[data-step=\"11\"]')?.click()")
                        await snapshot('tool.png')
                await page('overview')
            await command("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True})
            await js("state.q=0;state.tab='task';reset();draw()")
            for name in ('overview','review','trace'):
                await page(name)
                await snapshot(name+'-mobile.png')
                assert await js("document.documentElement.scrollWidth <= innerWidth + 1"), name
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
