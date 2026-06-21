"""Gemini 2.5 Flash — text generation client."""
import json
import re
import google.generativeai as genai
from config import config

genai.configure(api_key=config.GEMINI_API_KEY)

_model = None

def _get_model():
    global _model
    if _model is None:
        _model = genai.GenerativeModel(
            model_name=config.GEMINI_MODEL,
            generation_config=genai.types.GenerationConfig(
                temperature=0.85,
                top_p=0.95,
                max_output_tokens=8192,
            )
        )
    return _model


def build_brand_context(brand: dict) -> str:
    """Build a comprehensive brand intelligence context — injected into every prompt."""
    if not brand:
        return ""
    voice    = json.loads(brand.get("voice_profile") or "{}")
    colors   = json.loads(brand.get("brand_colors") or "[]")
    services = json.loads(brand.get("services") or "[]")
    icp      = json.loads(brand.get("icp") or "{}")

    # Pull brand document excerpts for even richer context
    docs_section = ""
    brand_id = brand.get("id")
    if brand_id:
        try:
            from database.db import get_db
            conn = get_db()
            docs = conn.execute(
                "SELECT extracted_content, filename FROM brand_documents WHERE brand_id=? LIMIT 4",
                (brand_id,)
            ).fetchall()
            conn.close()
            parts = [f"[{d['filename']}]: {(d['extracted_content'] or '')[:600]}"
                     for d in docs if d["extracted_content"]]
            if parts:
                docs_section = "\nCOMPANY DOCUMENT EXTRACTS:\n" + "\n---\n".join(parts)
        except Exception:
            pass

    # Format ICP cleanly
    icp_lines = []
    if icp.get("roles"):       icp_lines.append(f"Roles: {', '.join(icp['roles'])}")
    if icp.get("industries"):  icp_lines.append(f"Industries: {', '.join(icp['industries'])}")
    if icp.get("company_sizes"):icp_lines.append(f"Company sizes: {', '.join(icp['company_sizes'])}")
    if icp.get("pain_points"): icp_lines.append(f"Pain points: {'; '.join(icp['pain_points'][:4])}")
    if icp.get("goals"):       icp_lines.append(f"Goals: {'; '.join(icp['goals'][:3])}")
    icp_str = "\n".join(icp_lines) or "Senior business professionals"

    pillars = voice.get("pillars", "")
    if isinstance(pillars, list):
        pillars = " | ".join(pillars)

    key_messages = voice.get("key_messages", [])
    msgs_str = ("\n".join(f"• {m}" for m in key_messages[:5])
                if isinstance(key_messages, list) and key_messages else "Not defined")

    proof_points = voice.get("proof_points", [])
    proof_str = ("\n".join(f"• {p}" for p in proof_points[:5])
                 if isinstance(proof_points, list) and proof_points else "")

    # Build logo/visual identity line
    logo_path = brand.get("logo_path", "")
    logo_line = f"Logo on file: {logo_path.split('/')[-1]}" if logo_path else "No logo uploaded"
    color_palette_desc = ""
    if colors:
        color_palette_desc = (
            f"\nPrimary color: {colors[0]}"
            + (f" | Secondary: {colors[1]}" if len(colors) > 1 else "")
            + (f" | Accent: {colors[2]}" if len(colors) > 2 else "")
            + (f"\nLight tint: {colors[3]}" if len(colors) > 3 else "")
            + "\nWhen referencing visual design, use these exact hex colors."
        )

    ctx = f"""
╔══════════════════════════════════════════════════════╗
║            BRAND INTELLIGENCE CONTEXT                ║
╚══════════════════════════════════════════════════════╝

COMPANY: {brand.get('name', 'Unknown')}
WEBSITE: {brand.get('website_url', '')}
VISUAL IDENTITY: {logo_line}
BRAND COLORS: {', '.join(colors) if colors else 'Not set'}{color_palette_desc}

━━━ WHAT THIS COMPANY DOES ━━━
{brand.get('knowledge_summary', 'No summary available.')[:3000]}

━━━ SERVICES & OFFERINGS ━━━
{chr(10).join(f'• {s}' for s in services) if services else 'Not specified'}

━━━ BRAND VOICE & TONE ━━━
Voice description: {voice.get('description', 'Professional and authoritative')}
Formality: {brand.get('tone_formal', 50)}/100 | Boldness: {brand.get('tone_bold', 50)}/100 | Detail: {brand.get('tone_detailed', 50)}/100
Vocabulary style: {voice.get('vocabulary', 'Business-professional')}
Words/phrases to avoid: {', '.join(voice.get('avoid', [])) if isinstance(voice.get('avoid'), list) and voice.get('avoid') else 'Generic corporate buzzwords'}
Personality traits: {', '.join(voice.get('personality_traits', [])) if isinstance(voice.get('personality_traits'), list) else 'Authoritative, practical, results-driven'}

━━━ MESSAGING PILLARS ━━━
{pillars or 'Not defined'}

━━━ KEY MESSAGES ━━━
{msgs_str}

━━━ PROOF POINTS & ACHIEVEMENTS ━━━
{proof_str or 'Reference company expertise and client outcomes'}

━━━ TARGET AUDIENCE (ICP) ━━━
{icp_str}
{docs_section}

══════════════════════════════════════════════════════
MANDATORY CONTENT RULES:
1. Write as a senior human expert AT {brand.get('name', 'this company')} — first-person or brand-voice, never AI
2. Reference {brand.get('name', 'the company')}'s actual services and offerings naturally (not generically)
3. Speak directly to the ICP's pain points and goals listed above
4. Honor the tone settings: bold={brand.get('tone_bold', 50)}/100 means {"confident, assertive" if (brand.get("tone_bold") or 50) > 60 else "measured, considered"}; formal={brand.get('tone_formal', 50)}/100
5. Use specific numbers, real examples, named tools/methodologies whenever possible
6. Every sentence must earn its place — zero filler, zero padding
7. The messaging pillars must be the strategic backbone of all content
8. Visual content must use the brand color palette above — never default to generic blues or greys
══════════════════════════════════════════════════════
"""
    return ctx.strip()


