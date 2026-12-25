"""Generate the AEVRIT OBSIDIAN application icon (.ico / .png) programmatically."""
import math
from pathlib import Path
from PIL import Image, ImageDraw


def create_aevrit_icon_image(size: int = 256) -> Image.Image:
    """Render the geometric AEVRIT OBSIDIAN hexagon + cyan core icon."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.04)
    radius = int(size * 0.16)
    # Obsidian rounded square background
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(5, 6, 9, 255),
        outline=(113, 223, 255, 95),
        width=max(2, size // 48),
    )

    # Outer hexagon
    cx, cy = size / 2.0, size / 2.0
    r_hex = size * 0.30
    pts = [
        (
            cx + r_hex * math.cos(math.radians(60 * i - 90)),
            cy + r_hex * math.sin(math.radians(60 * i - 90)),
        )
        for i in range(6)
    ]
    draw.polygon(pts, outline=(240, 244, 248, 225), width=max(2, size // 42))

    # Central Intelligence Core dot
    r_core = size * 0.085
    draw.ellipse(
        [cx - r_core, cy - r_core, cx + r_core, cy + r_core],
        fill=(113, 223, 255, 255),
    )
    return img


def ensure_icon_files(assets_dir: Path) -> Path:
    """Create missing icon files without replacing existing desktop assets."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    ico_path = assets_dir / "aevrit.ico"
    png_path = assets_dir / "aevrit.png"
    if not png_path.exists() or not ico_path.exists():
        img = create_aevrit_icon_image(256)
        if not png_path.exists():
            img.save(png_path, format="PNG")
        if not ico_path.exists():
            img.save(ico_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ico_path
