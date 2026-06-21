"""Replicate — AI video generation using cheap open-source models.

Primary model  : wan-video/wan-2.2-t2v-fast  (fastest, cheapest — ~$0.014/run)
Fallback model : bytedance/seedance-1-lite    (highest quality at budget tier)
"""
import time
import uuid
import requests
from pathlib import Path
from config import config

# ── Model registry ─────────────────────────────────────────────────────────────
MODELS = {
    "wan-fast": {
        "id": "wan-video/wan-2.2-t2v-fast",
        "label": "Wan 2.2 Fast",
        "description": "Fastest & cheapest — great for drafts and quick previews",
        "max_duration": 5,
        "resolutions": ["480p", "720p"],
        "default_resolution": "480p",
    },
    "seedance-lite": {
        "id": "bytedance/seedance-1-lite",
        "label": "Seedance 1 Lite",
        "description": "Best balance of quality & cost — 480p/720p, 5–10 s clips",
        "max_duration": 10,
        "resolutions": ["480p", "720p"],
        "default_resolution": "720p",
    },
    "wan-standard": {
        "id": "wan-video/wan-2.5-t2v-fast",
        "label": "Wan 2.5 Fast",
        "description": "Newer Wan generation — slightly better motion at similar price",
        "max_duration": 5,
        "resolutions": ["480p", "720p"],
        "default_resolution": "720p",
    },
}

DEFAULT_MODEL = "wan-fast"
POLL_INTERVAL = 3   # seconds between status checks
MAX_WAIT      = 300  # 5-minute timeout


def _get_headers() -> dict:
    return {
        "Authorization": f"Token {config.REPLICATE_API_TOKEN}",
        "Content-Type": "application/json",
        "Prefer": "wait",  # Replicate: wait up to 60 s synchronously
    }


def _build_input(model_key: str, prompt: str, duration: int,
                 aspect_ratio: str, resolution: str) -> dict:
    """Build the model-specific input payload."""
    model_key = model_key if model_key in MODELS else DEFAULT_MODEL

    # Map friendly aspect ratio to width/height or ratio string
    ratio_map = {
        "16:9": "16:9",
        "9:16": "9:16",
        "1:1":  "1:1",
    }
    ratio = ratio_map.get(aspect_ratio, "16:9")

    if model_key == "wan-fast":
        return {
            "prompt": prompt,
            "num_frames": 81,           # ~5 s at 16 fps
            "aspect_ratio": ratio,
            "resolution": resolution or "480p",
        }
    elif model_key == "seedance-lite":
        return {
            "prompt": prompt,
            "duration": min(int(duration), 10),
            "aspect_ratio": ratio,
            "resolution": resolution or "720p",
        }
    elif model_key == "wan-standard":
        return {
            "prompt": prompt,
            "aspect_ratio": ratio,
            "resolution": resolution or "720p",
        }
    # Generic fallback
    return {"prompt": prompt}


def generate_video(
    prompt: str,
    model_key: str = DEFAULT_MODEL,
    duration: int = 5,
    aspect_ratio: str = "16:9",
    resolution: str = None,
    brand=None,
) -> dict:
    """Generate a video clip via Replicate and save it locally.

    Returns a dict with keys: success, web_path, filename, model, duration_s, error.
    """
    if not config.REPLICATE_API_TOKEN:
        return {"success": False, "error": "REPLICATE_API_TOKEN not configured"}

    model_cfg = MODELS.get(model_key, MODELS[DEFAULT_MODEL])
    model_id  = model_cfg["id"]
    res       = resolution or model_cfg["default_resolution"]

    # Enrich prompt with brand visual identity (logo analysis + colors) and voice
    if brand:
        try:
            from utils.brand_visual import get_brand_visual_suffix
            visual_suffix = get_brand_visual_suffix(brand)
            if visual_suffix:
                prompt = f"{prompt}, {visual_suffix}"
        except Exception:
            pass
        tone = brand.get("voice_description", "")
        if tone:
            prompt = f"{prompt}. Visual tone: {tone[:100]}"

    try:
        headers = _get_headers()
        payload = {
            "input": _build_input(model_key, prompt, duration, aspect_ratio, res),
        }
        # Use the model shorthand endpoint — no version hash needed, always uses latest
        url = f"https://api.replicate.com/v1/models/{model_id}/predictions"

        resp = requests.post(url, headers=headers, json=payload, timeout=90)
        resp.raise_for_status()
        prediction = resp.json()

        prediction_id  = prediction.get("id")
        prediction_url = prediction.get("urls", {}).get("get") or \
                         f"https://api.replicate.com/v1/predictions/{prediction_id}"

        # ── Poll until complete ────────────────────────────────────────────────
        waited = 0
        while waited < MAX_WAIT:
            time.sleep(POLL_INTERVAL)
            waited += POLL_INTERVAL

            poll_resp = requests.get(prediction_url, headers=headers, timeout=30)
            poll_resp.raise_for_status()
            status_data = poll_resp.json()
            status = status_data.get("status")

            if status == "succeeded":
                output = status_data.get("output")
                # Replicate returns a URL (string) or list of URLs
                video_url = output if isinstance(output, str) else \
                            (output[0] if isinstance(output, list) and output else None)
                if not video_url:
                    return {"success": False, "error": "Model returned no output URL"}

                # Download the video
                video_resp = requests.get(video_url, timeout=120)
                video_resp.raise_for_status()

                filename = f"video_{uuid.uuid4().hex[:8]}.mp4"
                filepath = config.VIDEO_DIR / filename
                with open(filepath, "wb") as f:
                    f.write(video_resp.content)

                return {
                    "success":    True,
                    "filename":   filename,
                    "filepath":   str(filepath),
                    "web_path":   f"/static/uploads/videos/{filename}",
                    "model":      model_id,
                    "model_label": model_cfg["label"],
                    "duration_s": duration,
                    "resolution": res,
                }

            elif status in ("failed", "canceled"):
                err = status_data.get("error") or f"Prediction {status}"
                return {"success": False, "error": err}

            # Still processing — keep polling
            # status is "starting" or "processing"

        return {"success": False, "error": "Timeout waiting for video generation"}

    except requests.HTTPError as e:
        try:
            detail = e.response.json()
        except Exception:
            detail = e.response.text
        return {"success": False, "error": f"HTTP {e.response.status_code}: {detail}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def get_available_models() -> list[dict]:
    """Return model list for the frontend dropdown."""
    return [
        {"key": k, **{f: v for f, v in m.items() if f != "id"}}
        for k, m in MODELS.items()
    ]
