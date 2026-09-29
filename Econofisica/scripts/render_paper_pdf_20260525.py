"""
Renderiza PAPER_ECONOFISICA_V2_20260525.md em PDF acadêmico.
Usa reportlab.platypus com estilos academic-paper.
"""
import re
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER, TA_LEFT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle,
)
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT = Path(__file__).resolve().parent.parent
MD_PATH = ROOT / "docs" / "PAPER_ECONOFISICA_V2_20260525.md"
PDF_PATH = ROOT / "docs" / "PAPER_ECONOFISICA_V2_20260525.pdf"

# ── Estilos ─────────────────────────────────────────────────────────────────────
styles = getSampleStyleSheet()

title_style = ParagraphStyle(
    name="Title", parent=styles["Title"],
    fontSize=15, leading=20, spaceAfter=14, alignment=TA_CENTER,
    fontName="Helvetica-Bold",
)
author_style = ParagraphStyle(
    name="Author", parent=styles["Normal"],
    fontSize=10, leading=14, alignment=TA_CENTER, spaceAfter=18,
    fontName="Helvetica-Oblique",
)
abstract_label_style = ParagraphStyle(
    name="AbstractLabel", parent=styles["Heading2"],
    fontSize=11, leading=14, fontName="Helvetica-Bold", spaceAfter=4,
    spaceBefore=10,
)
abstract_style = ParagraphStyle(
    name="Abstract", parent=styles["BodyText"],
    fontSize=9.5, leading=13.5, alignment=TA_JUSTIFY,
    leftIndent=10, rightIndent=10, spaceAfter=14,
    fontName="Helvetica",
)
keywords_style = ParagraphStyle(
    name="Keywords", parent=styles["BodyText"],
    fontSize=9, leading=12, alignment=TA_JUSTIFY,
    leftIndent=10, rightIndent=10, spaceAfter=10,
    fontName="Helvetica-Oblique",
)
h1_style = ParagraphStyle(
    name="H1", parent=styles["Heading1"],
    fontSize=13, leading=17, fontName="Helvetica-Bold",
    spaceAfter=8, spaceBefore=16, keepWithNext=True,
)
h2_style = ParagraphStyle(
    name="H2", parent=styles["Heading2"],
    fontSize=11, leading=15, fontName="Helvetica-Bold",
    spaceAfter=6, spaceBefore=10, keepWithNext=True,
)
h3_style = ParagraphStyle(
    name="H3", parent=styles["Heading3"],
    fontSize=10.5, leading=14, fontName="Helvetica-BoldOblique",
    spaceAfter=4, spaceBefore=8, keepWithNext=True,
)
body_style = ParagraphStyle(
    name="Body", parent=styles["BodyText"],
    fontSize=10, leading=14, alignment=TA_JUSTIFY,
    fontName="Helvetica", spaceAfter=6,
    firstLineIndent=14,
)
body_noindent_style = ParagraphStyle(
    name="BodyNI", parent=body_style,
    firstLineIndent=0,
)
equation_style = ParagraphStyle(
    name="Equation", parent=styles["Normal"],
    fontSize=10, leading=14, alignment=TA_CENTER,
    leftIndent=30, rightIndent=30,
    fontName="Helvetica-Oblique",
    spaceBefore=4, spaceAfter=4,
)
list_style = ParagraphStyle(
    name="List", parent=body_style,
    leftIndent=18, firstLineIndent=0, spaceAfter=4,
)
ref_style = ParagraphStyle(
    name="Ref", parent=styles["BodyText"],
    fontSize=9, leading=12, alignment=TA_JUSTIFY,
    leftIndent=18, firstLineIndent=-18, spaceAfter=4,
    fontName="Helvetica",
)


# ── Conversores de markdown ────────────────────────────────────────────────────


def md_inline_to_rl(s: str) -> str:
    """Converte markdown inline simples para reportlab XML markup."""
    # Escape XML
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # Restore allowed XML tags
    # **bold**
    s = re.sub(r"\*\*([^*]+?)\*\*", r"<b>\1</b>", s)
    # *italic* — só quando isolado
    s = re.sub(r"(?<![\*\w])\*([^*\n]+?)\*(?!\*)", r"<i>\1</i>", s)
    # `code`
    s = re.sub(r"`([^`]+?)`", r'<font face="Courier" size="9">\1</font>', s)
    # Links [text](url) → text
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    return s


