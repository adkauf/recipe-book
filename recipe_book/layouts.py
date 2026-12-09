"""Page layout strategies for recipe PDFs."""

from abc import ABC, abstractmethod
from xml.sax.saxutils import escape

from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate, Frame, FrameBreak, HRFlowable, NextPageTemplate,
    PageBreak, PageTemplate, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

_FrameBreakType = type(FrameBreak())

FALLBACK_FONT = "DejaVuSerif"


def is_fallback_char(ch):
    """True for Unicode Number Forms (U+2150–U+218F, e.g. ⅓ ⅛), which the
    body fonts mostly lack and pdf_text renders in FALLBACK_FONT."""
    return 0x2150 <= ord(ch) <= 0x218F


def pdf_text(text):
    """Make arbitrary JSON text safe for a Platypus Paragraph.

    Escapes XML special characters (Paragraph parses its text as mini-XML, so
    unescaped input like 'heat to 350<F' is a syntax error and '<b>…</b>'
    silently becomes formatting), then wraps fallback characters (see
    is_fallback_char) in a font tag.
    """
    text = escape(text)
    if not any(is_fallback_char(ch) for ch in text):
        return text
    return "".join(
        f'<font face="{FALLBACK_FONT}">{ch}</font>' if is_fallback_char(ch) else ch
        for ch in text
    )


# ── Shared rendering utilities ──────────────────────────────────────────────
# Module-level helpers any layout can call as building blocks.

def double_rule(theme, space_before=0, space_after=0):
    """Thick-over-thin accent rules, as drawn under titles."""
    return [
        HRFlowable(width="100%", thickness=2, color=theme.accent,
                   spaceBefore=space_before, spaceAfter=3),
        HRFlowable(width="100%", thickness=0.5, color=theme.accent,
                   spaceBefore=0, spaceAfter=space_after),
    ]


def section_heading(label, styles, theme):
    """Labelled section break with a thin accent rule."""
    return [
        Spacer(1, 0.3 * inch),
        Paragraph(label.upper(), styles["section_header"]),
        HRFlowable(width="100%", thickness=0.75, color=theme.accent, spaceBefore=4, spaceAfter=0),
        Spacer(1, 0.12 * inch),
    ]


def component_subheading(label, styles):
    """Italic sub-header for a named component within a section.

    No leading spacer: callers that stack multiple components add the gap
    between sections themselves, so the first header in a frame sits flush
    at the top instead of getting extra top padding no other frame content
    has (e.g. the meta line, which starts flush in the facing column).
    """
    return [
        Paragraph(pdf_text(label), styles["component_header"]),
        Spacer(1, 0.06 * inch),
    ]


def ingredient_table(ingredients, styles, text_width, qty_col=1.4 * inch):
    """Two-column table: right-aligned qty | left-aligned name + note."""
    name_col = text_width - qty_col

    rows = []
    for ing in ingredients:
        amt = ing.get("amount", {})
        if "descriptor" in amt:
            qty = amt["descriptor"]
        else:
            qty = amt.get("quantity", "")
            if "unit" in amt:
                qty += f' {amt["unit"]}'
        name = ing["name"]
        if "preparation" in ing:
            name += f", {ing['preparation']}"

        qty_cell = Paragraph(pdf_text(qty), styles["ingredient_qty"])
        name_cell = Paragraph(pdf_text(name), styles["ingredient_name"])

        if "note" in ing:
            name_content = [name_cell, Paragraph(pdf_text(ing["note"]), styles["ingredient_note"])]
        else:
            name_content = name_cell

        rows.append([qty_cell, name_content])

    table = Table(rows, colWidths=[qty_col, name_col], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (0, -1), 8),
    ]))
    return table


def variations_table(variations, styles, text_width):
    """Two-column table: italic accent ingredient | substitute text."""
    ing_col = 1.4 * inch
    text_col = text_width - ing_col

    rows = [
        [
            Paragraph(pdf_text(v["ingredient"]), styles["variation_ingredient"]),
            Paragraph(pdf_text(v["substitute"]), styles["variation_text"]),
        ]
        for v in variations
    ]

    table = Table(rows, colWidths=[ing_col, text_col], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (0, -1), 8),
    ]))
    return table


