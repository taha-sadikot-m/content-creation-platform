"""Hugging Face Inference API — free text-to-image via FLUX.1-schnell.

Model : black-forest-labs/FLUX.1-schnell
Provider: hf-inference (Hugging Face's own serverless tier — genuinely free)
Limit : rate-limited, but no credit card / billing required
"""
import io
import uuid
import requests
from pathlib import Path
from config import config

# FLUX.1-schnell via HF's free serverless inference
HF_API_URL = "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell"

# Style modifier lookup — prepended to every prompt
STYLE_PREFIXES = {
    "cinematic":   "cinematic film photography, dramatic lighting, shallow depth of field, 4K HDR, professional color grade,",
    "corporate":   "clean professional corporate photography, bright soft lighting, modern office environment, sharp focus,",
    "documentary": "photojournalistic documentary style, authentic candid, natural lighting, editorial photography,",
    "animated":    "clean vector illustration, flat design, vibrant bold colors, modern infographic style,",
}

# Negative guidance keywords (injected as negative_prompt)
NEGATIVE_PROMPT = "text, words, letters, watermark, logo, blur, low quality, distorted, ugly, nsfw"


def generate_image(
    prompt: str,
    style: str = "cinematic",
    width: int = 1024,
    height: int = 576,
    steps: int = 4,
) -> dict:
    """Generate a single image via HF free inference API.

    Returns dict with keys: success, filepath, filename, error.
    """
    if not config.HF_TOKEN:
        return {"success": False, "error": "HF_TOKEN not configured"}

    style_prefix = STYLE_PREFIXES.get(style, STYLE_PREFIXES["cinematic"])
    full_prompt = f"{style_prefix} {prompt}. No text, no words in the image."

    try:
        headers = {
            "Authorization": f"Bearer {config.HF_TOKEN}",
            "Content-Type": "application/json",
        }
        payload = {
            "inputs": full_prompt,
            "parameters": {
                "width": width,
                "height": height,
                "num_inference_steps": steps,
                "guidance_scale": 3.5,
                "negative_prompt": NEGATIVE_PROMPT,
            },
        }

        resp = requests.post(HF_API_URL, headers=headers, json=payload, timeout=120)
        resp.raise_for_status()

        # Response is raw image bytes
        filename = f"scene_{uuid.uuid4().hex[:8]}.jpg"
        filepath = config.TEMP_DIR / filename

        # Validate it's an image (HF returns image/jpeg or image/png)
        content_type = resp.headers.get("Content-Type", "")
        if "application/json" in content_type:
            # Error returned as JSON
            err = resp.json()
            return {"success": False, "error": str(err)}

        with open(filepath, "wb") as f:
            f.write(resp.content)

        return {
            "success": True,
            "filename": filename,
            "filepath": str(filepath),
        }

    except requests.HTTPError as e:
        try:
            detail = e.response.json()
        except Exception:
            detail = e.response.text[:300]
        return {"success": False, "error": f"HF API {e.response.status_code}: {detail}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def generate_images_batch(
    prompts: list[str],
    style: str = "cinematic",
    width: int = 1024,
    height: int = 576,
    on_progress=None,
) -> list[dict]:
    """Generate multiple images sequentially (HF free tier is not parallel-safe).

    on_progress(i, total, status_msg) — optional callback for progress reporting.
    Returns list of result dicts (same as generate_image).
    """
    results = []
    for i, prompt in enumerate(prompts):
        if on_progress:
            on_progress(i, len(prompts), f"Generating image {i + 1}/{len(prompts)}...")
        result = generate_image(prompt, style=style, width=width, height=height)
        results.append(result)
        if not result["success"]:
            # Log but keep going — use a placeholder on failure
            print(f"[HF image gen] Scene {i+1} failed: {result['error']}")
    return results
