"""Deterministic Mihrabi layout probe: same path on every device, screenshot at every step.
No model, no key. Writes report.json + numbered PNGs into the output folder."""
import base64, json, os, sys
from playwright.sync_api import sync_playwright

URL = sys.argv[1]; W = int(sys.argv[2]); H = int(sys.argv[3]); OUT = sys.argv[4]; NAME = sys.argv[5] if len(sys.argv) > 5 else f"{W}x{H}"
os.makedirs(OUT, exist_ok=True)
R = {"profile": NAME, "url": URL, "viewport": [W, H], "steps": [], "findings": [], "errors": [], "controls": []}

MEASURE = """() => {
  const q = s => document.querySelector(s);
  const bd = q('#txpage .tx-bd');
  const zero = [...document.querySelectorAll('body *')].filter(e => {
    const r = e.getBoundingClientRect(), st = getComputedStyle(e);
    return r.height === 0 && r.width > 0 && st.display !== 'none' && st.visibility !== 'hidden'
           && (e.textContent || '').trim().length > 0;
  }).length;
  const anims = document.getAnimations ? document.getAnimations().filter(a => a.playState === 'running').length : -1;
  const txt = (document.body.innerText || '');
  return {hash: location.hash, txpage: q('#txpage') ? Math.round(q('#txpage').getBoundingClientRect().height) : null,
    txbd_client: bd ? bd.clientHeight : null, txbd_scroll: bd ? bd.scrollHeight : null,
    txbd_overflow: bd ? (bd.scrollHeight - bd.clientHeight) : null,
    zeroHeight: zero, runningAnims: anims, noText: txt.includes('لا يوجد نص'),
    bodyH: document.body.scrollHeight, vw: innerWidth, vh: innerHeight,
    visibleText: txt.replace(/\\s+/g, ' ').trim().slice(0, 120)};
}"""

with sync_playwright() as p:
    b = p.chromium.launch(args=["--disable-gpu", "--disable-dev-shm-usage"])
    ctx = b.new_context(viewport={"width": W, "height": H}, device_scale_factor=2, is_mobile=True, has_touch=True,
                        locale="ar-EG", user_agent="Mozilla/5.0 (Linux; Android 13; SM-A075F) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/161 Mobile Safari/537.36")
    pg = ctx.new_page(); cdp = ctx.new_cdp_session(pg)
    pg.on("pageerror", lambda e: R["errors"].append(str(e)[:160]))

    def shot(n):
        d = cdp.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
        open(f"{OUT}/{n}.png", "wb").write(base64.b64decode(d["data"]))

    def m(): return pg.evaluate(MEASURE)

    def step(name, shotit=True):
        s = m()
        if shotit: shot(name)
        R["steps"].append({"step": name, **s})
        return s

    def frames(ms=10000):
        return pg.evaluate("""(ms)=>new Promise(r=>{let n=0,t0=performance.now();
            const f=()=>{n++;if(performance.now()-t0<ms)requestAnimationFrame(f);else r(n);};requestAnimationFrame(f);})""", ms)

    pg.goto(URL, wait_until="load", timeout=60000); pg.wait_for_timeout(4000)
    step("01-home")
    R["controls"] = pg.evaluate("""()=>[...document.querySelectorAll('button,[role=button],a,[role=tab]')]
        .filter(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0})
        .slice(0,50).map(e=>({t:((e.innerText||e.getAttribute('aria-label')||'')+'').trim().slice(0,25),id:e.id||''}))""")
    pg.goto(URL.rstrip("/") + "/#/mushaf", wait_until="load", timeout=60000); pg.wait_for_timeout(6000)
    s = step("02-mushaf")
    if s["txbd_client"] is None: R["findings"].append({"id": "no-tx-bd", "note": "the text body element is absent on the mushaf screen"})
    if s["noText"]: R["findings"].append({"id": "empty-text", "note": "screen says there is no text"})
    if s["zeroHeight"]: R["findings"].append({"id": "zero-height-text", "count": s["zeroHeight"]})
    n = frames(10000); R["findings"].append({"id": "render-loop", "framesIn10s": n, "runningAnims": s["runningAnims"]})

    mb = None
    for sel in ["#i-more", "[aria-label*='قائم']", "[aria-label*='menu']", "button:has-text('☰')"]:
        try:
            el = pg.query_selector(sel)
            if el and el.is_visible(): mb = el; break
        except Exception: pass
    if mb:
        mb.click(); pg.wait_for_timeout(1500); step("03-menu-open")
        try: pg.keyboard.press("Escape")
        except Exception: pass
        pg.wait_for_timeout(1500); step("04-menu-closed")
        if mb.is_visible(): mb.click(); pg.wait_for_timeout(800); pg.mouse.click(W - 8, H // 2); pg.wait_for_timeout(1200)
    else:
        R["findings"].append({"id": "no-menu-control"})

    for bid, label in (("#i-plus", "05-zoom-in"), ("#i-minus", "06-zoom-out")):
        el = pg.query_selector(bid)
        if el and el.is_visible():
            el.click(); pg.wait_for_timeout(1800); step(label)
        else:
            R["findings"].append({"id": "no-control", "control": bid})

    try:
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": int(W * 0.85), "y": H // 2}]})
        for i in range(1, 13):
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": int(W * (0.85 - 0.06 * i)), "y": H // 2}]})
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        pg.wait_for_timeout(2000); step("07-swipe-left")
    except Exception as e:
        R["errors"].append("swipe:" + str(e)[:120])

    ayah = pg.query_selector(".tx-ayah, [data-ayah], [data-a]")
    if ayah:
        ayah.click(); pg.wait_for_timeout(1800); step("08-ayah-tap")
        try: pg.keyboard.press("Escape")
        except Exception: pass
    else:
        R["findings"].append({"id": "no-ayah-element"})

    for num in (120, 121, 144, 145):
        try:
            pg.goto(URL.rstrip("/") + f"/#/mushaf?p={num}", wait_until="load", timeout=60000)
            pg.wait_for_timeout(4000)
            s = step(f"09-page-{num}")
            R.setdefault("pages", {})[num] = {"hash": s["hash"], "text": s["visibleText"], "txbd_scroll": s["txbd_scroll"]}
        except Exception as e:
            R["errors"].append(f"page{num}:" + str(e)[:100])

    pg.set_viewport_size({"width": H, "height": W}); pg.wait_for_timeout(2500); step("10-landscape")
    json.dump(R, open(f"{OUT}/report.json", "w"), ensure_ascii=False, indent=1)
    b.close()
print(json.dumps({"profile": NAME, "steps": [s["step"] for s in R["steps"]], "findings": R["findings"], "errors": R["errors"][:5]}, ensure_ascii=False)[:800])
