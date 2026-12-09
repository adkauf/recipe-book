"""Generate a PDF from a single recipe JSON file."""

from reportlab.lib.units import inch

from common import cli_parser, output_path_for, register_fonts, run_cli
from layouts import LAYOUTS, STANDARD
from themes import CLASSIC, THEMES
from validation import load_json, require_valid, validate_recipe


def recipe_to_pdf(recipe_path, output_dir, theme=CLASSIC, layout=STANDARD):
    """Convert a recipe JSON file to a PDF and return the output path."""
    register_fonts()

    recipe = load_json(recipe_path)
    require_valid(validate_recipe(recipe, recipe_path), "recipe")
    output_path = output_path_for(recipe_path, output_dir)

    page_w, _ = layout.page_size
    margin = theme.margin * inch
    text_width = page_w - 2 * margin

    keywords = recipe.get("keywords", [])
    if recipe.get("cuisine"):
        keywords = [recipe["cuisine"]] + keywords
    if recipe.get("category"):
        keywords = [recipe["category"]] + keywords
    keywords = list(dict.fromkeys(keywords))

    doc = layout.make_doc(
        str(output_path),
        theme,
        recipe_title=recipe["title"],
        title=recipe["title"],
        subject=recipe.get("category", ""),
        keywords=", ".join(keywords),
    )

    styles = layout.make_styles(theme)
    story = layout.build_story(recipe, styles, text_width, theme)
    doc.build(story)
    return output_path


def main():
    """Entry point."""
    args = cli_parser("Generate a PDF from a recipe JSON file.", "recipe").parse_args()
    run_cli(recipe_to_pdf, args.path, args.output_dir,
            theme=THEMES[args.theme], layout=LAYOUTS[args.layout])


if __name__ == "__main__":
    main()
