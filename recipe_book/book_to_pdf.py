"""Compile a recipe book JSON definition into a single PDF."""

import tempfile
from pathlib import Path

from PIL import Image as PILImage
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    Flowable, HRFlowable, Image, NextPageTemplate, PageBreak, Paragraph,
    SimpleDocTemplate, Spacer,
)
from reportlab.platypus.tableofcontents import TableOfContents

from common import cli_parser, output_path_for, register_fonts, run_cli
from layouts import LAYOUTS, STANDARD, double_rule, pdf_text
from themes import CLASSIC, THEMES
from validation import (
    ROOT, load_json, load_library_recipe, recipe_reference_errors, require_valid,
    schema_errors,
)


class _FrontMatterEnd(Flowable):
    """Zero-size marker placed after the TOC so the document knows, on every
    build pass, how many front-matter pages precede the first content page —
    the TOC may grow beyond one page in a large book."""

    def wrap(self, availWidth, availHeight):
        """Take up no space."""
        return 0, 0

    def draw(self):
        """Draw nothing."""


# ── Custom document template ────────────────────────────────────────────────

class BookDocTemplate(SimpleDocTemplate):
    """SimpleDocTemplate extended with TOC registration and page numbering."""

    def __init__(self, *args, theme, layout, extra_templates=(), **kwargs):
        self._theme = theme
        self._layout = layout
        self._extra_templates = extra_templates  # the layout's book_page_templates
        self._front_matter_pages = None  # set when _FrontMatterEnd is laid out
        super().__init__(*args, **kwargs)

    def addPageTemplates(self, pageTemplates):
        super().addPageTemplates(pageTemplates)
        # After SimpleDocTemplate appends its First/Later single-column templates,
        # append the layout's recipe templates so pageTemplates[0] stays First.
        if any(t.id == "Later" for t in pageTemplates):
            for t in self._extra_templates:
                if not any(pt.id == t.id for pt in self.pageTemplates):
                    super().addPageTemplates([t])

    def handle_documentBegin(self):
        # Reset per build pass: multiBuild runs several passes and the TOC
        # (and therefore the front-matter page count) can change between them.
        self._front_matter_pages = None
        super().handle_documentBegin()

    def handle_pageEnd(self):
        front = self._front_matter_pages
        if front is not None and self.page > front:
            page_w = self._layout.page_size[0]
            c = self.canv
            c.saveState()
            c.setFont(self._theme.body_font, 9)
            c.setFillColor(self._theme.light)
            c.drawCentredString(
                page_w / 2,
                0.6 * inch,
                str(self.page - front),
            )
            c.restoreState()
        super().handle_pageEnd()

    def afterFlowable(self, flowable):
        if isinstance(flowable, _FrontMatterEnd):
            # The marker is the first flowable on the first content page.
            self._front_matter_pages = self.page - 1
            return
        if not isinstance(flowable, Paragraph):
            return
        style_name = flowable.style.name
        text = flowable.getPlainText()
        front = self._front_matter_pages or 0
        page = max(1, self.page - front)
        if style_name == "SectionDividerTitle":
            # The divider renders the title uppercased; use the original
            # string for the TOC rather than round-tripping through case
            # transforms (str.title() mangles apostrophes: GRANDMA'S →
            # Grandma'S).
            label = getattr(flowable, "toc_label", text)
            self.notify("TOCEntry", (0, pdf_text(label), page))
        elif style_name == "RecipeTitle":
            self.notify("TOCEntry", (1, pdf_text(text), page))


# ── Validation ─────────────────────────────────────────────────────────────

def validate_book(book, book_path):
    """
    Validate book data against the schema, check recipe file references,
    and validate each referenced recipe against the recipe schema.
    Returns a list of error strings; empty list means valid.
    """
    stems = [
        ref["file"]
        for section in book.get("sections", [])
        for ref in section.get("recipes", [])
    ]
    return schema_errors(book, "book", book_path) + recipe_reference_errors(stems)


# ── Extended styles ────────────────────────────────────────────────────────

