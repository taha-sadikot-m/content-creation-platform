"""HTML → Playwright carousel builder.
Dynamic design engine: 6 layout archetypes driven by brand color + carousel type.
Falls back to HTML export when Playwright/Chromium is unavailable.
"""
import json
import re
import uuid
import asyncio
import subprocess
import sys
import zipfile
import colorsys
from pathlib import Path
from config import config


# ── Color utilities ───────────────────────────────────────────────────────────────

def _hex_to_hsl(hex_color: str) -> dict:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255
    hls = colorsys.rgb_to_hls(r, g, b)
    return {"h": hls[0] * 360, "l": hls[1], "s": hls[2]}


def _hsl_to_hex(h: float, s: float, l: float) -> str:
    r, g, b = colorsys.hls_to_rgb(h / 360, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return "#{:02x}{:02x}{:02x}".format(int(r * 255), int(g * 255), int(b * 255))


def _build_palette(primary: str) -> dict:
    hsl = _hex_to_hsl(primary)
    h, s, l = hsl["h"], hsl["s"], hsl["l"]
    return {
        "primary":       primary,
        "darker":        _hsl_to_hex(h, s, max(0.06, l * 0.55)),
        "dark_bg":       _hsl_to_hex(h, min(s * 0.35, 0.3), 0.09),
        "light_bg":      _hsl_to_hex(h, min(s * 0.07, 0.09), 0.97),
        "text_on_dark":  "#FFFFFF",
        "text_on_light": _hsl_to_hex(h, s * 0.4, 0.12),
        "muted_dark":    "rgba(255,255,255,0.55)",
        "muted_light":   _hsl_to_hex(h, s * 0.15, 0.42),
        "h": h, "s": s, "l": l,
    }


# ── Markdown stripper ─────────────────────────────────────────────────────────────

def _strip_md(text: str) -> str:
    text = re.sub(r'\*\*([^*\n]+)\*\*', r'\1', text or "")
    text = re.sub(r'\*([^*\n]+)\*',     r'\1', text)
    text = re.sub(r'__([^_\n]+)__',     r'\1', text)
    text = re.sub(r'_([^_\n]+)_',       r'\1', text)
    text = re.sub(r'^#{1,6}\s+', '',    text, flags=re.MULTILINE)
    text = re.sub(r'`([^`]+)`',         r'\1', text)
    text = re.sub(r'~~([^~]+)~~',       r'\1', text)
    text = re.sub(r'^\s*[-*+]\s+',      '• ', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*\d+\.\s+',      '• ', text, flags=re.MULTILINE)
    return text.strip()


def _body_to_html(raw: str, text_color: str = "rgba(255,255,255,0.88)",
                  bullet_color: str = "rgba(255,255,255,0.45)", font_size: int = 22) -> str:
    text  = _strip_md(raw or "")
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    if not lines:
        return ""
    if any(l.startswith("•") for l in lines):
        items = "".join(
            f'<li style="display:flex;gap:12px;align-items:flex-start;'
            f'font-size:{font_size}px;line-height:1.55;margin-bottom:10px;">'
            f'<span style="color:{bullet_color};flex-shrink:0;margin-top:3px;'
            f'font-size:{font_size-4}px;">▸</span>'
            f'<span style="color:{text_color}">{l.lstrip("• ").strip()}</span></li>'
            for l in lines
        )
        return f'<ul style="padding:0;list-style:none;margin:0;">{items}</ul>'
    return "".join(
        f'<p style="margin:0 0 10px;font-size:{font_size}px;line-height:1.6;color:{text_color};">{l}</p>'
        for l in lines
    )


def _wrap(content: str, bg_style: str) -> str:
    return (
        '<!DOCTYPE html><html><head><meta charset="UTF-8">'
        '<style>*{margin:0;padding:0;box-sizing:border-box;}'
        'html,body{width:1080px;height:1080px;overflow:hidden;'
        'font-family:"Inter",system-ui,sans-serif;}</style>'
        '</head><body>'
        f'<div style="width:1080px;height:1080px;position:relative;overflow:hidden;{bg_style}">'
        f'{content}'
        '</div></body></html>'
    )


# ── 6 Layout builders ─────────────────────────────────────────────────────────────

def _layout_list(slide: dict, pal: dict, brand_name: str, idx: int, total: int) -> str:
    """Bold gradient + ghost slide number — Listicle."""
    num   = f"{idx+1:02d}"
    prog  = f"{idx+1}/{total}"
    t     = slide.get("type", "content")
    hl    = _strip_md(slide.get("headline", ""))
    emoji = slide.get("emoji", "")
    bg    = f"background:linear-gradient(145deg,{pal['primary']} 0%,{pal['darker']} 100%);"

    ghost = (
        f'<div style="position:absolute;top:-60px;right:-30px;font-size:380px;'
        f'font-weight:900;color:rgba(255,255,255,0.06);line-height:1;'
        f'user-select:none;pointer-events:none;">{num}</div>'
    )
    footer = (
        f'<div style="position:absolute;bottom:44px;left:80px;font-size:12px;font-weight:700;'
        f'color:rgba(255,255,255,0.35);letter-spacing:3px;text-transform:uppercase;">{brand_name}</div>'
        f'<div style="position:absolute;bottom:44px;right:60px;font-size:13px;'
        f'color:rgba(255,255,255,0.35);">{prog}</div>'
    )

    if t == "title":
        body_html = _body_to_html(slide.get("body",""), "rgba(255,255,255,0.82)", "rgba(255,255,255,0.45)")
        inner = (
            f'<div style="position:relative;z-index:2;padding:90px 80px;height:1080px;'
            f'display:flex;flex-direction:column;justify-content:center;">'
            f'<div style="font-size:14px;font-weight:700;letter-spacing:4px;text-transform:uppercase;'
            f'color:rgba(255,255,255,0.45);margin-bottom:18px;">{brand_name}</div>'
            f'<div style="font-size:68px;margin-bottom:20px;">{emoji}</div>'
            f'<h1 style="font-size:70px;font-weight:900;line-height:1.05;letter-spacing:-2.5px;'
            f'color:#fff;margin-bottom:28px;">{hl}</h1>'
            f'<div style="max-width:820px;">{body_html}</div>'
            f'<div style="margin-top:44px;font-size:15px;font-weight:600;'
            f'color:rgba(255,255,255,0.4);">Swipe to read →</div>'
            f'</div>'
        )
    elif t in ("cta", "outro"):
        body_html = _body_to_html(slide.get("body",""), "rgba(255,255,255,0.85)", "rgba(255,255,255,0.45)")
        inner = (
            f'<div style="position:relative;z-index:2;padding:90px 80px;height:1080px;'
            f'display:flex;flex-direction:column;justify-content:center;">'
            f'<div style="font-size:60px;margin-bottom:20px;">{emoji}</div>'
            f'<h2 style="font-size:64px;font-weight:900;line-height:1.08;letter-spacing:-2px;'
            f'color:#fff;margin-bottom:24px;max-width:900px;">{hl}</h2>'
            f'<div style="max-width:820px;margin-bottom:40px;">{body_html}</div>'
            f'<div style="display:inline-block;padding:14px 28px;background:rgba(255,255,255,0.15);'
            f'border-radius:10px;font-size:16px;font-weight:800;letter-spacing:2px;'
            f'text-transform:uppercase;color:#fff;">{brand_name}</div>'
            f'</div>'
        )
    else:
        body_html = _body_to_html(slide.get("body",""), "rgba(255,255,255,0.88)", "rgba(255,255,255,0.45)")
        inner = (
            f'<div style="position:relative;z-index:2;padding:80px;height:1080px;'
            f'display:flex;flex-direction:column;justify-content:center;">'
            f'<div style="display:flex;align-items:center;gap:16px;margin-bottom:28px;">'
            f'<div style="min-width:44px;height:44px;background:rgba(255,255,255,0.15);'
            f'border-radius:10px;display:flex;align-items:center;justify-content:center;'
            f'font-weight:900;font-size:18px;color:#fff;">{num}</div>'
            f'<span style="font-size:40px;">{emoji}</span></div>'
            f'<h2 style="font-size:54px;font-weight:900;line-height:1.1;letter-spacing:-1.5px;'
            f'color:#fff;margin-bottom:28px;max-width:900px;">{hl}</h2>'
            f'<div style="max-width:880px;">{body_html}</div>'
            f'</div>'
        )

    return _wrap(ghost + inner + footer, bg)


def _layout_how_to(slide: dict, pal: dict, brand_name: str, idx: int, total: int) -> str:
    """Split panel — brand-color left stripe + step number, dark right with content."""
    num   = f"{idx+1:02d}"
    prog  = int((idx + 1) / total * 100)
    hl    = _strip_md(slide.get("headline", ""))
    emoji = slide.get("emoji", "")
    body_html = _body_to_html(slide.get("body",""), "rgba(255,255,255,0.85)", "rgba(255,255,255,0.4)")
    bg    = f"background:{pal['dark_bg']};"

    left = (
        f'<div style="position:absolute;left:0;top:0;width:260px;height:1080px;'
        f'background:{pal["primary"]};display:flex;flex-direction:column;'
        f'align-items:center;justify-content:center;">'
        f'<div style="font-size:110px;font-weight:900;color:rgba(255,255,255,0.15);line-height:1;">'
        f'{num}</div>'
        f'<div style="font-size:12px;font-weight:700;letter-spacing:5px;text-transform:uppercase;'
        f'color:rgba(255,255,255,0.45);margin-top:8px;">STEP</div>'
        f'<div style="font-size:48px;margin-top:24px;">{emoji}</div>'
        f'<div style="position:absolute;bottom:40px;font-size:11px;font-weight:700;'
        f'letter-spacing:3px;text-transform:uppercase;color:rgba(255,255,255,0.35);">'
        f'{brand_name}</div>'
        f'</div>'
    )
    right = (
        f'<div style="position:absolute;left:260px;top:0;right:0;height:1080px;'
        f'padding:80px 70px;display:flex;flex-direction:column;justify-content:center;">'
        f'<div style="font-size:12px;font-weight:700;letter-spacing:4px;text-transform:uppercase;'
        f'color:{pal["primary"]};margin-bottom:20px;">Step {idx+1} of {total}</div>'
        f'<h2 style="font-size:50px;font-weight:900;line-height:1.1;letter-spacing:-1.5px;'
        f'color:#fff;margin-bottom:30px;">{hl}</h2>'
        f'{body_html}'
        f'</div>'
    )
    bar = (
        f'<div style="position:absolute;bottom:0;left:260px;right:0;height:4px;'
        f'background:rgba(255,255,255,0.08);">'
        f'<div style="height:4px;background:{pal["primary"]};width:{prog}%;"></div>'
        f'</div>'
    )
    return _wrap(left + right + bar, bg)


def _layout_case_study(slide: dict, pal: dict, brand_name: str, idx: int, total: int) -> str:
    """Dark background + oversized quote mark — social proof."""
    prog  = f"{idx+1}/{total}"
    hl    = _strip_md(slide.get("headline", ""))
    emoji = slide.get("emoji", "")
    body_html = _body_to_html(slide.get("body",""), "rgba(255,255,255,0.80)", "rgba(255,255,255,0.4)")
    bg    = f"background:{pal['dark_bg']};"

    deco = (
        f'<div style="position:absolute;top:20px;left:50px;font-size:260px;font-weight:900;'
        f'color:{pal["primary"]};opacity:0.15;line-height:1;font-family:Georgia,serif;">"</div>'
        f'<div style="position:absolute;top:80px;left:0;width:6px;height:160px;'
        f'background:{pal["primary"]};border-radius:0 4px 4px 0;"></div>'
    )
    inner = (
        f'<div style="position:relative;z-index:2;padding:90px 80px;height:1080px;'
        f'display:flex;flex-direction:column;justify-content:center;">'
        f'<div style="font-size:52px;margin-bottom:16px;">{emoji}</div>'
        f'<h2 style="font-size:52px;font-weight:900;line-height:1.12;letter-spacing:-1.5px;'
        f'color:#fff;margin-bottom:32px;max-width:860px;">{hl}</h2>'
        f'<div style="max-width:880px;">{body_html}</div>'
        f'</div>'
    )
    footer = (
        f'<div style="position:absolute;bottom:44px;left:80px;font-size:12px;font-weight:700;'
        f'letter-spacing:3px;text-transform:uppercase;color:{pal["primary"]};">{brand_name}</div>'
        f'<div style="position:absolute;bottom:44px;right:60px;font-size:13px;'
        f'color:rgba(255,255,255,0.3);">{prog}</div>'
    )
    return _wrap(deco + inner + footer, bg)


def _layout_insight(slide: dict, pal: dict, brand_name: str, idx: int, total: int) -> str:
    """Light background, accent top bar, accent underline — data spotlight."""
    prog  = f"{idx+1}/{total}"
    hl    = _strip_md(slide.get("headline", ""))
    emoji = slide.get("emoji", "")
    body_html = _body_to_html(slide.get("body",""), pal["text_on_light"], pal["primary"], font_size=21)
    bg    = f"background:{pal['light_bg']};"

    top   = f'<div style="position:absolute;top:0;left:0;right:0;height:6px;background:{pal["primary"]};"></div>'
    inner = (
        f'<div style="position:relative;z-index:2;padding:90px 80px;height:1080px;'
        f'display:flex;flex-direction:column;justify-content:center;">'
        f'<div style="font-size:18px;font-weight:700;letter-spacing:4px;text-transform:uppercase;'
        f'color:{pal["primary"]};margin-bottom:24px;">{brand_name}</div>'
        f'<div style="font-size:64px;margin-bottom:20px;">{emoji}</div>'
        f'<h2 style="font-size:62px;font-weight:900;line-height:1.05;letter-spacing:-2px;'
        f'color:{pal["text_on_light"]};margin-bottom:32px;max-width:900px;">{hl}</h2>'
        f'<div style="width:80px;height:5px;background:{pal["primary"]};border-radius:3px;margin-bottom:32px;"></div>'
        f'<div style="max-width:880px;">{body_html}</div>'
        f'</div>'
    )
    prog_el = (
        f'<div style="position:absolute;bottom:44px;right:60px;font-size:13px;'
        f'color:{pal["muted_light"]};">{prog}</div>'
    )
    return _wrap(top + inner + prog_el, bg)


def _layout_storytelling(slide: dict, pal: dict, brand_name: str, idx: int, total: int) -> str:
    """Cinematic 3-color gradient + chapter dots."""
    prog  = f"{idx+1}/{total}"
    hl    = _strip_md(slide.get("headline", ""))
    emoji = slide.get("emoji", "")
    body_html = _body_to_html(slide.get("body",""), "rgba(255,255,255,0.85)", "rgba(255,255,255,0.4)")
    bg    = (f"background:linear-gradient(160deg,{pal['dark_bg']} 0%,"
             f"{pal['primary']} 55%,{pal['darker']} 100%);")

    dots = "".join(
        f'<div style="width:{"20px" if i==idx else "7px"};height:7px;border-radius:10px;'
        f'background:{"rgba(255,255,255,0.9)" if i==idx else "rgba(255,255,255,0.2)"};"></div>'
        for i in range(min(total, 12))
    )
    top_bar = (
        f'<div style="position:absolute;top:40px;left:80px;right:80px;'
        f'display:flex;align-items:center;gap:6px;">{dots}</div>'
    )
    inner = (
        f'<div style="position:relative;z-index:2;padding:110px 80px 80px;height:1080px;'
        f'display:flex;flex-direction:column;justify-content:center;">'
        f'<div style="font-size:64px;margin-bottom:24px;">{emoji}</div>'
        f'<h2 style="font-size:60px;font-weight:900;line-height:1.08;letter-spacing:-1.8px;'
        f'color:#fff;margin-bottom:28px;max-width:880px;">{hl}</h2>'
        f'<div style="max-width:840px;">{body_html}</div>'
        f'</div>'
    )
    footer = (
        f'<div style="position:absolute;bottom:44px;left:80px;font-size:12px;font-weight:700;'
        f'letter-spacing:3px;text-transform:uppercase;color:rgba(255,255,255,0.35);">{brand_name}</div>'
        f'<div style="position:absolute;bottom:44px;right:60px;font-size:13px;'
        f'color:rgba(255,255,255,0.35);">{prog}</div>'
    )
    return _wrap(top_bar + inner + footer, bg)


def _layout_framework(slide: dict, pal: dict, brand_name: str, idx: int, total: int) -> str:
    """Light background with corner bracket accents — blueprint feel."""
    prog  = f"{idx+1}/{total}"
    hl    = _strip_md(slide.get("headline", ""))
    emoji = slide.get("emoji", "")
    body_html = _body_to_html(slide.get("body",""), pal["text_on_light"], pal["primary"], font_size=21)
    bg    = f"background:{pal['light_bg']};"

    bw  = "4px"
    bsz = "52px"
    bc  = pal["primary"]
    corners = (
        f'<div style="position:absolute;top:40px;left:40px;width:{bsz};height:{bsz};'
        f'border-top:{bw} solid {bc};border-left:{bw} solid {bc};"></div>'
        f'<div style="position:absolute;top:40px;right:40px;width:{bsz};height:{bsz};'
        f'border-top:{bw} solid {bc};border-right:{bw} solid {bc};"></div>'
        f'<div style="position:absolute;bottom:40px;left:40px;width:{bsz};height:{bsz};'
        f'border-bottom:{bw} solid {bc};border-left:{bw} solid {bc};"></div>'
        f'<div style="position:absolute;bottom:40px;right:40px;width:{bsz};height:{bsz};'
        f'border-bottom:{bw} solid {bc};border-right:{bw} solid {bc};"></div>'
    )
    inner = (
        f'<div style="position:relative;z-index:2;padding:90px 90px;height:1080px;'
        f'display:flex;flex-direction:column;justify-content:center;">'
        f'<div style="display:inline-flex;align-items:center;gap:12px;margin-bottom:28px;'
        f'background:{pal["primary"]};padding:8px 16px;border-radius:6px;width:fit-content;">'
        f'<span style="font-size:22px;">{emoji}</span>'
        f'<span style="font-size:12px;font-weight:700;letter-spacing:3px;text-transform:uppercase;'
        f'color:#fff;">{brand_name}</span></div>'
        f'<h2 style="font-size:54px;font-weight:900;line-height:1.1;letter-spacing:-1.5px;'
        f'color:{pal["text_on_light"]};margin-bottom:32px;max-width:860px;">{hl}</h2>'
        f'<div style="max-width:880px;">{body_html}</div>'
        f'</div>'
    )
    prog_el = (
        f'<div style="position:absolute;bottom:52px;left:50%;transform:translateX(-50%);'
        f'font-size:12px;color:{pal["muted_light"]};">{prog}</div>'
    )
    return _wrap(corners + inner + prog_el, bg)


LAYOUT_FNS = {
    "list":         _layout_list,
    "how_to":       _layout_how_to,
    "case_study":   _layout_case_study,
    "insight":      _layout_insight,
    "storytelling": _layout_storytelling,
    "framework":    _layout_framework,
}


def build_slide_html(slide: dict, brand_colors: list, brand_name: str,
                     brand_logo_path: str = None, template: str = "default",
                     slide_index: int = 0, total_slides: int = 1,
                     carousel_type: str = "list") -> str:
    primary = brand_colors[0] if brand_colors else "#4F46E5"
    pal     = _build_palette(primary)
    fn      = LAYOUT_FNS.get(carousel_type, _layout_list)
    return fn(slide, pal, brand_name, slide_index, total_slides)


# ── Playwright helpers ────────────────────────────────────────────────────────────

def _ensure_playwright_chromium() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            browser.close()
        return True
    except Exception as e:
        err = str(e)
        if "Executable doesn't exist" in err or "playwright install" in err.lower():
            print("[Carousel] Chromium not found — auto-installing...")
            result = subprocess.run(
                [sys.executable, "-m", "playwright", "install", "chromium"],
                capture_output=True, text=True, timeout=120
            )
            if result.returncode == 0:
                print("[Carousel] ✅ Chromium installed.")
                return True
            print(f"[Carousel] ❌ Auto-install failed:\n{result.stderr}")
            return False
        return False


async def _screenshot_slides_async(slides_html: list, output_dir: Path, carousel_id: str) -> list:
    from playwright.async_api import async_playwright
    image_paths = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox", "--disable-setuid-sandbox"])
        page    = await browser.new_page(viewport={"width": 1080, "height": 1080})
        for i, html in enumerate(slides_html):
            tmp      = output_dir / f"{carousel_id}_s{i+1:02d}.html"
            img_path = output_dir / f"{carousel_id}_slide_{i+1:02d}.png"
            tmp.write_text(html, encoding="utf-8")
            await page.goto(f"file:///{tmp.as_posix()}", wait_until="networkidle")
            await page.screenshot(path=str(img_path), full_page=False)
            image_paths.append(str(img_path))
            tmp.unlink(missing_ok=True)
        await browser.close()
    return image_paths


def _fallback_html_export(slides_html: list, output_dir: Path, carousel_id: str) -> list:
    paths = []
    for i, html in enumerate(slides_html):
        p = output_dir / f"{carousel_id}_slide_{i+1:02d}.html"
        p.write_text(html, encoding="utf-8")
        paths.append(str(p))
    return paths


# ── Main pipeline ─────────────────────────────────────────────────────────────────

def generate_carousel(slides: list, brand: dict, template: str = "default",
                      carousel_type: str = "list") -> dict:
    brand_colors = []
    brand_name   = "Brand"
    brand_logo   = None
    if brand:
        try:
            brand_colors = json.loads(brand.get("brand_colors") or "[]")
        except Exception:
            pass
        brand_name = brand.get("name", "Brand")
        brand_logo = brand.get("logo_path")

    carousel_id = uuid.uuid4().hex[:10]
    output_dir  = config.CAROUSEL_DIR / carousel_id
    output_dir.mkdir(parents=True, exist_ok=True)

    total       = len(slides)
    slides_html = []
    for i, s in enumerate(slides):
        try:
            html = build_slide_html(
                slide=s, brand_colors=brand_colors, brand_name=brand_name,
                brand_logo_path=brand_logo, template=template,
                slide_index=i, total_slides=total, carousel_type=carousel_type,
            )
        except Exception as e:
            print(f"[Carousel] Layout error slide {i}: {e} — falling back")
            html = build_slide_html(
                slide=s, brand_colors=brand_colors, brand_name=brand_name,
                slide_index=i, total_slides=total, carousel_type="list",
            )
        slides_html.append(html)

    use_playwright = _ensure_playwright_chromium()
    image_paths    = []
    fallback_used  = False

    if use_playwright:
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            image_paths = loop.run_until_complete(
                _screenshot_slides_async(slides_html, output_dir, carousel_id)
            )
            loop.close()
        except Exception as e:
            print(f"[Carousel] Screenshot failed: {e}")
            use_playwright = False

    if not use_playwright or not image_paths:
        fallback_used = True
        image_paths   = _fallback_html_export(slides_html, output_dir, carousel_id)

    zip_path = config.CAROUSEL_DIR / f"{carousel_id}_slides.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in image_paths:
            zf.write(p, Path(p).name)

    pdf_path = None
    if not fallback_used:
        try:
            from PIL import Image as PILImage
            imgs = [PILImage.open(p).convert("RGB") for p in image_paths]
            if imgs:
                pdf_path = config.CAROUSEL_DIR / f"{carousel_id}_carousel.pdf"
                imgs[0].save(str(pdf_path), save_all=True, append_images=imgs[1:], resolution=150)
        except Exception as e:
            print(f"[Carousel] PDF failed: {e}")

    web_paths = [
        f"/static/uploads/carousels/{carousel_id}/{Path(p).name}"
        for p in image_paths
    ]

    result = {
        "success":       True,
        "carousel_id":   carousel_id,
        "slide_count":   len(image_paths),
        "image_paths":   image_paths,
        "web_paths":     web_paths,
        "thumbnail":     web_paths[0] if web_paths else None,
        "zip_path":      str(zip_path),
        "zip_web_path":  f"/static/uploads/carousels/{carousel_id}_slides.zip",
        "fallback_mode": fallback_used,
    }
    if pdf_path:
        result["pdf_path"]     = str(pdf_path)
        result["pdf_web_path"] = f"/static/uploads/carousels/{carousel_id}_carousel.pdf"
    if fallback_used:
        result["warning"] = (
            "Chromium unavailable — slides exported as HTML. "
            "Run: playwright install chromium  for PNG output."
        )
    return result
