---
name: explainer-page
description: Use when updating the phone explainer page (the animated puzzle that solves, scrambles and packs into its box) or the copy-ready friend prompt, both claude.ai artifacts built from explainer/.
---

# Explainer page and friend prompt

Both are private claude.ai artifacts owned by the user.

| Artifact | Slug | Source files |
|---|---|---|
| Einstein tile photo puzzle | `a4aad2de-b97b-45da-9350-fc069fd01f8e` | `explainer/index.html`, `geom.json`, `photo.jpg` |
| Puzzle maker prompt | `e6f2fbcf-f764-41f8-881c-0e89ed17e147` | `explainer/prompt.html` (text from `friend-prompt.md`) |

## Regenerate, then republish

```
.venv/bin/python explainer/build.py photo/original.jpg     # about 2 min (packs the box once)
```

`build.py` writes three files:
- `geom.json`: the 200 mm square, small Spectre pieces. For each piece: the outline, whether it's
  an edge piece, its centre, its well, and `tf`, a CSS `matrix()` into its well, flipped to
  SVG's y-down. Also the box wells, the edge-piece demo and the shape thumbnails.
- `photo.jpg`: the predicted grey print of the same crop.
- `prompt.html`: the prompt text, refreshed from `friend-prompt.md`.

**To republish:**
1. `get_artifact` for the current version.
2. `publish_files` with the slug, `base_version` and the changed files (patch mode keeps the rest).
3. Pass `shared_live` if the artifact's read mode is no longer `owner`.

## Rules

- `photo.jpg` is a family photo. It stays git-ignored and only goes into the private artifact.
  - If the user shares the page, remind them that the photo goes with it.
  - The friend prompt must never contain names, paths, photos or anything else personal.
- `index.html` reads `geom.json` with `fetch`, and the photo as a blob URL (the page's CSP only
  allows data: and blob: images).
- **Moves:** solved is the identity matrix, the box is `tf`, and scramble is a jittered grid with
  the scene scaled to 0.72.
- **When the box changes:** the page shows the current packing, so rebuild it after any `box.py`
  change that alters the layout.
- **When something new is learned:** update `friend-prompt.md` (its reference-design section),
  rebuild, and republish the prompt page.
