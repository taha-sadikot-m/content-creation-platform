"""SuiteContent — AI Content Generation Platform for C-Suite Leaders."""
import os
import json
import uuid
import threading
import traceback
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_file, redirect, url_for
from flask_cors import CORS
from werkzeug.utils import secure_filename
from config import config
from database.db import (
    init_db, get_active_brand, get_brand, upsert_brand,
    save_content, get_library, toggle_favourite, delete_content, get_library_stats
)

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH
CORS(app)

# ── Jinja2 Filters ────────────────────────────────────────────────────────────
app.jinja_env.filters['from_json'] = json.loads

# ── Pre-load heavy modules at startup so crashes surface immediately ───────────
# Importing inside route handlers causes silent ERR_CONNECTION_RESET on Windows
# when C-extension DLLs crash — much harder to debug than a clean startup error.
_gemini_client = None
_firecrawl_client = None

try:
    from utils import gemini_client as _gemini_client
    print("✅ Gemini client loaded")
except Exception as _e:
    print(f"⚠️  Gemini client failed to load: {_e}")
    print("   Install: pip install google-generativeai")

try:
    from utils import firecrawl_client as _firecrawl_client
    print("✅ Firecrawl client loaded")
except Exception as _e:
    print(f"⚠️  Firecrawl client failed to load: {_e}")

# ── Init DB ───────────────────────────────────────────────────────────────────
with app.app_context():
    init_db()

# ── Health Check ───────────────────────────────────────────────────────────────
@app.route("/api/health")
def health():
    key = config.GEMINI_API_KEY or ""
    return jsonify({
        "status": "ok",
        "gemini_key_set": bool(key),
        "gemini_key_format_ok": bool(key),  # Auth keys (new format) don't follow old AIzaSy pattern
        "gemini_key_hint": f"{key[:8]}..." if key else "NOT SET",
        "firecrawl_key": bool(config.FIRECRAWL_API_KEY),
        "gemini_client_loaded": _gemini_client is not None,
    })


# ─────────────────────────────── PAGES ────────────────────────────────────────

@app.route("/")
def dashboard():
    brand = get_active_brand()
    stats = get_library_stats(brand["id"] if brand else None)
    recent = get_library(brand["id"] if brand else None, limit=6)
    return render_template("dashboard.html", brand=brand, stats=stats, recent=recent)

@app.route("/brand-setup")
def brand_setup():
    brand = get_active_brand()
    return render_template("brand_setup.html", brand=brand)

@app.route("/text-content")
def text_content():
    brand = get_active_brand()
    return render_template("text_content.html", brand=brand)

@app.route("/image-studio")
def image_studio():
    brand = get_active_brand()
    return render_template("image_studio.html", brand=brand)

@app.route("/carousel-studio")
def carousel_studio():
    brand = get_active_brand()
    return render_template("carousel_studio.html", brand=brand)

@app.route("/document-studio")
def document_studio():
    brand = get_active_brand()
    return render_template("document_studio.html", brand=brand)

@app.route("/video-studio")
def video_studio():
    brand = get_active_brand()
    return render_template("video_studio.html", brand=brand)

@app.route("/repurpose")
def repurpose():
    brand = get_active_brand()
    return render_template("repurpose.html", brand=brand)

@app.route("/content-library")
def content_library():
    brand = get_active_brand()
    content_type = request.args.get("type", "")
    items = get_library(brand["id"] if brand else None, content_type or None, limit=50)
    stats = get_library_stats(brand["id"] if brand else None)
    return render_template("content_library.html", brand=brand, items=items, stats=stats,
                           active_type=content_type)

@app.route("/campaign-studio")
def campaign_studio():
    brand = get_active_brand()
    return render_template("campaign_studio.html", brand=brand)


# ─────────────────────────── API: BRAND ───────────────────────────────────────

@app.route("/api/brand/scrape", methods=["POST"])
def api_brand_scrape():
    try:
        data = request.get_json(force=True, silent=True) or {}
        url = (data.get("url") or "").strip()
        if not url:
            return jsonify({"success": False, "error": "URL is required"})
        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        # Validate Gemini client loaded at startup
        if _gemini_client is None:
            return jsonify({
                "success": False,
                "error": "Gemini AI is not available. Run: pip install google-generativeai  then restart the server."
            })

        # Validate Gemini key is present (Google has migrated to auth keys — no prefix check needed)
        key = config.GEMINI_API_KEY or ""
        if not key:
            return jsonify({"success": False,
                            "error": "GEMINI_API_KEY is not set. Get one at https://aistudio.google.com/apikey"})

        # Scrape the website
        result = _firecrawl_client.scrape_website(url) if _firecrawl_client else {"success": False, "content": ""}
        if not result.get("content"):
            return jsonify({"success": False,
                            "error": result.get("error", "Could not load the website. Check the URL and try again.")})

        # Extract brand intelligence with Gemini
        intelligence = _gemini_client.extract_brand_intelligence(result["content"], company_name="")
        return jsonify({"success": True, "data": intelligence, "scraped": result})

    except Exception as e:
        app.logger.error(f"Brand scrape error: {traceback.format_exc()}")
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/brand/analyze-text", methods=["POST"])
def api_brand_analyze_text():
    """Extract brand intelligence from pasted text (About page, brochure copy, etc.)"""
    try:
        data = request.get_json(force=True, silent=True) or {}
        text = (data.get("text") or "").strip()
        if not text:
            return jsonify({"success": False, "error": "No text provided"})
        if _gemini_client is None:
            return jsonify({"success": False, "error": "Gemini AI is not available"})
        intelligence = _gemini_client.extract_brand_intelligence(text, company_name="")
        return jsonify({"success": True, "data": intelligence})
    except Exception as e:
        app.logger.error(f"Brand text-analyze error: {traceback.format_exc()}")
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/brand/save", methods=["POST"])
def api_brand_save():
    try:
        form = request.form or {}
        files = request.files

        brand_data = {
            "name": form.get("name", ""),
            "website_url": form.get("website_url", ""),
            "knowledge_summary": form.get("knowledge_summary", ""),
            "tone_formal": int(form.get("tone_formal", 50)),
            "tone_bold": int(form.get("tone_bold", 50)),
            "tone_detailed": int(form.get("tone_detailed", 50)),
        }

        # Voice profile
        voice_profile = {
            "description": form.get("voice_description", ""),
            "pillars": form.get("pillars", ""),
            "vocabulary": form.get("vocabulary", "business-professional"),
        }
        brand_data["voice_profile"] = json.dumps(voice_profile)

        # ICP — store as lists for richer brand context
        def _to_list(val):
            if not val:
                return []
            # Handle both JSON arrays (from tag input) and comma-separated strings
            v = val.strip()
            if v.startswith('['):
                try:
                    result = json.loads(v)
                    return [str(x).strip() for x in result if x]
                except Exception:
                    pass
            return [s.strip() for s in v.split(',') if s.strip()]

        icp = {
            "roles":        _to_list(form.get("icp_roles", "")),
            "industries":   _to_list(form.get("icp_industries", "")),
            "pain_points":  _to_list(form.get("icp_pain_points", "")),
            "goals":        _to_list(form.get("icp_goals", "")),
        }
        brand_data["icp"] = json.dumps(icp)

        # Services — handle both JSON arrays (tag input) and comma-separated
        raw_services = form.get("services", "")
        if raw_services.strip().startswith('['):
            try:
                services = [str(s).strip() for s in json.loads(raw_services) if s]
            except Exception:
                services = [s.strip() for s in raw_services.split(',') if s.strip()]
        else:
            services = [s.strip() for s in raw_services.split(',') if s.strip()]
        brand_data["services"] = json.dumps(services)

        # Colors
        colors = [c.strip() for c in form.get("brand_colors", "#4F46E5").split(",") if c.strip()]
        brand_data["brand_colors"] = json.dumps(colors)

        # Logo upload
        if "logo" in files:
            logo_file = files["logo"]
            if logo_file.filename:
                ext = Path(secure_filename(logo_file.filename)).suffix
                logo_name = f"logo_{uuid.uuid4().hex[:8]}{ext}"
                logo_path = config.LOGO_DIR / logo_name
                logo_file.save(str(logo_path))
                brand_data["logo_path"] = str(logo_path).replace("\\", "/").replace("\\", "/")
                # Extract colors from logo
                if not form.get("brand_colors"):
                    from utils.color_extractor import extract_colors_from_file
                    extracted = extract_colors_from_file(str(logo_path))
                    brand_data["brand_colors"] = json.dumps(extracted)

        brand_id = upsert_brand(brand_data)
        return jsonify({"success": True, "brand_id": brand_id})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/brand/upload-doc", methods=["POST"])