def instruction_table(instructions, styles, text_width):
    """Two-column table: accent step number | body text.

    Used by single-column layouts where the table renders at a known fixed
    width. Side-by-side uses :func:`instruction_lines` instead so steps can
    re-wrap when they cross from the narrow right column onto a full-page
    overflow frame.
    """
    num_col = 0.3 * inch
    body_col = text_width - num_col

    rows = [
        [
            Paragraph(str(i), styles["step_num"]),
            Paragraph(pdf_text(step["step"]), styles["step_body"]),
        ]
        for i, step in enumerate(instructions, start=1)
    ]

    table = Table(rows, colWidths=[num_col, body_col], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (0, -1), 6),
    ]))
    return table


def variations_lines(variations, styles, theme):
    """Variations as inline-labeled paragraphs that reflow per frame width.

    Each variation is one Paragraph: italic-accent ingredient name, em-dash
    separator, then the substitute text. Side-by-side uses this so variations
    that overflow the right column reflow to the wider body frame.
    """
    accent = theme.accent.hexval().replace("0x", "#")
    italic = theme.body_font_italic
    items = []
    for v in variations:
        label = (
            f'<font name="{italic}" color="{accent}">'
            f'{pdf_text(v["ingredient"])}</font>'
        )
        text = f'{label} — {pdf_text(v["substitute"])}'
        items.append(Paragraph(text, styles["variation_line"]))
    return items


def instruction_lines(instructions, styles):
    """Numbered instructions as individual paragraphs.

    Each step is a separate Paragraph with a hanging-indent bullet for the
    step number. Unlike :func:`instruction_table`, these flowables re-wrap to
    whatever frame they are placed in — so steps that overflow from a narrow
    column onto a full-page-width page will reflow to the wider frame.
    """
    return [
        Paragraph(
            pdf_text(step["step"]),
            styles["step_line"],
            bulletText=f'{i}.',
        )
        for i, step in enumerate(instructions, start=1)
    ]


def notes_list(notes, styles):
    """Bulleted paragraphs for recipe-level notes."""
    return [Paragraph(pdf_text(f"· {note}"), styles["note_item"]) for note in notes]


def source_line(source):
    """Format a structured source into a single attribution sentence."""
    credit = ", ".join(
        part
        for part in (
            source.get("author"),
            source.get("name") or source.get("url"),
            f"p. {source['page']}" if source.get("page") else None,
            source.get("date"),
        )
        if part
    )
    lead = "Adapted from" if source.get("adapted") else "Recipe from"
    return f"{lead} {credit}."


def recipe_endnotes(recipe):
    """Endnotes for a recipe, with the attribution line appended when sourced."""
    endnotes = list(recipe.get("endnotes", []))
    if recipe.get("source"):
        endnotes.append(source_line(recipe["source"]))
    return endnotes


def recipe_meta_parts(recipe):
    """Build the meta-line strings: servings, yield, cuisine, method, time."""
    parts = []
    if "servings" in recipe:
        parts.append(f"Serves {recipe['servings']}")
    if "serving_size" in recipe:
        parts.append(recipe["serving_size"])
    if "yield" in recipe:
        parts.append(f"Yield: {recipe['yield']}")
    if "cuisine" in recipe:
        parts.append(recipe["cuisine"])
    if "method" in recipe:
        parts.append(", ".join(recipe["method"]).title())

    time = recipe.get("time")
    if time:
        if "total" in time:
            parts.append(f"Total: {time['total']}")
        else:
            breakdown = []
            if "prep" in time:
                breakdown.append(f"Prep {time['prep']}")
            if "inactive" in time:
                breakdown.append(f"Inactive {time['inactive']}")
            if "cook" in time:
                breakdown.append(f"Cook {time['cook']}")
            if breakdown:
                parts.append(" + ".join(breakdown))

    return parts


# ── Layout base class ───────────────────────────────────────────────────────

