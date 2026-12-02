"""Launch the real app (`streamlit run app.py`) and check it in a browser (audit, 2 Dec 2026).

For each country: pick it in the Country dropdown, wait for the run to finish, and record Streamlit exception boxes,
error alerts, browser console errors, "nan"/"inf" in the page text and server log tracebacks or warnings. Optionally
saves full-page screenshots at several window sizes, for the default scenario and an extreme one (Custom: US 100% plus
every channel cut 100%).

    python audit/live_check.py --repo . --countries Kenya Malawi Iraq
    python audit/live_check.py --repo . --countries Kenya --shots audit/screenshots/before --sizes 1920x1080 1366x768
"""
import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

NAN = re.compile(r"(?<![A-Za-z])(nan|NaN|inf)(?![A-Za-z])")


def start(repo: Path, port: int):
    log = open(repo / "audit" / f".streamlit_{port}.log", "w")
    p = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true",
                          "--server.port", str(port), "--browser.gatherUsageStats", "false"],
                         cwd=repo, stdout=log, stderr=subprocess.STDOUT)
    return p, log


def wait_idle(page, timeout=180):
    """Wait until Streamlit has finished rerunning (no running-status widget) and the page has settled."""
    t0 = time.time()
    time.sleep(1.0)
    while time.time() - t0 < timeout:
        running = page.locator("[data-testid='stStatusWidget']").count()
        if not running:
            time.sleep(1.5)
            if not page.locator("[data-testid='stStatusWidget']").count():
                return
        time.sleep(0.5)


def pick(page, label: str, option: str):
    box = page.locator("[data-testid='stSelectbox']").filter(has=page.get_by_text(label, exact=True)).first
    box.click()
    page.keyboard.type(option)
    page.keyboard.press("Enter")
    wait_idle(page)


def extreme(page):
    """Donor Scenario = Custom (US 100% bilateral by default), then every channel-cut slider to 100%."""
    pick(page, "Donor Scenario", "Custom")
    sliders = page.locator("[data-testid='stSlider']").filter(has_text="Channel Cut")
    for i in range(sliders.count()):                      # re-found after every rerun (the page re-renders)
        s = page.locator("[data-testid='stSlider']").filter(has_text="Channel Cut").nth(i)
        s.scroll_into_view_if_needed()
        box = s.locator("[data-baseweb='slider']").first.bounding_box() or s.bounding_box()
        page.mouse.click(box["x"] + box["width"] - 2, box["y"] + box["height"] / 2)      # right end of the track
        wait_idle(page)


SCROLLER = """() => { const c = [...document.querySelectorAll('[data-testid="stMain"], [data-testid="stAppViewContainer"], section, div')].find(e => e.scrollHeight > e.clientHeight + 50 && getComputedStyle(e).overflowY.match(/auto|scroll/));
  return c ? [c.scrollHeight, c.clientHeight] : [document.documentElement.scrollHeight, window.innerHeight]; }"""
SCROLL_TO = """(y) => { const c = [...document.querySelectorAll('[data-testid="stMain"], [data-testid="stAppViewContainer"], section, div')].find(e => e.scrollHeight > e.clientHeight + 50 && getComputedStyle(e).overflowY.match(/auto|scroll/));
  if (c) { c.scrollTop = y; } else { window.scrollTo(0, y); } }"""


def shoot(page, stem: Path, h: int, max_screens: int):
    """Screen-by-screen captures of the whole page (Streamlit scrolls inside its own container, so a 'full page'
    screenshot stops at the window): <stem>_01.png, _02.png, ... what a projector shows as the presenter scrolls."""
    total, view = page.evaluate(SCROLLER)
    step = max(int(view * 0.9), 300)
    for i, y in enumerate(range(0, max(total - view, 0) + step, step)[:max_screens], start=1):
        page.evaluate(SCROLL_TO, y)
        time.sleep(0.6)
        page.screenshot(path=f"{stem}_{i:02d}.png")


def check(page, console) -> dict:
    exc = page.locator("[data-testid='stException']").count()
    alerts = [a.inner_text()[:160] for a in page.locator("[data-testid='stAlertContentError']").all()]
    alerts += [w.inner_text()[:160] for w in page.locator("[data-testid='stAlertContentWarning']").all()
               if "widget with key" in w.inner_text() or "Session State" in w.inner_text()]
    text = page.locator("[data-testid='stMain']").inner_text()
    nans = sorted({text[max(0, m.start() - 40):m.end() + 20].replace("\n", " ") for m in NAN.finditer(text)})
    return {"exceptions": exc, "error_alerts": alerts, "console_errors": list(console), "nan_text": nans[:5]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--port", type=int, default=8611)
    ap.add_argument("--countries", nargs="+", default=["Kenya", "Malawi", "Iraq"])
    ap.add_argument("--shots")
    ap.add_argument("--sizes", nargs="+", default=["1920x1080"])
    ap.add_argument("--extreme", action="store_true", help="also check (and shoot) the extreme scenario")
    ap.add_argument("--max-screens", type=int, default=14)
    a = ap.parse_args()
    repo = Path(a.repo).resolve()
    proc, log = start(repo, a.port)
    bad = 0
    try:
        time.sleep(6)
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            for size in a.sizes:
                w, h = map(int, size.split("x"))
                for country in a.countries:
                    for mode in (["default", "extreme"] if a.extreme else ["default"]):
                        page = br.new_page(viewport={"width": w, "height": h})
                        console = []
                        page.on("console", lambda m, c=console: c.append(m.text[:160]) if m.type == "error" else None)
                        page.goto(f"http://localhost:{a.port}/", wait_until="networkidle", timeout=120000)
                        wait_idle(page)
                        pick(page, "Country", country)
                        if mode == "extreme":
                            extreme(page)
                        r = check(page, console)
                        ok = not (r["exceptions"] or r["error_alerts"] or r["console_errors"] or r["nan_text"])
                        bad += not ok
                        print(f"{size} {country} {mode}: {'OK' if ok else 'PROBLEM'} {'' if ok else r}")
                        if a.shots:
                            out = Path(a.shots)
                            out.mkdir(parents=True, exist_ok=True)
                            shoot(page, out / f"{country.replace(' ', '_')}_{mode}_{size}", h, a.max_screens)
                        page.close()
            br.close()
    finally:
        proc.terminate()
        proc.wait(timeout=20)
        log.close()
    server = (repo / "audit" / f".streamlit_{a.port}.log").read_text()
    issues = [ln for ln in server.splitlines() if re.search(r"Traceback|Error|Warning", ln)
              and "units lost scaled proportionally" not in ln]
    print(f"server log: {len(issues)} traceback/error/warning lines")
    for ln in issues[:15]:
        print("  ", ln[:200])
    bad += bool(issues)
    return bad


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
