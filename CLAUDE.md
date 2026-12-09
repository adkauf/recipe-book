# Recipe Book

Generates recipe and recipe-book PDFs from JSON via ReportLab.

## Commands

- `./scripts/gen_all.sh` — generate all recipes, books, menus, and shopping lists (runs glyph check first; non-zero exit on any failure)
- `python3 recipe_book/recipe_to_pdf.py data/recipes/<name>.json --theme print --layout sidebyside` — single recipe
- `python3 recipe_book/book_to_pdf.py data/books/<name>.json --theme print --layout sidebyside` — single book
- `python3 recipe_book/menu_to_pdf.py data/menus/<name>.json --theme print --style elegant` — single menu card (`--style classic|elegant`; elegant needs the fonts-ebgaramond-extra package)
- `python3 recipe_book/shopping_list_to_pdf.py data/shopping-lists/<name>.json --theme print` — single shopping list
- `./scripts/publish.sh [publish|prune]` — copy `output/*/*.pdf` to Google Drive, mirroring the recipes/books/menus/shopping-lists structure; `prune` removes stale Drive-only PDFs after confirmation (`publish` never deletes)
- `./scripts/drive_backup.sh backup|restore|prune` — back up / restore private content; `prune` removes stale Drive-only files after confirmation (`backup`/`restore` never delete)
- `python3 .claude/skills/add-recipe/validate.py <file>` — validate a recipe/book/menu/shopping-list JSON against its schema

## Automation

- A PostToolUse hook (`.claude/hooks/validate-content.sh`) auto-validates
  recipe/book/menu/shopping-list JSON (schema + glyph check) after every Write/Edit.
- Skills: `add-recipe` (recipe intake pipeline), `scale-recipe` (create a
  reduced/increased-portion version of a library recipe as a new file),
  `compose-book` (curate library recipes into a book), `shopping-list`
  (consolidated, store-ordered shopping-list PDF for recipes, a menu, or a
  book), `preview-pdf`
  (render PDFs to PNG with `pdftoppm` for visual inspection — use it
  before declaring layout/theme work done).
- A systemd user timer (`recipe-backup.timer`, machine-local) runs
  `drive_backup.sh backup` daily; check with
  `systemctl --user list-timers recipe-backup.timer`.

## Private content — IMPORTANT

`data/` (containing `recipes/`, `books/`, `menus/`, `shopping-lists/`, and `images/`) is
gitignored and exists ONLY locally. Never delete or `git clean` it;
`./scripts/drive_backup.sh backup` is its only safety net.

## Environment (ChromeOS / Crostini)

- Google Drive mounts at `/mnt/chromeos/GoogleDrive/` but ONLY for folders
  explicitly shared with Linux; the MyDrive root is read-only. Currently
  shared: `MyDrive/Recipes` (published PDFs), `MyDrive/Recipe Book` (backups).
- Fonts live at `/usr/share/fonts/chromeos/monotype/` (Garamond, Arial Narrow).

## Constraints

- Recipe, book, menu, and shopping-list JSON must validate against
  `schema/recipe.json` / `schema/book.json` / `schema/menu.json` /
  `schema/shopping-list.json` — the schemas are the source of truth for
  structure.
- All recipe text must pass `recipe_book/check_glyphs.py`; the fonts lack
  some Unicode glyphs, so check after adding text with diacritics.
- Every ingredient requires `amount`: a measured `{quantity, unit?}`, or
  `{descriptor}` (freeform, e.g. "to taste", "for serving", "as needed")
  for ingredients with no fixed amount.
- Recipe content: title, then servings and serving size (if appropriate),
  then ingredients (listed in order of use), then preparation method.
- `category` and `method` are closed enums in `schema/recipe.json` — use an
  existing value rather than adding one, so the library stays sortable.
  `method` is an array (a recipe can sear *and* braise).
- Recipe attribution belongs in the structured `source` object, not in
  prose; the renderer generates the credit line from it.
- Never use real people's names, real URLs/websites, or other identifying
  info as `examples`/sample values in schema files, docs, or PR text —
  this repo is public. Use clearly fake placeholders (e.g. "Jane Doe",
  "example.com", "Example Cookbook") instead.
- Fermentation and baking recipes weigh their primary bulk ingredients
  (vegetables/fruit in a ferment; flour, sugar, butter in a dough or
  batter) in grams rather than cups/tablespoons/counts — those vary too
  much by size and packing for the precision these recipes need. Salt in
  a ferment is always a measured weight scaled to the vegetable weight,
  never `to taste`. Small supporting ingredients (spices, aromatics) can
  stay volumetric.

## Conventions

- Python: PEP 8, PEP 20 (the Zen of Python), pylint-clean.
- Shell scripts: POSIX `sh`, `set -u`, start with `cd "$(dirname "$0")/.."`
  so they run from any directory; live in `scripts/`.
- Workflow: branch → push → PR to `main`; the user merges PRs on GitHub
  (branches auto-delete on merge). Don't commit directly to `main`.
- Keep `README.md` in sync: when a change adds a skill/script/command, or
  changes how a feature fundamentally works, update the relevant README
  section in the same PR rather than leaving it to drift.