def generate_page_ideas(brand: dict, page_type: str, count: int = 6) -> list:
    """Generate on-brand content ideas for any studio page — personalized to the company."""
    if not brand:
        return []

    services_raw = json.loads(brand.get("services") or "[]")
    services     = ", ".join(services_raw[:4]) if services_raw else "core services"
    icp          = json.loads(brand.get("icp") or "{}")
    roles        = icp.get("roles", ["senior executives"])
    audience_str = ", ".join(roles[:3]) if isinstance(roles, list) else "senior executives"
    brand_name   = brand.get("name", "the company")
    summary      = brand.get("knowledge_summary", "")[:600]
    voice        = json.loads(brand.get("voice_profile") or "{}")
    pillars_raw  = voice.get("pillars", "")
    pillars      = (", ".join(pillars_raw) if isinstance(pillars_raw, list) else pillars_raw) or ""

    TYPE_PROMPTS = {
        "text": f"""You are a senior content strategist for {brand_name}.
Generate {count} high-impact content ideas for their text content studio.
Company: {brand_name} | Services: {services} | Audience: {audience_str}
Company context: {summary}
Messaging pillars: {pillars}

Return a JSON array of {count} objects, each with:
- title: catchy 5-8 word idea name (e.g. "Why CFOs Are Failing at AI")
- description: 12-word description of who reads it and why they'd share it
- emoji: one relevant emoji
- values: object with these keys:
    format: one of [linkedin_post, twitter_thread, blog_post, ad_copy, email_sequence, content_ideas, cold_outreach, sales_proposal]
    topic: 2-3 sentence detailed brief of exactly what to write — mention {brand_name}'s specific services and the ICP's specific pain
    audience: specific audience for this piece
    format_type: one of [hook_insight_cta, data_led, storytelling, listicle, contrarian, announcement]

IMPORTANT: Ideas must be SPECIFIC to {brand_name}'s business, not generic. Mix formats evenly.""",

        "image": f"""You are a creative director for {brand_name}.
Generate {count} visual content ideas for their image studio.
Company: {brand_name} | Services: {services} | Audience: {audience_str}
Context: {summary}

Return a JSON array of {count} objects, each with:
- title: 4-6 word image concept name
- description: 12-word description of use case and impact
- emoji: one relevant emoji
- values: object with these keys:
    prompt: a detailed 50-70 word Imagen prompt. Be cinematic: mention mood, lighting, subject, setting, color palette (reference {brand_name}'s brand colors if set), and industry context. Make it feel premium and specifically relevant to {audience_str}.
    style: one of [photorealistic, corporate, illustration, abstract, social_graphic]
    platform: one of [linkedin_square, linkedin_banner, instagram_square, presentation_slide, twitter_card]

Mix platforms. Make prompts that would produce stunning, scroll-stopping imagery.""",

        "carousel": f"""You are a viral LinkedIn content strategist for {brand_name}.
Generate {count} carousel ideas that could each get 50K+ LinkedIn impressions.
Company: {brand_name} | Services: {services} | Audience: {audience_str}
Context: {summary}

Return a JSON array of {count} objects, each with:
- title: the carousel hook title (5-8 words — numbers, "why", "how" work well)
- description: 12-word description of why this carousel will perform
- emoji: one relevant emoji
- values: object with these keys:
    topic: 2-3 sentence detailed description of exactly what to cover in the carousel, including specific angles, data points to reference, and the key takeaway
    carousel_type: one of [list, how_to, case_study, insight, storytelling, framework]
    slide_count: 7 or 10
    audience: specific audience

Mix all carousel types. Make topics that challenge assumptions or reveal insider knowledge.""",

        "document": f"""You are a senior consultant for {brand_name}.
Generate {count} high-value document ideas for their document studio.
Company: {brand_name} | Services: {services} | Audience: {audience_str}

Return a JSON array of {count} objects, each with:
- title: document name (5-7 words)
- description: 12-word description of who reads it and the business outcome
- emoji: one relevant emoji
- values: object with these keys:
    doc_type: one of [docx, pptx, xlsx]
    sub_type: for docx use [executive_brief/whitepaper/case_study/proposal/report], for pptx use [pitch_deck/qbr/strategy/training/proposal], for xlsx use [budget/roi_calculator/campaign_tracker/headcount_planner]
    title: actual document title
    brief: 2-3 sentence description of what sections to include and the key argument to make
    audience: specific reader (e.g. "CFO at a Series B SaaS company")

Mix doc types. Prioritize documents that would close deals or establish authority.""",
    }

    prompt = TYPE_PROMPTS.get(page_type, TYPE_PROMPTS["text"])
    prompt += "\n\nReturn ONLY the JSON array. No markdown fences, no explanation, no labels."

    raw = generate_text(prompt, brand=brand, temperature=0.88)
    raw = re.sub(r"```json\s*|\s*```", "", raw).strip()
    try:
        ideas = json.loads(raw)
        if isinstance(ideas, list):
            return ideas[:count]
    except Exception:
        match = re.search(r'\[[\s\S]*\]', raw)
        if match:
            try:
                return json.loads(match.group())[:count]
            except Exception:
                pass
    return []


def generate_text(prompt: str, brand: dict = None, stream: bool = False,
                  temperature: float = 0.85, max_tokens: int = None) -> str:
    """Core text generation function."""
    gen_cfg = {"temperature": temperature, "top_p": 0.95}
    if max_tokens:
        gen_cfg["max_output_tokens"] = max_tokens
    model = genai.GenerativeModel(
        model_name=config.GEMINI_MODEL,
        generation_config=genai.types.GenerationConfig(**gen_cfg),
    )
    brand_ctx = build_brand_context(brand) if brand else ""
    full_prompt = f"{brand_ctx}\n\n{prompt}" if brand_ctx else prompt

    response = model.generate_content(full_prompt)
    return response.text.strip()


def generate_variants(prompt: str, brand: dict = None, count: int = 3) -> list[str]:
    """Generate multiple distinct variants of the same content."""
    variant_prompt = f"""
{prompt}

Generate exactly {count} DISTINCT variants of the above content.
Each variant must have a meaningfully different angle, hook, or structure.
Separate each variant with exactly this delimiter: ---VARIANT---

Do NOT number the variants or add labels. Just the content separated by ---VARIANT---
"""
    raw = generate_text(variant_prompt, brand=brand, temperature=0.95)
    parts = [p.strip() for p in raw.split("---VARIANT---") if p.strip()]
    return parts[:count] if parts else [raw]


def extract_brand_intelligence(scraped_content: str, company_name: str = "") -> dict:
    """Extract structured brand intelligence from scraped website content."""
    prompt = f"""
You are a senior brand strategist. Analyze this website content and extract comprehensive brand intelligence.

Company Name Hint: {company_name or 'Extract from content'}

Website Content:
{scraped_content[:6000]}

Return a JSON object with EXACTLY this structure (no markdown, pure JSON):
{{
  "name": "company name",
  "services": ["service1", "service2", "service3"],
  "target_audience": {{
    "roles": ["CFO", "CMO"],
    "company_sizes": ["mid-market", "enterprise"],
    "industries": ["SaaS", "Manufacturing"],
    "pain_points": ["pain1", "pain2"],
    "goals": ["goal1", "goal2"]
  }},
  "voice_profile": {{
    "description": "2-3 sentence brand voice description",
    "tone_formal": 70,
    "tone_bold": 65,
    "tone_detailed": 60,
    "pillars": ["pillar1", "pillar2", "pillar3"],
    "vocabulary": "business-professional with technical depth",
    "avoid": ["buzzwords to avoid"],
    "personality_traits": ["authoritative", "practical", "results-driven"]
  }},
  "key_messages": ["core message 1", "core message 2", "core message 3"],
  "proof_points": ["stat or achievement 1", "stat or achievement 2"],
  "competitors": ["competitor1 if mentioned"],
  "summary": "3-4 sentence company summary for content generation context"
}}
"""
    raw = generate_text(prompt, temperature=0.3)
    # Clean any markdown code fences
    raw = re.sub(r"```json\s*|\s*```", "", raw).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Attempt to extract JSON from response
        match = re.search(r'\{[\s\S]+\}', raw)
        if match:
            try:
                return json.loads(match.group())
            except:
                pass
    return {"name": company_name, "summary": scraped_content[:500], "services": [], "voice_profile": {}}


