# FORGE icon system

**Status:** Custom vector assets are authored in this repository. No icon font or third-party pack is used.

## Construction rules
- SVG source, 24×24 viewBox.
- Default stroke: currentColor, 1.8px, round linecap and linejoin.
- No shadows, gradients, textures, emoji, or decorative sparkles.
- Use geometric primitives and clear silhouettes that remain recognizable at 20–24dp.
- Each icon must have one semantic meaning and a consistent optical center.
- Active state may use a filled accent shape, but the default glyph remains monochrome.
- Keep SVGs editable and reviewable in Git diffs.

## Naming
Use lowercase kebab-case names based on the action, not the artwork: select, move, rotate, scale, add, undo, redo, layers, properties.

## Review
An icon is accepted only if:
1. it is recognizable at 20dp;
2. it remains distinct from related icons;
3. its meaning is clear with a text label;
4. it uses the same stroke geometry as the rest of the family;
5. it has a valid accessible label in the app.


## First authored assets
- Brand: [FORGE mark](brand/forge-mark.svg)
- Tools: [Select](icons/select.svg), [Move](icons/move.svg), [Rotate](icons/rotate.svg), [Scale](icons/scale.svg), [Add](icons/add.svg)
- Navigation/context: [Layers](icons/layers.svg), [Properties](icons/properties.svg)
- History: [Undo](icons/undo.svg), [Redo](icons/redo.svg)

These are original SVG source assets authored for this project. They are not downloaded icon-pack files. Each file is maintained separately so individual geometry can be reviewed and refined in code review.