class Layout(ABC):
    """
    Abstract base for a page layout strategy.

    Subclasses control page size, the full style dictionary, and how recipe
    content is assembled into a list of Platypus flowables. The shared
    utilities above are available as building blocks but are not required.
    """

    name: str = ""
    page_size: tuple = LETTER

    def make_styles(self, theme) -> dict:
        """
        Return the complete style dict for this layout + theme combination.
        Override to add, replace, or remove styles for a different layout.
        """
        b = theme.body_size
        t = theme.title_size
        return {
            "title": ParagraphStyle(
                "RecipeTitle",
                fontName=theme.body_font_bold,
                fontSize=t,
                leading=t + 6,
                alignment=TA_CENTER,
                textColor=theme.text,
                spaceAfter=8,
            ),
            "meta": ParagraphStyle(
                "RecipeMeta",
                fontName=theme.body_font_italic,
                fontSize=b - 0.5,
                leading=b + 3.5,
                alignment=TA_CENTER,
                textColor=theme.light,
            ),
            "section_header": ParagraphStyle(
                "RecipeSectionHeader",
                fontName=theme.header_font_bold,
                fontSize=b - 2.5,
                leading=b - 0.5,
                alignment=TA_LEFT,
                textColor=theme.text,
                charSpace=2.5,
            ),
            "ingredient_qty": ParagraphStyle(
                "RecipeIngredientQty",
                fontName=theme.body_font,
                fontSize=b,
                leading=b + 4.5,
                alignment=TA_RIGHT,
                textColor=theme.light,
            ),
            "ingredient_name": ParagraphStyle(
                "RecipeIngredientName",
                fontName=theme.body_font,
                fontSize=b,
                leading=b + 4.5,
                alignment=TA_LEFT,
                textColor=theme.text,
            ),
            "ingredient_note": ParagraphStyle(
                "RecipeIngredientNote",
                fontName=theme.body_font_italic,
                fontSize=b - 1.5,
                leading=b + 1.5,
                alignment=TA_LEFT,
                textColor=theme.light,
            ),
            "step_num": ParagraphStyle(
                "RecipeStepNum",
                fontName=theme.body_font_bold,
                fontSize=b + 0.5,
                leading=b + 5.5,
                alignment=TA_CENTER,
                textColor=theme.accent,
            ),
            "step_body": ParagraphStyle(
                "RecipeStepBody",
                fontName=theme.body_font,
                fontSize=b + 0.5,
                leading=b + 5.5,
                alignment=TA_LEFT,
                textColor=theme.text,
            ),
            "component_header": ParagraphStyle(
                "RecipeComponentHeader",
                fontName=theme.body_font_italic,
                fontSize=b + 0.5,
                leading=b + 3.5,
                alignment=TA_LEFT,
                textColor=theme.accent,
            ),
            "variation_ingredient": ParagraphStyle(
                "RecipeVariationIngredient",
                fontName=theme.body_font_italic,
                fontSize=b,
                leading=b + 4.5,
                alignment=TA_RIGHT,
                textColor=theme.accent,
            ),
            "variation_text": ParagraphStyle(
                "RecipeVariationText",
                fontName=theme.body_font,
                fontSize=b,
                leading=b + 4.5,
                alignment=TA_LEFT,
                textColor=theme.text,
            ),
            "note_item": ParagraphStyle(
                "RecipeNoteItem",
                fontName=theme.body_font_italic,
                fontSize=b - 0.5,
                leading=b + 3.5,
                alignment=TA_LEFT,
                textColor=theme.light,
                spaceBefore=3,
            ),
        }

    def make_doc(self, filename, theme, **kwargs):
        """Create and return the document template for this layout."""
        kwargs.pop("recipe_title", None)  # consumed by layouts that need it; ignored here
        margin = theme.margin * inch
        return SimpleDocTemplate(
            filename,
            pagesize=self.page_size,
            leftMargin=margin,
            rightMargin=margin,
            topMargin=margin,
            bottomMargin=margin,
            **kwargs,
        )

    def book_page_templates(self, theme, recipe_data):
        """Return the page templates a book needs beyond the default single
        column. recipe_data lists (title, note_or_None) for every recipe in
        book order."""
        del theme, recipe_data  # the default single column is enough
        return []

    def wrap_book_recipe(self, story, note_flowables=None):
        """Wrap a per-recipe story for the book context.
        note_flowables, if provided, are prepended before the recipe content."""
        if note_flowables:
            return list(note_flowables) + list(story)
        return story

    def recipe_first_template_name(self, recipe_idx):
        """Return the page template for the first page of the book's
        recipe_idx-th recipe; None (the default) keeps the current one."""
        del recipe_idx  # every recipe shares the default template

    def book_page_break(self, next_recipe_idx):
        """Return flowables for a page break between recipes in a book."""
        del next_recipe_idx  # every recipe shares the default template
        return [PageBreak()]

    def section_divider_break(self):
        """Return flowables for a page break before a section divider."""
        return [PageBreak()]

    @abstractmethod
    def build_story(self, recipe, styles, text_width, theme) -> list:
        """Assemble and return the full list of Platypus flowables for a recipe."""


