"""python-docx + python-pptx + openpyxl — document generation."""
import uuid
import json
import re
from pathlib import Path
from config import config

# Module-level openpyxl imports so helper functions can use them
try:
    from openpyxl.styles import Alignment as XlAlignment
    from openpyxl.utils import get_column_letter
except ImportError:
    XlAlignment = None
    def get_column_letter(n):
        # Fallback: A-Z then AA-ZZ
        result = ""
        while n:
            n, r = divmod(n - 1, 26)
            result = chr(65 + r) + result
        return result


# ── DOCX ──────────────────────────────────────────────────────────────────────

def build_docx(content: dict, brand: dict = None, doc_type: str = "report") -> dict:
    """Build a high-quality, richly-formatted DOCX from structured content."""
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor, Inches, Cm, Emu
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement

        doc = Document()

        # ── Brand colours ────────────────────────────────────────────────────
        primary_hex = "D15000"
        secondary_hex = "1A1A2E"
        if brand:
            colors = json.loads(brand.get("brand_colors") or "[]")
            if colors:   primary_hex   = colors[0].lstrip("#")
            if len(colors) > 1: secondary_hex = colors[1].lstrip("#")

        def hex_rgb(h):
            h = h.lstrip("#")
            return RGBColor(int(h[0:2],16), int(h[2:4],16), int(h[4:6],16))

        primary   = hex_rgb(primary_hex)
        secondary = hex_rgb(secondary_hex)
        brand_name = brand.get("name", "Company") if brand else "Company"
        title_text = content.get("title", doc_type.replace("_"," ").title())
        tagline    = content.get("tagline", "")

        # ── Page margins ─────────────────────────────────────────────────────
        for sec in doc.sections:
            sec.top_margin    = Inches(0.9)
            sec.bottom_margin = Inches(0.9)
            sec.left_margin   = Inches(1.1)
            sec.right_margin  = Inches(1.1)

        # ── Helpers ──────────────────────────────────────────────────────────
        def add_divider(color_hex=primary_hex, thickness="12"):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after  = Pt(6)
            pPr = p._p.get_or_add_pPr()
            pBdr = OxmlElement('w:pBdr')
            bottom = OxmlElement('w:bottom')
            bottom.set(qn('w:val'), 'single')
            bottom.set(qn('w:sz'), thickness)
            bottom.set(qn('w:space'), '1')
            bottom.set(qn('w:color'), color_hex.lstrip('#'))
            pBdr.append(bottom); pPr.append(pBdr)

        def set_para_shading(p, fill_hex):
            pPr = p._p.get_or_add_pPr()
            shd = OxmlElement('w:shd')
            shd.set(qn('w:val'), 'clear')
            shd.set(qn('w:color'), 'auto')
            shd.set(qn('w:fill'), fill_hex.lstrip('#'))
            pPr.append(shd)

        def add_inline_text(p, text, size=11, bold=False, italic=False,
                             color=None, space_after=None):
            """Add a run, parsing **bold** markers inline."""
            parts = re.split(r'(\*\*.*?\*\*)', str(text))
            for part in parts:
                if part.startswith('**') and part.endswith('**'):
                    r = p.add_run(part[2:-2])
                    r.bold = True
                else:
                    r = p.add_run(part)
                    r.bold = bold
                r.font.size = Pt(size)
                r.font.italic = italic
                if color: r.font.color.rgb = color
            if space_after is not None:
                p.paragraph_format.space_after = Pt(space_after)

        def add_heading(text, level=1, numbered=False, number=None):
            p = doc.add_paragraph()
            if level == 1:
                p.paragraph_format.space_before = Pt(18)
                p.paragraph_format.space_after  = Pt(4)
                label = f"{number}. {text}" if numbered and number else text
                r = p.add_run(label.upper())
                r.font.size = Pt(13)
                r.font.bold = True
                r.font.color.rgb = primary
                r.font.letter_spacing = Pt(0.5)
            elif level == 2:
                p.paragraph_format.space_before = Pt(10)
                p.paragraph_format.space_after  = Pt(3)
                r = p.add_run(text)
                r.font.size = Pt(12)
                r.font.bold = True
                r.font.color.rgb = secondary
            else:
                p.paragraph_format.space_before = Pt(6)
                r = p.add_run(text)
                r.font.size = Pt(11)
                r.font.bold = True
                r.font.color.rgb = hex_rgb("475569")
            return p

        def add_body(text, indent=False):
            if not text: return
            # Split on double newline for multiple paragraphs
            paras = [t.strip() for t in str(text).split('\n\n') if t.strip()]
            if not paras: paras = [str(text).strip()]
            for para_text in paras:
                p = doc.add_paragraph()
                p.paragraph_format.space_after  = Pt(6)
                p.paragraph_format.line_spacing = Pt(17)
                if indent:
                    p.paragraph_format.left_indent = Inches(0.2)
                add_inline_text(p, para_text, size=11, color=hex_rgb("374151"))

        def add_bullet(text, level=0, symbol="•"):
            p = doc.add_paragraph()
            indent_amt = Inches(0.25 + level * 0.2)
            p.paragraph_format.left_indent   = indent_amt
            p.paragraph_format.first_line_indent = Inches(-0.2)
            p.paragraph_format.space_after   = Pt(4)
            p.paragraph_format.line_spacing  = Pt(16)
            r_sym = p.add_run(f"{symbol}  ")
            r_sym.font.color.rgb = primary
            r_sym.font.bold = True
            r_sym.font.size = Pt(11)
            add_inline_text(p, str(text).lstrip('•–-* ').strip(), size=11, color=hex_rgb("374151"))

        def add_numbered_item(text, number):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent       = Inches(0.3)
            p.paragraph_format.first_line_indent = Inches(-0.25)
            p.paragraph_format.space_after        = Pt(5)
            p.paragraph_format.line_spacing       = Pt(16)
            r_num = p.add_run(f"{number}.  ")
            r_num.font.color.rgb = primary
            r_num.font.bold = True
            r_num.font.size = Pt(11)
            add_inline_text(p, str(text), size=11, color=hex_rgb("374151"))

        def add_callout(text):
            """Add a styled pull-quote / callout box using a single-cell table."""
            if not text: return
            tbl = doc.add_table(rows=1, cols=1)
            tbl.style = 'Table Grid'
            cell = tbl.cell(0, 0)
            cell.paragraphs[0].clear()
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after  = Pt(6)
            p.paragraph_format.left_indent  = Inches(0.1)
            # Orange left border via XML
            tc = cell._tc
            tcPr = tc.get_or_add_tcPr()
            tcBorders = OxmlElement('w:tcBorders')
            for side in ['top','right','bottom']:
                el = OxmlElement(f'w:{side}')
                el.set(qn('w:val'), 'nil')
                tcBorders.append(el)
            left = OxmlElement('w:left')
            left.set(qn('w:val'), 'single')
            left.set(qn('w:sz'), '24')
            left.set(qn('w:space'), '0')
            left.set(qn('w:color'), primary_hex.lstrip('#'))
            tcBorders.append(left)
            tcPr.append(tcBorders)
            # Light background
            shd = OxmlElement('w:shd')
            shd.set(qn('w:val'), 'clear')
            shd.set(qn('w:color'), 'auto')
            shd.set(qn('w:fill'), 'FFF3E9')
            tcPr.append(shd)
            r = p.add_run(f'"{text}"' if not text.startswith('"') else text)
            r.font.size = Pt(11)
            r.font.italic = True
            r.font.color.rgb = primary
            doc.add_paragraph()  # spacer after table

        # ══════════════════════════════════════════════════════════════════════
        # COVER PAGE
        # ══════════════════════════════════════════════════════════════════════
        # Coloured cover header block (simulated with a shaded paragraph)
        cover_p = doc.add_paragraph()
        cover_p.paragraph_format.space_before = Pt(0)
        cover_p.paragraph_format.space_after  = Pt(0)
        set_para_shading(cover_p, primary_hex)
        cover_p.paragraph_format.left_indent  = Inches(-1.1)
        cover_p.paragraph_format.right_indent = Inches(-1.1)

        # Brand name on cover
        brand_p = doc.add_paragraph()
        brand_p.paragraph_format.space_before = Pt(20)
        brand_p.paragraph_format.space_after  = Pt(4)
        rb = brand_p.add_run(brand_name.upper())
        rb.font.size  = Pt(10)
        rb.font.bold  = True
        rb.font.color.rgb = primary
        rb.font.letter_spacing = Pt(1.5)

        # Main title
        title_p = doc.add_paragraph()
        title_p.paragraph_format.space_after = Pt(8)
        rt = title_p.add_run(title_text)
        rt.font.size  = Pt(30)
        rt.font.bold  = True
        rt.font.color.rgb = secondary

        # Tagline
        if tagline:
            tl_p = doc.add_paragraph()
            tl_p.paragraph_format.space_after = Pt(4)
            rtl = tl_p.add_run(tagline)
            rtl.font.size   = Pt(13)
            rtl.font.italic = True
            rtl.font.color.rgb = hex_rgb("6B7280")

        add_divider(primary_hex, "18")
        doc.add_paragraph()  # whitespace

        # ══════════════════════════════════════════════════════════════════════
        # EXECUTIVE SUMMARY
        # ══════════════════════════════════════════════════════════════════════
        if content.get("executive_summary"):
            add_heading("Executive Summary", level=1)
            add_divider()
            add_body(content["executive_summary"])
            doc.add_paragraph()

        # ══════════════════════════════════════════════════════════════════════
        # SECTIONS
        # ══════════════════════════════════════════════════════════════════════
        sections = content.get("sections", [])
        for sec_num, section in enumerate(sections, 1):
            if isinstance(section, dict):
                heading  = section.get("heading", f"Section {sec_num}")
                body     = section.get("body",    section.get("content", ""))
                bullets  = section.get("bullets", [])
                callout  = section.get("callout", "")
            else:
                heading, body, bullets, callout = str(section), "", [], ""

            add_heading(heading, level=1, numbered=True, number=sec_num)
            add_divider()

            if body:
                add_body(body)

            if bullets:
                doc.add_paragraph()
                for b in bullets:
                    if b: add_bullet(b)

            if callout:
                doc.add_paragraph()
                add_callout(callout)

            doc.add_paragraph()

        # ══════════════════════════════════════════════════════════════════════
        # CONCLUSION
        # ══════════════════════════════════════════════════════════════════════
        if content.get("conclusion"):
            add_heading("Conclusion", level=1)
            add_divider()
            add_body(content["conclusion"])
            doc.add_paragraph()

        # ══════════════════════════════════════════════════════════════════════
        # RECOMMENDATIONS
        # ══════════════════════════════════════════════════════════════════════
        recs = content.get("recommendations", [])
        if recs:
            add_heading("Recommendations", level=1)
            add_divider()
            for i, rec in enumerate(recs, 1):
                if rec: add_numbered_item(rec, i)
            doc.add_paragraph()

        # ── Footer ───────────────────────────────────────────────────────────
        from datetime import date
        footer_sec = doc.sections[0]
        footer_p = footer_sec.footer.paragraphs[0]
        footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        fr = footer_p.add_run(f"{brand_name}  ·  Confidential  ·  {date.today().strftime('%B %Y')}")
        fr.font.size = Pt(8)
        fr.font.color.rgb = hex_rgb("9CA3AF")

        filename = f"doc_{uuid.uuid4().hex[:8]}.docx"
        filepath = config.EXPORT_DIR / filename
        doc.save(str(filepath))
        return {"success": True, "filename": filename,
                "filepath": str(filepath),
                "web_path": f"/static/uploads/exports/{filename}"}
    except Exception as e:
        import traceback; traceback.print_exc()
        return {"success": False, "error": str(e)}


