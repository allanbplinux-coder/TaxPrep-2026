"""Generate Microsoft Store / MSIX visual icon assets from master_icon_512.png."""
from __future__ import annotations

from pathlib import Path
from PIL import Image

ASSETS_DIR = Path(__file__).resolve().parent / "Assets"
MASTER_PATH = ASSETS_DIR / "master_icon_512.png"


def _resize_square(master: Image.Image, size: int) -> Image.Image:
    """Resize square RGBA icon using high-quality Lanczos resampling."""
    return master.resize((size, size), Image.Resampling.LANCZOS)


def _place_centered(master: Image.Image, width: int, height: int, icon_ratio: float = 0.72) -> Image.Image:
    """Center the square master icon onto a transparent wide/splash canvas."""
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    icon_size = max(16, int(round(min(width, height) * icon_ratio)))
    resized = _resize_square(master, icon_size)
    x = (width - icon_size) // 2
    y = (height - icon_size) // 2
    canvas.paste(resized, (x, y), resized)
    return canvas


def main() -> None:
    if not MASTER_PATH.exists():
        raise FileNotFoundError(f"Master icon not found: {MASTER_PATH}")

    master = Image.open(MASTER_PATH).convert("RGBA")

    square_assets: dict[str, int] = {
        # StoreLogo (base 50x50)
        "StoreLogo.png": 50,
        "StoreLogo.scale-100.png": 50,
        "StoreLogo.scale-125.png": 63,
        "StoreLogo.scale-150.png": 75,
        "StoreLogo.scale-200.png": 100,
        "StoreLogo.scale-400.png": 200,
        # Square44x44Logo (base 44x44)
        "Square44x44Logo.png": 44,
        "Square44x44Logo.scale-100.png": 44,
        "Square44x44Logo.scale-125.png": 55,
        "Square44x44Logo.scale-150.png": 66,
        "Square44x44Logo.scale-200.png": 88,
        "Square44x44Logo.scale-400.png": 176,
        # Square44x44Logo target-size + unplated (Windows 11 taskbar / Explorer)
        "Square44x44Logo.targetsize-16.png": 16,
        "Square44x44Logo.targetsize-16_altform-unplated.png": 16,
        "Square44x44Logo.targetsize-24.png": 24,
        "Square44x44Logo.targetsize-24_altform-unplated.png": 24,
        "Square44x44Logo.targetsize-32.png": 32,
        "Square44x44Logo.targetsize-32_altform-unplated.png": 32,
        "Square44x44Logo.targetsize-48.png": 48,
        "Square44x44Logo.targetsize-48_altform-unplated.png": 48,
        "Square44x44Logo.targetsize-256.png": 256,
        "Square44x44Logo.targetsize-256_altform-unplated.png": 256,
        # Square150x150Logo (base 150x150)
        "Square150x150Logo.png": 150,
        "Square150x150Logo.scale-100.png": 150,
        "Square150x150Logo.scale-125.png": 188,
        "Square150x150Logo.scale-150.png": 225,
        "Square150x150Logo.scale-200.png": 300,
        "Square150x150Logo.scale-400.png": 600,
        # Square71x71Logo (small tile)
        "SmallTile.png": 71,
        "SmallTile.scale-100.png": 71,
        "SmallTile.scale-125.png": 89,
        "SmallTile.scale-150.png": 107,
        "SmallTile.scale-200.png": 142,
        "SmallTile.scale-400.png": 284,
        # Square310x310Logo (large tile)
        "LargeTile.png": 310,
        "LargeTile.scale-100.png": 310,
        "LargeTile.scale-125.png": 388,
        "LargeTile.scale-150.png": 465,
        "LargeTile.scale-200.png": 620,
        # Store listing 1:1 high-res upload
        "StoreListing_512x512.png": 512,
    }

    for filename, size in square_assets.items():
        _resize_square(master, size).save(ASSETS_DIR / filename, format="PNG")

    rect_assets: dict[str, tuple[int, int, float]] = {
        # Wide310x150Logo
        "Wide310x150Logo.png": (310, 150, 0.78),
        "Wide310x150Logo.scale-100.png": (310, 150, 0.78),
        "Wide310x150Logo.scale-125.png": (388, 188, 0.78),
        "Wide310x150Logo.scale-150.png": (465, 225, 0.78),
        "Wide310x150Logo.scale-200.png": (620, 300, 0.78),
        # SplashScreen (620x300 base)
        "SplashScreen.png": (620, 300, 0.65),
        "SplashScreen.scale-100.png": (620, 300, 0.65),
        "SplashScreen.scale-125.png": (775, 375, 0.65),
        "SplashScreen.scale-150.png": (930, 450, 0.65),
        "SplashScreen.scale-200.png": (1240, 600, 0.65),
    }

    for filename, (width, height, ratio) in rect_assets.items():
        _place_centered(master, width, height, icon_ratio=ratio).save(
            ASSETS_DIR / filename, format="PNG"
        )

    print(f"Generated {len(square_assets) + len(rect_assets)} MSIX visual assets in {ASSETS_DIR}")


if __name__ == "__main__":
    main()