def api_brand_upload_doc():
    """Upload and index a brand document."""
    try:
        brand = get_active_brand()
        if not brand:
            return jsonify({"success": False, "error": "No brand configured"})

        file = request.files.get("document")
        if not file:
            return jsonify({"success": False, "error": "No file provided"})

        filename = secure_filename(file.filename)
        ext = filename.rsplit(".", 1)[-1].lower()
        if ext not in config.ALLOWED_DOC_EXTENSIONS:
            return jsonify({"success": False, "error": f"File type .{ext} not supported"})

        save_name = f"{uuid.uuid4().hex[:8]}_{filename}"
        filepath = config.DOC_DIR / save_name
        file.save(str(filepath))

        # Extract text
        extracted = _extract_text_from_file(str(filepath), ext)

        import sqlite3
        conn = sqlite3.connect(config.DATABASE_PATH)
        conn.execute("""INSERT INTO brand_documents (brand_id, filename, filepath, doc_type, extracted_content)
                        VALUES (?, ?, ?, ?, ?)""",
                     (brand["id"], filename, str(filepath), ext, extracted[:5000]))
        conn.commit()
        conn.close()

        # Run AI brand intelligence extraction on the document
        ai_data = {}
        if extracted and _gemini_client:
            try:
                brand_name = brand.get("name", "") if brand else ""
                ai_data = _gemini_client.extract_brand_intelligence(extracted, company_name=brand_name)
            except Exception:
                pass

        return jsonify({
            "success": True,
            "filename": filename,
            "extracted_preview": extracted[:300],
            "ai_data": ai_data          # structured brand intelligence for form auto-fill
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


def _extract_text_from_file(filepath: str, ext: str) -> str:
    try:
        if ext == "pdf":
            from pdfminer.high_level import extract_text
            return extract_text(filepath)
        elif ext in ("docx", "doc"):
            from docx import Document
            doc = Document(filepath)
            return "\n".join(p.text for p in doc.paragraphs)
        elif ext == "txt":
            with open(filepath, "r", errors="ignore") as f:
                return f.read()
        return ""
    except Exception:
        return ""


# ─────────────────────── API: AI IDEAS ───────────────────────────────────────

@app.route("/api/ideas/generate", methods=["POST"])
def api_ideas_generate():
    """Generate on-brand content ideas for a specific studio page."""
    try:
        if _gemini_client is None:
            return jsonify({"success": False, "error": "Gemini AI not available"})
        data      = request.get_json(force=True, silent=True) or {}
        page_type = data.get("page_type", "text")
        brand     = get_active_brand()
        ideas     = _gemini_client.generate_page_ideas(brand, page_type)
        return jsonify({"success": True, "ideas": ideas, "brand_name": brand.get("name") if brand else None})
    except Exception as e:
        app.logger.error(f"Ideas error: {traceback.format_exc()}")
        return jsonify({"success": False, "error": str(e), "ideas": []})


# ─────────────────────── API: TEXT CONTENT ────────────────────────────────────

@app.route("/api/text/save", methods=["POST"])
def api_text_save():
    """Save generated text content to library."""
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    try:
        item_id = save_content(
            brand["id"] if brand else None,
            "text", data.get("format", "text"),
            data.get("title", "Content")[:80],
            json.dumps(data.get("content", "")),
        )
        return jsonify({"success": True, "id": item_id})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/text/generate", methods=["POST"])
def api_text_generate():
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    # Support both new flat payload and legacy nested options
    content_type = data.get("format") or data.get("type", "linkedin_post")
    topic = data.get("topic", "")
    options = data.get("options", {})
    # Merge top-level keys into options for convenience
    for k in ("target_role", "tone_override", "extra_context", "variants",
              "linkedin_style", "email_type"):
        if k in data:
            options[k] = data[k]

    if not topic:
        return jsonify({"success": False, "error": "Topic is required"})

    try:
        gc = _gemini_client
        result_text = ""

        num_variants = int(options.get("variants", 1))

        if content_type == "linkedin_post":
            style_map = {
                "thought_leadership": "hook_insight_cta",
                "how_to_guide": "how_to",
                "data_insight": "data_story",
                "case_study": "case_study",
                "controversy": "hot_take",
            }
            fmt = style_map.get(options.get("linkedin_style", ""), "hook_insight_cta")
            if num_variants > 1:
                variants = gc.generate_variants(
                    prompt=f"Write a LinkedIn post in '{fmt}' style about: {topic}. {options.get('extra_context','')}",
                    brand=brand, count=num_variants
                )
                item_id = save_content(brand["id"] if brand else None, "text", "linkedin_post",
                                       f"LinkedIn: {topic[:50]}", json.dumps(variants))
                return jsonify({"success": True, "variants": variants, "id": item_id})
            result_text = gc.generate_linkedin_post(
                brand=brand, topic=topic,
                format_type=fmt,
                tone_override=options.get("tone_override"),
                executive=options.get("target_role"),
            )
        elif content_type == "linkedin_variants":
            variants = gc.generate_variants(
                prompt=f"Write a high-quality LinkedIn post about: {topic}",
                brand=brand, count=int(options.get("count", 3))
            )
            item_id = save_content(brand["id"] if brand else None, "text", "linkedin_variants",
                                   f"LinkedIn Variants: {topic[:50]}", json.dumps(variants),
                                   metadata={"topic": topic})
            return jsonify({"success": True, "variants": variants, "id": item_id})

        elif content_type == "twitter_thread":
            tweets = gc.generate_twitter_thread(brand=brand, topic=topic,
                                                  tweet_count=int(options.get("tweet_count", 7)))
            item_id = save_content(brand["id"] if brand else None, "text", "twitter_thread",
                                   f"Thread: {topic[:50]}", json.dumps(tweets))
            return jsonify({"success": True, "tweets": tweets, "id": item_id})

        elif content_type == "ad_copy":
            ads = gc.generate_ad_copy(
                brand=brand, platform=options.get("platform", "linkedin"),
                product_service=topic, goal=options.get("goal", "lead generation"),
                count=int(options.get("count", 5))
            )
            item_id = save_content(brand["id"] if brand else None, "text", "ad_copy",
                                   f"Ad Copy: {topic[:50]}", json.dumps(ads))
            return jsonify({"success": True, "ads": ads, "id": item_id})

        elif content_type == "blog_post":
            research = ""
            if options.get("use_research", True):
                from utils.tavily_client import research_topic
                research = research_topic(topic)
            result = gc.generate_blog_post(
                brand=brand, keyword=topic,
                angle=options.get("angle", ""),
                research_context=research,
                word_count=int(options.get("word_count", 1200))
            )
            item_id = save_content(brand["id"] if brand else None, "text", "blog_post",
                                   result.get("seo_title", topic), json.dumps(result))
            return jsonify({"success": True, "blog": result, "id": item_id})

        elif content_type == "email_sequence":
            emails = gc.generate_email_sequence(
                brand=brand, sequence_type=options.get("sequence_type", "cold"),
                goal=topic, email_count=int(options.get("email_count", 3))
            )
            item_id = save_content(brand["id"] if brand else None, "text", "email_sequence",
                                   f"Email: {topic[:50]}", json.dumps(emails))
            return jsonify({"success": True, "emails": emails, "id": item_id})

        elif content_type == "sales_proposal":
            proposal = gc.generate_sales_proposal(
                brand=brand, client_name=options.get("client_name", "Client"),
                client_problem=topic,
                proposed_solution=options.get("solution", ""),
                timeline=options.get("timeline", "4-6 weeks")
            )
            item_id = save_content(brand["id"] if brand else None, "text", "sales_proposal",
                                   proposal.get("title", f"Proposal: {topic[:40]}"),
                                   json.dumps(proposal))
            return jsonify({"success": True, "proposal": proposal, "id": item_id})

        elif content_type == "content_ideas":
            ideas = gc.generate_content_ideas(brand=brand, goal=topic,
                                               days=int(options.get("days", 30)))
            item_id = save_content(brand["id"] if brand else None, "text", "content_ideas",
                                   f"30-Day Plan: {topic[:40]}", json.dumps(ideas))
            return jsonify({"success": True, "ideas": ideas, "id": item_id})

        else:
            # Generic generation
            result_text = gc.generate_text(
                f"Write high-quality {content_type} content about: {topic}", brand=brand
            )

        # Save single text result
        if result_text:
            item_id = save_content(
                brand["id"] if brand else None, "text", content_type,
                f"{content_type.replace('_',' ').title()}: {topic[:50]}",
                result_text, metadata=options
            )
            return jsonify({"success": True, "content": result_text, "id": item_id})

    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


# ─────────────────────── API: IMAGES ──────────────────────────────────────────

@app.route("/api/images/generate", methods=["POST"])
def api_images_generate():
    """Generate images via HF FLUX.1-schnell (free)."""
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    description = data.get("prompt") or data.get("description", "")
    style = data.get("style", "corporate")
    platform = data.get("platform", "linkedin_square")
    num_images = min(int(data.get("num_images", 1)), 4)

    if not description:
        return jsonify({"success": False, "error": "Image prompt is required"})
    if not config.HF_TOKEN:
        return jsonify({"success": False, "error": "HF_TOKEN not set — get a free token at huggingface.co/settings/tokens"})

    try:
        import shutil
        from utils.hf_image_client import generate_image as hf_gen

        # Platform → resolution mapping
        platform_size = {
            "linkedin_square":   (1024, 1024),
            "linkedin_banner":   (1024,  538),
            "instagram_square":  (1024, 1024),
            "instagram_story":   ( 576, 1024),
            "twitter_card":      (1024,  538),
            "presentation_slide":(1024,  576),
        }
        w, h = platform_size.get(platform, (1024, 1024))

        from utils.image_utils import enrich_image_prompt, overlay_logo
        enriched_desc = enrich_image_prompt(description, brand)

        images = []
        for i in range(num_images):
            result = hf_gen(enriched_desc, style=style, width=w, height=h)
            if result.get("success"):
                # Move from temp → images dir so it persists
                dest = config.IMAGE_DIR / result["filename"]
                shutil.copy2(result["filepath"], dest)
                # Overlay brand logo (best-effort, non-fatal)
                if brand and brand.get("logo_path"):
                    overlay_logo(str(dest), brand["logo_path"])
                web_path = f"/static/uploads/images/{result['filename']}"
                img_meta = {"web_path": web_path, "filename": result["filename"], "success": True}
                images.append(img_meta)
                save_content(
                    brand["id"] if brand else None, "image", platform,
                    description[:60], web_path,
                    file_path=web_path, thumbnail_path=web_path,
                    metadata={"style": style, "platform": platform},
                )

        if not images:
            return jsonify({"success": False, "error": "All image generation attempts failed — check HF_TOKEN or try again."})

        return jsonify({
            "success": True,
            "images": images,
            "image": images[0],
            "web_path": images[0]["web_path"],
        })
    except Exception as e:
        app.logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/images/generate-post", methods=["POST"])
def api_images_generate_post():
    """Generate a complete social post: AI image + caption + hashtags."""
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    topic   = data.get("topic", "").strip()
    platform = data.get("platform", "linkedin")
    style    = data.get("style", "cinematic")

    if not topic:
        return jsonify({"success": False, "error": "Post topic is required"})
    if not config.HF_TOKEN:
        return jsonify({"success": False, "error": "HF_TOKEN not set — get a free token at huggingface.co/settings/tokens"})

    try:
        import re, shutil
        generate_text = _gemini_client.generate_text

        platform_guidance = {
            "linkedin":  "LinkedIn post — professional, insightful, 150–220 words, 3–5 relevant hashtags, starts with a bold hook",
            "instagram": "Instagram caption — engaging and punchy, 80–120 words, 6–10 hashtags with emojis, conversational",
            "twitter":   "Twitter/X post — punchy, under 240 characters (leave room for hashtags), 2–3 hashtags",
            "facebook":  "Facebook post — conversational, storytelling, 100–150 words, 2–3 hashtags",
        }

        style_desc = {
            "cinematic":   "cinematic film photography, dramatic lighting, 4K HDR",
            "corporate":   "clean professional corporate photography, modern office",
            "documentary": "documentary photojournalism, authentic, natural light",
            "illustrated": "clean vector flat illustration, vibrant colors",
        }.get(style, "cinematic photography")

        brand_name = brand.get("name", "Business Leader") if brand else "Business Leader"
        brand_voice = brand.get("voice_description", "") if brand else ""

        post_prompt = f"""You are a world-class social media strategist for C-suite executives.

Create a complete social media post for: {brand_name}
Topic: {topic}
Platform guidance: {platform_guidance.get(platform, 'professional post')}
Brand voice: {brand_voice or 'authoritative, insightful, forward-thinking'}

Return ONLY valid JSON — no markdown, no explanation:
{{
  "image_prompt": "a highly detailed FLUX AI image generation prompt, {style_desc}, NO text or words in the image, describes exactly what to show visually",
  "hook": "the opening line (max 15 words, must stop the scroll)",
  "caption": "the full post body text (without hook, without hashtags)",
  "hashtags": ["Hashtag1", "Hashtag2", "Hashtag3"],
  "cta": "the call to action line"
}}"""

        raw = generate_text(post_prompt, brand=brand, temperature=0.85)
        m = re.search(r'\{[\s\S]*\}', raw)
        if not m:
            raise ValueError(f"Gemini did not return valid JSON")
        post_data = json.loads(m.group(0))

        image_prompt = post_data.get("image_prompt", topic)
        caption      = post_data.get("caption", "")
        hook         = post_data.get("hook", "")
        hashtags     = post_data.get("hashtags", [])
        cta          = post_data.get("cta", "")

        # ── Image size by platform ────────────────────────────────────────────
        platform_size = {
            "linkedin":  (1024, 538),
            "instagram": (1024, 1024),
            "twitter":   (1024, 538),
            "facebook":  (1024, 538),
        }
        w, h = platform_size.get(platform, (1024, 1024))

        from utils.hf_image_client import generate_image as hf_gen
        from utils.image_utils import enrich_image_prompt, overlay_logo
        image_prompt = enrich_image_prompt(image_prompt, brand)
        img_result = hf_gen(image_prompt, style=style, width=w, height=h)

        if not img_result["success"]:
            return jsonify({"success": False, "error": f"Image failed: {img_result['error']}"})

        # Move from temp → images dir
        dest = config.IMAGE_DIR / img_result["filename"]
        shutil.copy2(img_result["filepath"], dest)
        # Overlay brand logo (best-effort, non-fatal)
        if brand and brand.get("logo_path"):
            overlay_logo(str(dest), brand["logo_path"])
        web_path = f"/static/uploads/images/{img_result['filename']}"

        # Build full caption string
        full_caption = f"{hook}\n\n{caption}\n\n{cta}" if cta else f"{hook}\n\n{caption}"
        hashtag_str  = " ".join(f"#{h.lstrip('#')}" for h in hashtags)

        save_content(
            brand["id"] if brand else None, "image", f"post_{platform}",
            topic[:60], f"{full_caption}\n\n{hashtag_str}",
            file_path=web_path, thumbnail_path=web_path,
            metadata={"style": style, "platform": platform, "topic": topic},
        )

        return jsonify({
            "success":      True,
            "image":        {"web_path": web_path, "filename": img_result["filename"]},
            "hook":         hook,
            "caption":      caption,
            "cta":          cta,
            "hashtags":     hashtags,
            "hashtag_str":  hashtag_str,
            "full_caption": full_caption,
            "image_prompt": image_prompt,
            "platform":     platform,
        })

    except Exception as e:
        app.logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/campaign/generate", methods=["POST"])
def api_campaign_generate():
    """Generate a full sequential campaign: N posts each with a unique image + caption."""
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()

    topic     = data.get("topic", "").strip()
    platform  = data.get("platform", "linkedin")
    style     = data.get("style", "cinematic")
    tone      = data.get("tone", "professional")
    num_posts = min(int(data.get("num_posts", 7)), 30)

    if not topic:
        return jsonify({"success": False, "error": "Campaign topic is required"})
    if not config.HF_TOKEN:
        return jsonify({"success": False, "error": "HF_TOKEN not set — get a free token at huggingface.co/settings/tokens"})

    try:
        import re, shutil
        generate_text = _gemini_client.generate_text

        platform_guidance = {
            "linkedin":  "LinkedIn — professional, 150–220 words, 3–5 hashtags, bold hook opening",
            "instagram": "Instagram — punchy, 80–120 words, 6–10 hashtags with emojis",
            "twitter":   "Twitter/X — under 220 chars for text, 2–3 hashtags",
            "facebook":  "Facebook — conversational storytelling, 100–150 words, 2–3 hashtags",
        }
        tone_desc = {
            "professional":  "authoritative, insightful, forward-thinking",
            "inspirational": "motivational, uplifting, energising",
            "educational":   "clear, informative, teaches something valuable",
            "storytelling":  "narrative-led, personal anecdote style",
            "contrarian":    "challenges conventional thinking, thought-provoking",
        }.get(tone, "authoritative, insightful")

        style_desc = {
            "cinematic":   "cinematic film photography, dramatic lighting, 4K HDR",
            "corporate":   "clean professional corporate photography, modern office",
            "documentary": "documentary photojournalism, authentic, natural light",
            "illustrated": "clean vector flat illustration, vibrant colors",
        }.get(style, "cinematic photography")

        brand_name  = brand.get("name", "Business Leader") if brand else "Business Leader"
        brand_voice = brand.get("voice_description", "") if brand else ""

        plan_prompt = f"""You are a world-class social media strategist for C-suite executives.

Create a {num_posts}-post sequential content campaign for: {brand_name}
Campaign topic: {topic}
Platform: {platform_guidance.get(platform, 'professional post')}
Tone: {tone_desc}
Brand voice: {brand_voice or tone_desc}

Generate exactly {num_posts} unique, sequential posts that build on each other as a coherent campaign journey.
Each post should have a distinct angle, not repeat the same ideas.

Return ONLY a valid JSON array (no markdown, no explanation):
[
  {{
    "post_number": 1,
    "angle": "one short phrase for the unique angle of this post",
    "image_prompt": "a highly detailed FLUX AI image generation prompt, {style_desc}, NO text or words in the image",
    "hook": "the opening line (max 15 words, must stop the scroll)",
    "caption": "the full post body text (without hook, without hashtags)",
    "hashtags": ["Hashtag1", "Hashtag2", "Hashtag3"],
    "cta": "the call to action line"
  }}
]"""

        raw = generate_text(plan_prompt, brand=brand, temperature=0.9)
        m = re.search(r'\[[\s\S]*\]', raw)
        if not m:
            raise ValueError("Gemini did not return a valid JSON array")
        posts_data = json.loads(m.group(0))

        platform_size = {
            "linkedin":  (1024, 538),
            "instagram": (1024, 1024),
            "twitter":   (1024, 538),
            "facebook":  (1024, 538),
        }
        w, h = platform_size.get(platform, (1024, 538))

        from utils.hf_image_client import generate_image as hf_gen
        from utils.image_utils import enrich_image_prompt, overlay_logo

        results = []
        for post in posts_data[:num_posts]:
            try:
                raw_img_prompt = enrich_image_prompt(post.get("image_prompt", topic), brand)
                img_result = hf_gen(raw_img_prompt, style=style, width=w, height=h)
                if img_result["success"]:
                    dest = config.IMAGE_DIR / img_result["filename"]
                    shutil.copy2(img_result["filepath"], dest)
                    if brand and brand.get("logo_path"):
                        overlay_logo(str(dest), brand["logo_path"])
                    web_path = f"/static/uploads/images/{img_result['filename']}"
                else:
                    web_path = None

                hook         = post.get("hook", "")
                caption      = post.get("caption", "")
                cta          = post.get("cta", "")
                hashtags     = post.get("hashtags", [])
                hashtag_str  = " ".join(f"#{h.lstrip('#')}" for h in hashtags)
                full_caption = f"{hook}\n\n{caption}\n\n{cta}" if cta else f"{hook}\n\n{caption}"

                if brand and web_path:
                    save_content(
                        brand["id"], "image", f"campaign_{platform}",
                        f"[{topic[:40]}] Post {post.get('post_number', '')}",
                        f"{full_caption}\n\n{hashtag_str}",
                        file_path=web_path, thumbnail_path=web_path,
                        metadata={"style": style, "platform": platform, "topic": topic,
                                  "campaign": True, "post_number": post.get("post_number")},
                    )

                results.append({
                    "post_number": post.get("post_number"),
                    "angle":       post.get("angle", ""),
                    "hook":        hook,
                    "caption":     caption,
                    "cta":         cta,
                    "hashtags":    hashtags,
                    "hashtag_str": hashtag_str,
                    "full_caption": full_caption,
                    "image_prompt": post.get("image_prompt", ""),
                    "image":       {"web_path": web_path} if web_path else None,
                    "platform":    platform,
                })
            except Exception as post_err:
                results.append({
                    "post_number": post.get("post_number"),
                    "error":       str(post_err),
                })

        return jsonify({"success": True, "posts": results, "total": len(results),
                        "topic": topic, "platform": platform})

    except Exception as e:
        app.logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/images/generate-variants", methods=["POST"])
def api_images_generate_variants():
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    description = data.get("prompt") or data.get("description", "")
    try:
        from utils.imagen_client import generate_image_variants
        results = generate_image_variants(
            description=description,
            brand=brand,
            style=data.get("style", "corporate"),
            platform=data.get("platform", "linkedin_banner"),
            count=int(data.get("count", 3))
        )
        # Return images array (consistent with generate endpoint)
        images = [r for r in results if r.get("success")]
        return jsonify({"success": True, "images": images, "variants": images})
    except Exception as e:
        app.logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)})