# ── PPTX ──────────────────────────────────────────────────────────────────────

def build_pptx(slides: list, brand: dict = None, title: str = "Presentation") -> dict:
    """Build a high-quality, richly-formatted PPTX from structured slide data."""
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt, Emu
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN

        W, H = Inches(13.33), Inches(7.5)
        prs = Presentation()
        prs.slide_width  = W
        prs.slide_height = H

        # ── Brand colours ────────────────────────────────────────────────────
        primary_hex   = "D15000"
        secondary_hex = "1A1A2E"
        accent_hex    = "FFF3E9"
        if brand:
            cols = json.loads(brand.get("brand_colors") or "[]")
            if cols:          primary_hex   = cols[0].lstrip("#")
            if len(cols) > 1: secondary_hex = cols[1].lstrip("#")

        def rgb(h):
            h = h.lstrip("#")
            return RGBColor(int(h[0:2],16), int(h[2:4],16), int(h[4:6],16))

        primary   = rgb(primary_hex)
        secondary = rgb(secondary_hex)
        white     = RGBColor(0xFF, 0xFF, 0xFF)
        light_txt = RGBColor(0x64, 0x74, 0x8B)
        body_txt  = RGBColor(0x1F, 0x29, 0x37)
        brand_name = brand.get("name", "Company") if brand else "Company"
        blank = prs.slide_layouts[6]
        total = len(slides)

        # ── Helpers ──────────────────────────────────────────────────────────
        def clean(text):
            if not text: return ""
            text = re.sub(r'\*\*(.+?)\*\*', r'\1', str(text))
            text = re.sub(r'\*(.+?)\*',     r'\1', text)
            text = re.sub(r'^#{1,6}\s+',    '',    text, flags=re.MULTILINE)
            return text.strip()

        def bg_solid(slide, color_hex):
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = rgb(color_hex)

        def add_rect(slide, left, top, width, height, fill_hex, line=False):
            from pptx.util import Inches as I
            shp = slide.shapes.add_shape(1, I(left), I(top), I(width), I(height))
            shp.fill.solid(); shp.fill.fore_color.rgb = rgb(fill_hex)
            if line: shp.line.fill.background()
            else:    shp.line.color.rgb = rgb(fill_hex)
            return shp

        def txbox(slide, text, left, top, width, height,
                  size=18, bold=False, color=None, align=PP_ALIGN.LEFT,
                  wrap=True, italic=False, spacing_after=0):
            """Add a plain single-run textbox."""
            t = clean(str(text)) if text else ""
            box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
            tf  = box.text_frame; tf.word_wrap = wrap
            p   = tf.paragraphs[0]; p.alignment = align
            p.space_after = Pt(spacing_after)
            run = p.add_run(); run.text = t
            run.font.size = Pt(size); run.font.bold = bold; run.font.italic = italic
            run.font.color.rgb = color or body_txt
            return box

        def bullets_frame(slide, bullet_list, left, top, width, height,
                          size=18, sub_size=15, title_line=None):
            """Render a bullet list into a textbox with one paragraph per bullet."""
            box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
            tf  = box.text_frame; tf.word_wrap = True
            first_para = True

            if title_line:
                p = tf.paragraphs[0]; first_para = False
                p.alignment = PP_ALIGN.LEFT
                p.space_after = Pt(6)
                r = p.add_run(); r.text = clean(title_line)
                r.font.size = Pt(sub_size + 1); r.font.bold = True; r.font.color.rgb = light_txt

            for item in (bullet_list or []):
                item = clean(str(item)).lstrip('•–-* ').strip()
                if not item: continue
                p = tf.paragraphs[0] if first_para else tf.add_paragraph()
                first_para = False
                p.alignment = PP_ALIGN.LEFT
                p.space_before = Pt(3)
                p.space_after  = Pt(6)
                # Bullet symbol
                rsym = p.add_run(); rsym.text = "● "
                rsym.font.color.rgb = primary; rsym.font.size = Pt(size - 4); rsym.font.bold = True
                # Bullet text
                rbody = p.add_run(); rbody.text = item
                rbody.font.size = Pt(size); rbody.font.color.rgb = body_txt
            return box

        def footer_bar(slide, slide_num):
            """Add a slim footer bar with brand name and slide number."""
            add_rect(slide, 0, 7.2, 13.33, 0.01, "E5E7EB")
            txbox(slide, brand_name.upper(), 0.4, 7.22, 6, 0.28,
                  size=8, bold=True, color=light_txt)
            txbox(slide, f"{slide_num} / {total}", 12.0, 7.22, 1.3, 0.28,
                  size=8, color=light_txt, align=PP_ALIGN.RIGHT)

        # ════════════════════════════════════════════════════════════════════
        # SLIDE RENDERERS
        # ════════════════════════════════════════════════════════════════════

        def render_cover(slide, data, idx):
            bg_solid(slide, primary_hex)
            # Subtle diagonal accent rectangle
            add_rect(slide, 9.5, 0, 3.83, 7.5, secondary_hex)
            # Thin white accent line
            add_rect(slide, 0, 6.5, 8.5, 0.06, "FFFFFF")
            # Brand name chip
            txbox(slide, brand_name.upper(), 0.55, 0.45, 8, 0.55,
                  size=11, bold=True, color=white, italic=False)
            # Main title
            sub_t = data.get("subtitle") or data.get("content") or ""
            title_top = 1.6 if sub_t else 2.2
            txbox(slide, data.get("title", "Presentation"), 0.55, title_top, 8.8, 2.8,
                  size=46, bold=True, color=white)
            # Subtitle
            if sub_t:
                txbox(slide, sub_t, 0.55, 4.5, 8.5, 1.2,
                      size=20, color=RGBColor(0xFF,0xCC,0xAA), italic=True)
            # Slide number
            txbox(slide, f"01 / {total}", 0.55, 6.55, 4, 0.4,
                  size=10, color=RGBColor(0xFF,0xFF,0xFF,))

        def render_section(slide, data, idx):
            """Chapter / section-break divider slide."""
            # Left accent panel (40%)
            add_rect(slide, 0, 0, 5.2, 7.5, primary_hex)
            # White right panel
            bg_solid(slide, "F9FAFB")
            # Re-draw left panel on top (bg covers it)
            add_rect(slide, 0, 0, 5.0, 7.5, primary_hex)
            # Section number
            sec_num = sum(1 for s in slides[:idx] if s.get("slide_type") == "section") + 1
            txbox(slide, str(sec_num).zfill(2), 0.5, 1.8, 4, 2.5,
                  size=96, bold=True, color=RGBColor(0xFF,0xFF,0xFF))
            txbox(slide, "SECTION", 0.5, 5.8, 4, 0.6,
                  size=11, bold=True, color=RGBColor(0xFF,0xCC,0xAA))
            # Section title on right
            txbox(slide, data.get("title", "Section"), 5.4, 2.5, 7.5, 2.2,
                  size=36, bold=True, color=secondary)
            sub = data.get("subtitle") or data.get("content") or ""
            if sub:
                txbox(slide, sub, 5.4, 4.9, 7.2, 1.2,
                      size=16, color=light_txt, italic=True)
            # Slide number bottom right
            txbox(slide, f"{idx+1} / {total}", 12.0, 7.1, 1.3, 0.35,
                  size=9, color=light_txt, align=PP_ALIGN.RIGHT)

        def render_bullets(slide, data, idx):
            """Standard content slide with title + rich bullet list."""
            bg_solid(slide, "FFFFFF")
            # Top accent bar (full width, 0.18")
            add_rect(slide, 0, 0, 13.33, 0.18, primary_hex)
            # Brand name top-right
            txbox(slide, brand_name.upper(), 9.5, 0.22, 3.6, 0.4,
                  size=8, bold=True, color=light_txt, align=PP_ALIGN.RIGHT)
            # Title
            slide_title = data.get("title", f"Slide {idx+1}")
            txbox(slide, slide_title, 0.45, 0.35, 12.4, 1.0,
                  size=30, bold=True, color=secondary)
            # Title underline
            add_rect(slide, 0.45, 1.3, 1.8, 0.055, primary_hex)
            # Subtitle / framing line
            subtitle = data.get("subtitle") or ""
            content_top = 1.55
            if subtitle:
                txbox(slide, subtitle, 0.45, 1.38, 12.2, 0.55,
                      size=14, color=light_txt, italic=True)
                content_top = 2.05
            # Bullets — normalise to list
            raw_bullets = data.get("bullets") or []
            if isinstance(raw_bullets, str):
                raw_bullets = [l.strip() for l in raw_bullets.split('\n') if l.strip()]
            # Fallback: use content string
            if not raw_bullets:
                content_str = data.get("content") or data.get("body") or ""
                raw_bullets = [l.strip() for l in content_str.split('\n') if l.strip()]

            bullets_frame(slide, raw_bullets, 0.45, content_top, 12.4, 7.5 - content_top - 0.55,
                          size=18, sub_size=14)
            footer_bar(slide, idx + 1)

        def render_two_column(slide, data, idx):
            """Two-column layout."""
            bg_solid(slide, "FFFFFF")
            add_rect(slide, 0, 0, 13.33, 0.18, primary_hex)
            txbox(slide, data.get("title", ""), 0.45, 0.35, 12.4, 1.0,
                  size=30, bold=True, color=secondary)
            add_rect(slide, 0.45, 1.3, 1.8, 0.055, primary_hex)
            # Divider line
            add_rect(slide, 6.66, 1.5, 0.02, 5.5, "E5E7EB")
            # Left column
            left_bullets = data.get("left_bullets") or []
            left_text    = data.get("left")  or data.get("content") or ""
            if not left_bullets and left_text:
                left_bullets = [l.strip() for l in left_text.split('\n') if l.strip()]
            txbox(slide, data.get("left_title",""), 0.45, 1.55, 5.9, 0.45, size=13, bold=True, color=primary)
            bullets_frame(slide, left_bullets, 0.45, 2.1, 5.9, 5.0)
            # Right column
            right_bullets = data.get("right_bullets") or []
            right_text    = data.get("right") or ""
            if not right_bullets and right_text:
                right_bullets = [l.strip() for l in right_text.split('\n') if l.strip()]
            txbox(slide, data.get("right_title",""), 7.0, 1.55, 5.9, 0.45, size=13, bold=True, color=primary)
            bullets_frame(slide, right_bullets, 7.0, 2.1, 5.9, 5.0)
            footer_bar(slide, idx + 1)

        def render_cta(slide, data, idx):
            """Closing / call-to-action slide."""
            bg_solid(slide, secondary_hex)
            # Right accent strip
            add_rect(slide, 10.5, 0, 2.83, 7.5, primary_hex)
            # Top thin stripe
            add_rect(slide, 0, 0, 10.5, 0.12, primary_hex)
            txbox(slide, "NEXT STEPS", 0.55, 0.7, 9.5, 0.6,
                  size=11, bold=True, color=RGBColor(0xFF,0xCC,0xAA))
            txbox(slide, data.get("title", "Let's Get Started"), 0.55, 1.4, 9.5, 1.5,
                  size=38, bold=True, color=white)
            raw_bullets = data.get("bullets") or []
            if isinstance(raw_bullets, str):
                raw_bullets = [l.strip() for l in raw_bullets.split('\n') if l.strip()]
            bullets_frame(slide, raw_bullets, 0.55, 3.1, 9.5, 3.8,
                          size=18, sub_size=14)
            txbox(slide, f"{idx+1} / {total}", 12.0, 7.1, 1.3, 0.35,
                  size=9, color=RGBColor(0xCC,0xCC,0xCC), align=PP_ALIGN.RIGHT)

        # ════════════════════════════════════════════════════════════════════
        # RENDER ALL SLIDES
        # ════════════════════════════════════════════════════════════════════
        for idx, sd in enumerate(slides):
            slide = prs.slides.add_slide(blank)
            stype = (
                sd.get("slide_type") or sd.get("slidetype") or sd.get("type")
                or ("cover" if idx == 0 else "bullets")
            )
            stype = stype.lower().strip()

            if stype in ("cover", "title") or idx == 0:
                render_cover(slide, sd, idx)
            elif stype == "section":
                render_section(slide, sd, idx)
            elif stype in ("two_column", "twocolumn", "two-column"):
                render_two_column(slide, sd, idx)
            elif stype in ("cta", "close", "closing", "next_steps"):
                render_cta(slide, sd, idx)
            else:
                render_bullets(slide, sd, idx)

            # Speaker notes
            notes = sd.get("speaker_notes") or sd.get("notes") or ""
            if notes:
                slide.notes_slide.notes_text_frame.text = clean(notes)

        filename = f"presentation_{uuid.uuid4().hex[:8]}.pptx"
        filepath = config.EXPORT_DIR / filename
        prs.save(str(filepath))
        return {"success": True, "filename": filename,
                "filepath": str(filepath),
                "web_path": f"/static/uploads/exports/{filename}"}
    except Exception as e:
        import traceback; traceback.print_exc()
        return {"success": False, "error": str(e)}


