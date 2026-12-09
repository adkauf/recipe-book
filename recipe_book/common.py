"""Shared plumbing for the PDF generators: fonts, output paths, and CLI.

Loading and validating the JSON content lives in validation.py.
"""

import argparse
import sys
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from layouts import LAYOUTS
from themes import THEMES
from validation import ROOT

_OUTPUT_DIR = ROOT / "output"


# ── Fonts ───────────────────────────────────────────────────────────────────

_FONT_DIR = "/usr/share/fonts/chromeos/monotype"

FONT_FILES = {
    "Garamond": f"{_FONT_DIR}/garamond.ttf",
    "Garamond-Bold": f"{_FONT_DIR}/garamond-bold.ttf",
    "Garamond-Italic": f"{_FONT_DIR}/garamond-italic.ttf",
    "Garamond-BoldItalic": f"{_FONT_DIR}/garamond-bolditalic.ttf",
    "ArialNarrow": f"{_FONT_DIR}/arialn.ttf",
    "ArialNarrow-Bold": f"{_FONT_DIR}/arialnb.ttf",
    "DejaVuSerif": "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
}


def register_font_files(font_files, install_hint):
    """Register each {name: path} TrueType font, failing fast if any is missing."""
    missing = [path for path in font_files.values() if not Path(path).exists()]
    if missing:
        raise FileNotFoundError(
            f"Font file(s) not found: {', '.join(missing)} — {install_hint}"
        )
    for name, path in font_files.items():
        pdfmetrics.registerFont(TTFont(name, path))


def register_fonts():
    """Register Garamond, Arial Narrow, and the fallback font."""
    register_font_files(FONT_FILES, "see the Dependencies section of the README.")
    pdfmetrics.registerFontFamily(
        "Garamond",
        normal="Garamond",
        bold="Garamond-Bold",
        italic="Garamond-Italic",
        boldItalic="Garamond-BoldItalic",
    )


# ── Output ──────────────────────────────────────────────────────────────────

def output_path_for(input_path, output_dir):
    """Create output_dir if needed and return the PDF path for input_path."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"{Path(input_path).stem}.pdf"


# ── CLI ─────────────────────────────────────────────────────────────────────

def cli_parser(description, kind, layout_help="Page layout for the PDF (default: standard)"):
    """Return the argument parser shared by the generators.

    kind names the input ("recipe", "shopping-list"); its PDFs default to
    output/<kind>s/. Pass layout_help=None to omit the --layout option.
    """
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "path", metavar=kind.replace("-", "_"), help=f"Path to the {kind} JSON file"
    )
    parser.add_argument(
        "-o", "--output-dir",
        type=Path,
        default=_OUTPUT_DIR / f"{kind}s",
        help=f"Output directory (default: output/{kind}s/ relative to project root)",
    )
    parser.add_argument(
        "--theme",
        choices=list(THEMES),
        default="classic",
        help="Visual theme for the PDF (default: classic)",
    )
    if layout_help:
        parser.add_argument(
            "--layout", choices=list(LAYOUTS), default="standard", help=layout_help
        )
    return parser


def run_cli(render, *args, **kwargs):
    """Call render(*args, **kwargs), report the PDF it wrote, exit 1 on error."""
    try:
        output_path = render(*args, **kwargs)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"Written to {output_path}")