# ── Standard layout ─────────────────────────────────────────────────────────

class StandardLayout(Layout):
    """
    Single-column layout on LETTER paper.
    Ingredients and instructions stacked, qty|name two-column table.
    """

    name = "standard"
    page_size = LETTER

    def build_story(self, recipe, styles, text_width, theme):
        story = []

        story.append(Paragraph(pdf_text(recipe["title"]), styles["title"]))
        story.extend(double_rule(theme, space_after=8))

        meta_parts = recipe_meta_parts(recipe)
        if meta_parts:
            story.append(Paragraph(pdf_text("  ·  ".join(meta_parts)), styles["meta"]))

        components = recipe["components"]
        use_headers = any(c.get("title") for c in components)

        story.extend(section_heading("Ingredients", styles, theme))
        for component in components:
            if use_headers and component.get("title") and component.get("ingredients"):
                story.extend(component_subheading(component["title"], styles))
            if component.get("ingredients"):
                story.append(ingredient_table(component["ingredients"], styles, text_width))
                if use_headers:
                    story.append(Spacer(1, 0.08 * inch))

        story.extend(section_heading("Instructions", styles, theme))
        for i, component in enumerate(components):
            if use_headers and component.get("title") and component.get("instructions"):
                story.extend(component_subheading(component["title"], styles))
            if component.get("instructions"):
                story.append(instruction_table(component["instructions"], styles, text_width))
                if use_headers and i < len(components) - 1:
                    story.append(Spacer(1, 0.15 * inch))

        if recipe.get("variations"):
            story.extend(section_heading("Variations", styles, theme))
            story.append(variations_table(recipe["variations"], styles, text_width))

        if recipe.get("notes"):
            story.extend(section_heading("Notes", styles, theme))
            story.extend(notes_list(recipe["notes"], styles))

        endnotes = recipe_endnotes(recipe)
        if endnotes:
            story.extend(section_heading("Endnotes", styles, theme))
            story.extend(notes_list(endnotes, styles))

        return story


# ── Side-by-side layout ─────────────────────────────────────────────────────

