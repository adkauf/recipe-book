"""Validate a recipe, book, menu, or shopping-list JSON file against its schema.

Usage: python3 .claude/skills/add-recipe/validate.py <file.json> [...]

The schema is chosen by the file's parent directory (recipes/ -> recipe,
books/ -> book, menus/ -> menu, shopping-lists/ -> shopping-list). Every
schema error in every file is reported; exits non-zero if any file is
invalid.
"""

import sys
from pathlib import Path

# This script lives outside recipe_book/; put it on the path so the
# renderers' validation code is shared rather than copied.
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "recipe_book"))
from validation import load_json, schema_errors  # noqa: E402  pylint: disable=wrong-import-position

SCHEMAS = {
    "recipes": "recipe",
    "books": "book",
    "menus": "menu",
    "shopping-lists": "shopping-list",
}


def main():
    """Entry point."""
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    invalid = False
    for arg in sys.argv[1:]:
        kind = SCHEMAS.get(Path(arg).resolve().parent.name)
        if kind is None:
            print(f"{arg}: not under recipes/, books/, menus/, or shopping-lists/",
                  file=sys.stderr)
            sys.exit(2)
        errors = schema_errors(load_json(arg), kind, arg)
        for error in errors:
            print(f"INVALID {error}", file=sys.stderr)
        if errors:
            invalid = True
        else:
            print(f"{arg}: valid ({kind} schema)")
    sys.exit(1 if invalid else 0)


if __name__ == "__main__":
    main()