# ─────────────────────── API: CAROUSEL ────────────────────────────────────────

@app.route("/api/carousel/generate-content", methods=["POST"])
def api_carousel_content():
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    topic = data.get("topic", "")
    slide_count = int(data.get("slide_count", 7))
    carousel_type = data.get("carousel_type", "list")

    if not topic:
        return jsonify({"success": False, "error": "Topic is required"})

    try:
        generate_carousel_content = _gemini_client.generate_carousel_content
        slides = generate_carousel_content(
            brand=brand, topic=topic, slide_count=slide_count,
            carousel_type=carousel_type,
            audience=data.get("audience", ""),
            data_points=data.get("data_points", "")
        )
        return jsonify({"success": True, "slides": slides})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/carousel/render", methods=["POST"])
def api_carousel_render():
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    slides = data.get("slides", [])
    template = data.get("template", "default")
    carousel_type = data.get("carousel_type", "list")

    if not slides:
        return jsonify({"success": False, "error": "Slides are required"})

    try:
        from utils.carousel_builder import generate_carousel
        result = generate_carousel(slides=slides, brand=brand, template=template, carousel_type=carousel_type)
        if result.get("success"):
            save_content(
                brand["id"] if brand else None, "carousel", "linkedin",
                f"Carousel: {slides[0].get('headline', '')[:50]}",
                json.dumps(slides),
                file_path=result.get("zip_web_path"),
                thumbnail_path=result.get("thumbnail"),
                metadata={"slide_count": len(slides), "template": template,
                           "pdf": result.get("pdf_web_path"), "zip": result.get("zip_web_path")}
            )
        return jsonify(result)
    except Exception as e:
        app.logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)})