def generate_linkedin_post(brand: dict, topic: str, format_type: str = "hook_insight_cta",
                           tone_override: str = None, executive: str = None) -> str:
    FORMAT_GUIDES = {
        "hook_insight_cta": "Hook (1-2 lines that stop the scroll) → Insight/Story (3-5 lines) → CTA (1 line). Use line breaks generously.",
        "storytelling": "Open with a personal/company story moment → Connect it to a universal business truth → End with a thought-provoking question.",
        "data_led": "Lead with a striking stat or number → Unpack what it means → Give 3 actionable takeaways → Close with your company's angle on solving it.",
        "listicle": "Punchy opening line → Numbered or bulleted list (5-7 items, each 1-2 lines) → Close with a strong summary statement.",
        "contrarian": "Challenge a popular belief in the first line → Build your counter-argument with evidence → Land with your differentiated perspective.",
        "announcement": "Announce something exciting → Tell the story behind it → What it means for your audience → CTA to engage.",
    }
    exec_line = f"\nWrite as {executive} personally sharing this, using first-person 'I'." if executive else ""
    tone_line = f"\nOverride tone to be: {tone_override}." if tone_override else ""

    prompt = f"""
Write a high-performing LinkedIn post about: "{topic}"
{exec_line}{tone_line}

FORMAT: {FORMAT_GUIDES.get(format_type, FORMAT_GUIDES['hook_insight_cta'])}

RULES:
- Maximum 280 words
- No hashtags unless they naturally fit (max 3 if used)
- EMOJI USAGE (strategic, not decorative): Use 1-3 emojis maximum per post. Place them at the start of key insight lines or bullet points — never in the opening hook. Choose contextually relevant ones: 📊 data/stats, 💡 insight/idea, 🎯 goal/focus, ⚡ speed/impact, 🔑 key point, 🚀 growth/launch, ✅ result/win. Never stack 2+ emojis together.
- Write in the EXACT brand voice described in the context
- The post must sound human, authentic, and from direct experience
- End with either a question, a bold statement, or a simple call-to-action
- Use short paragraphs (2-3 lines max per paragraph) for mobile readability
- The first line MUST be scroll-stopping and immediately interesting

Write only the post. No labels, no "Here's the post:", nothing extra.
"""
    return generate_text(prompt, brand=brand, temperature=0.88)


def generate_twitter_thread(brand: dict, topic: str, tweet_count: int = 7) -> list[str]:
    prompt = f"""
Write a {tweet_count}-tweet Twitter/X thread about: "{topic}"

RULES:
- Tweet 1: The hook — must be the most compelling single sentence that makes people want to read more. Start with a number or powerful claim.
- Tweets 2-{tweet_count-1}: Each tweet = one clear idea. 240 chars max. Each standalone but connects to the thread.
- Tweet {tweet_count}: CTA or powerful close — what's the takeaway action?
- Tweet 1: Start with "🧵" to signal a thread, then the hook
- Tweets 2 onwards: open each with ONE contextually relevant emoji (📊 🎯 💡 ⚡ 🔑 ✅ 🚀 🔥) that matches the tweet's idea
- Keep language tight, punchy, no filler words
- Each tweet must be able to stand alone but flows naturally in sequence

Return ONLY the tweets, separated by ---TWEET--- delimiter. No labels, no numbering.
"""
    raw = generate_text(prompt, brand=brand, temperature=0.9)
    tweets = [t.strip() for t in raw.split("---TWEET---") if t.strip()]
    if not tweets:
        tweets = [t.strip() for t in raw.split("\n\n") if t.strip()]
    return tweets[:tweet_count]


def generate_ad_copy(brand: dict, platform: str, product_service: str,
                     goal: str, count: int = 5) -> list[dict]:
    PLATFORM_SPECS = {
        "linkedin": {"headline_chars": 70, "body_chars": 600, "cta_options": ["Learn More", "Download Now", "Get Started", "Book a Demo", "Sign Up"]},
        "meta": {"headline_chars": 40, "body_chars": 125, "cta_options": ["Learn More", "Shop Now", "Sign Up", "Get Quote", "Book Now"]},
        "google": {"headline_chars": 30, "body_chars": 90, "cta_options": ["Learn More", "Sign Up", "Get Started", "Book Now"]},
    }
    spec = PLATFORM_SPECS.get(platform.lower(), PLATFORM_SPECS["linkedin"])

    prompt = f"""
Create {count} high-converting {platform} ad copy variants for:
Product/Service: {product_service}
Campaign Goal: {goal}

Platform Specs:
- Headline: max {spec['headline_chars']} characters
- Body: max {spec['body_chars']} characters
- CTA options: {', '.join(spec['cta_options'])}

Each variant must:
- Have a distinct hook and angle (don't repeat approaches)
- Speak directly to the target audience's pain point
- Have clear value proposition
- Use power words that drive action
- Be within character limits

Return as JSON array with {count} objects, each having: headline, body, cta, angle (brief description of the angle used)
Return ONLY the JSON array. No markdown, no explanation.
"""
    raw = generate_text(prompt, brand=brand, temperature=0.9)
    raw = re.sub(r"```json\s*|\s*```", "", raw).strip()
    try:
        return json.loads(raw)
    except:
        return [{"headline": "Drive Results with AI", "body": raw[:200], "cta": "Learn More", "angle": "Generated"}]


def generate_blog_post(brand: dict, keyword: str, angle: str,
                       research_context: str = "", word_count: int = 1200) -> dict:
    prompt = f"""
Write a comprehensive, SEO-optimized blog post.

Target Keyword: "{keyword}"
Angle/Thesis: {angle}
Target Word Count: ~{word_count} words

Research Context (use these facts and data points):
{research_context[:2000] if research_context else 'Use your knowledge of the topic.'}

Structure requirements:
- SEO Title (60 chars max, must include keyword)
- Meta Description (155 chars max, compelling, includes keyword)
- H1 Heading (different from title but includes keyword naturally)
- Introduction (hook + thesis, 80-100 words)
- 4-5 H2 sections with detailed, valuable content — prefix each H2 with ONE relevant emoji (e.g. ## 🎯 Your Strategy, ## 📊 The Data, ## 💡 Key Insights, ## ⚡ How to Execute, ## ✅ Next Steps)
- Each section: 150-250 words with concrete examples
- Conclusion with key takeaway + subtle CTA
- Internal linking opportunities (suggest 2-3 anchor texts)

QUALITY STANDARDS:
- Every paragraph must add new value — no fluff or padding
- Use specific numbers, examples, and insights
- Write at a senior business professional reading level
- Sound like a genuine expert, not an AI
- Make it interesting enough that someone would share it

Return as JSON:
{{
  "seo_title": "...",
  "meta_description": "...",
  "h1": "...",
  "content": "full blog post in markdown",
  "word_count": approximate_number,
  "suggested_links": ["anchor text 1", "anchor text 2"]
}}
Return ONLY the JSON. No markdown fences.
"""
    raw = generate_text(prompt, brand=brand, temperature=0.8)
    raw = re.sub(r"```json\s*|\s*```", "", raw).strip()
    try:
        return json.loads(raw)
    except:
        return {"seo_title": keyword, "meta_description": "", "h1": keyword, "content": raw, "word_count": word_count}