def make_book_styles(base_styles, theme):
    """Add cover, TOC, and section-divider styles to the base recipe style dict."""
    styles = dict(base_styles)
    b = theme.body_size
    t = theme.title_size
    styles.update({
        "cover_title": ParagraphStyle(
            "CoverTitle",
            fontName=theme.body_font_bold,
            fontSize=t + 8,
            leading=t + 14,
            alignment=TA_CENTER,
            textColor=theme.text,
        ),
        "cover_subtitle": ParagraphStyle(
            "CoverSubtitle",
            fontName=theme.body_font_italic,
            fontSize=t - 12,
            leading=t - 6,
            alignment=TA_CENTER,
            textColor=theme.medium,
        ),
        "cover_description": ParagraphStyle(
            "CoverDescription",
            fontName=theme.body_font,
            fontSize=b + 0.5,
            leading=b + 5.5,
            alignment=TA_CENTER,
            textColor=theme.light,
        ),
        "cover_byline": ParagraphStyle(
            "CoverByline",
            fontName=theme.body_font,
            fontSize=b + 0.5,
            leading=b + 4.5,
            alignment=TA_CENTER,
            textColor=theme.text,
        ),
        "cover_edition": ParagraphStyle(
            "CoverEdition",
            fontName=theme.body_font_italic,
            fontSize=b - 1.5,
            leading=b + 2.5,
            alignment=TA_CENTER,
            textColor=theme.light,
        ),
        "toc_heading": ParagraphStyle(
            "TOCHeading",
            fontName=theme.body_font_bold,
            fontSize=t,
            leading=t + 6,
            alignment=TA_LEFT,
            textColor=theme.text,
        ),
        "section_divider_title": ParagraphStyle(
            "SectionDividerTitle",
            fontName=theme.body_font_bold,
            fontSize=t - 6,
            leading=t,
            alignment=TA_CENTER,
            textColor=theme.text,
            charSpace=3,
        ),
        "section_divider_desc": ParagraphStyle(
            "SectionDividerDesc",
            fontName=theme.body_font_italic,
            fontSize=b + 0.5,
            leading=b + 5.5,
            alignment=TA_CENTER,
            textColor=theme.light,
        ),
        "editorial_note": ParagraphStyle(
            "EditorialNote",
            fontName=theme.body_font_italic,
            fontSize=b + 0.5,
            leading=b + 5.5,
            alignment=TA_CENTER,
            textColor=theme.light,
        ),
    })
    return styles


# ── Image helpers ──────────────────────────────────────────────────────────

def _flatten_image(path):
    """Return a temp JPEG path with transparency composited onto white."""
    pil_img = PILImage.open(path).convert("RGBA")
    bg = PILImage.new("RGB", pil_img.size, (255, 255, 255))
    bg.paste(pil_img, mask=pil_img.split()[3])
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        bg.save(tmp, format="JPEG", quality=95)
    return tmp.name


# ── Cover page ─────────────────────────────────────────────────────────────

def cover_page(book, styles, theme, layout, cover_image_path=None):
    """Return flowables for the cover page followed by a PageBreak."""
    page_w, page_h = layout.page_size
    margin = theme.margin * inch
    story = []

    story.append(Spacer(1, (page_h * 0.28) - margin))
    story.append(Paragraph(pdf_text(book["title"]), styles["cover_title"]))
    story.extend(double_rule(theme, space_before=10, space_after=10))

    if "subtitle" in book:
        story.append(Paragraph(pdf_text(book["subtitle"]), styles["cover_subtitle"]))

    if "description" in book and book["description"] != book.get("title"):
        story.append(Spacer(1, 0.15 * inch))
        story.append(Paragraph(pdf_text(book["description"]), styles["cover_description"]))

    if cover_image_path:
        img = Image(cover_image_path)
        max_w = page_w - 2 * margin
        max_h = page_h * 0.28
        # Never upscale a small image past its natural size.
        scale = min(1.0, max_w / img.drawWidth, max_h / img.drawHeight)
        img.drawWidth *= scale
        img.drawHeight *= scale
        img.hAlign = "CENTER"
        story.append(Spacer(1, 0.25 * inch))
        story.append(img)
        story.append(Spacer(1, 0.25 * inch))
    else:
        story.append(Spacer(1, page_h * 0.3))

    if "author" in book:
        story.append(Paragraph(pdf_text(book["author"]), styles["cover_byline"]))

    edition_parts = []
    if "edition" in book:
        edition_parts.append(book["edition"])
    if "date" in book:
        edition_parts.append(book["date"][:4])
    if edition_parts:
        story.append(Spacer(1, 0.1 * inch))
        story.append(Paragraph(pdf_text("  ·  ".join(edition_parts)), styles["cover_edition"]))

    story.append(PageBreak())
    return story


# ── Table of contents page ──────────────────────────────────────────────────

def toc_page(styles, theme, layout):
    """Return flowables for the table of contents page followed by a PageBreak."""
    _, page_h = layout.page_size
    b = theme.body_size
    margin = theme.margin * inch

    toc = TableOfContents()
    toc.dotsMinLevel = 0
    toc.levelStyles = [
        ParagraphStyle(
            "TOCSection",
            fontName=theme.body_font_bold,
            fontSize=b,
            leading=b + 7,
            textColor=theme.text,
            spaceAfter=1,
        ),
        ParagraphStyle(
            "TOCRecipe",
            fontName=theme.body_font,
            fontSize=b - 0.5,
            leading=b + 5,
            textColor=theme.text,
            leftIndent=16,
        ),
    ]

    return [
        Spacer(1, (page_h * 0.15) - margin),
        Paragraph("Contents", styles["toc_heading"]),
        *double_rule(theme, space_before=8, space_after=20),
        toc,
        PageBreak(),
    ]


