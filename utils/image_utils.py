"""
image_utils.py
Post-processing utilities for generated images.
- overlay_logo: composite brand logo onto a generated image (bottom-right corner)
- enrich_image_prompt: append brand color description to an AI image prompt
"""

import os
from pathlib import Path


# ── Brand color prompt enrichment ────────────────────────────────────────────

def enrich_image_prompt(base_prompt: str, brand: dict | None) -> str:
    """
    Enrich an image generation prompt with brand visual identity.
    Uses Gemini Vision analysis of the brand logo as the primary signal
    (richer than hex codes — captures style, mood, geometry).
    Falls back to brand colors if no logo is available.
    FLUX and video models are text-to-image only, so all brand info is text.
    """
    if not brand:
        return base_prompt

    try:
        from utils.brand_visual import get_brand_visual_suffix
        suffix = get_brand_visual_suffix(brand)
    except Exception:
        suffix = ""

    if not suffix:
        return base_prompt

    return f"{base_prompt}, {suffix}"


# ── Logo overlay ──────────────────────────────────────────────────────────────

def overlay_logo(
    image_path: str,
    logo_path: str,
    position: str = "bottom_right",
    scale: float = 0.12,
    padding: int = 24,
    opacity: float = 0.82,
) -> bool:
    """
    Composite brand logo onto a generated image using Pillow.

    Args:
        image_path: Absolute path to the generated PNG/JPEG.
        logo_path:  Absolute path to the brand logo (PNG, JPEG; SVG skipped).
        position:   'bottom_right' | 'bottom_left' | 'bottom_center'
        scale:      Logo width as fraction of base image width (default 12%).
        padding:    Pixel gap from edge.
        opacity:    Logo opacity 0.0–1.0.

    Returns:
        True if overlay succeeded, False if skipped/failed.
    """
    if not logo_path or not os.path.isfile(logo_path):
        return False

    # Skip SVG — Pillow cannot handle them
    ext = Path(logo_path).suffix.lower()
    if ext in (".svg", ".ai", ".eps"):
        return False

    try:
        from PIL import Image

        base = Image.open(image_path).convert("RGBA")
        logo = Image.open(logo_path).convert("RGBA")

        # Resize logo to scale% of base width, keeping aspect ratio
        logo_w = max(40, int(base.width * scale))
        ratio  = logo_w / logo.width
        logo_h = int(logo.height * ratio)
        logo   = logo.resize((logo_w, logo_h), Image.LANCZOS)

        # Apply opacity
        if opacity < 1.0:
            r, g, b, a = logo.split()
            a = a.point(lambda x: int(x * opacity))
            logo.putalpha(a)

        # Compute paste position
        bw, bh = base.size
        if position == "bottom_right":
            x = bw - logo_w - padding
            y = bh - logo_h - padding
        elif position == "bottom_left":
            x = padding
            y = bh - logo_h - padding
        else:  # bottom_center
            x = (bw - logo_w) // 2
            y = bh - logo_h - padding

        base.paste(logo, (x, y), logo)

        # Save back — convert to RGB for JPEG, keep RGBA for PNG
        if image_path.lower().endswith((".jpg", ".jpeg")):
            base.convert("RGB").save(image_path, quality=95)
        else:
            base.save(image_path)

        return True

    except Exception as exc:
        # Non-fatal — generation succeeded, overlay is best-effort
        print(f"[image_utils] overlay_logo failed: {exc}")
        return False