def generate_email_sequence(brand: dict, sequence_type: str, goal: str,
                            email_count: int = 3) -> list[dict]:
    SEQ_GUIDES = {
        "cold": "cold outreach to a prospect who doesn't know the company yet — pattern interrupt opener, pain-point hook, social proof, soft CTA",
        "nurture": "warming up a prospect who has shown interest — provide value first, establish expertise, build trust, guide toward decision",
        "reengagement": "win back someone who went cold — acknowledge the gap, lead with something new/valuable, re-establish relevance, create urgency",
        "onboarding": "guide a new customer through first steps — warm welcome, quick win, feature highlight, check-in, success milestone",
    }
    prompt = f"""
Write a {email_count}-email {sequence_type} sequence.
Campaign Goal: {goal}
Sequence Strategy: {SEQ_GUIDES.get(sequence_type, sequence_type)}

For each email provide:
- Subject line (A/B test with 2 options)
- Preview text (80 chars)
- Opening line (pattern interrupt — must make them keep reading)
- Body (conversational, value-first, max 200 words)
- CTA (clear single action)
- Timing (when to send relative to previous email)

Return as JSON array with {email_count} email objects:
[{{"email_number": 1, "subject_a": "...", "subject_b": "...", "preview_text": "...", "opening": "...", "body": "...", "cta": "...", "timing": "Day 1"}}]
Return ONLY the JSON array.
"""
    raw = generate_text(prompt, brand=brand, temperature=0.85)
    raw = re.sub(r"```json\s*|\s*```", "", raw).strip()
    try:
        return json.loads(raw)
    except:
        return [{"email_number": 1, "subject_a": "Following up", "body": raw, "timing": "Day 1"}]


def generate_sales_proposal(brand: dict, client_name: str, client_problem: str,
                             proposed_solution: str, timeline: str = "4-6 weeks") -> dict:
    prompt = f"""
Write a compelling sales proposal.

Client: {client_name}
Problem/Pain Point: {client_problem}
Proposed Solution: {proposed_solution}
Timeline: {timeline}

Structure:
1. Executive Summary (why this matters to the client, 100 words)
2. Understanding Your Challenge (show we understand their pain deeply)
3. Our Proposed Solution (specific, detailed, tailored to their problem)
4. Why Us (proof points, differentiators — pull from brand context)
5. Engagement Model (how we work, what client can expect)
6. Investment (timeline and investment range placeholder)
7. Next Steps (3 concrete steps to move forward)

Tone: Professional, confident, client-centric. Never generic.
Every sentence should prove we understand their specific situation.

Return as JSON:
{{
  "title": "Proposal title",
  "sections": [
    {{"heading": "Executive Summary", "content": "..."}},
    ...
  ]
}}
Return ONLY the JSON.
"""
    raw = generate_text(prompt, brand=brand, temperature=0.75)
    raw = re.sub(r"```json\s*|\s*```", "", raw).strip()
    try:
        return json.loads(raw)
    except:
        return {"title": f"Proposal for {client_name}", "sections": [{"heading": "Proposal", "content": raw}]}


def generate_carousel_content(brand: dict, topic: str, slide_count: int = 7,
                               carousel_type: str = "list",
                               audience: str = "", data_points: str = "") -> list[dict]:
    TYPE_GUIDES = {
        "list": f"Top-{slide_count - 2} listicle. Slide 1 = hook. Slides 2-{slide_count-1} = one ranked item each with specific evidence or example. Last = CTA.",
        "how_to": f"Step-by-step guide. Slide 1 = problem statement hook. Slides 2-{slide_count-1} = one numbered step each with the 'why'. Last = CTA with outcome promise.",
        "case_study": "Story arc. Slide 1 = bold result (hook). Slide 2 = the problem. Slides 3-N = approach, key moves, obstacles. Second-to-last = results with numbers. Last = lesson + CTA.",
        "insight": f"Data-driven insights. Slide 1 = most shocking stat as hook. Slides 2-{slide_count-1} = each opens with a stat/data point, then the so-what implication. Last = prediction + CTA.",
        "storytelling": "Narrative arc. Slide 1 = tension hook ('I almost failed because...'). Build through challenge, turning point, breakthrough, lesson. Last = takeaway + CTA.",
        "framework": f"Original framework reveal. Slide 1 = the problem this framework solves (hook). Slide 2 = framework overview with name. Slides 3-{slide_count-1} = one component each. Last = how to apply it + CTA.",
    }
    brand_ctx = build_brand_context(brand) if brand else ""
    brand_name = brand.get("name", "the company") if brand else "the company"
    audience_line = f"Target Audience: {audience}" if audience else "Target Audience: senior executives and business leaders"
    data_line = f"Data/Stats to weave in: {data_points}" if data_points else ""

    prompt = f"""You are a world-class LinkedIn content strategist who has created viral posts for Fortune 500 executives. Your carousels regularly hit 50,000+ impressions.

Create a {slide_count}-slide LinkedIn carousel for {brand_name}.
Topic: "{topic}"
Format: {TYPE_GUIDES.get(carousel_type, TYPE_GUIDES['list'])}
{audience_line}
{data_line}
{brand_ctx}

━━━ SLIDE REQUIREMENTS ━━━

SLIDE 1 — HOOK (most critical):
• Headline: 5-8 words MAX. Must trigger "I need to see the rest" response.
• Patterns that work: "X things I wish I knew about Y", "The [adjective] truth about X", "Stop doing X. Do Y instead.", "Why X fails (and what actually works)"
• Body: 1-2 sentences that deepen the hook — add a surprising stat or bold claim
• Emoji: attention-grabbing

SLIDES 2 to {slide_count - 1} — CONTENT:
• Headline: Short, punchy, benefit-driven (max 8 words)
• Body: 3-4 bullet points OR 2-3 short sentences. Include at least ONE of:
  - A specific number or percentage ("reduces costs by 40%")
  - A named tool, framework, or company example
  - A counterintuitive insight that challenges assumptions
  - A concrete before/after or cause/effect
• Each slide must deliver standalone value — worth screenshotting on its own
• Bullets use "• " prefix on each line

SLIDE {slide_count} — CTA:
• Headline: One action + one promise ("Follow [name] for weekly CFO insights")
• Body: 1 sentence core takeaway + 1 sentence action instruction
• Emoji: 🚀 or similar forward-momentum emoji

━━━ QUALITY RULES ━━━
✓ SPECIFIC beats VAGUE: "Cut reporting from 5 days to 4 hours" not "save time"
✓ Use power verbs: eliminate, triple, unlock, transform, reveal, expose
✓ NO corporate jargon, NO wishy-washy hedging ("it might be worth considering...")
✓ Build momentum — each slide makes them want the next one
✓ Headlines in present tense, active voice

Return EXACTLY this JSON (array of {slide_count} objects, no markdown, no explanation):
[
  {{"slide_number": 1, "type": "title", "headline": "compelling 6-word hook", "body": "2 sentence hook deepener with a specific insight", "emoji": "🎯"}},
  {{"slide_number": 2, "type": "content", "headline": "Point one headline", "body": "• First bullet with specific detail\\n• Second bullet with example\\n• Third bullet with insight", "emoji": "💡"}},
  {{"slide_number": {slide_count}, "type": "cta", "headline": "Follow [name] for [specific value]", "body": "Core takeaway sentence. What to do right now.", "emoji": "🚀"}}
]
"""
    raw = generate_text(prompt, brand=brand, temperature=0.88)
    # Strip markdown code fences (opening and closing)
    raw = re.sub(r"```(?:json)?", "", raw).strip().strip("`").strip()
    # Try to extract JSON array robustly
    slides = None
    # Strategy 1: direct parse
    try:
        slides = json.loads(raw)
    except Exception:
        pass
    # Strategy 2: find outermost [ ... ] block
    if slides is None:
        match = re.search(r'\[[\s\S]*\]', raw)
        if match:
            candidate = match.group(0)
            # Trim any trailing garbage after the last }
            last_brace = candidate.rfind('}')
            if last_brace != -1:
                candidate = candidate[:last_brace+1].rstrip() + ']'
            try:
                slides = json.loads(candidate)
            except Exception:
                pass
    # Strategy 3: extract individual slide objects and build array
    if slides is None:
        objs = re.findall(r'\{[^{}]*"headline"[^{}]*\}', raw, re.DOTALL)
        if objs:
            try:
                slides = [json.loads(o) for o in objs]
            except Exception:
                pass

    if slides and isinstance(slides, list) and len(slides) > 0:
        result = []
        for i, s in enumerate(slides[:slide_count]):
            result.append({
                "slide_number": i + 1,
                "type": s.get("type", "title" if i == 0 else ("cta" if i == slide_count - 1 else "content")),
                "headline": s.get("headline") or s.get("title") or f"Key Insight #{i+1}",
                "body": s.get("body") or s.get("content") or s.get("bullets") or "",
                "emoji": s.get("emoji") or (["🎯","💡","📊","🔑","⚡","🎯","🚀"][i % 7]),
                "cta": s.get("cta", ""),
            })
        return result

    # Last-resort fallback: simplified prompt with no brand context (avoids token overflow)
    simple_prompt = f"""Create a {slide_count}-slide LinkedIn carousel about "{topic}" for {brand_name}.
Audience: {audience or "business professionals"}

Return ONLY a JSON array, no other text:
[{{"slide_number":1,"type":"title","headline":"hook headline max 8 words","body":"1-2 sentence hook with a bold claim or stat","emoji":"🎯"}},
 {{"slide_number":2,"type":"content","headline":"point headline","body":"• bullet with specific detail\\n• bullet with example\\n• bullet with insight","emoji":"💡"}},
 ...repeat for slides 3 to {slide_count-1}...
 {{"slide_number":{slide_count},"type":"cta","headline":"Follow {brand_name} for [value]","body":"One takeaway. One action.","emoji":"🚀"}}]"""
    raw2 = generate_text(simple_prompt, brand=None, temperature=0.80)
    raw2 = re.sub(r"```(?:json)?", "", raw2).strip().strip("`").strip()
    match2 = re.search(r'\[[\s\S]*\]', raw2)
    if match2:
        try:
            slides2 = json.loads(match2.group(0))
            if isinstance(slides2, list) and len(slides2) > 0:
                result = []
                for i, s in enumerate(slides2[:slide_count]):
                    result.append({
                        "slide_number": i + 1,
                        "type": s.get("type", "title" if i == 0 else ("cta" if i == slide_count - 1 else "content")),
                        "headline": s.get("headline") or s.get("title") or f"Insight #{i+1}",
                        "body": s.get("body") or s.get("content") or "",
                        "emoji": s.get("emoji") or ["🎯","💡","📊","🔑","⚡","🏆","🚀"][i % 7],
                        "cta": s.get("cta", ""),
                    })
                return result
        except Exception:
            pass

    # Absolute last resort: topic-aware placeholders (not generic)
    emojis = ["🎯","💡","📊","🔑","⚡","🏆","🚀","💰","🔥","🎪"]
    return [
        {"slide_number": 1, "type": "title", "emoji": "🎯",
         "headline": f"{slide_count - 2} things about {topic[:40]}",
         "body": f"Most people get {topic[:30]} wrong. Here's what actually works.", "cta": ""},
        *[{"slide_number": i+1, "type": "content", "emoji": emojis[i % len(emojis)],
           "headline": f"Point {i} on {topic[:25]}", "body": f"Key insight #{i} about {topic}.", "cta": ""}
          for i in range(1, slide_count - 1)],
        {"slide_number": slide_count, "type": "cta", "emoji": "🚀",
         "headline": f"Follow {brand_name} for more",
         "body": "Save this and implement one idea today.", "cta": ""},
    ]