# ─────────────────────── API: DOCUMENTS ───────────────────────────────────────

@app.route("/api/documents/generate", methods=["POST"])
def api_documents_generate():
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    # doc_type is the file format (docx/pptx/xlsx), sub_type is the document category
    doc_type = data.get("doc_type", "docx")   # file format
    sub_type = data.get("sub_type", "report")  # document category
    output_format = doc_type  # use doc_type as the file format
    context = {
        "title": data.get("title", ""),
        "brief": data.get("brief", ""),
        "audience": data.get("audience", ""),
        "length": data.get("length", "standard"),
        "slide_count": data.get("slide_count", 12),
        "template_type": data.get("template_type", sub_type),
        "period": data.get("period", "quarterly"),
        "requirements": data.get("requirements", ""),
        "context": data.get("context", ""),
    }

    try:
        generate_document_content = _gemini_client.generate_document_content
        content = generate_document_content(brand=brand, doc_type=sub_type, context=context)

        if output_format == "docx":
            from utils.document_builder import build_docx
            result = build_docx(content=content, brand=brand, doc_type=sub_type)
        elif output_format == "pptx":
            slides = content.get("slides", [])
            if not slides:
                # Robust conversion: sections → slides
                slides = [{"slide_type": "cover", "title": content.get("title", "Presentation"),
                           "content": content.get("executive_summary", ""), "speaker_notes": ""}]
                for sec in content.get("sections", []):
                    slide_content = sec.get("content", "")
                    # Wrap long content into bullet lines for readability
                    if len(slide_content) > 300:
                        sentences = slide_content.replace(". ", ".\n").split("\n")
                        slide_content = "\n".join(s.strip() for s in sentences if s.strip())
                    slides.append({"slide_type": "content",
                                   "title": sec.get("heading", ""),
                                   "content": slide_content,
                                   "speaker_notes": ""})
                if content.get("recommendations"):
                    slides.append({"slide_type": "cta", "title": "Key Recommendations",
                                   "content": "\n".join(f"• {r}" for r in content["recommendations"]),
                                   "speaker_notes": ""})
            from utils.document_builder import build_pptx
            result = build_pptx(slides=slides, brand=brand, title=content.get("title", "Presentation"))
        elif output_format == "xlsx":
            template_type = data.get("sub_type", data.get("template_type", "project_tracker"))
            from utils.document_builder import build_xlsx
            result = build_xlsx(template_type=template_type, data=context, brand=brand)
        else:
            return jsonify({"success": False, "error": f"Unknown format: {output_format}"})

        if result.get("success"):
            save_content(brand["id"] if brand else None, "document", f"{doc_type}_{output_format}",
                         content.get("title", f"{doc_type} {output_format}"),
                         json.dumps(content),
                         file_path=result["web_path"],
                         metadata={"format": output_format, "doc_type": doc_type})
        return jsonify({**result, "content_preview": content})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})



