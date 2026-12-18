"""Playwright UI checks against the isolated audit stack (http://127.0.0.1:28080).
Usage: python audit/ui_test.py   (password of the audit stack: audit-pass-1)"""
import json, sys
from playwright.sync_api import sync_playwright

B = "http://127.0.0.1:28080"
SHOTS = "audit/screenshots"
PW = "audit-pass-1"
log = []

def attach(page, tag):
    page.on("console", lambda m: m.type in ("error", "warning") and log.append(f"[{tag}] console.{m.type}: {m.text[:160]}"))
    page.on("pageerror", lambda e: log.append(f"[{tag}] pageerror: {str(e)[:160]}"))
    page.on("requestfailed", lambda r: log.append(f"[{tag}] requestfailed: {r.method} {r.url} {r.failure}"))
    page.on("response", lambda r: r.status >= 400 and log.append(f"[{tag}] HTTP {r.status} {r.request.method} {r.url}"))

def login_flow(p, viewport, tag):
    ctx = p.chromium.launch().new_context(viewport=viewport)
    page = ctx.new_page(); attach(page, tag)
    page.goto(B); page.wait_for_load_state("networkidle")
    page.screenshot(path=f"{SHOTS}/{tag}-01-login.png")
    pw = page.locator("input[type=password]")
    submit = page.locator("button[type=submit]")
    log.append(f"[{tag}] submit disabled with empty pw: {submit.is_disabled()}")
    pw.fill("wrong-password"); submit.click(); page.wait_for_timeout(800)
    log.append(f"[{tag}] wrong pw message: {page.locator('form').inner_text()[-120:]!r}")
    pw.fill("x" * 100); submit.click(); page.wait_for_timeout(800)
    log.append(f"[{tag}] 100-char pw message: {page.locator('form').inner_text()[-160:]!r}")
    page.screenshot(path=f"{SHOTS}/{tag}-02-login-longpw.png")
    pw.fill(PW); submit.click(); page.wait_for_timeout(2500)
    page.screenshot(path=f"{SHOTS}/{tag}-03-dashboard.png", full_page=True)
    return ctx, page

with sync_playwright() as p:
    # Desktop
    ctx, page = login_flow(p, {"width": 1440, "height": 900}, "desktop")
    log.append(f"[desktop] logout control present: {page.get_by_text('Log out').count() + page.get_by_text('Logout').count() + page.get_by_text('Sign out').count()}")
    page.get_by_title("Settings").click(); page.wait_for_timeout(1200)
    page.screenshot(path=f"{SHOTS}/desktop-04-settings.png", full_page=True)
    # invalid / extreme inputs
    page.fill("#duration", "-5"); page.fill("#retention", "99999999999")
    page.fill("#notify-url", "not a url " + "A" * 3000)
    page.get_by_text("Save Settings").click(); page.wait_for_timeout(1200)
    s = ctx.request.get(f"{B}/api/settings").json()
    log.append(f"[desktop] after extreme input: duration={s['record_duration']} retention={s['retention_days']} notify_len={len(s['notify_url'])}")
    page.screenshot(path=f"{SHOTS}/desktop-05-settings-extreme.png", full_page=True)
    # long password change -> 72-byte limit
    page.fill("#current-password", PW); page.fill("#app-password", "y" * 100)
    page.get_by_role("button", name="Update Password").click(); page.wait_for_timeout(1200)
    page.screenshot(path=f"{SHOTS}/desktop-06-password-100chars.png", full_page=True)
    # change password -> own session invalidated?
    page.fill("#current-password", PW); page.fill("#app-password", PW)
    page.get_by_role("button", name="Update Password").click(); page.wait_for_timeout(1200)
    r = ctx.request.get(f"{B}/api/settings")
    log.append(f"[desktop] after own password change, /api/settings -> {r.status}")
    page.keyboard.press("Escape"); page.wait_for_timeout(500)
    page.get_by_title("Refresh cameras").click(); page.wait_for_timeout(1500)
    page.screenshot(path=f"{SHOTS}/desktop-07-after-pw-change.png", full_page=True)
    ctx.close()
    # Mobile
    ctx, page = login_flow(p, {"width": 375, "height": 812}, "mobile")
    for name in ("Events", "Recordings", "Home"):
        loc = page.get_by_role("button", name=name)
        if loc.count():
            loc.first.click(); page.wait_for_timeout(700)
            page.screenshot(path=f"{SHOTS}/mobile-tab-{name.lower()}.png")
    ctx.close()

print("\n".join(dict.fromkeys(log)))
