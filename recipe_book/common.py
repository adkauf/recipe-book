"""Shared plumbing for the PDF generators: paths, fonts, validation, and CLI."""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import jsonschema
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from layouts import LAYOUTS
from themes import THEMES

ROOT = Path(__file__).parent.parent
RECIPES_DIR = ROOT / "data" / "recipes"
_SCHEMA_DIR = ROOT / "schema"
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


# ── I/O ─────────────────────────────────────────────────────────────────────

def load_json(path):
    """Load and return data from a JSON file."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_library_recipe(stem):
    """Load a recipe from data/recipes/ by its filename stem."""
    return load_json(RECIPES_DIR / f"{stem}.json")


def output_path_for(input_path, output_dir):
    """Create output_dir if needed and return the PDF path for input_path."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"{Path(input_path).stem}.pdf"


# ── Validation ──────────────────────────────────────────────────────────────

def schema_errors(data, schema_name, label):
    """Validate data against schema/<schema_name>.json.

    Returns a list of "label: path: message" strings; empty means valid.
    """
    schema = load_json(_SCHEMA_DIR / f"{schema_name}.json")
    body = {k: v for k, v in data.items() if k != "$schema"}
    errors = []
    for err in jsonschema.Draft202012Validator(schema).iter_errors(body):
        where = " -> ".join(str(p) for p in err.absolute_path) or "(root)"
        if err.context:
            # Composite failure (anyOf/oneOf): the top-level message dumps the
            # whole instance; the sub-error messages say what actually failed.
            message = " OR ".join(sorted({sub.message for sub in err.context}))
        else:
            message = err.message
        errors.append(f"{label}: {where}: {message}")
    return errors


def validate_recipe(recipe, label):
    """Validate recipe data against the recipe schema; see schema_errors."""
    return schema_errors(recipe, "recipe", label)


def recipe_reference_errors(stems):
    """Return errors for referenced library recipes that are missing or invalid."""
    errors = []
    for stem in dict.fromkeys(stems):
        label = f"data/recipes/{stem}.json"
        if not (RECIPES_DIR / f"{stem}.json").exists():
            errors.append(f"Missing recipe file: {label}")
            continue
        errors.extend(validate_recipe(load_library_recipe(stem), label))
    return errors


def iso_date_errors(data, label):
    """Return an error if data has a "date" that isn't an ISO date."""
    if "date" not in data:
        return []
    try:
        date.fromisoformat(data["date"])
    except ValueError:
        return [f"{label}: date: {data['date']!r} is not a valid ISO date"]
    return []


def require_valid(errors, kind):
    """Raise ValueError listing errors, if there are any."""
    if errors:
        raise ValueError(f"Invalid {kind}:\n" + "\n".join(f"  {e}" for e in errors))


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