@app.route("/api/documents/library")
def api_documents_library():
    from datetime import datetime as _dt

    db_items = get_library(content_type="document", limit=200)
    seen = set()
    results = []

    for item in db_items:
        fp = item.get("file_path") or ""
        if not fp:
            continue
        fname = os.path.basename(fp)
        ext = os.path.splitext(fname)[1].lower().lstrip(".")
        if ext not in ("docx", "pptx", "xlsx"):
            continue
        fs = _oo_resolve_path(fname)
        if not fs:
            continue
        seen.add(fname)
        results.append({
            "id": item.get("id"),
            "filename": fname,
            "web_path": fp,
            "title": item.get("title") or fname,
            "sub_type": (item.get("sub_type") or "").replace("_", " "),
            "ext": ext,
            "size_kb": round(os.path.getsize(fs) / 1024, 1),
            "created_at": item.get("created_at") or "",
        })

    for fname in sorted(os.listdir(str(config.EXPORT_DIR)), reverse=True):
        if fname in seen:
            continue
        ext = os.path.splitext(fname)[1].lower().lstrip(".")
        if ext not in ("docx", "pptx", "xlsx"):
            continue
        fs = str(config.EXPORT_DIR / fname)
        if not os.path.isfile(fs):
            continue
        mtime = os.path.getmtime(fs)
        results.append({
            "id": None,
            "filename": fname,
            "web_path": f"/static/uploads/exports/{fname}",
            "title": fname,
            "sub_type": "",
            "ext": ext,
            "size_kb": round(os.path.getsize(fs) / 1024, 1),
            "created_at": _dt.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M"),
        })

    results.sort(key=lambda x: x["created_at"], reverse=True)
    return jsonify({"success": True, "docs": results, "total": len(results)})


# ─────────────────────── API: VIDEO ───────────────────────────────────────────