# ── XLSX ──────────────────────────────────────────────────────────────────────

def build_xlsx(template_type: str, data: dict, brand: dict = None) -> dict:
    """Build a branded Excel spreadsheet."""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter

        wb = openpyxl.Workbook()
        ws = wb.active

        primary_hex = "4F46E5"
        if brand:
            colors = json.loads(brand.get("brand_colors") or "[]")
            if colors:
                primary_hex = colors[0].lstrip("#")
        brand_name = brand.get("name", "Company") if brand else "Company"

        header_fill = PatternFill(start_color=primary_hex, end_color=primary_hex, fill_type="solid")
        alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF", size=11)
        title_font = Font(bold=True, color=primary_hex, size=14)
        thin_border = Border(
            left=Side(style='thin', color='E2E8F0'),
            right=Side(style='thin', color='E2E8F0'),
            top=Side(style='thin', color='E2E8F0'),
            bottom=Side(style='thin', color='E2E8F0'),
        )

        TEMPLATES = {
            "budget": _budget_template,
            "campaign_tracker": _campaign_tracker_template,
            "headcount_planner": _headcount_planner_template,
            "roi_calculator": _roi_calculator_template,
            "project_tracker": _project_tracker_template,
        }
        builder = TEMPLATES.get(template_type, _generic_template)
        builder(ws, data, brand_name, header_fill, header_font, title_font, alt_fill, thin_border)

        filename = f"spreadsheet_{uuid.uuid4().hex[:8]}.xlsx"
        filepath = config.EXPORT_DIR / filename
        wb.save(str(filepath))

        return {
            "success": True,
            "filename": filename,
            "filepath": str(filepath),
            "web_path": f"/static/uploads/exports/{filename}",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def _apply_header_row(ws, headers, row, header_fill, header_font, thin_border):
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col, value=h)
        cell.fill = header_fill
        cell.font = header_font
        if XlAlignment:
            cell.alignment = XlAlignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = thin_border


