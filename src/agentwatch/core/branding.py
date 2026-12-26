from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

ACCENT_THEMES: dict[str, dict[str, Any]] = {
    "mint": {
        "id": "mint",
        "label": "薄荷青",
        "primary": "#5eead4",
        "dim": "rgba(94, 234, 212, 0.12)",
        "border": "rgba(94, 234, 212, 0.34)",
        "glow": "rgba(94, 234, 212, 0.28)",
        "rgb": "94, 234, 212",
        "heatmap": ["#1f2228", "#163a38", "#1d615b", "#2ea89c", "#5eead4"],
    },
    "glacier": {
        "id": "glacier",
        "label": "冰川蓝",
        "primary": "#60a5fa",
        "dim": "rgba(96, 165, 250, 0.13)",
        "border": "rgba(96, 165, 250, 0.36)",
        "glow": "rgba(96, 165, 250, 0.28)",
        "rgb": "96, 165, 250",
        "heatmap": ["#1f2228", "#182c4a", "#1e457d", "#3472c2", "#60a5fa"],
    },
    "titanium": {
        "id": "titanium",
        "label": "钛银白",
        "primary": "#e2e8f0",
        "dim": "rgba(226, 232, 240, 0.11)",
        "border": "rgba(226, 232, 240, 0.32)",
        "glow": "rgba(226, 232, 240, 0.22)",
        "rgb": "226, 232, 240",
        "heatmap": ["#1f2228", "#2d323b", "#505866", "#94a0b2", "#e2e8f0"],
    },
    "amber": {
        "id": "amber",
        "label": "琥珀金",
        "primary": "#f5b14c",
        "dim": "rgba(245, 177, 76, 0.14)",
        "border": "rgba(245, 177, 76, 0.38)",
        "glow": "rgba(245, 177, 76, 0.26)",
        "rgb": "245, 177, 76",
        "heatmap": ["#1f2228", "#3d2c15", "#6e4c1d", "#b57d2b", "#f5b14c"],
    },
}


def get_accent_theme(theme_id: str | None) -> dict[str, Any]:
    key = (theme_id or "mint").strip().lower()
    return ACCENT_THEMES.get(key, ACCENT_THEMES["mint"])


def render_brand_icon(accent_color: str = "#5eead4", size: int = 64) -> Image.Image:
    """Render the 03 Interlock brand mark with 4x supersampling for crisp Windows icons."""
    render_size = max(256, size * 4)
    img = Image.new("RGBA", (render_size, render_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = render_size * (8.0 / 256.0)
    radius = int(round(render_size * (56.0 / 256.0)))
    border_w = max(2, int(round(render_size * (6.0 / 256.0))))
    draw.rounded_rectangle(
        (pad, pad, render_size - pad, render_size - pad),
        radius=radius,
        fill=(18, 19, 23, 255),
        outline=(54, 58, 68, 255),
        width=border_w,
    )

    offset = render_size * (20.0 / 256.0)
    unit = render_size * (4.5 / 256.0)

    def pt(x: float, y: float) -> tuple[float, float]:
        return (offset + x * unit, offset + y * unit)

    white_poly = [
        pt(8.5, 35.5),
        pt(20.0, 8.8),
        pt(26.6, 8.8),
        pt(18.6, 28.4),
        pt(22.6, 28.4),
        pt(19.8, 35.5),
    ]
    accent_poly = [
        pt(39.5, 12.5),
        pt(28.0, 39.2),
        pt(21.4, 39.2),
        pt(29.4, 19.6),
        pt(25.4, 19.6),
        pt(28.2, 12.5),
    ]
    draw.polygon(white_poly, fill=(242, 245, 249, 255))
    draw.polygon(accent_poly, fill=accent_color)

    if render_size == size:
        return img
    return img.resize((size, size), Image.Resampling.LANCZOS)


def ensure_brand_ico(ico_path: Path, accent_color: str = "#5eead4", force: bool = False) -> Path:
    """Generate a multi-resolution Windows .ico file containing 16..256px frames."""
    ico_path.parent.mkdir(parents=True, exist_ok=True)
    if ico_path.exists() and not force:
        return ico_path
    base = render_brand_icon(accent_color=accent_color, size=256)
    base.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return ico_path


def ensure_brand_icns(icns_path: Path, accent_color: str = "#5eead4", force: bool = False) -> Path:
    """Generate a macOS .icns app icon (falls back to 512px PNG if ICNS encoder is unavailable)."""
    icns_path.parent.mkdir(parents=True, exist_ok=True)
    if icns_path.exists() and not force:
        return icns_path
    base = render_brand_icon(accent_color=accent_color, size=512)
    try:
        base.save(icns_path, format="ICNS")
    except Exception:
        base.save(icns_path, format="PNG")
    return icns_path


def _load_bold_font(px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        # Windows
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/consolab.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        # macOS
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/HelveticaNeue.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial Bold.ttf",
        # Linux / generic
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "segoeuib.ttf",
        "arialbd.ttf",
    ):
        try:
            return ImageFont.truetype(candidate, px)
        except Exception:
            continue
    return ImageFont.load_default()


def render_tray_gauge_icon(
    percent: int | None,
    accent_color: str = "#5eead4",
    is_running: bool = False,
    is_warn: bool = False,
    size: int = 64,
) -> Image.Image:
    """Render a crisp 4x-supersampled circular quota fuel-gauge with center digits for the tray."""
    render_size = max(256, size * 4)
    img = Image.new("RGBA", (render_size, render_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(round(render_size * 0.04))
    radius = int(round(render_size * 0.22))
    draw.rounded_rectangle(
        (pad, pad, render_size - pad, render_size - pad),
        radius=radius,
        fill=(16, 18, 22, 255),
        outline=(54, 58, 68, 255),
        width=max(2, int(round(render_size * 0.025))),
    )

    ring_pad = int(round(render_size * 0.14))
    ring_w = max(8, int(round(render_size * 0.11)))
    box = (ring_pad, ring_pad, render_size - ring_pad, render_size - ring_pad)
    # Background ring track
    draw.arc(box, start=0, end=360, fill=(46, 51, 61, 255), width=ring_w)

    arc_color = "#f5b14c" if is_warn else accent_color
    if percent is not None:
        clamped = max(0, min(100, int(round(percent))))
        sweep = max(8, int(round((clamped / 100.0) * 360.0))) if clamped > 0 else 0
        if sweep > 0:
            draw.arc(box, start=-90, end=-90 + sweep, fill=arc_color, width=ring_w)
        text = "99" if clamped >= 100 else str(clamped)
    else:
        draw.arc(box, start=-90, end=270, fill=arc_color, width=ring_w)
        text = "AW"

    font_size = int(round(render_size * (0.37 if len(text) <= 2 else 0.30)))
    font = _load_bold_font(font_size)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = (render_size - tw) / 2 - bbox[0]
    ty = (render_size - th) / 2 - bbox[1] - render_size * 0.01
    draw.text((tx, ty), text, font=font, fill=(242, 245, 249, 255))

    if is_running:
        dot_r = int(round(render_size * 0.085))
        cx = render_size - pad - dot_r - int(round(render_size * 0.03))
        cy = pad + dot_r + int(round(render_size * 0.03))
        draw.ellipse((cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r), fill=accent_color, outline=(16, 18, 22, 255), width=4)

    return img.resize((size, size), Image.Resampling.LANCZOS)
