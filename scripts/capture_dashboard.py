"""Start the real dashboard headless and take screenshots with Playwright."""
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
PORT = 8599
URL = f"http://localhost:{PORT}"


def launch(p):
    try:
        return p.chromium.launch()
    except Exception:                     # Playwright's own Chromium is not installed
        return p.chromium.launch(channel="msedge")


def settle(page):
    page.wait_for_timeout(700)
    page.wait_for_function("!document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=30000)
    page.wait_for_timeout(900)
    if page.locator('[data-testid="stException"]').count():
        sys.exit("dashboard error: " + page.locator('[data-testid="stException"]').first.inner_text())


def number(page, label, value):
    box = page.get_by_label(label, exact=True)
    box.fill(str(value))
    box.press("Enter")
    settle(page)


def slider(page, label, target):
    thumb = page.locator('[data-testid="stSlider"]', has_text=label).get_by_role("slider")
    thumb.focus()
    now = int(float(thumb.get_attribute("aria-valuenow") or thumb.input_value()))
    for _ in range(abs(target - now)):
        thumb.press("ArrowRight" if target > now else "ArrowLeft")
    settle(page)


def tab(page, name):
    page.get_by_role("tab", name=name).click()
    settle(page)


def shot(page, name):
    page.screenshot(path=OUT / f"{name}.png")
    print(f"{name}.png")


server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true",
                           "--server.port", str(PORT)], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try:
            urllib.request.urlopen(URL + "/_stcore/health", timeout=1)
            break
        except OSError:
            time.sleep(0.5)
    with sync_playwright() as p:
        browser = launch(p)
        page = browser.new_page(viewport={"width": 1500, "height": 1080}, device_scale_factor=1.25)
        page.goto(URL)
        page.get_by_text("Packet timeline").first.wait_for(timeout=60000)
        settle(page)
        page.set_viewport_size({"width": 1500, "height": 1560})
        settle(page)
        shot(page, "dash_timeline")
        page.set_viewport_size({"width": 1500, "height": 1080})
        tab(page, "Event log and metrics")
        shot(page, "dash_log")
        tab(page, "Compare protocols")
        shot(page, "dash_compare")
        page.locator('[data-testid="stSelectbox"]').first.locator("input").click()
        page.get_by_role("option", name="TCP").click()
        settle(page)
        number(page, "Message size (bytes)", 60000)
        number(page, "Receiver buffer (bytes)", 14000)
        number(page, "Application read rate (bytes/ms, 0 = instant)", 30)
        for label in ("Packet loss %", "Corruption %", "ACK loss %"):
            slider(page, label, 0)
        slider(page, "Network capacity", 6)
        tab(page, "TCP windows")
        shot(page, "dash_tcp")
        browser.close()
finally:
    server.terminate()
