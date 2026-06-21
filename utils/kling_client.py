"""Kling AI — video generation via fal.ai."""
import os
import uuid
import requests
from pathlib import Path
from config import config


KLING_MODELS = {
    "text_to_video": "fal-ai/kling-video/v1.6/standard/text-to-video",
    "text_to_video_pro": "fal-ai/kling-video/v1.6/pro/text-to-video",
    "image_to_video": "fal-ai/kling-video/v1.6/standard/image-to-video",
}

DURATION_OPTIONS = ["5", "10"]
ASPECT_RATIOS = {
    "landscape": "16:9",
    "portrait": "9:16",
    "square": "1:1",
}


def generate_video(
    prompt: str,
    duration: str = "5",
    aspect_ratio: str = "16:9",
    negative_prompt: str = "blurry, low quality, distorted",
    model_type: str = "text_to_video",
    brand: dict = None,
) -> dict:
    """Generate a video using Kling AI via fal.ai."""
    if not config.FAL_KEY:
        return {"success": False, "error": "FAL_KEY not configured. Add your fal.ai API key to .env"}

    try:
        import fal_client

        os.environ["FAL_KEY"] = config.FAL_KEY
        model = KLING_MODELS.get(model_type, KLING_MODELS["text_to_video"])

        # Enhance prompt with brand context
        enhanced_prompt = _enhance_video_prompt(prompt, brand)

        result = fal_client.subscribe(
            model,
            arguments={
                "prompt": enhanced_prompt,
                "negative_prompt": negative_prompt,
                "duration": duration,
                "aspect_ratio": aspect_ratio,
                "cfg_scale": 0.5,
            },
            with_logs=False,
        )

        video_url = result.get("video", {}).get("url") or result.get("url")
        if not video_url:
            return {"success": False, "error": "No video URL in response", "raw": result}

        # Download the video
        filename = f"video_{uuid.uuid4().hex[:8]}.mp4"
        filepath = config.VIDEO_DIR / filename
        _download_file(video_url, filepath)

        return {
            "success": True,
            "filename": filename,
            "filepath": str(filepath),
            "web_path": f"/static/uploads/videos/{filename}",
            "video_url": video_url,
            "duration": duration,
            "aspect_ratio": aspect_ratio,
        }

    except ImportError:
        return {"success": False, "error": "fal-client not installed. Run: pip install fal-client"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def generate_video_from_image(
    image_path: str,
    prompt: str = "Smooth cinematic motion",
    duration: str = "5",
    aspect_ratio: str = "16:9",
) -> dict:
    """Animate a static image into a video."""
    if not config.FAL_KEY:
        return {"success": False, "error": "FAL_KEY not configured"}

    try:
        import fal_client

        os.environ["FAL_KEY"] = config.FAL_KEY

        # Upload image first
        with open(image_path, "rb") as f:
            image_url = fal_client.upload(f, "image/png")

        result = fal_client.subscribe(
            KLING_MODELS["image_to_video"],
            arguments={
                "image_url": image_url,
                "prompt": prompt,
                "duration": duration,
                "aspect_ratio": aspect_ratio,
            }
        )

        video_url = result.get("video", {}).get("url") or result.get("url")
        if not video_url:
            return {"success": False, "error": "No video URL in response"}

        filename = f"video_{uuid.uuid4().hex[:8]}.mp4"
        filepath = config.VIDEO_DIR / filename
        _download_file(video_url, filepath)

        return {
            "success": True,
            "filename": filename,
            "filepath": str(filepath),
            "web_path": f"/static/uploads/videos/{filename}",
            "video_url": video_url,
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def _enhance_video_prompt(prompt: str, brand: dict = None) -> str:
    """Add cinematic quality descriptors to the prompt."""
    import json
    quality_suffix = (
        "cinematic quality, smooth motion, professional production, "
        "8K resolution, dynamic camera movement, dramatic lighting, "
        "broadcast quality"
    )
    brand_note = ""
    if brand:
        colors = []
        try:
            colors = json.loads(brand.get("brand_colors") or "[]")
        except:
            pass
        if colors:
            brand_note = f"Color palette: {', '.join(colors[:2])}, "
    return f"{prompt}. {brand_note}{quality_suffix}"


def _download_file(url: str, filepath: Path):
    """Download a file from URL to local path."""
    resp = requests.get(url, timeout=120, stream=True)
    resp.raise_for_status()
    with open(filepath, "wb") as f:
        for chunk in resp.iter_content(chunk_size=8192):
            f.write(chunk)
