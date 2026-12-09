"""Check that every character in the recipe and book files has a glyph in
the font that will render it.

Layout code (layouts.pdf_text) sends characters in the Unicode Number Forms
block (U+2150–218F, e.g. ⅓ ⅔ ⅛) to the DejaVuSerif fallback font because
Garamond lacks most of them; everything else renders in the theme's body
fonts. This script mirrors that routing and reports any character with no
glyph, so a new fraction or symbol that would print as a missing-glyph box
is caught before it reaches a PDF.

The header fonts (Arial Narrow) are not checked: they only ever render the
fixed section labels (INGREDIENTS, INSTRUCTIONS, …), never text from the
JSON files.
"""

import glob
import sys
import unicodedata
from pathlib import Path

from reportlab.pdfbase.ttfonts import TTFontFile

from common import FONT_FILES
from layouts import FALLBACK_FONT, is_fallback_char
from menu_to_pdf import ELEGANT_FONT_FILES, ELEGANT_TITLE_FONT, menu_recipe_stems
from themes import THEMES
from validation import RECIPES_DIR, ROOT, load_json, load_library_recipe

# Fonts that render JSON text: every theme's body faces.
_BODY_FONTS = sorted({
    face
    for theme in THEMES.values()
    for face in (
        theme.body_font,
        theme.body_font_bold,
        theme.body_font_italic,
        theme.body_font_bold_italic,
    )
})


def _text_chars(value):
    """Yield every character from all strings nested in a JSON value."""
    if isinstance(value, str):
        yield from value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _text_chars(v)
    elif isinstance(value, list):
        for v in value:
            yield from _text_chars(v)


# The chancery title font renders only menu titles; every other elegant
# face renders general menu text.
_ELEGANT_BODY_FONTS = sorted(set(ELEGANT_FONT_FILES) - {ELEGANT_TITLE_FONT})


def _menu_extra_chars(menu):
    """Yield characters a menu renders that come from referenced recipes."""
    for stem in menu_recipe_stems(menu):
        if (RECIPES_DIR / f"{stem}.json").exists():
            yield from _text_chars(load_library_recipe(stem).get("title", ""))


def _collect_chars(globs):
    """Return {char: first file it was seen in} for general, menu, and
    menu-title text. Menus are tracked separately because their text renders
    in the elegant fonts too, and menu titles render in the chancery font."""
    seen, menu_seen, title_seen = {}, {}, {}
    for pattern in globs:
        is_menu = pattern.startswith("data/menus/")
        target = menu_seen if is_menu else seen
        for f in sorted(glob.glob(str(ROOT / pattern))):
            name = Path(f).name
            data = load_json(f)
            for ch in _text_chars(data):
                target.setdefault(ch, name)
            if is_menu:
                for ch in _menu_extra_chars(data):
                    target.setdefault(ch, name)
                for ch in _text_chars(data.get("title", "")):
                    title_seen.setdefault(ch, name)
    return seen, menu_seen, title_seen


def check_glyphs(globs=(
    "data/recipes/*.json",
    "data/books/*.json",
    "data/menus/*.json",
    "data/shopping-lists/*.json",
)):
    """Return error strings for characters lacking a glyph in their font.

    Book, menu, and shopping-list files are checked too: their titles,
    descriptions, section titles, dish/item names, and notes all render into
    the PDF in the same body fonts. Menu text (including the titles of
    recipes a menu references) additionally renders in the elegant style's
    EB Garamond faces, so it is checked against those as well.
    """
    coverage = {
        name: TTFontFile(path).charToGlyph
        for name, path in {**FONT_FILES, **ELEGANT_FONT_FILES}.items()
    }
    seen, menu_seen, title_seen = _collect_chars(globs)
    checks = [
        (seen, _BODY_FONTS),
        (menu_seen, _BODY_FONTS + _ELEGANT_BODY_FONTS),
        (title_seen, [ELEGANT_TITLE_FONT]),
    ]

    errors = []
    reported = set()
    for chars, body_fonts in checks:
        for ch, first_file in sorted(chars.items()):
            fonts_needed = [FALLBACK_FONT] if is_fallback_char(ch) else body_fonts
            missing = [name for name in fonts_needed
                       if ord(ch) not in coverage[name] and (ch, name) not in reported]
            if missing:
                reported.update((ch, name) for name in missing)
                char_name = unicodedata.name(ch, "UNKNOWN")
                errors.append(
                    f"U+{ord(ch):04X} {ch!r} ({char_name}, first seen in {first_file}) "
                    f"has no glyph in: {', '.join(missing)}"
                )
    return errors


def main():
    """Entry point."""
    errors = check_glyphs()
    if errors:
        for e in errors:
            print(f"  ERROR  {e}", file=sys.stderr)
        sys.exit(1)
    print("All recipe and book characters have glyphs in their rendering fonts.")


if __name__ == "__main__":
    main()
