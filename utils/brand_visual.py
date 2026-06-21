"""
brand_visual.py
Use Gemini Vision to analyze a brand logo and return a rich visual style
descriptor that can be injected into image/video generation prompts.

FLUX and video models are text-to-image only — they cannot receive image files
as input directly. This module bridges the gap: Gemini reads the logo image and
translates its visual DNA (colors, style, mood, geometry) into a prompt string
that guides FLUX toward brand-consistent visuals.

Results are cached in-memory per logo_path so analysis only runs once per
server session.
"""

import os
from pathlib import Path

# In-memory cache: normalized logo_path -> visual description string
_cache: dict[str, str] = {}

_SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
_MIME_MAP = {
    ".png":  "image/png",
    ".jpg":  "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

_ANALYSIS_PROMPT = """You are a brand visual analyst. Analyze this brand logo and write a 2-sentence visual style descriptor optimized for AI image generation prompts.

Focus on:
- Exact color palette (describe hues — warm orange, deep navy, forest green, etc.)
- Visual design style (minimalist, bold geometric, organic, typographic, illustrative, etc.)
- Mood and brand personality (premium, energetic, trustworthy, innovative, playful, corporate, etc.)
- Any dominant shapes, lines, or motifs

Output ONLY the 2-sentence descriptor. No preamble, no labels. Write it so it can be appended directly to an image generation prompt.

Good example output:
"Bold geometric design with a warm coral-orange (#E8531A) primary and clean white, radiating energy and modern confidence. Minimalist sharp-edged icon style, premium yet approachable, suited to professional tech and business contexts."
"""


def analyze_logo(logo_path: str) -> str:
    """
    Analyze brand logo with Gemini Vision and return a visual style descriptor
    for use in image/video generation prompts.

    Returns empty string if logo is SVG, missing, or analysis fails.
    Result is cached in-memory for the server session lifetime.
    """
    if not logo_path:
        return ""

    # Normalize path separators
    logo_path = logo_path.replace("\\", "/")

    # Cache hit
    if logo_path in _cache:
        return _cache[logo_path]

    # Check file exists and is a supported type
    ext = Path(logo_path).suffix.lower()
    if ext not in _SUPPORTED_EXTS:
        # SVG and others — skip silently
        _cache[logo_path] = ""
        return ""

    if not os.path.isfile(logo_path):
        _cache[logo_path] = ""
        return ""

    try:
        import google.generativeai as genai

        with open(logo_path, "rb") as f:
            logo_bytes = f.read()

        mime = _MIME_MAP[ext]

        # Use Gemini Flash (multimodal) — fast and cheap for vision tasks
        model = genai.GenerativeModel("gemini-2.5-flash")
        response = model.generate_content([
            _ANALYSIS_PROMPT,
            {"mime_type": mime, "data": logo_bytes},
        ])
        description = response.text.strip()
        _cache[logo_path] = description
        return description

    except Exception as exc:
        print(f"[brand_visual] logo analysis failed for {logo_path}: {exc}")
        _cache[logo_path] = ""
        return ""


def get_brand_visual_suffix(brand: dict | None) -> str:
    """
    Return a ready-to-append prompt suffix for image/video generation.
    Combines logo visual style + brand color palette into one string.
    """
    if not brand:
        return ""

    import json

    parts = []

    # 1. Logo visual analysis (richest signal)
    logo_path = brand.get("logo_path", "")
    if logo_path:
        desc = analyze_logo(logo_path)
        if desc:
            parts.append(f"Brand visual identity: {desc}")

    # 2. Color palette fallback / reinforcement
    colors_raw = brand.get("brand_colors") or "[]"
    if isinstance(colors_raw, str):
        try:
            colors = json.loads(colors_raw)
        except Exception:
            colors = []
    else:
        colors = colors_raw

    if colors:
        color_str = ", ".join(colors[:3])
        if not parts:
            # No logo analysis — use colors as primary signal
            parts.append(f"Brand color palette: {color_str} — use these exact tones throughout")
        else:
            # Reinforce with hex codes
            parts.append(f"Exact brand colors: {color_str}")

    # 3. Industry context
    industry = brand.get("industry", "")
    if industry:
        parts.append(f"{industry} industry aesthetic")

    if not parts:
        return ""

    return ", ".join(parts) + ", warm professional lighting, cohesive brand-aligned composition"
