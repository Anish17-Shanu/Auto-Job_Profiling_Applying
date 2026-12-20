from io import BytesIO
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

from app.engine.tailoring import BULLET_PATTERN, TailoredResume

ACCENT = colors.HexColor("#0f766e")
INK = colors.HexColor("#111827")
MUTED = colors.HexColor("#4b5563")


def _pdf_styles() -> dict[str, ParagraphStyle]:
    return {
        "name": ParagraphStyle("Name", fontName="Helvetica-Bold", fontSize=19, leading=22, textColor=INK, spaceAfter=2),
        "headline": ParagraphStyle("Headline", fontName="Helvetica", fontSize=10.5, leading=14, textColor=ACCENT, spaceAfter=2),
        "contact": ParagraphStyle("Contact", fontName="Helvetica", fontSize=8.8, leading=12, textColor=MUTED, spaceAfter=6),
        "section": ParagraphStyle("Section", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=ACCENT, spaceBefore=10, spaceAfter=3),
        "body": ParagraphStyle("Body", fontName="Helvetica", fontSize=9.6, leading=13.2, textColor=INK, alignment=TA_LEFT),
        "bullet": ParagraphStyle("Bullet", fontName="Helvetica", fontSize=9.6, leading=13.2, textColor=INK, leftIndent=12, bulletIndent=2, spaceAfter=1),
    }


def _pdf_paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(_pdf_text(text)), style)


def _pdf_text(value: str) -> str:
    return (value or "").encode("latin-1", "replace").decode("latin-1")


def render_resume_pdf(resume: TailoredResume) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=LETTER,
        leftMargin=0.7 * inch,
        rightMargin=0.7 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"{resume.full_name} - Resume",
        author=resume.full_name,
    )
    styles = _pdf_styles()
    story = [
        _pdf_paragraph(resume.full_name, styles["name"]),
        _pdf_paragraph(resume.headline, styles["headline"]),
        _pdf_paragraph(resume.contact_line, styles["contact"]),
        HRFlowable(width="100%", thickness=0.7, color=ACCENT, spaceBefore=2, spaceAfter=2),
        _pdf_paragraph("PROFESSIONAL SUMMARY", styles["section"]),
        _pdf_paragraph(resume.summary, styles["body"]),
        _pdf_paragraph("CORE SKILLS", styles["section"]),
        _pdf_paragraph(resume.skills_line, styles["body"]),
    ]
    for section in resume.sections:
        story.append(_pdf_paragraph(section.heading, styles["section"]))
        for line in section.lines:
            stripped = line.lstrip("-*•●▪◦ ").strip()
            if not stripped:
                continue
            if BULLET_PATTERN.match(line):
                story.append(Paragraph(escape(_pdf_text(stripped)), styles["bullet"], bulletText="•"))
            else:
                story.append(_pdf_paragraph(stripped, styles["body"]))
    story.append(Spacer(1, 6))
    doc.build(story)
    return buffer.getvalue()


def render_cover_letter_pdf(text: str, candidate_name: str) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=LETTER,
        leftMargin=1.0 * inch,
        rightMargin=1.0 * inch,
        topMargin=0.9 * inch,
        bottomMargin=0.9 * inch,
        title=f"{candidate_name} - Cover Letter",
        author=candidate_name,
    )
    letter_style = ParagraphStyle("Letter", fontName="Helvetica", fontSize=10.5, leading=15, textColor=INK, spaceAfter=10)
    story = []
    for block in text.strip().split("\n\n"):
        for line in block.splitlines():
            if line.strip():
                story.append(Paragraph(escape(_pdf_text(line.strip())), letter_style))
    doc.build(story)
    return buffer.getvalue()


def render_resume_docx(resume: TailoredResume) -> bytes:
    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.6)
    section.bottom_margin = Inches(0.6)
    section.left_margin = Inches(0.75)
    section.right_margin = Inches(0.75)
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)

    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run(resume.full_name)
    run.bold = True
    run.font.size = Pt(20)

    headline = document.add_paragraph()
    headline.alignment = WD_ALIGN_PARAGRAPH.CENTER
    head_run = headline.add_run(resume.headline)
    head_run.font.color.rgb = RGBColor(0x0F, 0x76, 0x6E)
    head_run.font.size = Pt(11)

    contact = document.add_paragraph()
    contact.alignment = WD_ALIGN_PARAGRAPH.CENTER
    contact_run = contact.add_run(resume.contact_line)
    contact_run.font.size = Pt(9)
    contact_run.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

    def heading(value: str) -> None:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(10)
        paragraph.paragraph_format.space_after = Pt(3)
        run = paragraph.add_run(value)
        run.bold = True
        run.font.size = Pt(10)
        run.font.color.rgb = RGBColor(0x0F, 0x76, 0x6E)

    heading("PROFESSIONAL SUMMARY")
    document.add_paragraph(resume.summary)
    heading("CORE SKILLS")
    document.add_paragraph(resume.skills_line)

    for item in resume.sections:
        heading(item.heading)
        for line in item.lines:
            stripped = line.lstrip("-*•●▪◦ ").strip()
            if not stripped:
                continue
            if BULLET_PATTERN.match(line):
                document.add_paragraph(stripped, style="List Bullet")
            else:
                document.add_paragraph(stripped)

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def render_cover_letter_docx(text: str) -> bytes:
    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    for block in text.strip().split("\n\n"):
        for line in block.splitlines():
            if line.strip():
                document.add_paragraph(line.strip())
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()