def generate_document_content(brand: dict, doc_type: str, context: dict) -> dict:
    """Generate content for DOCX/PPTX/XLSX documents."""
    brand_name = brand.get("name", "the company") if brand else "the company"
    brief     = context.get("brief", context.get("context", ""))
    title_hint = context.get("title", "").strip()
    audience  = context.get("audience", "senior executives and business leaders")
    length    = context.get("length", "standard")
    slide_n   = context.get("slide_count", 12)

    # ── DOCX prompts ─────────────────────────────────────────────────────────
    DOCX_SEC_FORMAT = '''{{"heading": "Section Title", "body": "2-3 rich paragraphs of detailed prose, 200-350 words each. Use specific examples, data points, and expert insight.", "bullets": ["key point one with detail", "key point two with detail", "key point three with detail"], "callout": "one powerful stat, quote, or highlight sentence to display in a pull-quote box"}}'''

    DOCX_PROMPTS = {
        "executive_brief": f"""You are a senior business writer creating a premium executive brief for {brand_name}.
{f'Title: "{title_hint}"' if title_hint else ''}
Content to cover: {brief or 'executive strategic overview'}
Audience: {audience}

Write with authority, precision, and insight. Each section must be substantive — no filler.

Return ONLY valid JSON:
{{"title": "Compelling Document Title", "tagline": "one powerful subtitle sentence", "executive_summary": "3 substantial paragraphs covering context, key findings, and strategic implications. Minimum 200 words.", "sections": [{DOCX_SEC_FORMAT}, {DOCX_SEC_FORMAT}, {DOCX_SEC_FORMAT}, {DOCX_SEC_FORMAT}], "conclusion": "2 substantial paragraphs with forward-looking recommendations and clear next steps, minimum 150 words.", "recommendations": ["Specific actionable recommendation with rationale", "Specific actionable recommendation with rationale", "Specific actionable recommendation with rationale", "Specific actionable recommendation with rationale", "Specific actionable recommendation with rationale"]}}
""",
        "whitepaper": f"""You are an expert thought-leadership writer for {brand_name}.
Write a premium professional whitepaper{f' titled "{title_hint}"' if title_hint else ''}.
Focus: {brief or 'industry trends, challenges, and strategic solutions'}
Audience: {audience}

This must read like a McKinsey/BCG publication — rigorous, insightful, specific.

Return ONLY valid JSON:
{{"title": "Compelling Whitepaper Title", "tagline": "strategic subtitle", "executive_summary": "3 paragraphs: market context + problem statement + your thesis. 250 words minimum.", "sections": [{DOCX_SEC_FORMAT}, {DOCX_SEC_FORMAT}, {DOCX_SEC_FORMAT}, {DOCX_SEC_FORMAT}, {DOCX_SEC_FORMAT}], "conclusion": "Forward-looking synthesis, 200 words minimum.", "recommendations": ["Strategic recommendation with business impact", "Strategic recommendation with business impact", "Strategic recommendation with business impact", "Strategic recommendation with business impact", "Strategic recommendation with business impact"]}}
""",
        "case_study": f"""Write a compelling, detailed case study for {brand_name}.
{f'Title: {title_hint}' if title_hint else ''}
Story: {brief or 'client success story with measurable impact'}
Audience: {audience}

Include real-sounding specifics: percentages, timelines, stakeholder roles. Make it vivid and credible.

Return ONLY valid JSON:
{{"title": "Case Study Title: Result-Led Headline", "tagline": "The challenge, the solution, the proof", "executive_summary": "Result-first 2-paragraph summary with key metrics upfront.", "sections": [{{"heading": "The Challenge", "body": "Vivid description of the client situation, pain points, and stakes. What was at risk? 200 words.", "bullets": ["specific pain point 1", "specific pain point 2", "specific pain point 3"], "callout": "key challenge stat or quote"}}, {{"heading": "Our Approach", "body": "Methodology and strategy. What made the approach unique? 200 words.", "bullets": ["approach pillar 1", "approach pillar 2", "approach pillar 3"], "callout": "key approach differentiator"}}, {{"heading": "Implementation", "body": "How it was executed. Timeline, team, milestones, hurdles overcome. 200 words.", "bullets": ["phase 1 action", "phase 2 action", "phase 3 action"], "callout": "timeline or key milestone"}}, {{"heading": "Results & Impact", "body": "Specific, quantified outcomes. Business impact and transformation. 250 words.", "bullets": ["result 1 with metric", "result 2 with metric", "result 3 with metric"], "callout": "headline result — the most impressive number"}}], "conclusion": "Lessons learned and transferable insights. 150 words.", "recommendations": ["Key takeaway for similar organisations", "Key takeaway for similar organisations", "Key takeaway for similar organisations"]}}
""",
        "proposal": f"""Write a premium business proposal for {brand_name}.
{f'Title: {title_hint}' if title_hint else ''}
Details: {brief or 'professional services proposal'}
For: {audience}

Return ONLY valid JSON:
{{"title": "Proposal Title", "tagline": "Delivering [outcome] for [audience]", "executive_summary": "2-paragraph opening that immediately establishes understanding of the client's challenge and our proposed outcome. 180 words.", "sections": [{{"heading": "Understanding Your Challenge", "body": "Demonstrate deep understanding of the problem, its business impact, and cost of inaction. 220 words.", "bullets": ["pain point 1", "pain point 2", "pain point 3"], "callout": "cost of inaction insight"}}, {{"heading": "Our Proposed Solution", "body": "Describe the solution clearly, its approach, and what makes it uniquely suited. 220 words.", "bullets": ["solution element 1", "solution element 2", "solution element 3"], "callout": "unique value proposition"}}, {{"heading": "Scope of Work & Timeline", "body": "Clear phases, deliverables, and realistic timeline. 200 words.", "bullets": ["phase 1: deliverable + timeframe", "phase 2: deliverable + timeframe", "phase 3: deliverable + timeframe"], "callout": "total timeline or key milestone"}}, {{"heading": "Investment & ROI", "body": "Pricing rationale, value equation, and ROI framing. 180 words.", "bullets": ["investment element 1", "expected return 1", "risk mitigation point"], "callout": "expected ROI or payback period"}}, {{"heading": "Why {brand_name}", "body": "Credentials, differentiators, relevant proof points. 200 words.", "bullets": ["differentiator 1", "differentiator 2", "proof point"], "callout": "strongest credential or client result"}}], "conclusion": "Clear next steps and confident closing. 120 words.", "recommendations": ["Immediate next step", "Timeline recommendation", "Risk mitigation note"]}}
""",
        "report": f"""Write a comprehensive, data-driven report for {brand_name}.
{f'Title: {title_hint}' if title_hint else ''}
Focus: {brief or 'performance and strategic analysis'}
Period: {context.get('period', 'current period')}
Audience: {audience}

Return ONLY valid JSON:
{{"title": "Report Title", "tagline": "Period | Prepared by {brand_name}", "executive_summary": "3 paragraphs: situation overview, key findings, and top priorities. 250 words.", "sections": [{{"heading": "Situation Overview", "body": "Context and starting conditions. 220 words.", "bullets": ["context point 1", "context point 2", "context point 3"], "callout": "key context stat"}}, {{"heading": "Key Findings", "body": "Detailed findings with data points and analysis. 280 words.", "bullets": ["finding 1 with data", "finding 2 with data", "finding 3 with data", "finding 4 with data"], "callout": "most significant finding"}}, {{"heading": "Performance Analysis", "body": "Interpretation of what the findings mean for the business. 250 words.", "bullets": ["implication 1", "implication 2", "implication 3"], "callout": "strategic implication"}}, {{"heading": "Opportunities & Risks", "body": "Where to double-down and what to watch. 220 words.", "bullets": ["opportunity 1", "opportunity 2", "risk to mitigate 1", "risk to mitigate 2"], "callout": "biggest opportunity or risk"}}], "conclusion": "Overall assessment and recommended strategic direction. 180 words.", "recommendations": ["Priority 1 with rationale", "Priority 2 with rationale", "Priority 3 with rationale", "Priority 4 with rationale"]}}
""",
        "policy": f"""Write a professional, comprehensive policy document for {brand_name}.
{f'Title: {title_hint}' if title_hint else ''}
Policy area: {brief or 'company policy and procedures'}
Audience: {audience}

Return ONLY valid JSON:
{{"title": "Policy Document Title", "tagline": "Version 1.0 | {brand_name}", "executive_summary": "Policy purpose, scope, and who it applies to. 150 words.", "sections": [{{"heading": "Purpose & Scope", "body": "What this policy covers, why it exists, and who it applies to. 180 words.", "bullets": ["scope item 1", "scope item 2", "scope item 3"], "callout": "core policy objective"}}, {{"heading": "Policy Statement", "body": "The core rules, principles, and requirements in clear, unambiguous language. 220 words.", "bullets": ["rule 1", "rule 2", "rule 3", "rule 4"], "callout": "key compliance requirement"}}, {{"heading": "Roles & Responsibilities", "body": "Who is responsible for what, including ownership and accountability. 200 words.", "bullets": ["role 1: responsibility", "role 2: responsibility", "role 3: responsibility"], "callout": "policy owner"}}, {{"heading": "Procedures & Implementation", "body": "Step-by-step procedures for compliance. 220 words.", "bullets": ["step 1", "step 2", "step 3", "step 4", "step 5"], "callout": "key procedure checkpoint"}}, {{"heading": "Exceptions, Escalation & Enforcement", "body": "How to handle edge cases, escalate issues, and consequences of non-compliance. 180 words.", "bullets": ["exception process", "escalation path", "enforcement consequence"], "callout": "escalation contact or process"}}], "conclusion": "Review cycle, effective date, and acknowledgement requirements. 100 words.", "recommendations": ["Implementation note 1", "Training requirement", "Review schedule"]}}
""",
    }

    # Shared slide bullet format instruction
    _SLIDE_FORMAT = '''{{"slide_type": "bullets", "title": "Slide Title", "subtitle": "optional one-line framing sentence", "bullets": ["Detailed bullet point one — include a specific example, metric, or insight", "Detailed bullet point two — substantive, not vague", "Detailed bullet point three", "Detailed bullet point four"], "speaker_notes": "2-3 sentences the presenter would say to expand on this slide"}}'''
    _COVER_FORMAT = '''{{"slide_type": "cover", "title": "Compelling Deck Title", "subtitle": "Strategic subtitle or tagline", "speaker_notes": "Opening welcome and framing remarks"}}'''
    _SECTION_FORMAT = '''{{"slide_type": "section", "title": "Chapter Title", "subtitle": "What this section covers"}}'''
    _CTA_FORMAT = '''{{"slide_type": "cta", "title": "Next Steps", "bullets": ["Action item 1 with owner and date", "Action item 2 with owner and date", "Action item 3"], "speaker_notes": "Closing call to action"}}'''

    # ── PPTX prompts ─────────────────────────────────────────────────────────
    PPTX_PROMPTS = {
        "pitch_deck": f"""You are a world-class pitch deck writer for {brand_name}.
Create a compelling {slide_n}-slide investor/client pitch deck.
{f'Title: "{title_hint}"' if title_hint else ''}
Key messages: {brief or 'company pitch and value proposition'}
Audience: {audience}

QUALITY STANDARD: Every bullet must be specific, substantive, and persuasive. No vague platitudes.
Use 3-5 bullets per content slide. Each bullet should be a complete, informative sentence.
Include section divider slides to create visual chapters.

Return ONLY a JSON object with exactly {slide_n} slides:
{{"title": "Deck Title", "slides": [
  {_COVER_FORMAT},
  {_SECTION_FORMAT},
  {_SLIDE_FORMAT},
  {_SLIDE_FORMAT},
  {_CTA_FORMAT}
]}}
Structure: Cover → Section: Problem → 2-3 problem slides → Section: Solution → 2-3 solution slides → Traction/Proof → Team/Credentials → Investment/Ask → Next Steps CTA.
Make exactly {slide_n} slides. Fill every bullet with real, specific, compelling content.
""",
        "qbr": f"""Create a premium {slide_n}-slide Quarterly Business Review deck for {brand_name}.
{f'Title: "{title_hint}"' if title_hint else ''}
Topics: {brief or 'quarterly performance, wins, learnings, and forward plan'}
Audience: {audience}

Every slide must have 3-5 substantial bullets with specifics. Include section dividers.

Return ONLY a JSON object with exactly {slide_n} slides:
{{"title": "QBR Title", "slides": [
  {_COVER_FORMAT},
  {_SECTION_FORMAT},
  {_SLIDE_FORMAT},
  {_SLIDE_FORMAT},
  {_CTA_FORMAT}
]}}
Structure: Cover → Section: Quarter in Review → Executive Summary → Key Metrics → Wins & Highlights → Section: Challenges → Challenges & Learnings → Section: Forward Plan → Next Quarter Priorities → Resource Requirements → CTA.
Make exactly {slide_n} slides total with rich, performance-specific content.
""",
        "strategy": f"""Create a premium {slide_n}-slide strategic presentation for {brand_name}.
{f'Title: "{title_hint}"' if title_hint else ''}
Strategy focus: {brief or 'strategic direction and priorities'}
Audience: {audience}

This must read like a Bain or McKinsey strategy presentation — rigorous, insight-driven, and clear.
Every slide needs 3-5 detailed bullets. Include section dividers between strategic themes.

Return ONLY a JSON object with exactly {slide_n} slides:
{{"title": "Strategy Deck Title", "slides": [
  {_COVER_FORMAT},
  {_SECTION_FORMAT},
  {_SLIDE_FORMAT},
  {_SLIDE_FORMAT},
  {_CTA_FORMAT}
]}}
Structure: Cover → Section: Context & Why Now → Market Landscape → Current State Assessment → Section: Strategic Direction → Vision & Goals → Strategic Pillars (one slide per pillar) → Section: Execution → Roadmap → Resources & Investment → Section: Next Steps → CTA.
Make exactly {slide_n} slides with specific, expert-level strategic content.
""",
        "training": f"""Create a comprehensive {slide_n}-slide training deck for {brand_name}.
{f'Title: "{title_hint}"' if title_hint else ''}
Training topic: {brief or 'professional development and skill building'}
Audience: {audience}

Every content slide needs 3-5 detailed, instructional bullets. Include section dividers for modules.

Return ONLY a JSON object with exactly {slide_n} slides:
{{"title": "Training Title", "slides": [
  {_COVER_FORMAT},
  {{"slide_type": "bullets", "title": "Learning Objectives", "subtitle": "By the end of this session you will be able to...", "bullets": ["objective 1 — specific skill or knowledge", "objective 2", "objective 3", "objective 4"], "speaker_notes": "Welcome remarks and agenda overview"}},
  {_SECTION_FORMAT},
  {_SLIDE_FORMAT},
  {_SLIDE_FORMAT},
  {{"slide_type": "bullets", "title": "Practice Activity", "subtitle": "Let's apply what we've learned", "bullets": ["activity instruction 1", "activity instruction 2", "discussion question 1", "discussion question 2"], "speaker_notes": "Facilitator: allow 10-15 minutes for this activity"}},
  {{"slide_type": "cta", "title": "Key Takeaways & Next Steps", "bullets": ["core takeaway 1", "core takeaway 2", "core takeaway 3", "action to take this week"], "speaker_notes": "Closing remarks and Q&A"}}
]}}
Make exactly {slide_n} slides with rich, instructional content that would genuinely teach the topic.
""",
        "proposal": f"""Create a compelling {slide_n}-slide proposal presentation for {brand_name}.
{f'Title: "{title_hint}"' if title_hint else ''}
Proposal details: {brief or 'professional services or solution proposal'}
For: {audience}

Every slide needs 3-5 specific, persuasive bullets. Include section dividers.

Return ONLY a JSON object with exactly {slide_n} slides:
{{"title": "Proposal Title", "slides": [
  {_COVER_FORMAT},
  {{"slide_type": "bullets", "title": "Executive Summary", "subtitle": "The challenge, our solution, and the outcome", "bullets": ["understanding of client challenge", "proposed approach in one sentence", "expected key outcome", "why {brand_name} is uniquely qualified"], "speaker_notes": "Opening — establish credibility and understanding"}},
  {_SECTION_FORMAT},
  {_SLIDE_FORMAT},
  {_SLIDE_FORMAT},
  {_CTA_FORMAT}
]}}
Structure: Cover → Exec Summary → Section: Understanding the Challenge → Problem slides → Section: Our Solution → Solution slides → Why Us → Investment & ROI → Next Steps CTA.
Make exactly {slide_n} slides total.
""",
    }

    # Determine which prompt map to use based on whether this is called for PPTX
    is_pptx = doc_type in PPTX_PROMPTS
    prompt_map = PPTX_PROMPTS if is_pptx else DOCX_PROMPTS

    base_prompt = prompt_map.get(
        doc_type,
        f"""Write a professional {doc_type.replace('_',' ')} document for {brand_name}.
{f'Title: {title_hint}' if title_hint else ''}
Content focus: {brief or doc_type}
Audience: {audience}

Return ONLY this JSON:
{{"title": "document title AI generates", "executive_summary": "overview paragraph", "sections": [{{"heading": "section 1 heading", "content": "detailed section content 200+ words"}}, {{"heading": "section 2 heading", "content": "detailed section content 200+ words"}}, {{"heading": "section 3 heading", "content": "detailed section content 200+ words"}}], "conclusion": "conclusion paragraph", "recommendations": ["recommendation 1", "recommendation 2"]}}
"""
    )

    brand_ctx = build_brand_context(brand) if brand else ""
    strict_rule = (
        "\n\nCRITICAL JSON RULES:"
        "\n• Return ONLY valid JSON. Zero markdown fences. No explanation before or after."
        "\n• For PPTX: use EXACTLY these key names: slide_type, title, subtitle, bullets (array), speaker_notes"
        "\n• slide_type must be one of: cover, section, bullets, two_column, cta"
        "\n• bullets must always be a JSON array of strings — never a plain string"
        "\n• For DOCX: sections must have: heading, body, bullets (array), callout"
        "\n• Fill every field with real, specific, detailed content — absolutely no placeholders like 'slide title' or 'content here'"
        "\n• Each bullet must be a complete, substantive sentence — minimum 8 words"
    )
    full_prompt = (brand_ctx + "\n\n" if brand_ctx else "") + base_prompt + strict_rule

    raw = generate_text(full_prompt, brand=None, temperature=0.75)  # brand already in prompt
    raw = re.sub(r"```(?:json)?", "", raw).strip().strip("`").strip()

    # Parse JSON with multi-strategy fallback
    parsed = None
    match = re.search(r'\{[\s\S]*\}', raw)
    if match:
        candidate = match.group(0)
        try:
            parsed = json.loads(candidate)
        except Exception:
            last_brace = candidate.rfind('}')
            try:
                parsed = json.loads(candidate[:last_brace+1])
            except Exception:
                pass
    if parsed is None:
        try:
            parsed = json.loads(raw)
        except Exception:
            pass
    if parsed is None:
        return {"title": title_hint or doc_type.replace('_',' ').title(),
                "executive_summary": raw, "sections": [], "conclusion": "", "recommendations": []}

    # ── Normalise PPTX slide keys — fix AI inconsistencies ──────────────────
    if "slides" in parsed and isinstance(parsed["slides"], list):
        KEY_ALIASES = {
            "slide_type": ["slidetype", "type", "slide-type", "slideType"],
            "speaker_notes": ["speakernotes", "notes", "speaker-notes", "speakerNotes"],
            "content": ["body", "text", "description", "slide_content"],
            "title": ["heading", "slide_title", "slideTitle"],
            "subtitle": ["sub_title", "subTitle", "tagline", "sub_heading"],
            "bullets": ["bullet_points", "bulletPoints", "points", "items", "key_points"],
        }
        cleaned = []
        for s in parsed["slides"]:
            ns = {}
            for canonical, aliases in KEY_ALIASES.items():
                # Try canonical first, then each alias
                val = s.get(canonical)
                if val is None:
                    for alias in aliases:
                        val = s.get(alias)
                        if val is not None:
                            break
                ns[canonical] = val or ""
            # Preserve any extra keys (slide_number etc.)
            for k, v in s.items():
                if k not in ns:
                    ns[k] = v
            cleaned.append(ns)
        parsed["slides"] = cleaned

    return parsed