@app.route("/api/video/generate-script", methods=["POST"])
def api_video_script():
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    topic = data.get("topic", "")
    if not topic:
        return jsonify({"success": False, "error": "Topic required"})

    # Duration guess from platform
    platform = data.get("platform", "linkedin")
    dur_map = {"linkedin": 120, "instagram_reel": 45, "youtube_short": 55,
               "twitter": 35, "presentation": 90}
    duration = dur_map.get(platform, 60)

    try:
        if _gemini_client is None:
            return jsonify({"success": False, "error": "Gemini AI not available."})
        generate_video_script = _gemini_client.generate_video_script
        generate_text = _gemini_client.generate_text
        build_brand_context = _gemini_client.build_brand_context
        script_data = generate_video_script(
            brand=brand, topic=topic, duration=duration,
            format_type=data.get("video_type", "explainer")
        )
        # Normalise: always extract a plain string for the script text
        if isinstance(script_data, dict):
            script_text = script_data.get("full_script") or script_data.get("hook") or ""
        else:
            script_text = str(script_data)
            script_data = {"full_script": script_text, "hook": "", "key_points": [],
                           "b_roll_suggestions": [], "cta": "", "title_for_video": topic}

        # Generate a video prompt suggestion from the plain script text
        video_prompt = generate_text(
            f"Write a concise visual prompt (2 sentences) for AI video generation. Describe ideal scene, mood, camera angle.\n\nScript excerpt:\n{script_text[:600]}",
            brand=None
        )
        return jsonify({
            "success": True,
            "script": script_text,       # plain string — safe for .split(), TTS, clipboard
            "script_data": script_data,  # structured dict for rich display
            "word_count": len(script_text.split()),
            "video_prompt": video_prompt.strip()
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/video/generate-voiceover", methods=["POST"])
def api_video_voiceover():
    data = request.get_json(force=True, silent=True) or {}
    text = data.get("text", "")
    voice = data.get("voice", "aura-orion-en")
    if not text:
        return jsonify({"success": False, "error": "Text required"})
    try:
        from utils.deepgram_client import text_to_speech
        result = text_to_speech(text=text, voice=voice)
        return jsonify(result)
    except Exception as e:
        app.logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/video/generate", methods=["POST"])
def api_video_generate():
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    prompt = data.get("prompt", "")
    duration = int(data.get("duration", 5))
    aspect_ratio = data.get("aspect_ratio", "16:9")
    model_key = data.get("model", "wan-fast")
    resolution = data.get("resolution", None)
    if not prompt:
        return jsonify({"success": False, "error": "Prompt required"})
    try:
        from utils.replicate_client import generate_video
        result = generate_video(
            prompt=prompt,
            model_key=model_key,
            duration=duration,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            brand=brand,
        )
        if result.get("success"):
            save_content(
                brand["id"] if brand else None, "video", result.get("model_label", "replicate"),
                prompt[:60], prompt,
                file_path=result["web_path"],
                thumbnail_path=None,
                metadata={"duration": duration, "aspect_ratio": aspect_ratio,
                          "model": result.get("model"), "resolution": result.get("resolution")},
            )
        return jsonify(result)
    except Exception as e:
        app.logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/video/models", methods=["GET"])
def api_video_models():
    try:
        from utils.replicate_client import get_available_models
        return jsonify({"success": True, "models": get_available_models()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/video/voices", methods=["GET"])
def api_video_voices():
    try:
        from utils.deepgram_client import get_available_voices
        return jsonify({"success": True, "voices": get_available_voices()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


# ─────────────── API: VIDEO COMPOSE (Image Slideshow Pipeline) ────────────────

# In-memory job store: job_id → {status, progress, result, error}
_compose_jobs: dict = {}


def _run_compose_job(job_id: str, script: str, audio_web_path: str | None,
                     style: str, scene_count: int, brand: dict | None) -> None:
    """Background thread: generate images -> compose video."""
    def _progress(msg: str, stage: int = None, images_done: int = None):
        _compose_jobs[job_id]["progress"] = msg
        if stage is not None:
            _compose_jobs[job_id]["stage"] = stage
        if images_done is not None:
            _compose_jobs[job_id]["images_done"] = images_done
        print(f"[compose:{job_id[:6]}] {msg}")

    try:
        _compose_jobs[job_id]["status"] = "running"
        _compose_jobs[job_id]["stage"] = 1
        _compose_jobs[job_id]["images_done"] = 0
        _compose_jobs[job_id]["images_total"] = scene_count

        # ── 1. Generate scene prompts via Gemini (script-segmented) ────────────
        _progress("Planning visual scenes from voiceover script...", stage=1)

        import re, json as _json

        STYLE_GUIDES = {
            "cinematic":   "cinematic film photography, dramatic chiaroscuro lighting, shallow depth of field f/1.8, anamorphic lens compression, Kodak film aesthetic",
            "corporate":   "clean professional commercial photography, bright diffused studio lighting, modern minimalist environment, sharp focus throughout",
            "documentary": "photojournalistic documentary, authentic candid moment, Leica reportage style, natural available light, editorial quality",
            "animated":    "clean vector illustration, flat design, vibrant bold colors, modern infographic style, Behance-featured artwork",
        }
        style_guide = STYLE_GUIDES.get(style, STYLE_GUIDES["cinematic"])

        # Split script into scene_count timed segments so each image matches voiceover
        words = script.split()
        total_words = len(words)
        wps = max(1, total_words // scene_count)
        segments = []
        for i in range(scene_count):
            start = i * wps
            end = start + wps if i < scene_count - 1 else total_words
            segments.append(" ".join(words[start:end]))

        # Build segment list for Gemini
        segments_json = _json.dumps([
            {"scene": i + 1, "narration": seg} for i, seg in enumerate(segments)
        ], ensure_ascii=False)

        scene_prompt_request = f"""You are a world-class film director and AI image prompt engineer.

A narrator will speak the following script segments, one per scene. For each segment, create the PERFECT visual scene that will be shown on screen WHILE those words are being spoken — the image must directly illustrate the narration.

STYLE: {style_guide}
TOTAL SCENES: {scene_count}

SCRIPT SEGMENTS (one per scene):
{segments_json}

PROMPT RULES:
- Structure: [shot type] of [specific subject doing something], [detailed environment], [lighting direction and quality], [color temperature], [depth of field], [mood/atmosphere]
- Shot types: Close-up, Medium shot, Wide establishing shot, Over-the-shoulder, Low-angle, Bird's-eye view
- Be specific: not "a professional" but "a confident 45-year-old executive in a navy suit"
- NEVER mention text, words, letters, signs, screens with text, or watermarks
- Each scene visually distinct — vary shot type, lighting, subject, environment
- Prompt must directly visualize what is being narrated in that segment

Return ONLY valid JSON, no markdown:
{{
  "scenes": [
    {{
      "scene": 1,
      "prompt": "Hyper-specific FLUX image generation prompt, {style_guide}",
      "caption": "6-word scene caption"
    }}
  ]
}}
Exactly {scene_count} scene objects.
"""
        raw = _gemini_client.generate_text(scene_prompt_request, brand=brand, temperature=0.65)

        # Strip markdown fences, extract JSON robustly
        raw_clean = re.sub(r'```(?:json)?\s*|\s*```', '', raw).strip()
        scene_data = None
        # Try full parse first
        try:
            m = re.search(r'\{[\s\S]*\}', raw_clean)
            if m:
                scene_data = _json.loads(m.group(0))
        except _json.JSONDecodeError:
            pass
        # Fallback: try to salvage a partial scenes array
        if not scene_data:
            arr_m = re.search(r'"scenes"\s*:\s*(\[[\s\S]*)', raw_clean)
            if arr_m:
                try:
                    # Close truncated array gracefully
                    partial = arr_m.group(1).rstrip().rstrip(',')
                    if not partial.endswith(']'):
                        partial += ']'
                    scenes = _json.loads(partial)
                    scene_data = {"scenes": scenes}
                except Exception:
                    pass
        if not scene_data:
            raise ValueError(f"Gemini did not return valid JSON: {raw[:300]}")
        scenes = scene_data.get("scenes", [])
        if not scenes:
            raise ValueError("Gemini returned empty scenes list")
        # Trim/pad to scene_count
        while len(scenes) < scene_count:
            scenes.append(scenes[-1])
        scenes = scenes[:scene_count]
        # Normalize: ensure each scene has prompt and caption keys
        for s in scenes:
            if "prompt" not in s:
                s["prompt"] = s.get("description", "cinematic scene")
            if "caption" not in s:
                s["caption"] = f"Scene {s.get('scene', '')}"

        _compose_jobs[job_id]["scenes"] = scenes
        _compose_jobs[job_id]["segments"] = segments  # store for per-scene regen

        # ── 2. Generate images via HF FLUX.1-schnell ─────────────────────────
        from utils.hf_image_client import generate_image
        from utils.video_composer import generate_placeholder_image

        image_paths = []
        for i, scene in enumerate(scenes):
            _progress(f"Generating image {i + 1} of {scene_count}...", stage=2, images_done=i)
            enriched_prompt = scene["prompt"]
            if brand:
                try:
                    from utils.image_utils import enrich_image_prompt
                    enriched_prompt = enrich_image_prompt(enriched_prompt, brand)
                except Exception:
                    pass
            result = generate_image(enriched_prompt, style=style, width=1280, height=720)
            if result["success"]:
                image_paths.append(result["filepath"])
                _compose_jobs[job_id]["images_done"] = i + 1
                # Store web-accessible copy in images dir for scene preview & regen
                try:
                    import shutil as _shutil
                    scene_name = f"scene_{job_id[:8]}_{i:02d}.jpg"
                    scene_dest = config.IMAGE_DIR / scene_name
                    _shutil.copy2(result["filepath"], scene_dest)
                    scene["image_web_path"] = f"/static/uploads/images/{scene_name}"
                    scene["image_fs_path"]  = str(scene_dest)
                    _compose_jobs[job_id]["scenes"] = scenes  # update with paths
                except Exception:
                    pass
            else:
                _progress(f"Image {i+1} failed — using placeholder", stage=2, images_done=i+1)
                placeholder = generate_placeholder_image(scene.get("caption", "Scene"))
                image_paths.append(placeholder)
                scene["image_web_path"] = ""
                scene["image_fs_path"]  = placeholder

        # Store final image_paths for rerender/replacement
        _compose_jobs[job_id]["image_paths"] = image_paths

        if not any(Path(p).exists() for p in image_paths):
            raise ValueError("All image generations failed")

        # ── 3. Resolve audio file path ────────────────────────────────────────
        audio_fs_path = None
        if audio_web_path:
            # Convert web path to filesystem path
            # e.g. /static/uploads/temp/audio_abc.mp3 → config.TEMP_DIR / audio_abc.mp3
            filename = Path(audio_web_path).name
            candidate = config.TEMP_DIR / filename
            if candidate.exists():
                audio_fs_path = str(candidate)

        # ── 4. Compose video ──────────────────────────────────────────────────
        _progress("Composing video with Ken Burns effects...", stage=3, images_done=scene_count)
        from utils.video_composer import compose_video

        out_filename = f"composed_{uuid.uuid4().hex[:8]}.mp4"
        out_path = str(config.VIDEO_DIR / out_filename)

        result = compose_video(
            image_paths=image_paths,
            audio_path=audio_fs_path,
            output_path=out_path,
            captions=[s.get("caption", "") for s in scenes],
            on_progress=_progress,
        )

        if not result["success"]:
            raise ValueError(result["error"])

        # ── 5. Save to library ────────────────────────────────────────────────
        web_path = f"/static/uploads/videos/{out_filename}"
        try:
            if brand:
                save_content(
                    brand["id"], "video", "compose",
                    script[:60], script,
                    file_path=web_path,
                    thumbnail_path=None,
                    metadata={"style": style, "scene_count": scene_count},
                )
        except Exception:
            pass

        _compose_jobs[job_id]["status"] = "completed"
        _compose_jobs[job_id]["progress"] = "Done!"
        _compose_jobs[job_id]["result"] = {
            "web_path": web_path,
            "duration": result.get("duration"),
            "scene_count": len(scenes),
            "scenes": scenes,
        }

    except Exception as e:
        tb = traceback.format_exc()
        print(f"[compose:{job_id[:6]}] ERROR: {e}\n{tb}")
        _compose_jobs[job_id]["status"] = "failed"
        _compose_jobs[job_id]["error"] = str(e)


@app.route("/api/video/compose", methods=["POST"])
def api_video_compose():
    """Start a video compose job. Returns job_id for polling."""
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()

    script = data.get("script", "").strip()
    audio_web_path = data.get("audio_path")   # e.g. /static/uploads/temp/audio_xxx.mp3
    style = data.get("style", "cinematic")
    scene_count = max(4, min(int(data.get("scene_count", 6)), 10))

    if not script:
        return jsonify({"success": False, "error": "Script is required"})
    if not config.HF_TOKEN:
        return jsonify({"success": False, "error": "HF_TOKEN not set in .env — get a free token at huggingface.co/settings/tokens"})

    job_id = uuid.uuid4().hex
    _compose_jobs[job_id] = {
        "status": "starting",
        "progress": "Starting...",
        "style": style,
        "audio_web_path": data.get("audio_path", ""),
        "result": None,
        "error": None,
        "scenes": [],
    }

    t = threading.Thread(
        target=_run_compose_job,
        args=(job_id, script, audio_web_path, style, scene_count, brand),
        daemon=True,
    )
    t.start()

    return jsonify({"success": True, "job_id": job_id})


@app.route("/api/video/compose/status/<job_id>", methods=["GET"])
def api_video_compose_status(job_id: str):
    """Poll compose job status."""
    job = _compose_jobs.get(job_id)
    if not job:
        return jsonify({"success": False, "error": "Job not found"})
    return jsonify({"success": True, **job})


@app.route("/api/video/compose/regenerate-scene", methods=["POST"])
def api_video_regenerate_scene():
    """Regenerate a single scene image without rerunning the whole pipeline."""
    data    = request.get_json(force=True, silent=True) or {}
    job_id  = data.get("job_id", "")
    scene_i = int(data.get("scene_index", 0))
    custom_prompt = data.get("prompt", "").strip()

    job = _compose_jobs.get(job_id)
    if not job:
        return jsonify({"success": False, "error": "Job not found — generate video first"})

    scenes      = job.get("scenes", [])
    image_paths = job.get("image_paths", [])
    style       = job.get("style", "cinematic")
    brand       = get_active_brand()

    if scene_i < 0 or scene_i >= len(scenes):
        return jsonify({"success": False, "error": f"Scene index {scene_i} out of range"})

    try:
        from utils.hf_image_client import generate_image

        prompt = custom_prompt or scenes[scene_i].get("prompt", "cinematic scene")
        if brand:
            from utils.image_utils import enrich_image_prompt
            prompt = enrich_image_prompt(prompt, brand)

        result = generate_image(prompt, style=style, width=1280, height=720)
        if not result["success"]:
            return jsonify({"success": False, "error": result["error"]})

        # Overwrite the stored scene image
        import shutil
        scene_name = f"scene_{job_id[:8]}_{scene_i:02d}.jpg"
        scene_dest = config.IMAGE_DIR / scene_name
        shutil.copy2(result["filepath"], scene_dest)
        web_path = f"/static/uploads/images/{scene_name}"

        # Update job state
        scenes[scene_i]["image_web_path"] = web_path
        scenes[scene_i]["image_fs_path"]  = str(scene_dest)
        if scene_i < len(image_paths):
            image_paths[scene_i] = str(scene_dest)
        else:
            image_paths.append(str(scene_dest))

        _compose_jobs[job_id]["scenes"]      = scenes
        _compose_jobs[job_id]["image_paths"] = image_paths

        return jsonify({"success": True, "web_path": web_path, "scene_index": scene_i})

    except Exception as e:
        app.logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/video/compose/upload-scene", methods=["POST"])
def api_video_upload_scene():
    """Replace a scene image with a user-uploaded file."""
    job_id  = request.form.get("job_id", "")
    scene_i = int(request.form.get("scene_index", 0))

    job = _compose_jobs.get(job_id)
    if not job:
        return jsonify({"success": False, "error": "Job not found"})

    if "image" not in request.files:
        return jsonify({"success": False, "error": "No image file provided"})

    file = request.files["image"]
    if not file.filename:
        return jsonify({"success": False, "error": "Empty filename"})

    scenes      = job.get("scenes", [])
    image_paths = job.get("image_paths", [])

    if scene_i < 0 or scene_i >= len(scenes):
        return jsonify({"success": False, "error": f"Scene index {scene_i} out of range"})

    try:
        ext        = Path(secure_filename(file.filename)).suffix.lower() or ".jpg"
        scene_name = f"scene_{job_id[:8]}_{scene_i:02d}{ext}"
        scene_dest = config.IMAGE_DIR / scene_name
        file.save(str(scene_dest))
        web_path = f"/static/uploads/images/{scene_name}"

        scenes[scene_i]["image_web_path"] = web_path
        scenes[scene_i]["image_fs_path"]  = str(scene_dest)
        if scene_i < len(image_paths):
            image_paths[scene_i] = str(scene_dest)
        else:
            image_paths.append(str(scene_dest))

        _compose_jobs[job_id]["scenes"]      = scenes
        _compose_jobs[job_id]["image_paths"] = image_paths

        return jsonify({"success": True, "web_path": web_path, "scene_index": scene_i})

    except Exception as e:
        app.logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/video/compose/rerender", methods=["POST"])
def api_video_rerender():
    """Re-compose video from existing scene images (no AI image regen)."""
    data   = request.get_json(force=True, silent=True) or {}
    job_id = data.get("job_id", "")

    job = _compose_jobs.get(job_id)
    if not job:
        return jsonify({"success": False, "error": "Job not found"})

    image_paths = job.get("image_paths", [])
    scenes      = job.get("scenes", [])
    style       = job.get("style", "cinematic")

    if not image_paths:
        return jsonify({"success": False, "error": "No scene images available"})

    # Reset job to running state
    _compose_jobs[job_id]["status"]   = "running"
    _compose_jobs[job_id]["stage"]    = 3
    _compose_jobs[job_id]["progress"] = "Re-composing video..."
    _compose_jobs[job_id]["result"]   = None

    brand = get_active_brand()

    def _do_rerender():
        try:
            audio_web_path = job.get("audio_web_path")
            audio_fs_path  = None
            if audio_web_path:
                filename = Path(audio_web_path).name
                candidate = config.TEMP_DIR / filename
                if candidate.exists():
                    audio_fs_path = str(candidate)

            _compose_jobs[job_id]["progress"] = "Composing video with Ken Burns effects..."
            from utils.video_composer import compose_video

            out_filename = f"composed_{uuid.uuid4().hex[:8]}.mp4"
            out_path     = str(config.VIDEO_DIR / out_filename)

            result = compose_video(
                image_paths=image_paths,
                audio_path=audio_fs_path,
                output_path=out_path,
                captions=[s.get("caption", "") for s in scenes],
                on_progress=lambda msg: _compose_jobs[job_id].update({"progress": msg}),
            )

            if not result["success"]:
                raise ValueError(result["error"])

            web_path = f"/static/uploads/videos/{out_filename}"
            _compose_jobs[job_id]["status"]   = "completed"
            _compose_jobs[job_id]["stage"]    = 3
            _compose_jobs[job_id]["progress"] = "Done!"
            _compose_jobs[job_id]["result"]   = {
                "web_path":    web_path,
                "duration":    result.get("duration"),
                "scene_count": len(scenes),
                "scenes":      scenes,
            }
        except Exception as e:
            _compose_jobs[job_id]["status"] = "failed"
            _compose_jobs[job_id]["error"]  = str(e)

    import threading
    threading.Thread(target=_do_rerender, daemon=True).start()
    return jsonify({"success": True, "job_id": job_id, "message": "Re-render started"})


# ─────────────────────── API: REPURPOSE ───────────────────────────────────────

@app.route("/api/images/enhance-prompt", methods=["POST"])
def api_images_enhance_prompt():
    data = request.get_json(force=True, silent=True) or {}
    prompt = data.get("prompt", "")
    style = data.get("style", "photorealistic")
    brand = get_active_brand()
    try:
        generate_text = _gemini_client.generate_text
        enhanced = generate_text(
            f"Enhance this image prompt for AI image generation. Make it detailed, cinematic, and specific. Style: {style}. Original: '{prompt}'. Reply with ONLY the enhanced prompt, no explanation.",
            brand=brand
        )
        return jsonify({"success": True, "enhanced_prompt": enhanced.strip()})
    except Exception as e:
        app.logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/video/auto-prompt", methods=["POST"])
def api_video_auto_prompt():
    data = request.get_json(force=True, silent=True) or {}
    raw_script = data.get("script", "")
    # Safely extract text whether sent as string or dict
    if isinstance(raw_script, dict):
        script = raw_script.get("full_script") or raw_script.get("hook") or str(raw_script)
    else:
        script = str(raw_script)
    style = data.get("style", "cinematic")
    brand = get_active_brand()
    try:
        generate_text = _gemini_client.generate_text
        prompt = generate_text(
            f"Based on this video script, write a concise visual prompt for AI video generation. Describe the scene, setting, mood, and camera style. Style: {style}.\n\nScript:\n{script[:1000]}\n\nReply with ONLY the visual prompt.",
            brand=brand
        )
        return jsonify({"success": True, "prompt": prompt.strip()})
    except Exception as e:
        app.logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/videos/library")
def api_videos_library():
    from datetime import datetime as _dt
    seen = set()
    results = []

    # DB items first (have metadata like script snippet as title)
    try:
        db_items = get_library(content_type="video", limit=200)
        for item in db_items:
            fp = item.get("file_path") or ""
            fname = os.path.basename(fp)
            if not fname.lower().endswith(".mp4"):
                continue
            fs = str(config.VIDEO_DIR / fname)
            if not os.path.isfile(fs):
                continue
            seen.add(fname)
            results.append({
                "filename": fname,
                "web_path": f"/static/uploads/videos/{fname}",
                "title": (item.get("title") or fname)[:80],
                "size_mb": round(os.path.getsize(fs) / (1024 * 1024), 1),
                "created_at": item.get("created_at") or "",
            })
    except Exception:
        pass

    # Filesystem scan for any videos not in DB
    try:
        for fname in sorted(os.listdir(str(config.VIDEO_DIR)), reverse=True):
            if fname in seen:
                continue
            if not fname.lower().endswith(".mp4"):
                continue
            fs = str(config.VIDEO_DIR / fname)
            if not os.path.isfile(fs):
                continue
            mtime = os.path.getmtime(fs)
            results.append({
                "filename": fname,
                "web_path": f"/static/uploads/videos/{fname}",
                "title": fname,
                "size_mb": round(os.path.getsize(fs) / (1024 * 1024), 1),
                "created_at": _dt.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M"),
            })
    except Exception:
        pass

    results.sort(key=lambda x: x["created_at"], reverse=True)
    return jsonify({"success": True, "videos": results, "total": len(results)})


@app.route("/api/repurpose/save", methods=["POST"])
def api_repurpose_save():
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    outputs = data.get("outputs", {})
    try:
        for fmt, content in outputs.items():
            save_content(brand["id"] if brand else None, "text", f"repurposed_{fmt}",
                         f"Repurposed: {fmt}", str(content))
        return jsonify({"success": True, "count": len(outputs)})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/repurpose/content", methods=["POST"])
def api_repurpose():
    data = request.get_json(force=True, silent=True) or {}
    brand = get_active_brand()
    source = data.get("content") or data.get("source_content", "")
    formats = data.get("formats", [])
    if not source:
        return jsonify({"success": False, "error": "Source content required"})

    try:
        generate_text = _gemini_client.generate_text
        build_brand_context = _gemini_client.build_brand_context
        brand_ctx = build_brand_context(brand) if brand else ""
        outputs = {}
        for fmt in (formats or ["linkedin_post", "twitter_thread", "key_takeaways"]):
            fmt_prompt = {
                "linkedin_post": "a high-impact LinkedIn post (200-300 words) with hook, insight, and CTA",
                "twitter_thread": "a Twitter thread of 7-10 tweets (start each with 1/, 2/, etc.)",
                "email": "an email newsletter section (subject line + body, 150-250 words)",
                "blog_summary": "a concise blog article summary (intro paragraph, 3 key points, conclusion)",
                "ad_copy": "3 ad copy variants (headline + body + CTA each)",
                "carousel_script": "a 7-slide carousel outline (Slide 1: [headline] / [bullet points])",
                "podcast_outline": "a podcast episode outline (intro, 4-5 segment titles with brief descriptions, outro)",
                "sales_email": "a cold sales email (subject + body, 150 words max, problem-solution-CTA)",
                "key_takeaways": "5-7 key takeaways as bullet points",
                "quotes": "5 quotable snippets (1-2 sentences each, suitable for social media)"
            }.get(fmt, f"content in {fmt} format")
            result = generate_text(
                f"{brand_ctx}\n\nRepurpose the following content as {fmt_prompt}:\n\n{source[:3000]}",
                brand=None
            )
            outputs[fmt] = result

        if outputs:
            save_content(brand["id"] if brand else None, "text", "repurposed",
                         f"Repurposed Content", json.dumps(outputs))
        return jsonify({"success": True, "outputs": outputs})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/repurpose/trending", methods=["GET"])
def api_trending():
    brand = get_active_brand()
    industry = request.args.get("industry", "business")
    role = request.args.get("role", "CMO")
    try:
        from utils.tavily_client import get_trending_topics
        topics = get_trending_topics(industry=industry, role=role)
        return jsonify({"success": True, "topics": topics})
    except Exception as e:
        return jsonify({"success": False, "error": str(e), "topics": []})


# ─────────────────────── API: LIBRARY ─────────────────────────────────────────

@app.route("/api/library", methods=["GET"])
def api_library():
    try:
        brand = get_active_brand()
        content_type = request.args.get("type", "")
        page = int(request.args.get("page", 1))
        limit = int(request.args.get("limit", 20))
        offset = (page - 1) * limit
        items = get_library(brand["id"] if brand else None, content_type or None, limit, offset)
        return jsonify({"success": True, "items": items})
    except Exception as e:
        return jsonify({"success": False, "error": str(e), "items": []})


@app.route("/api/library/<int:item_id>", methods=["GET"])
def api_get_library_item(item_id):
    try:
        from database.db import get_db
        conn = get_db()
        row = conn.execute(
            "SELECT * FROM content_items WHERE id=?", (item_id,)
        ).fetchone()
        conn.close()
        if not row:
            return jsonify({"success": False, "error": "Not found"}), 404
        item = dict(row)
        return jsonify({"success": True, "item": item})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/library/<int:item_id>/favourite", methods=["POST"])
def api_toggle_favourite(item_id):
    try:
        toggle_favourite(item_id)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.route("/api/library/<int:item_id>", methods=["DELETE"])
def api_delete_content(item_id):
    try:
        delete_content(item_id)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


# ─────────────────────── FILE SERVING ─────────────────────────────────────────

# ─────────────────── API: ONLYOFFICE ───────────────────────────────────

def _oo_resolve_path(filename):
    # Search EXPORT_DIR first (generated docs), then DOC_DIR (uploaded brand docs)
    safe = os.path.basename(filename)
    for d in (config.EXPORT_DIR, config.DOC_DIR):
        p = d / safe
        if p.is_file():
            return str(p)
    return None


@app.route("/api/onlyoffice/editor-config")
def api_onlyoffice_editor_config():
    import hashlib
    filename = request.args.get("filename", "")
    if not filename:
        return jsonify({"success": False, "error": "filename required"})

    docs_url   = (config.ONLYOFFICE_DOCS_URL  or "").rstrip("/")
    jwt_secret =  config.ONLYOFFICE_JWT_SECRET or ""

    # Determine public app URL (needed so OnlyOffice server can fetch the file and post callbacks).
    # Priority: ONLYOFFICE_APP_URL env > RENDER_EXTERNAL_URL (auto-set by Render) > request.host_url
    cfg_app_url = (config.ONLYOFFICE_APP_URL or "").rstrip("/")
    render_url  = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    app_url = cfg_app_url or render_url or request.host_url.rstrip("/")
    # Ensure https on Render (host_url may come in as http behind Render's proxy)
    if render_url and app_url.startswith("http://"):
        app_url = "https://" + app_url[7:]

    if not docs_url:
        return jsonify({"success": False, "error": "OnlyOffice not configured"})

    fs_path = _oo_resolve_path(filename)
    if not fs_path:
        return jsonify({"success": False, "error": f"File not found: {os.path.basename(filename)}"})

    safe = os.path.basename(fs_path)
    ext  = os.path.splitext(safe)[1].lower().lstrip(".")
    doc_type_map = {"docx": "word", "doc": "word", "pptx": "slide", "ppt": "slide", "xlsx": "cell", "xls": "cell"}
    document_type = doc_type_map.get(ext, "word")

    mtime   = str(int(os.path.getmtime(fs_path)))
    doc_key = hashlib.md5(f"{safe}_{mtime}".encode()).hexdigest()[:20]

    editor_config = {
        "document": {
            "fileType": ext,
            "key":      doc_key,
            "title":    safe,
            "url":      f"{app_url}/api/onlyoffice/file/{safe}",
        },
        "documentType": document_type,
        "editorConfig": {
            "callbackUrl": f"{app_url}/api/onlyoffice/callback/{safe}",
            "mode": "edit",
            "user": {"id": "sc-user", "name": "User"},
            "customization": {
                "autosave": True, "forcesave": False,
                "compactHeader": True, "toolbarNoTabs": False,
                "hideRightMenu": False, "hideRulers": False,
            },
        },
    }

    if jwt_secret:
        try:
            import jwt as _jwt
            token = _jwt.encode(editor_config, jwt_secret, algorithm="HS256")
            # PyJWT < 2.0 returns bytes; >= 2.0 returns str. Normalise to str.
            if isinstance(token, bytes):
                token = token.decode("utf-8")
            editor_config["token"] = token
            app.logger.info(f"[onlyoffice] JWT token added for {safe}")
        except ImportError:
            app.logger.error("[onlyoffice] PyJWT not installed — add PyJWT>=2.4.0 to requirements.txt")
        except Exception as jwt_exc:
            app.logger.warning(f"[onlyoffice] JWT signing failed: {jwt_exc}")

    return jsonify({
        "success": True, "config": editor_config,
        "api_script": f"{docs_url}/web-apps/apps/api/documents/api.js",
        "filename": safe,
        "app_url": app_url,  # include for debugging
    })


@app.route("/api/onlyoffice/file/<filename>")
def api_onlyoffice_file(filename):
    fs_path = _oo_resolve_path(filename)
    if not fs_path:
        return jsonify({"error": "not found"}), 404
    return send_file(fs_path, as_attachment=False)


@app.route("/api/onlyoffice/callback/<filename>", methods=["POST"])
def api_onlyoffice_callback(filename):
    import urllib.request as _urllib
    fs_path = _oo_resolve_path(filename)
    if not fs_path:
        return jsonify({"error": 0})

    data   = request.get_json(force=True, silent=True) or {}
    status = data.get("status", 0)

    if status in (2, 6):
        download_url = data.get("url", "")
        if download_url:
            try:
                with _urllib.urlopen(download_url, timeout=30) as resp:
                    updated_bytes = resp.read()
                with open(fs_path, "wb") as fout:
                    fout.write(updated_bytes)
                app.logger.info(f"[onlyoffice] saved {os.path.basename(fs_path)} ({len(updated_bytes):,} bytes)")
            except Exception as save_exc:
                app.logger.error(f"[onlyoffice] callback error for {filename}: {save_exc}")
                return jsonify({"error": 1}), 200

    return jsonify({"error": 0})



@app.route("/download/<path:filepath>")
def download_file(filepath):
    full_path = config.UPLOAD_DIR.parent / filepath
    if full_path.exists():
        return send_file(str(full_path), as_attachment=True)
    return jsonify({"error": "File not found"}), 404


# ─────────────────────── ERROR HANDLERS ────────────────────────────────────────

@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "Endpoint not found"}), 404
    return render_template("dashboard.html", brand=get_active_brand(), stats={}, recent=[]), 404

@app.errorhandler(500)
def server_error(e):
    app.logger.error(f"500 error: {traceback.format_exc()}")
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": str(e)}), 500
    return jsonify({"success": False, "error": "Internal server error"}), 500

@app.errorhandler(Exception)
def handle_exception(e):
    app.logger.error(f"Unhandled exception: {traceback.format_exc()}")
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": str(e)}), 500
    return jsonify({"success": False, "error": "Internal server error"}), 500


if __name__ == "__main__":
    app.run(debug=config.DEBUG, host="0.0.0.0", port=5000)