class SideBySideLayout(Layout):
    """
    Two-column layout on LETTER paper using ReportLab Frames.

    Page 1: full-width title frame at top, then left (ingredients) and right
    (instructions) frames side by side.  Any overflow continues on subsequent
    pages in a single full-page-width frame.
    """

    name = "sidebyside"
    page_size = LETTER

    _LEFT_FRAC = 0.38
    _COL_GAP = 0.2 * inch
    _SECTION_GAP = 0.2 * inch  # gap between components within a column
    _HANG = 16  # hanging-indent points (~3 chars at body size)

    def make_styles(self, theme):
        styles = super().make_styles(theme)
        b = theme.body_size
        h = self._HANG
        styles["meta"] = ParagraphStyle(
            "RecipeMeta",
            fontName=theme.body_font_italic,
            fontSize=b - 0.5,
            leading=b + 3.5,
            alignment=TA_LEFT,
            textColor=theme.light,
            spaceAfter=6,
        )
        styles["ingredient_line"] = ParagraphStyle(
            "RecipeIngredientLine",
            fontName=theme.body_font,
            fontSize=b,
            leading=b + 4,
            alignment=TA_LEFT,
            textColor=theme.text,
            leftIndent=h,
            firstLineIndent=-h,
            spaceAfter=1,
        )
        styles["ingredient_note_line"] = ParagraphStyle(
            "RecipeIngredientNoteLine",
            fontName=theme.body_font_italic,
            fontSize=b - 1.5,
            leading=b + 1.5,
            alignment=TA_LEFT,
            textColor=theme.light,
            leftIndent=h,
            spaceAfter=3,
        )
        # Numbered instruction line: hanging-indent paragraph that reflows per
        # frame width. The bullet (step number) sits at column 0 in accent
        # color; body text starts at leftIndent and continuation lines align
        # under the body.
        step_indent = 0.3 * inch
        styles["step_line"] = ParagraphStyle(
            "RecipeStepLine",
            fontName=theme.body_font,
            fontSize=b + 0.5,
            leading=b + 5.5,
            alignment=TA_LEFT,
            textColor=theme.text,
            leftIndent=step_indent,
            bulletIndent=0,
            bulletFontName=theme.body_font_bold,
            bulletFontSize=b + 0.5,
            bulletColor=theme.accent,
            spaceAfter=10,
        )
        # Variation line: italic-accent ingredient inline with body text.
        # Single paragraph per variation so it reflows on overflow.
        styles["variation_line"] = ParagraphStyle(
            "RecipeVariationLine",
            fontName=theme.body_font,
            fontSize=b,
            leading=b + 4.5,
            alignment=TA_LEFT,
            textColor=theme.text,
            spaceAfter=6,
        )
        return styles

    def _ingredient_lines(self, ingredients, styles):
        items = []
        for ing in ingredients:
            parts = []
            amt = ing.get("amount", {})
            descriptor = amt.get("descriptor")
            if "quantity" in amt:
                qty = amt["quantity"]
                if "unit" in amt:
                    qty += f' {amt["unit"]}'
                parts.append(qty)
            name = ing["name"]
            if "preparation" in ing:
                name += f', {ing["preparation"]}'
            if descriptor:
                name += f', {descriptor}'
            parts.append(name)
            items.append(Paragraph(pdf_text(" ".join(parts)), styles["ingredient_line"]))
            if "note" in ing:
                items.append(Paragraph(pdf_text(ing["note"]), styles["ingredient_note_line"]))
        return items

    def _title_height(self, theme, title, note=None):
        """Height of the full-width title frame: the title paragraph and its
        rules, plus a book's editorial note when there is one."""
        margin = theme.margin * inch
        text_w = self.page_size[0] - 2 * margin
        b = theme.body_size
        title_style = ParagraphStyle(
            "_TitleMeasure",
            fontName=theme.body_font_bold,
            fontSize=theme.title_size,
            leading=theme.title_size + 6,
        )
        _, height = Paragraph(pdf_text(title), title_style).wrap(text_w, 9999 * inch)
        height += 18  # spaceAfter (8) + two HR lines (~6) + small buffer (4)
        if note:
            note_style = ParagraphStyle(
                "_NoteMeasure",
                fontName=theme.body_font_italic,
                fontSize=b + 0.5,
                leading=b + 5.5,
            )
            _, note_h = Paragraph(pdf_text(f'"{note}"'), note_style).wrap(text_w, 9999 * inch)
            height += note_h + 0.15 * inch  # note paragraph + Spacer below it
        return height

    def _first_page_template(self, template_id, theme, title_h):
        """First recipe page: a full-width title frame of height title_h over
        the left (ingredients) and right (instructions) columns."""
        margin = theme.margin * inch
        page_w, page_h = self.page_size
        text_w = page_w - 2 * margin
        body_h = page_h - 2 * margin - title_h
        # Subtract the gap from left_w so the right column keeps its full share.
        left_w = text_w * self._LEFT_FRAC - self._COL_GAP
        right_x = margin + left_w + self._COL_GAP
        right_w = text_w * (1 - self._LEFT_FRAC)
        frames = [
            Frame(
                margin, margin + body_h, text_w, title_h,
                leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="title",
            ),
            Frame(
                margin, margin, left_w, body_h,
                leftPadding=0, rightPadding=0, topPadding=8, bottomPadding=0, id="left",
            ),
            Frame(
                right_x, margin, right_w, body_h,
                leftPadding=0, rightPadding=0, topPadding=8, bottomPadding=0, id="right",
            ),
        ]
        return PageTemplate(id=template_id, frames=frames, pagesize=self.page_size)

    def _body_template(self, theme):
        """Overflow pages: a single full-page-width column."""
        margin = theme.margin * inch
        page_w, page_h = self.page_size
        frame = Frame(
            margin, margin, page_w - 2 * margin, page_h - 2 * margin,
            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="body",
        )
        return PageTemplate(id="recipe_body", frames=[frame], pagesize=self.page_size)

    def book_page_templates(self, theme, recipe_data):
        # Each recipe gets its own first-page template, sized to its own
        # title and note, plus the shared overflow template.
        templates = [
            self._first_page_template(
                self.recipe_first_template_name(i), theme,
                self._title_height(theme, title, note),
            )
            for i, (title, note) in enumerate(recipe_data)
        ]
        return templates + [self._body_template(theme)]

    def make_doc(self, filename, theme, **kwargs):
        title_h = self._title_height(theme, kwargs.pop("recipe_title"))
        doc = BaseDocTemplate(filename, pagesize=self.page_size, **kwargs)
        doc.addPageTemplates([
            self._first_page_template("recipe_first", theme, title_h),
            self._body_template(theme),
        ])
        return doc

    def wrap_book_recipe(self, story, note_flowables=None):
        if note_flowables:
            # Insert notes BEFORE the first FrameBreak so they render in the
            # full-width title frame, below the title HRs.
            result = []
            inserted = False
            for f in story:
                if not inserted and isinstance(f, _FrameBreakType):
                    result.extend(note_flowables)
                    inserted = True
                result.append(f)
            if not inserted:
                result = list(note_flowables) + list(story)
        else:
            result = list(story)
        result.append(NextPageTemplate("Later"))
        return result

    def recipe_first_template_name(self, recipe_idx):
        return f"recipe_first_{recipe_idx}"

    def book_page_break(self, next_recipe_idx):
        return [NextPageTemplate(self.recipe_first_template_name(next_recipe_idx)), PageBreak()]

    def build_story(self, recipe, styles, text_width, theme):
        story = []

        # Activate the overflow template up front: any page break — whether
        # from ingredients spilling out of the left frame or from instructions
        # exceeding the right frame — should land on a full-page-width body
        # page rather than another two-column first-page template.
        story.append(NextPageTemplate("recipe_body"))

        # ── Title frame (full width) ────────────────────────────────────────
        story.append(Paragraph(pdf_text(recipe["title"]), styles["title"]))
        story.extend(double_rule(theme))
        story.append(FrameBreak())  # → left frame

        # ── Left frame: metadata + ingredients ─────────────────────────────
        components = recipe["components"]
        use_headers = any(c.get("title") for c in components)

        meta_parts = recipe_meta_parts(recipe)
        if meta_parts:
            story.append(Paragraph(pdf_text("  ·  ".join(meta_parts)), styles["meta"]))

        first_group = True
        for component in components:
            if not component.get("ingredients"):
                continue
            if not first_group:
                story.append(Spacer(1, self._SECTION_GAP))
            if use_headers and component.get("title"):
                story.extend(component_subheading(component["title"], styles))
            story.extend(self._ingredient_lines(component["ingredients"], styles))
            first_group = False

        if recipe.get("notes"):
            story.extend(section_heading("Notes", styles, theme))
            story.extend(notes_list(recipe["notes"], styles))

        story.append(FrameBreak())              # → right frame

        # ── Right frame: instructions + variations ──────────────────────────
        # Instructions are individual Paragraphs (not a Table) so they reflow
        # to whatever frame they land in — narrow on the page-1 right column,
        # full page width on overflow pages.
        first_group = True
        for component in components:
            if not component.get("instructions"):
                continue
            if not first_group:
                story.append(Spacer(1, self._SECTION_GAP))
            if use_headers and component.get("title"):
                story.extend(component_subheading(component["title"], styles))
            story.extend(instruction_lines(component["instructions"], styles))
            first_group = False

        if recipe.get("variations"):
            story.extend(section_heading("Variations", styles, theme))
            story.extend(variations_lines(recipe["variations"], styles, theme))

        endnotes = recipe_endnotes(recipe)
        if endnotes:
            story.extend(section_heading("Endnotes", styles, theme))
            story.extend(notes_list(endnotes, styles))

        return story


# ── Registry ────────────────────────────────────────────────────────────────

STANDARD = StandardLayout()
SIDEBYSIDE = SideBySideLayout()

LAYOUTS = {layout.name: layout for layout in (STANDARD, SIDEBYSIDE)}
