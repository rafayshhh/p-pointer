"""Creative workflow guidance for screenshot-grounded physical Photoshop operation."""
from dataclasses import dataclass, asdict
import json
from pydantic import BaseModel, Field


class DesignDirection(BaseModel):
    objective: str
    audience: str
    composition: str
    palette: list[str] = Field(min_length=2, max_length=8)
    typography: str
    hierarchy: list[str] = Field(min_length=1, max_length=8)
    spacing: str
    asset_requirements: list[str]
    deliverables: list[str]


WORKFLOW_CATEGORIES = {
    "social_post": (1080, 1350), "story": (1080, 1920), "thumbnail": (1280, 720),
    "poster": (1080, 1350), "banner": (1920, 640), "advertisement": (1080, 1350),
    "brand_graphic": (1080, 1080), "app_promo": (1080, 1350), "photo_manipulation": (1920, 1080),
    "editorial": (1600, 2400), "wallpaper": (2560, 1440), "presentation": (1920, 1080),
    "gaming_artwork": (1920, 1080),
}


@dataclass
class CreativeBrief:
    objective: str
    audience: str = "Specified by the user"
    direction: str = "Follow the user's visual direction"
    width: int = 1080
    height: int = 1350
    color_mode: str = "RGB"
    deliverables: str = "Editable PSD and PNG; ask before overwriting"

    def prompt(self):
        if not 1 <= self.width <= 30000 or not 1 <= self.height <= 30000:
            raise ValueError("Invalid canvas dimensions")
        return "Creative brief: " + json.dumps(asdict(self)) + "\n" + WORKFLOW


WORKFLOW = """Execution mode: PHYSICAL DESKTOP. Do not use hidden scripts or shell commands.
First inspect Photoshop's version/workspace, foreground dialogs and current document.
Plan the palette, typography hierarchy, focal point, composition, grid, margins and asset needs.
Use only user-provided or appropriately licensed assets; ask when required assets are absent.
Create the requested dimensions/resolution/color mode and verify the New Document fields.
Locate tools visually; panels and shortcuts vary with workspace and locale. Inspect after each action.
Keep named layer groups for background, imagery, typography and finishing. Text stays editable.
Use shape layers, smart objects, adjustment layers and masks for reversible edits.
Identify Move/Transform, selection, brush, pen, gradient and crop controls from current UI.
Check alignment, guides, text bounds, opacity, blending modes and layer styles in context.
After the first draft, inspect the actual canvas at fit view and text at readable zoom.
Critique hierarchy, contrast, spacing, optical alignment, color harmony and asset quality.
Identify specific visible problems, correct one at a time and inspect the revised canvas.
Do not label work professional solely from a model score. State uncertainty and request review.
Save editable PSD and export PNG only to user-approved paths. Confirm overwrite dialogs.
Verify document dimensions, editable text/layers, exported file existence and visual output.
If blocked by missing tools/assets or unfamiliar dialogs, request human takeover.
"""
