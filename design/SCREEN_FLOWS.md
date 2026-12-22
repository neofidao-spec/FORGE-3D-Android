# FORGE screen flows — v0.1

**Status:** UX contract for the first product slice. Screens remain design specifications until implemented and tested.

## 1. Launch and recovery

### Normal launch
1. Show a restrained FORGE mark on the canvas background.
2. Restore the last active project only if its recovery state is valid.
3. Otherwise open Projects.
4. Never show a fake progress percentage. If Blender runtime initialization is still running, show an indeterminate progress state and a short status label.

### First launch
- Explain local project storage and required file access in plain language.
- Ask for permissions only when the user starts an action that needs them.
- Do not immediately request broad storage access without explaining why.
- Provide a test project and a “Create new scene” action.
- Do not block launch with a long extraction task on the UI thread.

### Recovery
- If a recovery file exists, show its timestamp and source project.
- Let the user open recovery as a separate copy.
- Never silently replace the original project.
- If recovery is incomplete, report what could not be restored.

## 2. Projects screen

Purpose: find, create, and manage real Blender project files.

Primary actions:
- New scene
- Open file
- Recent projects
- Recover project

A recent row contains:
- filename;
- location or folder name;
- last modified timestamp;
- file size when available;
- recovery/missing-asset status when relevant.

Avoid large thumbnail cards that waste vertical space. Use a clean list with an optional compact preview. File operations must use Android document access safely and preserve the original path where possible.

## 3. Workspace screen

The workspace uses the portrait/landscape compositions in WORKSPACE_SPEC.md. It shows a controlled Blender viewport with the custom FORGE interface, not the default Blender desktop layout.

Required visible context:
- project title and save state;
- selected object;
- active tool;
- current mode;
- undo/redo;
- primary transforms.

The first slice supports Select, Move, Rotate, Scale, Add, Object Mode, and a limited Edit Mode path only after the command bridge is proven.

## 4. Add menu

The Add menu is contextual and grouped by object type:
- Mesh
- Curve
- Text
- Empty
- Camera
- Light

Only show object types that the selected runtime can create. The list uses readable labels and a simple custom silhouette per type. Choosing an item closes the menu, creates the object, selects it, and reports success; on failure the menu remains available and the scene is unchanged.

## 5. Inspector screen/sheet

Inspector sections:
1. Transform
2. Object
3. Geometry
4. Material

Sections are conditional on selection and runtime support. Transform is first. Advanced properties are progressively disclosed; do not dump every Blender property into one long panel.

## 6. Assets screen

First release uses local assets available in the Blender runtime or user-selected files. The screen must distinguish:
- bundled assets;
- project-linked assets;
- user-imported assets;
- unavailable/missing assets.

Do not add a cloud marketplace, account system, or paid asset dependency to the core product.

## 7. Settings

Initial settings:
- viewport quality profile;
- gesture sensitivity;
- haptic feedback;
- autosave/recovery interval;
- interface theme;
- diagnostic information (Blender version, build revision, Vulkan device, driver, memory tier).

Do not expose unsupported toggles. Advanced rendering settings remain hidden until implemented and validated.

## 8. Error and confirmation language

Use direct messages:
- “Could not save. Your previous file is unchanged.”
- “This project uses features this build cannot edit safely.”
- “Texture not found. The project can still open, but the material may look different.”
- “Not enough memory to open this scene. Close other apps or try a lighter viewport profile.”

Avoid vague messages such as “Something went wrong” without a next action.