def _budget_template(ws, data, brand_name, hf, hfont, tfont, af, tb):
    ws.title = "Budget"
    ws['A1'] = f"{brand_name} — Annual Budget"
    ws['A1'].font = tfont
    ws['A2'] = data.get("fiscal_year", "FY 2025")
    categories = data.get("categories", ["Marketing", "Sales", "HR", "Tech", "Operations", "G&A"])
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Total"]
    _apply_header_row(ws, ["Category"] + months, 4, hf, hfont, tb)
    for i, cat in enumerate(categories, 5):
        ws.cell(row=i, column=1, value=cat).font = __import__('openpyxl').styles.Font(bold=True)
        for j in range(2, 14):
            ws.cell(row=i, column=j, value=0)
        # Total formula
        ws.cell(row=i, column=14, value=f"=SUM(B{i}:M{i})")
        if i % 2 == 0:
            for col in range(1, 15):
                ws.cell(row=i, column=col).fill = af
    ws.column_dimensions['A'].width = 20
    for col in range(2, 15):
        ws.column_dimensions[get_column_letter(col)].width = 10


def _campaign_tracker_template(ws, data, brand_name, hf, hfont, tfont, af, tb):
    ws.title = "Campaign Tracker"
    ws['A1'] = f"{brand_name} — Campaign Performance Tracker"
    ws['A1'].font = tfont
    headers = ["Campaign", "Platform", "Start Date", "End Date", "Budget", "Impressions", "Clicks", "CTR%", "Conversions", "Conv Rate%", "CPL", "ROI%", "Status"]
    _apply_header_row(ws, headers, 3, hf, hfont, tb)
    for i in range(4, 20):
        ws.cell(row=i, column=8, value=f"=IF(F{i}>0,G{i}/F{i}*100,0)")  # CTR
        ws.cell(row=i, column=10, value=f"=IF(G{i}>0,I{i}/G{i}*100,0)")  # Conv Rate
        ws.cell(row=i, column=11, value=f"=IF(I{i}>0,E{i}/I{i},0)")  # CPL
        if i % 2 == 0:
            for col in range(1, 14):
                ws.cell(row=i, column=col).fill = af
    ws.column_dimensions['A'].width = 22
    for col in range(2, 14):
        ws.column_dimensions[get_column_letter(col)].width = 13


