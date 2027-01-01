import hashlib
import os
import unicodedata
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont


def font_for_pdf_text(text: str) -> str:
    try:
        text.encode("cp1252")
        return "Helvetica"
    except UnicodeEncodeError:
        pass

    candidates = []
    configured_path = os.getenv("PDF_FONT_PATH", "").strip()
    if configured_path:
        candidates.append(Path(configured_path))
    if os.name == "nt":
        candidates.append(
            Path(os.getenv("WINDIR", r"C:\Windows")) / "Fonts" / "Nirmala.ttc"
        )
    candidates.extend(
        [
            Path("/usr/share/fonts/truetype/noto/NotoSansTelugu-Regular.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
        ]
    )
    font_path = next((path for path in candidates if path.is_file()), None)
    if font_path is None:
        raise ValueError(
            "This PDF contains characters not supported by the built-in fonts. "
            "Install a Unicode TrueType font and set PDF_FONT_PATH in .env."
        )

    font_name = "CinemaUnicode_" + hashlib.sha256(
        str(font_path.resolve()).encode("utf-8")
    ).hexdigest()[:10]
    if font_name not in pdfmetrics.getRegisteredFontNames():
        font = TTFont(font_name, str(font_path), subfontIndex=0, shapable=True)
        if not font.shapable:
            raise RuntimeError(
                "Unicode PDF text shaping is unavailable. Install the uharfbuzz "
                "dependency from requirements.txt."
            )
        missing = {
            character
            for character in text
            if ord(character) > 255
            and unicodedata.category(character) != "Cf"
            and ord(character) not in font.face.charToGlyph
        }
        if missing:
            codepoints = ", ".join(f"U+{ord(character):04X}" for character in sorted(missing))
            raise ValueError(
                f"The configured PDF font does not contain required characters: "
                f"{codepoints}."
            )
        pdfmetrics.registerFont(font)
        registerFontFamily(
            font_name,
            normal=font_name,
            bold=font_name,
            italic=font_name,
            boldItalic=font_name,
        )
    return font_name