def generate_video_script(brand: dict, topic: str, duration: int = 60,
                           format_type: str = "educational") -> dict:
    FORMAT_GUIDE = {
        "educational": "Teach something valuable in a structured way. Hook → 3 key points → Takeaway",
        "storytelling": "Tell a compelling story that illustrates a business lesson",
        "promotional": "Showcase value proposition engagingly without being salesy",
        "thought_leadership": "Share a bold perspective or contrarian insight",
    }
    wpm = 150
    words = int((duration / 60) * wpm)
    prompt = f"""
Write a video script for a {duration}-second {format_type} video.
Topic: "{topic}"
Approach: {FORMAT_GUIDE.get(format_type, 'Engaging and informative')}
Target word count: ~{words} words (spoken at natural pace)

Return JSON:
{{
  "hook": "First 5-second spoken line (most critical)",
  "full_script": "Complete word-for-word script",
  "key_points": ["point 1", "point 2", "point 3"],
  "b_roll_suggestions": ["visual to show here", "visual to show there"],
  "cta": "Final 5-second call to action",
  "title_for_video": "On-screen title text"
}}
Return ONLY the JSON.
"""
    raw = generate_text(prompt, brand=brand, temperature=0.85)
    raw = re.sub(r"```json\s*|\s*```", "", raw).strip()
    try:
        return json.loads(raw)
    except:
        return {"hook": topic, "full_script": raw, "key_points": [], "cta": "Follow for more"}


