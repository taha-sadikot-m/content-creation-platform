"""Google Imagen 3 — image generation client."""
import base64
import uuid
import os
from pathlib import Path
import google.generativeai as genai
from config import config

genai.configure(api_key=config.GEMINI_API_KEY)


STYLE_PRESETS = {
    "photorealistic": "photorealistic, professional photography, high resolution, crisp detail, editorial quality",
    "corporate": "clean corporate design, professional, minimal, business aesthetic, polished",
    "illustration": "digital illustration, modern flat design, professional, clean lines, vibrant",
    "abstract": "abstract digital art, modern, dynamic, conceptual, professional",
    "infographic": "clean infographic style, data visualization, modern design, professional, minimal",
    "social_graphic": "social media graphic, bold typography, high contrast, modern design",
}

PLATFORM_SIZES = {
    "linkedin_banner": (1200, 628),
    "linkedin_square": (1080, 1080),
    "instagram_square": (1080, 1080),
    "instagram_portrait": (1080, 1350),
    "twitter_header": (1500, 500),
    "blog_hero": (1600, 900),
    "ad_banner": (1200, 628),
    "story": (1080, 1920),
}


def build_image_prompt(description: str, brand: dict = None, style: str = "corporate",
                       platform: str = "linkedin_banner", text_overlay: str = None) -> str:
    style_desc = STYLE_PRESETS.get(style, STYLE_PRESETS["corporate"])
    brand_note = ""
    if brand:
        colors = []
        try:
            import json
            colors = json.loads(brand.get("brand_colors") or "[]")
        except:
            pass
        color_note = f"Color palette: {', '.join(colors[:3])}" if colors else ""
        brand_note = f"Brand: {brand.get('name', '')}. {color_note}"

    text_note = f'Include text overlay: "{text_overlay}"' if text_overlay else "No text overlay — pure visual"

    prompt = f"""
{description}

Style: {style_desc}
{brand_note}
{text_note}
Platform: Optimized for {platform.replace('_', ' ')}

Quality requirements:
- Professional grade, suitable for Fortune 500 marketing materials
- Clean composition with clear visual hierarchy
- No watermarks, no people unless specified
- Avoid clichés (no handshakes, no generic office stock)
- The image should communicate the concept visually without needing text
"""
    return prompt.strip()


def generate_image(description: str, brand: dict = None, style: str = "corporate",
                   platform: str = "linkedin_banner", text_overlay: str = None,
                   filename_prefix: str = "img") -> dict:
    """Generate an image using Imagen 3 and save to disk."""
    try:
        from google import genai as google_genai
        from google.genai import types as genai_types

        client = google_genai.Client(api_key=config.GEMINI_API_KEY)
        prompt = build_image_prompt(description, brand, style, platform, text_overlay)

        response = client.models.generate_images(
            model=config.IMAGEN_MODEL,
            prompt=prompt,
            config=genai_types.GenerateImagesConfig(
                number_of_images=1,
                aspect_ratio="16:9" if platform in ["linkedin_banner", "blog_hero", "ad_banner"] else "1:1",
                safety_filter_level="BLOCK_ONLY_HIGH",
                person_generation="DONT_ALLOW",
            )
        )

        if response.generated_images:
            img_data = response.generated_images[0].image.image_bytes
            filename = f"{filename_prefix}_{uuid.uuid4().hex[:8]}.png"
            filepath = config.IMAGE_DIR / filename
            with open(filepath, "wb") as f:
                f.write(img_data)
            return {
                "success": True,
                "filename": filename,
                "filepath": str(filepath),
                "web_path": f"/static/uploads/images/{filename}",
                "style": style,
                "platform": platform,
            }
        else:
            return {"success": False, "error": "No images generated"}

    except Exception as e:
        return {"success": False, "error": str(e)}


def generate_image_variants(description: str, brand: dict = None,
                             style: str = "corporate", platform: str = "linkedin_banner",
                             count: int = 3) -> list[dict]:
    """Generate multiple variants of an image."""
    results = []
    prompts = [
        description,
        f"{description} - alternative composition with different focal point",
        f"{description} - minimalist interpretation",
        f"{description} - bold and dynamic version",
    ]
    for i in range(min(count, len(prompts))):
        result = generate_image(prompts[i], brand=brand, style=style,
                                 platform=platform, filename_prefix=f"variant_{i+1}")
        results.append(result)
    return results


def generate_ad_creative(headline: str, body: str, brand: dict = None,
                          platform: str = "linkedin_banner") -> dict:
    """Generate a complete ad creative with visual description."""
    description = f"""
Professional {platform.replace('_', ' ')} advertisement.
Concept: {headline}
Visual theme: Abstract, symbolic representation of the idea without literal text
The image should convey: trust, professionalism, and {headline.lower()}
Use brand colors in the composition
Clean, minimal design with strong visual impact
"""
    return generate_image(description, brand=brand, style="corporate",
                          platform=platform, filename_prefix="ad")
