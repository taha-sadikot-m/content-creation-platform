"""Extract brand colors from logo images."""
import io
import uuid
import requests
from pathlib import Path
from PIL import Image
from colorthief import ColorThief
from config import config


def extract_colors_from_file(filepath: str, color_count: int = 5) -> list[str]:
    """Extract dominant colors from an image file."""
    try:
        ct = ColorThief(filepath)
        palette = ct.get_palette(color_count=color_count, quality=1)
        hex_colors = [rgb_to_hex(r, g, b) for r, g, b in palette]
        # Filter out near-white and near-black for more useful palette
        filtered = [c for c in hex_colors if not _is_too_light(c) and not _is_too_dark(c)]
        # If all filtered out, return originals
        return filtered[:5] if filtered else hex_colors[:5]
    except Exception as e:
        print(f"[ColorExtractor] Error: {e}")
        return ["#4F46E5", "#7C3AED", "#1F2937"]  # Default SuiteAI colors


def extract_colors_from_url(image_url: str, color_count: int = 5) -> list[str]:
    """Download image from URL and extract colors."""
    try:
        resp = requests.get(image_url, timeout=15)
        resp.raise_for_status()
        img_bytes = io.BytesIO(resp.content)
        ct = ColorThief(img_bytes)
        palette = ct.get_palette(color_count=color_count, quality=1)
        return [rgb_to_hex(r, g, b) for r, g, b in palette][:5]
    except Exception:
        return ["#4F46E5", "#7C3AED", "#1F2937"]


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{r:02X}{g:02X}{b:02X}"


def hex_to_rgb(hex_color: str) -> tuple:
    hex_color = hex_color.lstrip("#")
    return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))


def _is_too_light(hex_color: str) -> bool:
    r, g, b = hex_to_rgb(hex_color)
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    return luminance > 0.92


def _is_too_dark(hex_color: str) -> bool:
    r, g, b = hex_to_rgb(hex_color)
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    return luminance < 0.05


def generate_color_palette(primary: str) -> dict:
    """Generate a full color system from a primary brand color."""
    r, g, b = hex_to_rgb(primary)
    return {
        "primary": primary,
        "primary_light": _lighten(r, g, b, 0.4),
        "primary_dark": _darken(r, g, b, 0.3),
        "accent": _complement(r, g, b),
        "neutral_light": "#F8FAFC",
        "neutral_dark": "#1E293B",
        "text_on_primary": "#FFFFFF" if _is_too_dark(primary) or not _is_too_light(primary) else "#1E293B",
    }


def _lighten(r, g, b, amount):
    r = min(255, int(r + (255 - r) * amount))
    g = min(255, int(g + (255 - g) * amount))
    b = min(255, int(b + (255 - b) * amount))
    return rgb_to_hex(r, g, b)


def _darken(r, g, b, amount):
    r = max(0, int(r * (1 - amount)))
    g = max(0, int(g * (1 - amount)))
    b = max(0, int(b * (1 - amount)))
    return rgb_to_hex(r, g, b)


def _complement(r, g, b):
    return rgb_to_hex(255 - r, 255 - g, 255 - b)