def is_equation_line(line: str) -> bool:
    """Heurística pra detectar linhas de equação (indentadas com 2-4 espaços
    e contendo símbolos matemáticos)."""
    if not line.startswith("  "):
        return False
    s = line.strip()
    return bool(re.search(r"[=≈≤≥√Σπω∈→·²³−]", s) and len(s) > 5 and "·" in s + "·")


def render_md_to_pdf():
    md = MD_PATH.read_text(encoding="utf-8")
    lines = md.split("\n")

    doc = SimpleDocTemplate(
        str(PDF_PATH), pagesize=A4,
        leftMargin=2.2 * cm, rightMargin=2.2 * cm,
        topMargin=2.0 * cm, bottomMargin=2.0 * cm,
        title="Econofísica v2 — Paper Técnico",
        author="Felipe Tilki",
    )

    story = []
    in_abstract = False
    in_references = False
    in_keywords = False
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # ── Title (primeiro H1) ──
        if line.startswith("# ") and not story:
            title_text = line[2:].strip()
            story.append(Paragraph(md_inline_to_rl(title_text), title_style))
            i += 1
            # próxima linha em branco
            while i < len(lines) and not lines[i].strip():
                i += 1
            # author line (negrito + data)
            if i < len(lines) and lines[i].startswith("**"):
                story.append(Paragraph(md_inline_to_rl(lines[i].strip()), author_style))
                i += 1
            continue

        # ── horizontal rule (---) ──
        if stripped == "---":
            story.append(Spacer(1, 6))
            i += 1
            continue

        # ── headers ──
        if line.startswith("## "):
            header = line[3:].strip()
            in_references = (header == "Referências")
            story.append(Paragraph(md_inline_to_rl(header), h1_style))
            i += 1
            continue

        if line.startswith("### "):
            story.append(Paragraph(md_inline_to_rl(line[4:].strip()), h2_style))
            i += 1
            continue

        # ── Resumo / Abstract ──
        if stripped == "## Resumo":
            i += 1
            continue
        if line.startswith("**Palavras-chave**:"):
            txt = line.replace("**Palavras-chave**:", "<b>Palavras-chave:</b>")
            story.append(Paragraph(md_inline_to_rl(txt).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>"), keywords_style))
            i += 1
            continue

        # ── Linhas em branco ──
        if not stripped:
            i += 1
            continue

        # ── Listas com - ──
        if stripped.startswith("- "):
            item = stripped[2:].strip()
            story.append(Paragraph(f"• {md_inline_to_rl(item)}", list_style))
            i += 1
            continue

        # ── Equação centralizada (linhas indentadas com 2 espaços e símbolos) ──
        if line.startswith("  ") and is_equation_line(line):
            story.append(Paragraph(md_inline_to_rl(stripped), equation_style))
            i += 1
            continue

        # ── Referências: cada parágrafo é uma ref isolada ──
        if in_references and stripped:
            # Reúne multi-linha pertencente à mesma ref (até próxima linha em branco)
            ref_buf = [stripped]
            j = i + 1
            while j < len(lines) and lines[j].strip() and not lines[j].startswith("##"):
                ref_buf.append(lines[j].strip())
                j += 1
            story.append(Paragraph(md_inline_to_rl(" ".join(ref_buf)), ref_style))
            i = j
            continue

        # ── Parágrafo normal ──
        # Reúne linhas até próxima em branco ou estrutura
        buf = [stripped]
        j = i + 1
        while j < len(lines):
            nxt = lines[j].rstrip()
            if not nxt.strip(): break
            if nxt.startswith("#") or nxt.startswith("- ") or nxt.strip() == "---":
                break
            if nxt.startswith("  ") and is_equation_line(nxt):
                break
            buf.append(nxt.strip())
            j += 1
        paragraph_text = " ".join(buf)
        story.append(Paragraph(md_inline_to_rl(paragraph_text), body_style))
        i = j

    # Build
    doc.build(story)
    return PDF_PATH


if __name__ == "__main__":
    out = render_md_to_pdf()
    print(f"PDF gerado: {out}")
    print(f"Tamanho: {out.stat().st_size:,} bytes")
    # Page count
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(out))
        print(f"Páginas: {len(reader.pages)}")
    except Exception as e:
        print(f"(pypdf não disponível: {e})")
    # Word count do markdown
    words = len(MD_PATH.read_text(encoding="utf-8").split())
    print(f"Palavras MD: {words:,}")