def repurpose_content(brand: dict, source_content: str, source_type: str = "blog") -> dict:
    prompt = f"""
You are a content repurposing expert. Take this {source_type} and transform it into multiple formats.

SOURCE CONTENT:
{source_content[:3000]}

Create ALL of the following from this single piece:

1. LINKEDIN_POSTS: 5 distinct LinkedIn posts (different angles, formats). Each may use 1-3 strategic emojis (📊💡🎯⚡🔑) — never in the opening hook line, only as visual anchors for key points.
2. TWITTER_THREAD: 6-tweet thread. Tweet 1 starts with 🧵. Each subsequent tweet opens with one relevant emoji matching its idea.
3. EMAIL_NEWSLETTER: One email newsletter section (subject + body, 150 words). Minimal emojis — subject line may have one, body uses them only for bullet-point anchors.
4. INSTAGRAM_CAPTIONS: 3 Instagram captions (different tones: professional, casual, inspiring). Instagram-appropriate emoji use: 3-6 emojis woven naturally into each caption, not dumped at the end. Use them as punctuation replacements and visual rhythm.
5. CAROUSEL_OUTLINE: Outline for 8-slide LinkedIn carousel (just slide headlines)
6. KEY_QUOTES: 3 pull quotes that could be made into graphics

Return as JSON:
{{
  "linkedin_posts": ["post1", "post2", "post3", "post4", "post5"],
  "twitter_thread": ["tweet1", "tweet2", ...],
  "email_newsletter": {{"subject": "...", "body": "..."}},
  "instagram_captions": ["cap1", "cap2", "cap3"],
  "carousel_outline": ["Slide 1 headline", "Slide 2 headline", ...],
  "key_quotes": ["quote1", "quote2", "quote3"]
}}
Return ONLY the JSON. No markdown.
"""
    raw = generate_text(prompt, brand=brand, temperature=0.88)
    raw = re.sub(r"```json\s*|\s*```", "", raw).strip()
    try:
        return json.loads(raw)
    except:
        return {"error": "Failed to parse", "raw": raw}


def generate_content_ideas(brand: dict, goal: str, days: int = 30) -> list[dict]:
    prompt = f"""
Generate a {days}-day content strategy for a C-suite leader with this goal: "{goal}"

For each piece of content provide:
- Day number
- Platform (LinkedIn, Twitter, Blog, Email, Instagram)
- Content type (post, carousel, article, thread, video)
- Topic/Angle (specific and compelling)
- Format (hook_insight_cta, listicle, storytelling, etc.)

Return as JSON array of {days} objects:
[{{"day": 1, "platform": "LinkedIn", "type": "post", "topic": "...", "format": "storytelling", "why": "Why this works"}}]
Return ONLY the JSON array.
"""
    raw = generate_text(prompt, brand=brand, temperature=0.9)
    raw = re.sub(r"```json\s*|\s*```", "", raw).strip()
    try:
        return json.loads(raw)
    except:
        return []