def _headcount_planner_template(ws, data, brand_name, hf, hfont, tfont, af, tb):
    ws.title = "Headcount Planner"
    ws['A1'] = f"{brand_name} — Headcount Planner"
    ws['A1'].font = tfont
    headers = ["Department", "Role", "Level", "Status", "Open Date", "Target Hire Date", "Salary Range (Min)", "Salary Range (Max)", "Annual Cost", "Notes"]
    _apply_header_row(ws, headers, 3, hf, hfont, tb)
    for i in range(4, 30):
        ws.cell(row=i, column=9, value=f"=IF(H{i}>0,(G{i}+H{i})/2,0)")  # Avg cost
        if i % 2 == 0:
            for col in range(1, 11):
                ws.cell(row=i, column=col).fill = af
    ws.column_dimensions['A'].width = 18
    ws.column_dimensions['B'].width = 22
    for col in range(3, 11):
        ws.column_dimensions[get_column_letter(col)].width = 16


def _roi_calculator_template(ws, data, brand_name, hf, hfont, tfont, af, tb):
    ws.title = "ROI Calculator"
    ws['A1'] = f"{brand_name} — Marketing ROI Calculator"
    ws['A1'].font = tfont
    channels = data.get("channels", ["LinkedIn", "Google", "Meta", "Email", "SEO", "Events"])
    headers = ["Channel", "Monthly Spend (₹)", "Leads Generated", "CPL (₹)", "SQL Rate %", "SQLs", "Deal Close Rate %", "Deals Closed", "Avg Deal Value (₹)", "Revenue (₹)", "ROI %"]
    _apply_header_row(ws, headers, 3, hf, hfont, tb)
    for i, ch in enumerate(channels, 4):
        ws.cell(row=i, column=1, value=ch)
        ws.cell(row=i, column=4, value=f"=IF(C{i}>0,B{i}/C{i},0)")  # CPL
        ws.cell(row=i, column=6, value=f"=C{i}*E{i}/100")  # SQLs
        ws.cell(row=i, column=8, value=f"=F{i}*G{i}/100")  # Deals
        ws.cell(row=i, column=10, value=f"=H{i}*I{i}")  # Revenue
        ws.cell(row=i, column=11, value=f"=IF(B{i}>0,(J{i}-B{i})/B{i}*100,0)")  # ROI
        if i % 2 == 0:
            for col in range(1, 12):
                ws.cell(row=i, column=col).fill = af
    for col in range(1, 12):
        ws.column_dimensions[get_column_letter(col)].width = 18


