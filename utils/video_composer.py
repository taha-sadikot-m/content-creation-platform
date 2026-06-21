"""Video composer — stitches images into a cinematic video.

Pipeline per image:
  1. Resize to 130% of target (Ken Burns headroom)
  2. Apply Ken Burns effect (smooth pan + zoom via custom make_frame)
  3. Fade in / fade out at clip boundaries
Clips are concatenated → voiceover audio overlaid → exported as H.264 MP4.

Requires: moviepy>=2.0, Pillow, numpy, imageio-ffmpeg
"""
import random
import uuid
import numpy as np
from pathlib import Path
from PIL import Image

# ── Ken Burns parameters ──────────────────────────────────────────────────────
TARGET_W   = 1280
TARGET_H   = 720
SCALE      = 1.30   # 30% larger for pan/zoom headroom
FPS        = 24
FADE_DUR   = 0.45   # seconds of fade in / fade out per clip


def _smoothstep(t: float) -> float:
    """Ease-in-out interpolation (smoother than linear)."""
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _load_and_scale(img_path: str) -> np.ndarray:
    """Open image, convert to RGB, scale to SCALE×target size."""
    img = Image.open(img_path).convert("RGB")
    large_w = int(TARGET_W * SCALE)
    large_h = int(TARGET_H * SCALE)
    img = img.resize((large_w, large_h), Image.LANCZOS)
    return np.array(img)


def _random_ken_burns_positions(large_w: int, large_h: int) -> tuple:
    """Return (start_x, start_y, end_x, end_y) for a Ken Burns move."""
    max_x = large_w - TARGET_W
    max_y = large_h - TARGET_H

    cx, cy = max_x // 2, max_y // 2   # centre anchor

    moves = [
        # (start_x, start_y, end_x,   end_y)   — description
        (0,   0,   max_x, max_y),    # diagonal TL → BR (zoom feel)
        (max_x, 0,   0,   max_y),    # diagonal TR → BL
        (0,   cy,  max_x, cy),       # pan left → right
        (max_x, cy,  0,   cy),       # pan right → left
        (cx,  0,   cx,   max_y),     # pan top → bottom
        (cx,  max_y, cx,  0),        # pan bottom → top
        (cx,  cy,  0,    0),         # zoom out from centre TL
        (cx,  cy,  max_x, max_y),   # zoom out from centre BR
        (0,   0,   cx,   cy),        # zoom in to centre
    ]
    return random.choice(moves)


def ken_burns_clip(img_path: str, duration: float, direction_seed: int = None):
    """Return a moviepy VideoClip with Ken Burns effect applied to the image."""
    from moviepy import VideoClip

    if direction_seed is not None:
        random.seed(direction_seed)

    img_array = _load_and_scale(img_path)
    large_h, large_w = img_array.shape[:2]
    max_x = large_w - TARGET_W
    max_y = large_h - TARGET_H

    sx, sy, ex, ey = _random_ken_burns_positions(large_w, large_h)

    def make_frame(t: float) -> np.ndarray:
        # Smoothstep progress
        progress = _smoothstep(t / duration)

        x = int(sx + (ex - sx) * progress)
        y = int(sy + (ey - sy) * progress)
        x = max(0, min(x, max_x))
        y = max(0, min(y, max_y))

        frame = img_array[y : y + TARGET_H, x : x + TARGET_W].copy()

        # Brightness fade in / fade out
        if t < FADE_DUR:
            alpha = t / FADE_DUR
        elif t > duration - FADE_DUR:
            alpha = (duration - t) / FADE_DUR
        else:
            alpha = 1.0

        alpha = max(0.0, min(1.0, alpha))
        if alpha < 1.0:
            frame = (frame * alpha).astype(np.uint8)

        return frame

    return VideoClip(make_frame, duration=duration).with_fps(FPS)


def compose_video(
    image_paths: list[str],
    audio_path: str | None,
    output_path: str,
    captions: list[str] | None = None,
    seconds_per_scene: float | None = None,
    on_progress=None,
) -> dict:
    """Stitch images with Ken Burns into a video and overlay audio.

    Returns dict: {success, output_path, duration, error}
    """
    from moviepy import AudioFileClip, concatenate_videoclips

    if not image_paths:
        return {"success": False, "error": "No images provided"}

    try:
        # ── Determine duration per scene ──────────────────────────────────────
        audio = None
        audio_duration = None
        if audio_path and Path(audio_path).exists():
            audio = AudioFileClip(audio_path)
            audio_duration = audio.duration

        n = len(image_paths)
        if seconds_per_scene is None:
            if audio_duration:
                seconds_per_scene = audio_duration / n
                seconds_per_scene = max(seconds_per_scene, 3.0)
            else:
                seconds_per_scene = 6.0

        # ── Build clips ───────────────────────────────────────────────────────
        clips = []
        for i, img_path in enumerate(image_paths):
            if on_progress:
                on_progress(f"Composing scene {i+1}/{n}...")

            # Last clip absorbs any leftover audio time
            if i == n - 1 and audio_duration:
                dur = max(audio_duration - seconds_per_scene * (n - 1), 3.0)
            else:
                dur = seconds_per_scene

            clip = ken_burns_clip(img_path, duration=dur, direction_seed=i * 7)
            clips.append(clip)

        if on_progress:
            on_progress("Rendering final video...")

        # ── Concatenate ───────────────────────────────────────────────────────
        final = concatenate_videoclips(clips, method="chain")

        # ── Attach audio ──────────────────────────────────────────────────────
        if audio:
            # Trim audio to video length (or pad video to audio length)
            vid_dur = final.duration
            if audio_duration > vid_dur:
                audio = audio.subclipped(0, vid_dur)
            elif audio_duration < vid_dur:
                final = final.subclipped(0, audio_duration)
            final = final.with_audio(audio)

        # ── Write ─────────────────────────────────────────────────────────────
        final.write_videofile(
            output_path,
            fps=FPS,
            codec="libx264",
            audio_codec="aac",
            threads=2,
            logger=None,
            preset="fast",
        )

        result_duration = final.duration

        # Cleanup
        final.close()
        for clip in clips:
            clip.close()
        if audio:
            audio.close()

        return {"success": True, "output_path": output_path, "duration": result_duration}

    except Exception as e:
        import traceback
        return {"success": False, "error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc()}


def generate_placeholder_image(text: str, width: int = TARGET_W, height: int = TARGET_H) -> str:
    """Generate a simple gradient placeholder image when HF API fails."""
    from PIL import Image as PILImage, ImageDraw, ImageFont
    import os

    img = PILImage.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)

    # Dark gradient background
    for y in range(height):
        r = int(20 + 40 * y / height)
        g = int(20 + 30 * y / height)
        b = int(40 + 60 * y / height)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Centre text
    try:
        draw.text((width // 2, height // 2), text[:60], fill=(200, 200, 220), anchor="mm")
    except Exception:
        pass

    path = str(Path(os.environ.get("TEMP", "/tmp")) / f"placeholder_{uuid.uuid4().hex[:6]}.jpg")
    img.save(path, "JPEG", quality=85)
    return path
