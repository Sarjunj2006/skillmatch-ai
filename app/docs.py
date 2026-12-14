"""File helpers: resume upload -> text, and resume JSON -> DOCX."""
import io

import pdfplumber
from docx import Document
from docx.shared import Inches, Pt


def extract_text(filename: str, data: bytes) -> str:
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return "\n".join((p.extract_text() or "") for p in pdf.pages).strip()
    if name.endswith(".docx"):
        doc = Document(io.BytesIO(data))
        lines = [p.text for p in doc.paragraphs]
        for t in doc.tables:
            for row in t.rows:
                lines.append(" | ".join(c.text for c in row.cells))
        return "\n".join(lines).strip()
    if name.endswith((".txt", ".md")):
        return data.decode("utf-8", errors="ignore").strip()
    raise ValueError("Unsupported file type. Upload a PDF, DOCX or TXT file.")


def build_docx(p: dict) -> bytes:
    """Simple single-column, ATS-friendly resume."""
    d = Document()
    sec = d.sections[0]
    sec.left_margin = sec.right_margin = Inches(0.75)
    sec.top_margin = sec.bottom_margin = Inches(0.6)
    normal = d.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)

    def para(text="", bold=False, size=None, space_after=2):
        para_ = d.add_paragraph()
        run = para_.add_run(text)
        run.bold = bold
        if size:
            run.font.size = Pt(size)
        para_.paragraph_format.space_after = Pt(space_after)
        return para_

    def heading(text):
        h = para(text.upper(), bold=True, size=11, space_after=2)
        h.paragraph_format.space_before = Pt(8)

    def bullet(text):
        b = d.add_paragraph(text, style="List Bullet")
        b.paragraph_format.space_after = Pt(1)

    para(p.get("name", ""), bold=True, size=18, space_after=0)
    contact = [x for x in [p.get("email"), p.get("phone"), p.get("location"), *p.get("links", [])] if x]
    if contact:
        para("  |  ".join(contact), space_after=4)

    if p.get("summary"):
        heading("Summary")
        para(p["summary"])
    if p.get("skills"):
        heading("Skills")
        para(", ".join(p["skills"]))
    if p.get("experience"):
        heading("Experience")
        for e in p["experience"]:
            head = " — ".join(x for x in [e.get("title"), e.get("company")] if x)
            if e.get("dates"):
                head += f"   ({e['dates']})"
            para(head, bold=True, space_after=1)
            for b in e.get("bullets", []):
                bullet(b)
    if p.get("projects"):
        heading("Projects")
        for pr in p["projects"]:
            para(pr.get("name", ""), bold=True, space_after=1)
            for b in pr.get("bullets", []):
                bullet(b)
    if p.get("education"):
        heading("Education")
        for ed in p["education"]:
            line = ", ".join(x for x in [ed.get("degree"), ed.get("school")] if x)
            if ed.get("dates"):
                line += f"  ({ed['dates']})"
            para(line)
    if p.get("certifications"):
        heading("Certifications")
        for c in p["certifications"]:
            bullet(c)

    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