def _project_tracker_template(ws, data, brand_name, hf, hfont, tfont, af, tb):
    ws.title = "Project Tracker"
    ws['A1'] = f"{brand_name} — Project Tracker"
    ws['A1'].font = tfont
    headers = ["#", "Task / Deliverable", "Owner", "Priority", "Status", "Start Date", "Due Date", "% Complete", "Dependencies", "Notes"]
    _apply_header_row(ws, headers, 3, hf, hfont, tb)
    for i in range(4, 50):
        ws.cell(row=i, column=1, value=i - 3)
        ws.cell(row=i, column=4, value="Medium")
        ws.cell(row=i, column=5, value="Not Started")
        ws.cell(row=i, column=8, value=0)
        if i % 2 == 0:
            for col in range(1, 11):
                ws.cell(row=i, column=col).fill = af
    ws.column_dimensions['B'].width = 30
    ws.column_dimensions['C'].width = 16
    ws.column_dimensions['J'].width = 25


def _generic_template(ws, data, brand_name, hf, hfont, tfont, af, tb):
    ws['A1'] = f"{brand_name} — Spreadsheet"
    ws['A1'].font = tfont
    if "headers" in data:
        _apply_header_row(ws, data["headers"], 3, hf, hfont, tb)
    if "rows" in data:
        for i, row in enumerate(data["rows"], 4):
            for j, val in enumerate(row, 1):
                ws.cell(row=i, column=j, value=val)
