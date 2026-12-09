"""Load and validate the project's JSON content against its schemas.

Kept free of ReportLab so lightweight tools (the add-recipe skill's
validate.py) can use it without loading the PDF stack.
"""

import json
from datetime import date
from pathlib import Path

import jsonschema

ROOT = Path(__file__).parent.parent
RECIPES_DIR = ROOT / "data" / "recipes"
_SCHEMA_DIR = ROOT / "schema"


# ── I/O ─────────────────────────────────────────────────────────────────────

def load_json(path):
    """Load and return data from a JSON file."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_library_recipe(stem):
    """Load a recipe from data/recipes/ by its filename stem."""
    return load_json(RECIPES_DIR / f"{stem}.json")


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