# ── Section divider ────────────────────────────────────────────────────────

def section_divider(section, styles, theme, layout, next_template=None):
    """Return flowables for a section break page followed by a PageBreak."""
    _, page_h = layout.page_size
    margin = theme.margin * inch
    story = []

    story.append(Spacer(1, (page_h * 0.42) - margin))
    title_para = Paragraph(pdf_text(section["title"].upper()), styles["section_divider_title"])
    title_para.toc_label = section["title"]  # original case for the TOC entry
    story.append(title_para)
    story.append(HRFlowable(width="60%", thickness=0.75, color=theme.accent,
                            spaceBefore=12, spaceAfter=0))

    if "description" in section:
        story.append(Spacer(1, 0.2 * inch))
        story.append(Paragraph(pdf_text(section["description"]), styles["section_divider_desc"]))

    if next_template:
        story.append(NextPageTemplate(next_template))
    story.append(PageBreak())
    return story


# ── Compiler ────────────────────────────────────────────────────────────────

def _book_doc(book, output_path, theme, layout, recipes):
    """Return the BookDocTemplate for book, with the layout's page templates."""
    margin = theme.margin * inch
    keywords = [k for k in (book.get("theme", ""), "cookbook", book.get("author", "")) if k]
    recipe_data = [
        (recipes[ref["file"]]["title"], ref.get("note"))
        for section in book["sections"] for ref in section["recipes"]
    ]
    return BookDocTemplate(
        str(output_path),
        theme=theme,
        layout=layout,
        extra_templates=layout.book_page_templates(theme, recipe_data),
        pagesize=layout.page_size,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title=book["title"],
        subject=book.get("theme", ""),
        author=book.get("author", ""),
        keywords=", ".join(keywords),
    )


def _book_recipe(ref, recipe, styles, theme, layout):
    """Return flowables for one book recipe, led by its editorial note if any."""
    text_width = layout.page_size[0] - 2 * (theme.margin * inch)
    note_flowables = []
    if ref.get("note"):
        note_flowables = [
            Paragraph(pdf_text(f'"{ref["note"]}"'), styles["editorial_note"]),
            Spacer(1, 0.15 * inch),
        ]
    recipe_story = layout.build_story(recipe, styles, text_width, theme)
    return layout.wrap_book_recipe(recipe_story, note_flowables)


def _book_body(book, recipes, styles, theme, layout):
    """Return flowables for each section's divider (if titled) and recipes,
    with the page breaks between them."""
    story = []
    recipe_idx = 0
    for section in book["sections"]:
        for r_idx, ref in enumerate(section["recipes"]):
            opens_divider = r_idx == 0 and section.get("title")
            if recipe_idx:  # break the page after the previous recipe
                if opens_divider:
                    story.extend(layout.section_divider_break())
                else:
                    story.extend(layout.book_page_break(recipe_idx))
            if opens_divider:
                story.extend(section_divider(
                    section, styles, theme, layout,
                    next_template=layout.recipe_first_template_name(recipe_idx),
                ))
            story.extend(_book_recipe(ref, recipes[ref["file"]], styles, theme, layout))
            recipe_idx += 1
    return story


def compile_book(book_path, output_dir, theme=CLASSIC, layout=STANDARD):
    """Compile a book JSON into a single PDF and return the output path."""
    register_fonts()

    book = load_json(book_path)
    require_valid(validate_book(book, book_path), "book")
    output_path = output_path_for(book_path, output_dir)

    # Load each referenced recipe once; validation already confirmed the
    # files exist and are well-formed.
    recipes = {
        ref["file"]: load_library_recipe(ref["file"])
        for section in book["sections"] for ref in section["recipes"]
    }
    doc = _book_doc(book, output_path, theme, layout, recipes)
    styles = make_book_styles(layout.make_styles(theme), theme)

    image_path = ROOT / book["cover_image"] if "cover_image" in book else None
    tmp_image = _flatten_image(image_path) if image_path and image_path.exists() else None
    try:
        doc.multiBuild([
            NextPageTemplate("Later"),  # cover and TOC use the single-column template
            *cover_page(book, styles, theme, layout, cover_image_path=tmp_image),
            *toc_page(styles, theme, layout),
            _FrontMatterEnd(),  # first content page starts here
            *_book_body(book, recipes, styles, theme, layout),
        ])
    finally:
        if tmp_image:
            Path(tmp_image).unlink(missing_ok=True)
    return output_path


# ── CLI ─────────────────────────────────────────────────────────────────────

def main():
    """Entry point."""
    args = cli_parser("Compile a recipe book JSON into a PDF.", "book").parse_args()
    run_cli(compile_book, args.path, args.output_dir,
            theme=THEMES[args.theme], layout=LAYOUTS[args.layout])


if __name__ == "__main__":
    main()
