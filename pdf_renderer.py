"""
A4 vector PDF renderer using ReportLab.
Supports:
  1) client_green (default): Branded green curved-banner Transaction Invoice matching client reference.
  2) minimal: Clean enterprise monochrome (white / #F7F7F7 / #E5E7EB) layout.
"""

from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from invoice_parser import InvoiceRecord
from themes import InvoiceTheme, resolve_theme


PAGE_W, PAGE_H = A4  # 595.27 x 841.89 pt
MARGIN_X = 34.0
CONTENT_W = PAGE_W - (2 * MARGIN_X)  # 527.27 pt

_FONTS_REGISTERED = False
GOOGLE_FONT_FAMILIES = {
    "inter": ("Inter", "inter"),
    "poppins": ("Poppins", "poppins"),
    "montserrat": ("Montserrat", "montserrat"),
    "plus_jakarta": ("Plus Jakarta Sans", "plus_jakarta"),
    "dm_sans": ("DM Sans", "dm_sans"),
    "roboto": ("Roboto", "roboto"),
    "lato": ("Lato", "lato"),
    "playfair": ("Playfair Display", "playfair"),
    "lora": ("Lora", "lora"),
    "jetbrains_mono": ("JetBrains Mono", "jetbrains_mono"),
}
_FONT_MAP: Dict[str, str] = {
    "sans": "Helvetica",
    "sans_bold": "Helvetica-Bold",
    "sans_semi": "Helvetica-Bold",
    "sans_italic": "Helvetica-Oblique",
    "serif": "Times-Roman",
    "serif_bold": "Times-Bold",
    "serif_italic": "Times-Italic",
    "mono": "Courier",
    "mono_bold": "Courier-Bold",
    "mono_italic": "Courier-Oblique",
}


def _register_fonts() -> Dict[str, str]:
    global _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return _FONT_MAP

    fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    candidates = {
        "sans": ("SegoeUI", fonts_dir / "segoeui.ttf"),
        "sans_bold": ("SegoeUI-Bold", fonts_dir / "segoeuib.ttf"),
        "sans_semi": ("SegoeUI-Semi", fonts_dir / "seguisb.ttf"),
        "sans_italic": ("SegoeUI-Italic", fonts_dir / "segoeuii.ttf"),
        "serif": ("Georgia", fonts_dir / "georgia.ttf"),
        "serif_bold": ("Georgia-Bold", fonts_dir / "georgiab.ttf"),
        "serif_italic": ("Georgia-Italic", fonts_dir / "georgiai.ttf"),
        "mono": ("Consolas", fonts_dir / "consola.ttf"),
        "mono_bold": ("Consolas-Bold", fonts_dir / "consolab.ttf"),
        "mono_italic": ("Consolas-Italic", fonts_dir / "consolai.ttf"),
    }
    if not (fonts_dir / "seguisb.ttf").exists() and (fonts_dir / "segoeuib.ttf").exists():
        candidates["sans_semi"] = ("SegoeUI-Bold", fonts_dir / "segoeuib.ttf")

    bundled_dir = Path(__file__).resolve().parent / "fonts"
    for fid, (_, slug) in GOOGLE_FONT_FAMILIES.items():
        candidates[fid] = (f"GF-{fid}-Regular", bundled_dir / f"{slug}-regular.ttf")
        candidates[f"{fid}_bold"] = (f"GF-{fid}-Bold", bundled_dir / f"{slug}-bold.ttf")
        candidates[f"{fid}_italic"] = (f"GF-{fid}-Italic", bundled_dir / f"{slug}-italic.ttf")

    for role, (alias, ttf_path) in candidates.items():
        if ttf_path.exists():
            try:
                pdfmetrics.registerFont(TTFont(alias, str(ttf_path)))
                _FONT_MAP[role] = alias
            except Exception:
                pass

    _FONTS_REGISTERED = True
    return _FONT_MAP


def _wrap(text: str, font_name: str, font_size: float, max_width: float) -> List[str]:
    if not text:
        return []
    return simpleSplit(text, font_name, font_size, max_width)


def _format_customer_address_display(lines: List[str]) -> str:
    if not lines:
        return "—"
    joined = ", ".join(lines)
    low = joined.lower()
    if "empty/null" in low or "unknown/default" in low:
        return "—"
    return joined


def _draw_custom_logo(
    c: canvas.Canvas,
    logo_bytes: bytes,
    x: float,
    y_top: float,
    max_w: float = 160.0,
    max_h: float = 48.0,
) -> Tuple[float, float]:
    img = Image.open(io.BytesIO(logo_bytes))
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA")
    iw, ih = img.size
    if iw <= 0 or ih <= 0:
        return (0.0, 0.0)
    scale = min(max_w / iw, max_h / ih)
    draw_w = iw * scale
    draw_h = ih * scale
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    c.drawImage(
        ImageReader(buf),
        x,
        y_top - draw_h,
        width=draw_w,
        height=draw_h,
        mask="auto",
        preserveAspectRatio=True,
    )
    return (draw_w, draw_h)


def _draw_white_footer_logo(
    c: canvas.Canvas,
    logo_bytes: bytes,
    x: float,
    y_center: float,
    max_w: float = 108.0,
    max_h: float = 26.0,
) -> float:
    """Convert an uploaded logo into a crisp pure-white silhouette for dark footers."""
    img = Image.open(io.BytesIO(logo_bytes)).convert("RGBA")
    iw, ih = img.size
    if iw <= 0 or ih <= 0:
        return 0.0

    alpha_band = img.getchannel("A")
    alpha_min, _ = alpha_band.getextrema()
    has_transparency = alpha_min < 245

    pixels = img.load()
    white_img = Image.new("RGBA", (iw, ih), (255, 255, 255, 0))
    wpix = white_img.load()

    if has_transparency:
        for py in range(ih):
            for px in range(iw):
                _, _, _, a = pixels[px, py]
                if a > 0:
                    wpix[px, py] = (255, 255, 255, a)
    else:
        for py in range(ih):
            for px in range(iw):
                r, g, b, _ = pixels[px, py]
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                if lum < 240:
                    a = min(255, int((242.0 - lum) * 1.5))
                    wpix[px, py] = (255, 255, 255, a)

    # Trim transparent margins so footer logo scales cleanly
    bbox = white_img.getbbox()
    if bbox:
        white_img = white_img.crop(bbox)
        iw, ih = white_img.size

    scale = min(max_w / iw, max_h / ih)
    draw_w = iw * scale
    draw_h = ih * scale
    buf = io.BytesIO()
    white_img.save(buf, format="PNG")
    buf.seek(0)
    c.drawImage(
        ImageReader(buf),
        x,
        y_center - draw_h / 2.0,
        width=draw_w,
        height=draw_h,
        mask="auto",
        preserveAspectRatio=True,
    )
    return draw_w


# ==============================================================================
# CLIENT GREEN RECEIPT DESIGN (DEFAULT)
# ==============================================================================

def _draw_sprout_crown(c: canvas.Canvas, cx: float, cy: float, theme: InvoiceTheme) -> None:
    """Three-leaf crown emblem matching the brand theme."""
    c.saveState()
    c.setFillColor(theme.accent)

    # Center upright leaf
    p = c.beginPath()
    p.moveTo(cx, cy)
    p.curveTo(cx - 5, cy + 8, cx - 4, cy + 16, cx, cy + 20)
    p.curveTo(cx + 4, cy + 16, cx + 5, cy + 8, cx, cy)
    p.close()
    c.drawPath(p, stroke=0, fill=1)

    # Left angled leaf
    c.setFillColor(theme.primary_dark)
    pl = c.beginPath()
    pl.moveTo(cx - 2, cy)
    pl.curveTo(cx - 10, cy + 2, cx - 14, cy + 9, cx - 14, cy + 14)
    pl.curveTo(cx - 8, cy + 13, cx - 4, cy + 8, cx - 2, cy)
    pl.close()
    c.drawPath(pl, stroke=0, fill=1)

    # Right angled leaf
    pr = c.beginPath()
    pr.moveTo(cx + 2, cy)
    pr.curveTo(cx + 10, cy + 2, cx + 14, cy + 9, cx + 14, cy + 14)
    pr.curveTo(cx + 8, cy + 13, cx + 4, cy + 8, cx + 2, cy)
    pr.close()
    c.drawPath(pr, stroke=0, fill=1)
    c.restoreState()


def _draw_green_icon(c: canvas.Canvas, kind: str, x: float, y: float, color: colors.Color, size: float = 11.0) -> None:
    c.saveState()
    c.setStrokeColor(color)
    c.setFillColor(color)
    c.setLineWidth(1.05)
    s = size
    if kind == "mail_solid":
        c.roundRect(x, y + s * 0.14, s, s * 0.72, 1.5, stroke=0, fill=1)
        c.setStrokeColor(colors.white)
        c.setLineWidth(1.0)
        p = c.beginPath()
        p.moveTo(x + 1, y + s * 0.80)
        p.lineTo(x + s * 0.5, y + s * 0.42)
        p.lineTo(x + s - 1, y + s * 0.80)
        c.drawPath(p, stroke=1, fill=0)
    elif kind == "phone_solid":
        c.roundRect(x + s * 0.22, y + 1, s * 0.56, s - 2, 1.8, stroke=0, fill=1)
        c.setStrokeColor(colors.white)
        c.line(x + s * 0.38, y + 2.5, x + s * 0.62, y + 2.5)
    elif kind == "globe":
        c.circle(x + s * 0.5, y + s * 0.5, s * 0.43, stroke=1, fill=0)
        c.ellipse(x + s * 0.26, y + s * 0.07, x + s * 0.74, y + s * 0.93, stroke=1, fill=0)
        c.line(x + s * 0.07, y + s * 0.5, x + s * 0.93, y + s * 0.5)
    elif kind == "doc":
        c.roundRect(x + 1.5, y + 1, s - 3, s - 2, 1.2, stroke=1, fill=0)
        c.line(x + 3.5, y + s * 0.68, x + s - 3.5, y + s * 0.68)
        c.line(x + 3.5, y + s * 0.48, x + s - 3.5, y + s * 0.48)
        c.line(x + 3.5, y + s * 0.28, x + s * 0.68, y + s * 0.28)
    elif kind == "cart":
        p = c.beginPath()
        p.moveTo(x + 1, y + s * 0.82)
        p.lineTo(x + s * 0.24, y + s * 0.82)
        p.lineTo(x + s * 0.36, y + s * 0.32)
        p.lineTo(x + s * 0.86, y + s * 0.32)
        p.lineTo(x + s * 0.94, y + s * 0.68)
        p.lineTo(x + s * 0.28, y + s * 0.68)
        c.drawPath(p, stroke=1, fill=0)
        c.circle(x + s * 0.42, y + s * 0.14, 1.1, stroke=0, fill=1)
        c.circle(x + s * 0.78, y + s * 0.14, 1.1, stroke=0, fill=1)
    elif kind == "calendar":
        c.roundRect(x + 1, y + 1, s - 2, s * 0.78, 1.2, stroke=1, fill=0)
        c.line(x + 1, y + s * 0.62, x + s - 1, y + s * 0.62)
        c.line(x + s * 0.32, y + s * 0.78, x + s * 0.32, y + s * 0.95)
        c.line(x + s * 0.68, y + s * 0.78, x + s * 0.68, y + s * 0.95)
    elif kind == "card":
        c.roundRect(x + 1, y + s * 0.16, s - 2, s * 0.68, 1.5, stroke=1, fill=0)
        c.rect(x + 1, y + s * 0.56, s - 2, s * 0.14, stroke=0, fill=1)
    elif kind == "user":
        c.circle(x + s * 0.5, y + s * 0.68, s * 0.20, stroke=1, fill=0)
        p = c.beginPath()
        p.moveTo(x + s * 0.16, y + s * 0.12)
        p.curveTo(x + s * 0.20, y + s * 0.42, x + s * 0.80, y + s * 0.42, x + s * 0.84, y + s * 0.12)
        c.drawPath(p, stroke=1, fill=0)
    elif kind == "store":
        c.rect(x + 1.5, y + 1.2, s - 3, s * 0.52, stroke=1, fill=0)
        p = c.beginPath()
        p.moveTo(x + 1, y + s * 0.64)
        p.lineTo(x + s * 0.22, y + s * 0.90)
        p.lineTo(x + s * 0.78, y + s * 0.90)
        p.lineTo(x + s - 1, y + s * 0.64)
        p.close()
        c.drawPath(p, stroke=1, fill=0)
    elif kind == "pin":
        c.circle(x + s * 0.5, y + s * 0.64, s * 0.28, stroke=1, fill=1)
        c.setFillColor(colors.white)
        c.circle(x + s * 0.5, y + s * 0.64, s * 0.10, stroke=0, fill=1)
        c.setFillColor(color)
        p = c.beginPath()
        p.moveTo(x + s * 0.24, y + s * 0.52)
        p.lineTo(x + s * 0.5, y + s * 0.06)
        p.lineTo(x + s * 0.76, y + s * 0.52)
        p.close()
        c.drawPath(p, stroke=0, fill=1)
    elif kind == "clipboard":
        c.roundRect(x + 1.5, y + 1, s - 3, s * 0.82, 1.5, stroke=1, fill=0)
        c.roundRect(x + s * 0.32, y + s * 0.76, s * 0.36, s * 0.18, 1, stroke=1, fill=1)
        c.line(x + 3.5, y + s * 0.54, x + s - 3.5, y + s * 0.54)
        c.line(x + 3.5, y + s * 0.34, x + s - 3.5, y + s * 0.34)
    elif kind == "cube":
        c.roundRect(x + 1.2, y + 1.2, s - 2.4, s - 2.4, 1.4, stroke=1, fill=0)
        c.line(x + 1.2, y + s * 0.62, x + s - 1.2, y + s * 0.62)
        c.line(x + s * 0.5, y + s * 0.62, x + s * 0.5, y + 1.2)
    elif kind == "shield_check":
        p = c.beginPath()
        p.moveTo(x + s * 0.5, y + s * 0.94)
        p.lineTo(x + s * 0.88, y + s * 0.76)
        p.lineTo(x + s * 0.82, y + s * 0.34)
        p.lineTo(x + s * 0.5, y + s * 0.08)
        p.lineTo(x + s * 0.18, y + s * 0.34)
        p.lineTo(x + s * 0.12, y + s * 0.76)
        p.close()
        c.drawPath(p, stroke=1, fill=0)
        c.line(x + s * 0.32, y + s * 0.48, x + s * 0.46, y + s * 0.34)
        c.line(x + s * 0.46, y + s * 0.34, x + s * 0.70, y + s * 0.62)
    elif kind == "lock":
        c.roundRect(x + s * 0.18, y + s * 0.12, s * 0.64, s * 0.50, 1.5, stroke=1, fill=0)
        p = c.beginPath()
        p.moveTo(x + s * 0.30, y + s * 0.62)
        p.curveTo(x + s * 0.30, y + s * 0.92, x + s * 0.70, y + s * 0.92, x + s * 0.70, y + s * 0.62)
        c.drawPath(p, stroke=1, fill=0)
    elif kind == "headset":
        p = c.beginPath()
        p.moveTo(x + s * 0.16, y + s * 0.42)
        p.curveTo(x + s * 0.16, y + s * 0.94, x + s * 0.84, y + s * 0.94, x + s * 0.84, y + s * 0.42)
        c.drawPath(p, stroke=1, fill=0)
        c.roundRect(x + s * 0.10, y + s * 0.24, s * 0.18, s * 0.30, 1.5, stroke=1, fill=0)
        c.roundRect(x + s * 0.72, y + s * 0.24, s * 0.18, s * 0.30, 1.5, stroke=1, fill=0)
    elif kind == "leaf_white":
        p = c.beginPath()
        p.moveTo(x + 1, y + 2)
        p.curveTo(x + 3, y + s * 0.85, x + s * 0.78, y + s, x + s - 1, y + s * 0.90)
        p.curveTo(x + s * 0.85, y + s * 0.25, x + s * 0.35, y + 1, x + 1, y + 2)
        p.close()
        c.drawPath(p, stroke=0, fill=1)
    c.restoreState()


def _draw_color_card_badge(
    c: canvas.Canvas,
    net_code: str,
    x: float,
    y_bot: float,
    w: float,
    h: float,
    fonts: Dict[str, str],
) -> None:
    """Draw colorful network badges (VISA, Mastercard, Amex, Discover) matching reference."""
    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#E5E7EB"))
    c.setLineWidth(0.75)
    c.roundRect(x, y_bot, w, h, 4, stroke=1, fill=1)

    code = (net_code or "").upper()
    if code == "VI":
        c.setFillColor(colors.HexColor("#1A1F71"))
        c.setFont(fonts["sans_bold"], h * 0.44)
        c.drawCentredString(x + w / 2.0, y_bot + h * 0.33, "VISA")
    elif code == "MC":
        r = h * 0.30
        cy = y_bot + h / 2.0
        cx1 = x + w / 2.0 - r * 0.55
        cx2 = x + w / 2.0 + r * 0.55
        c.setFillColor(colors.HexColor("#EB001B"))
        c.circle(cx1, cy, r, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#F79E1B"))
        c.circle(cx2, cy, r, stroke=0, fill=1)
    elif code in ("AX", "AMEX"):
        c.setFillColor(colors.HexColor("#006FCF"))
        c.setFont(fonts["sans_bold"], h * 0.25)
        c.drawCentredString(x + w / 2.0, y_bot + h * 0.54, "AMERICAN")
        c.drawCentredString(x + w / 2.0, y_bot + h * 0.24, "EXPRESS")
    elif code in ("DI", "DS"):
        # Orange corner swoosh
        c.setFillColor(colors.HexColor("#F36F21"))
        p = c.beginPath()
        p.moveTo(x + w * 0.52, y_bot)
        p.lineTo(x + w - 3, y_bot)
        p.curveTo(x + w, y_bot, x + w, y_bot + 3, x + w, y_bot + h * 0.36)
        p.curveTo(x + w * 0.80, y_bot + h * 0.16, x + w * 0.65, y_bot + 2, x + w * 0.52, y_bot)
        p.close()
        c.drawPath(p, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#111827"))
        c.setFont(fonts["sans_bold"], h * 0.28)
        c.drawCentredString(x + w / 2.0, y_bot + h * 0.40, "DISCOVER")
        c.setFillColor(colors.HexColor("#F36F21"))
        c.circle(x + w * 0.545, y_bot + h * 0.48, h * 0.11, stroke=0, fill=1)
    c.restoreState()


def _render_client_green(
    record: InvoiceRecord,
    output_path: Path,
    theme: InvoiceTheme,
    logo_bytes: Optional[bytes],
    fonts: Dict[str, str],
) -> Path:
    c = canvas.Canvas(str(output_path), pagesize=A4)
    c.setTitle(f"{record.invoice_number} - {record.customer_name}")
    c.setAuthor(record.dba_name or record.merchant_name)
    c.setSubject(f"Transaction Invoice {record.invoice_number}")

    right_x = PAGE_W - MARGIN_X

    # Clean white background
    c.setFillColor(colors.white)
    c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)

    # Top-right flowing theme waves
    c.saveState()
    c.setFillColor(theme.wave_light)
    p = c.beginPath()
    p.moveTo(PAGE_W * 0.50, PAGE_H)
    p.curveTo(PAGE_W * 0.64, PAGE_H - 42, PAGE_W * 0.78, PAGE_H - 48, PAGE_W, PAGE_H - 96)
    p.lineTo(PAGE_W, PAGE_H)
    p.close()
    c.drawPath(p, stroke=0, fill=1)

    c.setFillColor(theme.wave_mid)
    p2 = c.beginPath()
    p2.moveTo(PAGE_W * 0.65, PAGE_H)
    p2.curveTo(PAGE_W * 0.74, PAGE_H - 28, PAGE_W * 0.86, PAGE_H - 36, PAGE_W, PAGE_H - 72)
    p2.lineTo(PAGE_W, PAGE_H)
    p2.close()
    c.drawPath(p2, stroke=0, fill=1)

    c.setFillColor(theme.wave_accent)
    p3 = c.beginPath()
    p3.moveTo(PAGE_W * 0.77, PAGE_H)
    p3.curveTo(PAGE_W * 0.84, PAGE_H - 18, PAGE_W * 0.92, PAGE_H - 24, PAGE_W, PAGE_H - 48)
    p3.lineTo(PAGE_W, PAGE_H)
    p3.close()
    c.drawPath(p3, stroke=0, fill=1)
    c.restoreState()

    # ------------------------------------------------------------------
    # 1. HEADER: BRAND LOGO + CONTACT STACK
    # ------------------------------------------------------------------
    header_top = PAGE_H - 24.0
    div_x = 248.0

    if logo_bytes:
        try:
            _draw_custom_logo(c, logo_bytes, MARGIN_X, header_top - 4.0, max_w=200.0, max_h=56.0)
        except Exception:
            logo_bytes = None

    if not logo_bytes:
        dba = (record.dba_name or record.merchant_name or "Company").strip()
        words = dba.split()
        if len(words) >= 3:
            top_line = " ".join(words[:2])
            bot_line = " ".join(words[2:]).upper()
        elif len(words) == 2:
            top_line = words[0]
            bot_line = words[1].upper()
        else:
            top_line = dba
            bot_line = (record.merchant_name or "").upper()

        top_sz = 20.5
        while top_sz > 13.0 and pdfmetrics.stringWidth(top_line, fonts["sans_semi"], top_sz) > 205.0:
            top_sz -= 0.5
        c.setFillColor(theme.accent)
        c.setFont(fonts["sans_semi"], top_sz)
        c.drawString(MARGIN_X, header_top - 36.0, top_line)

        top_w = pdfmetrics.stringWidth(top_line, fonts["sans_semi"], top_sz)
        _draw_sprout_crown(c, MARGIN_X + top_w * 0.62, header_top - 18.0, theme)

        if bot_line:
            c.setFillColor(theme.text_main)
            c.setFont(fonts["sans_semi"], 12.5)
            c.drawString(MARGIN_X + 18.0, header_top - 53.0, bot_line)

    # Vertical divider & 3 contact items
    c.setStrokeColor(theme.card_border)
    c.setLineWidth(0.9)
    c.line(div_x, header_top - 60.0, div_x, header_top - 10.0)

    cx = div_x + 16.0
    cy = header_top - 18.0
    contact_items = [
        ("mail_solid", record.merchant_email),
        ("phone_solid", record.merchant_tel),
        ("globe", record.merchant_domain),
    ]
    for ik, txt in contact_items:
        if not txt:
            continue
        _draw_green_icon(c, ik, cx, cy - 1.5, theme.accent, size=11.0)
        c.setFillColor(theme.text_main)
        c.setFont(fonts["sans"], 9.2)
        c.drawString(cx + 16.0, cy, txt)
        if ik == "globe":
            tw = pdfmetrics.stringWidth(txt, fonts["sans"], 9.2)
            href = txt if txt.startswith(("http://", "https://")) else f"https://{txt}"
            c.linkURL(href, (cx + 16.0, cy - 2, cx + 16.0 + tw, cy + 10), relative=0)
        cy -= 17.5

    # ------------------------------------------------------------------
    # 2. FULL-WIDTH CURVED BANNER ("Transaction Invoice" | "INVOICE")
    # ------------------------------------------------------------------
    ban_top = PAGE_H - 98.0
    ban_h = 48.0
    ban_bot = ban_top - ban_h

    # Right soft tab background
    c.saveState()
    c.setFillColor(theme.accent_soft)
    c.rect(0, ban_bot, PAGE_W, ban_h, stroke=0, fill=1)

    # Mid accent wave edge
    c.setFillColor(theme.banner_mid)
    pw = c.beginPath()
    pw.moveTo(0, ban_bot)
    pw.lineTo(0, ban_top)
    pw.lineTo(PAGE_W * 0.72, ban_top)
    pw.curveTo(PAGE_W * 0.76, ban_top - 16, PAGE_W * 0.73, ban_bot + 10, PAGE_W * 0.69, ban_bot)
    pw.close()
    c.drawPath(pw, stroke=0, fill=1)

    # Deep primary banner wave
    c.setFillColor(theme.primary_dark)
    pb = c.beginPath()
    pb.moveTo(0, ban_bot)
    pb.lineTo(0, ban_top)
    pb.lineTo(PAGE_W * 0.69, ban_top)
    pb.curveTo(PAGE_W * 0.73, ban_top - 16, PAGE_W * 0.70, ban_bot + 10, PAGE_W * 0.66, ban_bot)
    pb.close()
    c.drawPath(pb, stroke=0, fill=1)
    c.restoreState()

    c.setFillColor(colors.white)
    c.setFont(fonts["sans_bold"], 16.5)
    c.drawString(MARGIN_X, ban_bot + 23.0, "Transaction Invoice")

    c.setFillColor(theme.accent_soft)
    c.setFont(fonts["sans"], 9.2)
    c.drawString(MARGIN_X, ban_bot + 9.0, "Official Purchase Receipt")

    c.setFillColor(theme.primary_dark)
    c.setFont(fonts["sans_semi"], 12.5)
    c.drawRightString(right_x - 16.0, ban_bot + 19.0, "I N V O I C E")

    # ------------------------------------------------------------------
    # 3. 4-COLUMN METADATA STRIP
    # ------------------------------------------------------------------
    strip_top = ban_bot - 14.0
    strip_h = 40.0
    strip_bot = strip_top - strip_h

    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(theme.card_border)
    c.setLineWidth(0.85)
    c.roundRect(MARGIN_X, strip_bot, CONTENT_W, strip_h, 7, stroke=1, fill=1)
    c.restoreState()

    cols = [
        ("doc", "Transaction ID", record.transaction_id or "—", 128.0),
        ("cart", "Order ID", record.order_id or "—", 104.0),
        ("calendar", "Date & Time", record.date_raw or record.date_formatted, 140.0),
        ("card", "Payment Type", f"{record.payment_brand} ({record.payment_code})" if record.payment_code else record.payment_brand, 155.27),
    ]
    sx = MARGIN_X
    for i, (ik, lbl, val, cw) in enumerate(cols):
        if i > 0:
            c.setStrokeColor(theme.card_border)
            c.setLineWidth(0.7)
            c.line(sx, strip_bot + 7, sx, strip_top - 7)
        _draw_green_icon(c, ik, sx + 9, strip_bot + 14, theme.accent, size=12.5)
        c.setFillColor(theme.text_muted)
        c.setFont(fonts["sans"], 7.8)
        c.drawString(sx + 26, strip_top - 14.0, lbl)

        val_sz = 8.4 if i < 2 else 8.0
        max_vw = cw - (64 if i == 3 else 30)
        while val_sz > 6.5 and pdfmetrics.stringWidth(val, fonts["sans_bold"], val_sz) > max_vw:
            val_sz -= 0.4
        c.setFillColor(colors.HexColor("#111827"))
        c.setFont(fonts["sans_bold"], val_sz)
        c.drawString(sx + 26, strip_bot + 10.0, val)

        if i == 3 and record.payment_code:
            _draw_color_card_badge(c, record.payment_code, sx + cw - 36, strip_bot + 10, 30.0, 20.0, fonts)
        sx += cw

    # ------------------------------------------------------------------
    # 4. CUSTOMER & MERCHANT INFORMATION CARDS (Symmetrical & Compact)
    # ------------------------------------------------------------------
    cards_top = strip_bot - 14.0
    card_gap = 14.0
    card_w = (CONTENT_W - card_gap) / 2.0
    hdr_h = 26.0
    cards_h = 144.0
    cards_bot = cards_top - cards_h

    def _draw_green_info_card(x: float, title: str, ik: str) -> float:
        c.saveState()
        c.setFillColor(colors.white)
        c.setStrokeColor(theme.card_border)
        c.setLineWidth(0.9)
        c.roundRect(x, cards_bot, card_w, cards_h, 7, stroke=1, fill=1)

        hy = cards_top - hdr_h
        c.setFillColor(theme.accent_soft)
        c.roundRect(x, hy, card_w, hdr_h, 7, stroke=0, fill=1)
        c.rect(x, hy, card_w, 7, stroke=0, fill=1)

        c.setStrokeColor(theme.card_border)
        c.roundRect(x, cards_bot, card_w, cards_h, 7, stroke=1, fill=0)
        c.line(x, hy, x + card_w, hy)
        c.restoreState()

        _draw_green_icon(c, ik, x + 12, hy + 7, theme.primary_dark, size=12.0)
        c.setFillColor(theme.primary_dark)
        c.setFont(fonts["sans_bold"], 10.2)
        c.drawString(x + 29, hy + 9, title)
        return hy

    def _draw_card_row_divider(x: float, y: float) -> None:
        c.saveState()
        c.setStrokeColor(theme.table_stripe)
        c.setLineWidth(0.6)
        c.line(x + 12, y, x + card_w - 12, y)
        c.restoreState()

    # Left Card: Customer Information (1-line compact address!)
    hy1 = _draw_green_info_card(MARGIN_X, "Customer Information", "user")
    addr_1line = _format_customer_address_display(record.customer_address_lines)
    cust_rows = [
        ("Name:", record.customer_name, None),
        ("Email:", record.customer_email or "—", None),
        ("Phone:", record.customer_tel or "—", None),
        ("Address:", addr_1line, "pin"),
    ]
    row_step_c = (hy1 - cards_bot) / len(cust_rows)
    for idx_r, (lbl, val, icon_k) in enumerate(cust_rows):
        ry_top = hy1 - idx_r * row_step_c
        ry_bot = ry_top - row_step_c
        if idx_r < len(cust_rows) - 1:
            _draw_card_row_divider(MARGIN_X, ry_bot)
        text_y = ry_bot + (row_step_c - 7.5) / 2.0
        c.setFillColor(theme.text_main)
        c.setFont(fonts["sans_bold"], 8.5)
        c.drawString(MARGIN_X + 12, text_y, lbl)

        vx = MARGIN_X + 64
        if icon_k == "pin":
            _draw_green_icon(c, "pin", vx, text_y - 1.5, theme.accent, size=9.8)
            vx += 13

        max_vw = MARGIN_X + card_w - 10 - vx
        val_sz = 8.4
        while val_sz > 6.8 and pdfmetrics.stringWidth(val, fonts["sans"], val_sz) > max_vw:
            val_sz -= 0.3
        if pdfmetrics.stringWidth(val, fonts["sans"], val_sz) <= max_vw:
            c.setFillColor(theme.text_main)
            c.setFont(fonts["sans"], val_sz)
            c.drawString(vx, text_y, val)
        else:
            lines = _wrap(val, fonts["sans"], 7.8, max_vw)[:2]
            sy = ry_top - (row_step_c - 18) / 2.0 - 6.5
            c.setFillColor(theme.text_main)
            c.setFont(fonts["sans"], 7.8)
            for ln in lines:
                c.drawString(vx, sy, ln)
                sy -= 9.5

    # Right Card: Merchant Information
    rx = MARGIN_X + card_w + card_gap
    hy2 = _draw_green_info_card(rx, "Merchant Information", "store")
    merch_fields = [
        ("Merchant:", record.merchant_name, None),
        ("DBA:", record.dba_name, None),
        ("Address:", record.merchant_address, "pin"),
        ("Email:", record.merchant_email, None),
        ("Phone:", record.merchant_tel, None),
        ("Website:", record.merchant_domain, "globe"),
    ]
    row_step_m = (hy2 - cards_bot) / len(merch_fields)
    for idx_r, (lbl, val, icon_k) in enumerate(merch_fields):
        ry_top = hy2 - idx_r * row_step_m
        ry_bot = ry_top - row_step_m
        if idx_r < len(merch_fields) - 1:
            _draw_card_row_divider(rx, ry_bot)
        text_y = ry_bot + (row_step_m - 7.5) / 2.0
        c.setFillColor(theme.text_main)
        c.setFont(fonts["sans_bold"], 8.3)
        c.drawString(rx + 12, text_y, lbl)

        vx = rx + 64
        if icon_k == "pin":
            _draw_green_icon(c, "pin", vx, text_y - 1.5, theme.accent, size=9.5)
            vx += 13
        elif icon_k == "globe":
            _draw_green_icon(c, "globe", vx, text_y - 1.5, theme.accent, size=9.5)
            vx += 13

        max_vw = rx + card_w - 10 - vx
        disp = val or "—"
        val_sz = 8.2
        while val_sz > 6.7 and pdfmetrics.stringWidth(disp, fonts["sans"], val_sz) > max_vw:
            val_sz -= 0.3

        if icon_k == "globe" and val:
            c.setFillColor(theme.primary_dark)
            c.setFont(fonts["sans_semi"], val_sz)
            c.drawString(vx, text_y, disp)
            uw = pdfmetrics.stringWidth(disp, fonts["sans_semi"], val_sz)
            c.setStrokeColor(theme.primary_dark)
            c.setLineWidth(0.55)
            c.line(vx, text_y - 1.5, vx + uw, text_y - 1.5)
            href = val if val.startswith(("http://", "https://")) else f"https://{val}"
            c.linkURL(href, (vx, text_y - 2, vx + uw, text_y + 9), relative=0)
        elif pdfmetrics.stringWidth(disp, fonts["sans"], val_sz) <= max_vw:
            c.setFillColor(theme.text_main)
            c.setFont(fonts["sans"], val_sz)
            c.drawString(vx, text_y, disp)
        else:
            lines = _wrap(disp, fonts["sans"], 7.5, max_vw)[:2]
            sy = ry_top - (row_step_m - 17) / 2.0 - 6.0
            c.setFillColor(theme.text_main)
            c.setFont(fonts["sans"], 7.5)
            for ln in lines:
                c.drawString(vx, sy, ln)
                sy -= 9.0

    # ------------------------------------------------------------------
    # 5. TRANSACTION DETAILS PRODUCT CARD (only Subtotal & Total below row)
    # ------------------------------------------------------------------
    td_top = cards_bot - 14.0
    prod_lines = _wrap(record.product, fonts["sans_bold"], 9.5, 225.0)[:2]
    row_h = max(36.0, 16.0 + len(prod_lines) * 12.0)

    totals_h = 56.0
    td_h = 30.0 + 24.0 + row_h + totals_h + 12.0
    td_bot = td_top - td_h

    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(theme.card_border)
    c.setLineWidth(0.9)
    c.roundRect(MARGIN_X, td_bot, CONTENT_W, td_h, 7, stroke=1, fill=1)
    c.restoreState()

    _draw_green_icon(c, "clipboard", MARGIN_X + 14, td_top - 21, theme.primary_dark, size=12.0)
    c.setFillColor(theme.primary_dark)
    c.setFont(fonts["sans_bold"], 10.5)
    c.drawString(MARGIN_X + 31, td_top - 19, "Transaction Details")

    # Inner table box (Header + Product Row)
    it_x = MARGIN_X + 12.0
    it_w = CONTENT_W - 24.0
    it_top = td_top - 30.0
    it_hdr_h = 24.0
    it_hdr_bot = it_top - it_hdr_h
    it_row_bot = it_hdr_bot - row_h

    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(theme.card_border)
    c.setLineWidth(0.75)
    c.roundRect(it_x, it_row_bot, it_w, it_hdr_h + row_h, 5, stroke=1, fill=1)

    c.setFillColor(theme.table_header_bg)
    c.roundRect(it_x, it_hdr_bot, it_w, it_hdr_h, 5, stroke=0, fill=1)
    c.rect(it_x, it_hdr_bot, it_w, 5, stroke=0, fill=1)
    c.restoreState()

    c.setFillColor(colors.white)
    c.setFont(fonts["sans_semi"], 8.6)
    c.drawString(it_x + 14, it_hdr_bot + 8.0, "Product")
    c.drawCentredString(it_x + 282, it_hdr_bot + 8.0, "Quantity")
    c.drawCentredString(it_x + 374, it_hdr_bot + 8.0, "Unit Price")
    c.drawCentredString(it_x + 460, it_hdr_bot + 8.0, "Subtotal")

    # Vertical cell dividers
    c.setStrokeColor(theme.table_stripe)
    c.setLineWidth(0.6)
    for vx in (it_x + 240, it_x + 324, it_x + 418):
        c.line(vx, it_row_bot, vx, it_hdr_bot)

    _draw_green_icon(c, "cube", it_x + 12, it_hdr_bot - 22, theme.accent, size=12.0)
    py = it_hdr_bot - 21.0 if len(prod_lines) == 1 else it_hdr_bot - 15.5
    c.setFillColor(colors.HexColor("#111827"))
    c.setFont(fonts["sans_bold"], 9.3)
    for ln in prod_lines:
        c.drawString(it_x + 30, py, ln)
        py -= 11.5

    mid_row_y = it_row_bot + row_h / 2.0 - 3.5
    c.setFillColor(colors.HexColor("#111827"))
    c.setFont(fonts["sans_semi"], 9.5)
    c.drawCentredString(it_x + 282, mid_row_y, str(record.quantity))
    c.drawCentredString(it_x + 374, mid_row_y, f"${record.unit_price:,.2f}")
    c.setFont(fonts["sans_bold"], 9.5)
    c.drawCentredString(it_x + 460, mid_row_y, f"${record.amount_paid:,.2f}")

    # Sleek soft-tinted summary pill below product table (Subtotal & Total only)
    sum_w = 186.0
    sum_x = it_x + it_w - sum_w
    sum_bot = td_bot + 10.0
    sum_top = it_row_bot - 8.0
    c.saveState()
    c.setFillColor(theme.card_bg)
    c.setStrokeColor(theme.card_border)
    c.setLineWidth(0.75)
    c.roundRect(sum_x, sum_bot, sum_w, sum_top - sum_bot, 5, stroke=1, fill=1)
    c.restoreState()

    tot_lbl_x = sum_x + 12.0
    tot_val_x = sum_x + sum_w - 12.0
    ty = sum_top - 16.0

    c.setFillColor(theme.text_muted)
    c.setFont(fonts["sans"], 8.8)
    c.drawString(tot_lbl_x, ty, "Subtotal")
    c.setFillColor(theme.text_main)
    c.setFont(fonts["sans_semi"], 9.0)
    c.drawRightString(tot_val_x, ty, f"${record.amount_paid:,.2f}")

    c.setStrokeColor(theme.card_border)
    c.setLineWidth(0.8)
    c.line(tot_lbl_x, ty - 7.5, tot_val_x, ty - 7.5)

    c.setFillColor(theme.text_main)
    c.setFont(fonts["sans_bold"], 10.0)
    c.drawString(tot_lbl_x, ty - 23.0, "Total")
    c.setFillColor(theme.primary_dark)
    c.setFont(fonts["sans_bold"], 12.5)
    c.drawRightString(tot_val_x, ty - 24.0, f"${record.amount_paid:,.2f}")

    # ------------------------------------------------------------------
    # 6. TRANSACTION APPROVED + TRANSACTION VALUE BANNER
    # ------------------------------------------------------------------
    app_top = td_bot - 14.0
    app_h = 58.0
    app_bot = app_top - app_h

    c.saveState()
    c.setFillColor(theme.paid_bg)
    c.setStrokeColor(theme.paid_border)
    c.setLineWidth(0.9)
    c.roundRect(MARGIN_X, app_bot, CONTENT_W, app_h, 7, stroke=1, fill=1)
    c.restoreState()

    chk_cx = MARGIN_X + 30.0
    chk_cy = app_bot + app_h / 2.0
    c.setFillColor(theme.accent)
    c.circle(chk_cx, chk_cy, 15.0, stroke=0, fill=1)
    c.setStrokeColor(colors.white)
    c.setLineWidth(2.4)
    cp = c.beginPath()
    cp.moveTo(chk_cx - 6.0, chk_cy - 0.5)
    cp.lineTo(chk_cx - 1.5, chk_cy - 5.0)
    cp.lineTo(chk_cx + 6.5, chk_cy + 4.5)
    c.drawPath(cp, stroke=1, fill=0)

    c.setFillColor(theme.primary_dark)
    c.setFont(fonts["sans_bold"], 13.0)
    c.drawString(MARGIN_X + 56.0, app_bot + 31.0, "Transaction Approved")

    c.setFillColor(theme.text_muted)
    c.setFont(fonts["sans"], 8.5)
    c.drawString(MARGIN_X + 56.0, app_bot + 16.0, "This transaction has been successfully processed.")

    val_div_x = MARGIN_X + 364.0
    c.setStrokeColor(theme.paid_border)
    c.setLineWidth(0.9)
    c.line(val_div_x, app_bot + 10, val_div_x, app_top - 10)

    val_cx = val_div_x + (right_x - val_div_x) / 2.0
    c.setFillColor(theme.text_main)
    c.setFont(fonts["sans_bold"], 8.5)
    c.drawCentredString(val_cx, app_bot + 36.5, "Transaction Value")
    c.setFillColor(theme.primary_dark)
    c.setFont(fonts["sans_bold"], 17.0)
    c.drawCentredString(val_cx, app_bot + 15.0, f"${record.amount_paid:,.2f}")

    # ------------------------------------------------------------------
    # 7. PAYMENT METHOD & SECURE PAYMENT (Symmetrical Matching Cards)
    # ------------------------------------------------------------------
    pm_top = app_bot - 14.0
    pm_h = 76.0
    pm_bot = pm_top - pm_h
    pm_w = 326.0
    sec_x = MARGIN_X + pm_w + card_gap
    sec_w = CONTENT_W - pm_w - card_gap

    # Left card: Payment Method
    c.saveState()
    c.setFillColor(theme.card_bg)
    c.setStrokeColor(theme.card_border)
    c.setLineWidth(0.85)
    c.roundRect(MARGIN_X, pm_bot, pm_w, pm_h, 7, stroke=1, fill=1)
    # Right card: Secure Payment
    c.setFillColor(colors.white)
    c.roundRect(sec_x, pm_bot, sec_w, pm_h, 7, stroke=1, fill=1)
    c.restoreState()

    _draw_green_icon(c, "card", MARGIN_X + 14, pm_top - 19, theme.accent, size=12.0)
    c.setFillColor(theme.text_main)
    c.setFont(fonts["sans_bold"], 9.5)
    c.drawString(MARGIN_X + 31, pm_top - 17, "Payment Method")

    card_code = (record.payment_code or "").upper()
    if card_code in ("VI", "MC", "AX", "AMEX", "DI", "DS"):
        _draw_color_card_badge(c, card_code, MARGIN_X + 14.0, pm_bot + 14.0, 54.0, 28.0, fonts)
        info_x = MARGIN_X + 78.0
    else:
        info_x = MARGIN_X + 14.0

    brand_line = f"{record.payment_brand} ({card_code})" if card_code else record.payment_brand
    acct_display = record.masked_account or f"•••• {record.card_last4}"
    c.setFillColor(colors.HexColor("#111827"))
    c.setFont(fonts["sans_bold"], 9.0)

    has_gateway_meta = any((record.auth_number, record.entry_mode, record.source_code))
    if has_gateway_meta:
        c.drawString(info_x, pm_bot + 36.5, f"{brand_line}  •  {acct_display}")
        c.setFillColor(theme.text_muted)
        c.setFont(fonts["sans"], 7.9)
        c.drawString(
            info_x,
            pm_bot + 23.0,
            f"Auth: {record.auth_number or '—'}  •  Entry: {record.entry_mode or '—'}  •  Source: {record.source_code or '—'}",
        )
        c.drawString(info_x, pm_bot + 10.5, f"Type: {record.transaction_type or '—'}")
    else:
        c.drawString(info_x, pm_bot + 29.0, f"{brand_line}  •  {acct_display}")
        c.setFillColor(theme.text_muted)
        c.setFont(fonts["sans"], 8.2)
        c.drawString(info_x, pm_bot + 15.0, "Authorized Card Payment")

    # Right card content: Secure Payment
    _draw_green_icon(c, "shield_check", sec_x + 14, pm_top - 34, theme.primary_dark, size=19.0)
    c.setFillColor(theme.text_main)
    c.setFont(fonts["sans_bold"], 10.0)
    c.drawString(sec_x + 40, pm_top - 26, "Secure Payment")
    c.setFillColor(theme.text_muted)
    c.setFont(fonts["sans"], 7.9)
    c.drawString(sec_x + 40, pm_top - 39, "Your payment was processed")
    c.drawString(sec_x + 40, pm_top - 50, "safely and securely.")

    # ------------------------------------------------------------------
    # 8. CURVED FOOTER BANNER
    # ------------------------------------------------------------------
    c.saveState()
    # Soft outer wave
    c.setFillColor(theme.wave_accent)
    fw1 = c.beginPath()
    fw1.moveTo(0, 0)
    fw1.lineTo(0, 92)
    fw1.curveTo(PAGE_W * 0.25, 114, PAGE_W * 0.60, 82, PAGE_W, 108)
    fw1.lineTo(PAGE_W, 0)
    fw1.close()
    c.drawPath(fw1, stroke=0, fill=1)

    # Mid wave
    c.setFillColor(theme.banner_mid)
    fw2 = c.beginPath()
    fw2.moveTo(0, 0)
    fw2.lineTo(0, 82)
    fw2.curveTo(PAGE_W * 0.30, 102, PAGE_W * 0.68, 76, PAGE_W, 96)
    fw2.lineTo(PAGE_W, 0)
    fw2.close()
    c.drawPath(fw2, stroke=0, fill=1)

    # Deep footer body
    c.setFillColor(theme.primary_dark)
    fw3 = c.beginPath()
    fw3.moveTo(0, 0)
    fw3.lineTo(0, 74)
    fw3.curveTo(PAGE_W * 0.32, 92, PAGE_W * 0.68, 72, PAGE_W, 88)
    fw3.lineTo(PAGE_W, 0)
    fw3.close()
    c.drawPath(fw3, stroke=0, fill=1)
    c.restoreState()

    dba_words = (record.dba_name or record.merchant_name or "Company").split()
    brand_l1 = " ".join(dba_words[:2]) if len(dba_words) > 2 else (dba_words[0] if dba_words else "Company")
    brand_l2 = " ".join(dba_words[2:]) if len(dba_words) > 2 else (" ".join(dba_words[1:]) if len(dba_words) > 1 else "")

    foot_cols = [
        ("leaf_white", brand_l1, brand_l2),
        ("shield_check", "Secure", "Checkout"),
        ("lock", "PCI DSS", "Compliant"),
        ("headset", "Customer Support", record.merchant_tel or record.merchant_email),
    ]
    fc_w = CONTENT_W / 4.0
    for i, (ik, l1, l2) in enumerate(foot_cols):
        fx = MARGIN_X + i * fc_w
        if i > 0:
            c.setStrokeColor(theme.divider_tint)
            c.setLineWidth(0.75)
            c.line(fx, 40, fx, 66)

        if i == 0 and logo_bytes:
            try:
                w_drawn = _draw_white_footer_logo(c, logo_bytes, fx + 4, 52.0, max_w=108.0, max_h=26.0)
            except Exception:
                w_drawn = 0.0
            if w_drawn > 0:
                if w_drawn <= 30.0:
                    c.setFillColor(colors.white)
                    c.setFont(fonts["sans_semi"], 8.2)
                    c.drawString(fx + w_drawn + 10, 54, l1[:18])
                    c.setFont(fonts["sans"], 8.0)
                    c.drawString(fx + w_drawn + 10, 43, l2[:20])
                continue

        _draw_green_icon(c, ik, fx + 10, 44, colors.white, size=15.0)
        c.setFillColor(colors.white)
        c.setFont(fonts["sans_semi"], 8.2)
        c.drawString(fx + 30, 54, l1[:20])
        c.setFont(fonts["sans"], 8.0)
        c.drawString(fx + 30, 43, l2[:22])

    # Bottom "Thank You for Your Purchase!"
    ty_txt = "Thank You for Your Purchase!"
    c.setFillColor(colors.white)
    c.setFont(fonts["sans_italic"], 10.5)
    c.drawCentredString(PAGE_W / 2.0, 15.0, ty_txt)

    tw = pdfmetrics.stringWidth(ty_txt, fonts["sans_italic"], 10.5)
    c.setStrokeColor(theme.wave_accent)
    c.setLineWidth(0.75)
    c.line(MARGIN_X + 60, 18.5, (PAGE_W - tw) / 2.0 - 14, 18.5)
    c.line((PAGE_W + tw) / 2.0 + 14, 18.5, right_x - 60, 18.5)

    c.showPage()
    c.save()
    return output_path


# ==============================================================================
# ENTERPRISE MINIMAL (WHITE & GRAY) DESIGN
# ==============================================================================

def _initials(name: str) -> str:
    stop = {"THE", "AND", "OF", "FOR", "CORP", "LLC", "INC"}
    words = [w for w in name.upper().split() if w.isalpha() and w not in stop]
    if len(words) >= 2:
        return f"{words[0][0]}{words[1][0]}"
    if words:
        return words[0][:2]
    return "CO"


def _draw_grayscale_payment_icons(
    c: canvas.Canvas,
    right_x: float,
    y_top: float,
    active_code: str,
    fonts: Dict[str, str],
) -> None:
    badge_w, badge_h, gap = 36.0, 20.0, 5.0
    start_x = right_x - (4 * badge_w + 3 * gap)
    y_bot = y_top - badge_h
    code = (active_code or "").upper()
    for idx, net_code in enumerate(("VI", "MC", "AX", "DI")):
        bx = start_x + idx * (badge_w + gap)
        is_active = (code == net_code) or (net_code == "AX" and code == "AMEX") or (net_code == "DI" and code == "DS")
        c.saveState()
        c.setFillColor(colors.HexColor("#F7F7F7") if is_active else colors.white)
        c.setStrokeColor(colors.HexColor("#9CA3AF") if is_active else colors.HexColor("#E5E7EB"))
        c.setLineWidth(1.0 if is_active else 0.75)
        c.roundRect(bx, y_bot, badge_w, badge_h, 4, stroke=1, fill=1)
        ink_dark = colors.HexColor("#374151") if is_active else colors.HexColor("#6B7280")
        ink_mid = colors.HexColor("#6B7280") if is_active else colors.HexColor("#9CA3AF")
        if net_code == "VI":
            c.setFillColor(ink_dark)
            c.setFont(fonts["sans_bold"], 7.8)
            c.drawCentredString(bx + badge_w / 2.0, y_bot + 7.0, "VISA")
        elif net_code == "MC":
            cy = y_bot + badge_h / 2.0
            c.setFillColor(ink_dark)
            c.circle(bx + badge_w / 2.0 - 4.0, cy, 5.2, stroke=0, fill=1)
            c.setFillColor(ink_mid)
            c.circle(bx + badge_w / 2.0 + 4.0, cy, 5.2, stroke=0, fill=1)
        elif net_code == "AX":
            c.setFillColor(ink_dark)
            c.setFont(fonts["sans_bold"], 6.0)
            c.drawCentredString(bx + badge_w / 2.0, y_bot + 7.6, "AMEX")
        elif net_code == "DI":
            c.setFillColor(ink_dark)
            c.setFont(fonts["sans_bold"], 5.2)
            c.drawCentredString(bx + badge_w / 2.0, y_bot + 7.8, "DISCOVER")
        c.restoreState()


def _render_minimal(
    record: InvoiceRecord,
    output_path: Path,
    theme: InvoiceTheme,
    logo_bytes: Optional[bytes],
    fonts: Dict[str, str],
) -> Path:
    mx = 44.0
    cw = PAGE_W - 2 * mx
    right_x = PAGE_W - mx
    top_y = PAGE_H - 44.0

    c = canvas.Canvas(str(output_path), pagesize=A4)
    c.setTitle(f"{record.invoice_number} - {record.customer_name}")
    c.setAuthor(record.dba_name or record.merchant_name)

    c.setFillColor(colors.white)
    c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)

    logo_h = 0.0
    if logo_bytes:
        try:
            _, logo_h = _draw_custom_logo(c, logo_bytes, mx, top_y, max_w=132.0, max_h=38.0)
        except Exception:
            logo_h = 0.0
    if logo_h <= 0.0:
        c.setFillColor(theme.card_bg)
        c.setStrokeColor(theme.card_border)
        c.roundRect(mx, top_y - 34.0, 34.0, 34.0, 8, stroke=1, fill=1)
        c.setFillColor(theme.text_main)
        c.setFont(fonts["sans_bold"], 12.5)
        c.drawCentredString(mx + 17.0, top_y - 21.5, _initials(record.dba_name))
        logo_h = 34.0

    left_y = top_y - logo_h - 14.0
    company_name = record.dba_name or record.merchant_name
    c.setFillColor(theme.text_main)
    c.setFont(fonts["sans_bold"], 14.5)
    for ln in _wrap(company_name, fonts["sans_bold"], 14.5, 250.0)[:2]:
        c.drawString(mx, left_y, ln)
        left_y -= 17.0
    if record.merchant_name and record.merchant_name.lower() != company_name.lower():
        c.setFillColor(theme.text_muted)
        c.setFont(fonts["sans_semi"], 8.5)
        c.drawString(mx, left_y + 2, record.merchant_name)
        left_y -= 13.0
    left_y -= 2.0
    if record.merchant_domain:
        c.setFillColor(colors.HexColor("#374151"))
        c.setFont(fonts["sans"], 8.5)
        c.drawString(mx, left_y, record.merchant_domain)
        dw = pdfmetrics.stringWidth(record.merchant_domain, fonts["sans"], 8.5)
        href = record.merchant_domain if record.merchant_domain.startswith(("http://", "https://")) else f"https://{record.merchant_domain}"
        c.linkURL(href, (mx, left_y - 2, mx + dw, left_y + 9), relative=0)
        left_y -= 13.0
    if record.merchant_email:
        c.setFillColor(theme.text_muted)
        c.setFont(fonts["sans"], 8.5)
        c.drawString(mx, left_y, record.merchant_email)
        left_y -= 13.0
    if record.merchant_tel:
        c.setFillColor(theme.text_muted)
        c.setFont(fonts["sans"], 8.5)
        c.drawString(mx, left_y, record.merchant_tel)
        left_y -= 13.0

    _draw_grayscale_payment_icons(c, right_x, top_y, record.payment_code, fonts)
    inv_title_y = top_y - 46.0
    c.setFillColor(theme.text_main)
    c.setFont(fonts["sans_bold"], 21.0)
    c.drawRightString(right_x, inv_title_y, "INVOICE")

    pill_w, pill_h = 52.0, 18.0
    c.setFillColor(theme.paid_bg)
    c.setStrokeColor(theme.paid_border)
    c.roundRect(right_x - pill_w, inv_title_y - 25.0, pill_w, pill_h, 8, stroke=1, fill=1)
    c.setFillColor(theme.paid_text)
    c.circle(right_x - pill_w + 11.5, inv_title_y - 16.0, 2.2, stroke=0, fill=1)
    c.setFont(fonts["sans_bold"], 7.5)
    c.drawString(right_x - pill_w + 18.5, inv_title_y - 19.0, "PAID")

    meta_y = inv_title_y - 46.0
    for lbl, val, vfn in (
        ("Invoice Number", f"#{record.invoice_number}", fonts["mono_bold"]),
        ("Invoice Date", record.date_formatted, fonts["sans_semi"]),
        ("Order ID", record.order_id or "—", fonts["mono"]),
        ("Transaction ID", record.transaction_id or "—", fonts["mono"]),
    ):
        c.setFillColor(theme.text_muted)
        c.setFont(fonts["sans"], 8.5)
        c.drawString(right_x - 175.0, meta_y, lbl)
        c.setFillColor(theme.text_main)
        c.setFont(vfn, 8.8)
        c.drawRightString(right_x, meta_y, val)
        meta_y -= 14.5

    divider_y = min(left_y, meta_y) - 10.0
    c.setStrokeColor(theme.card_border)
    c.line(mx, divider_y, right_x, divider_y)

    cards_top = divider_y - 20.0
    card_gap = 18.0
    card_w = (cw - card_gap) / 2.0
    inner_w = card_w - 32.0

    billing_items: List[Tuple[str, str, float, colors.Color, float]] = [
        ("BILLING INFORMATION", fonts["sans_bold"], 7.5, theme.text_muted, 15.0),
        (record.customer_name, fonts["sans_bold"], 10.5, theme.text_main, 15.0),
    ]
    addr_display = _format_customer_address_display(record.customer_address_lines)
    if addr_display == "—":
        billing_items.append(("—", fonts["sans"], 8.5, colors.HexColor("#374151"), 12.5))
    else:
        for aln in record.customer_address_lines:
            for ln in _wrap(aln, fonts["sans"], 8.5, inner_w)[:2]:
                billing_items.append((ln, fonts["sans"], 8.5, colors.HexColor("#374151"), 12.5))
    if record.customer_email:
        for ln in _wrap(record.customer_email, fonts["sans"], 8.5, inner_w)[:2]:
            billing_items.append((ln, fonts["sans"], 8.5, theme.text_muted, 12.5))
    billing_items.append((f"Phone: {record.customer_tel}" if record.customer_tel else "Phone: —", fonts["sans"], 8.5, theme.text_muted, 12.5))

    merchant_items: List[Tuple[str, str, float, colors.Color, float]] = [
        ("MERCHANT INFORMATION", fonts["sans_bold"], 7.5, theme.text_muted, 15.0),
        (record.merchant_name or record.dba_name, fonts["sans_bold"], 10.5, theme.text_main, 14.5),
    ]
    if record.dba_name and record.dba_name.lower() != (record.merchant_name or "").lower():
        for ln in _wrap(f"DBA: {record.dba_name}", fonts["sans_semi"], 8.5, inner_w)[:2]:
            merchant_items.append((ln, fonts["sans_semi"], 8.5, colors.HexColor("#374151"), 13.0))
    for ln in _wrap(record.merchant_address, fonts["sans"], 8.5, inner_w)[:2]:
        merchant_items.append((ln, fonts["sans"], 8.5, colors.HexColor("#374151"), 12.5))
    if record.merchant_email:
        merchant_items.append((record.merchant_email, fonts["sans"], 8.5, theme.text_muted, 12.5))
    if record.merchant_tel:
        merchant_items.append((f"Phone: {record.merchant_tel}", fonts["sans"], 8.5, theme.text_muted, 12.5))
    if record.merchant_domain:
        merchant_items.append((record.merchant_domain, fonts["sans"], 8.5, colors.HexColor("#374151"), 12.5))

    info_h = max(132.0, 28.0 + sum(s for *_, s in billing_items), 28.0 + sum(s for *_, s in merchant_items))
    info_bot = cards_top - info_h
    for cx, items in ((mx, billing_items), (mx + card_w + card_gap, merchant_items)):
        c.setFillColor(theme.card_bg)
        c.setStrokeColor(theme.card_border)
        c.roundRect(cx, info_bot, card_w, info_h, 8, stroke=1, fill=1)
        ty = cards_top - 18.0
        for txt, fn, sz, col, step in items:
            c.setFillColor(col)
            c.setFont(fn, sz)
            c.drawString(cx + 16.0, ty, txt)
            ty -= step

    table_top = info_bot - 22.0
    tbl_hdr_h = 30.0
    prod_lines = _wrap(record.product, fonts["sans_bold"], 9.8, 255.0)[:3]
    tbl_row_h = max(52.0, 26.0 + len(prod_lines) * 13.5)
    tbl_bot = table_top - tbl_hdr_h - tbl_row_h
    hdr_bot = table_top - tbl_hdr_h

    c.setFillColor(colors.white)
    c.setStrokeColor(theme.card_border)
    c.roundRect(mx, tbl_bot, cw, tbl_hdr_h + tbl_row_h, 8, stroke=1, fill=1)
    c.setFillColor(theme.card_bg)
    c.roundRect(mx, hdr_bot, cw, tbl_hdr_h, 8, stroke=0, fill=1)
    c.rect(mx, hdr_bot, cw, 8, stroke=0, fill=1)
    c.setStrokeColor(theme.card_border)
    c.roundRect(mx, tbl_bot, cw, tbl_hdr_h + tbl_row_h, 8, stroke=1, fill=0)
    c.line(mx, hdr_bot, right_x, hdr_bot)

    c.setFillColor(theme.text_muted)
    c.setFont(fonts["sans_bold"], 8.0)
    c.drawString(mx + 16, hdr_bot + 11.5, "PRODUCT")
    c.drawRightString(mx + 324, hdr_bot + 11.5, "QUANTITY")
    c.drawRightString(mx + 416, hdr_bot + 11.5, "UNIT PRICE")
    c.drawRightString(right_x - 16, hdr_bot + 11.5, "SUBTOTAL")

    py = hdr_bot - 19.0
    c.setFillColor(theme.text_main)
    c.setFont(fonts["sans_bold"], 9.8)
    for ln in prod_lines:
        c.drawString(mx + 16, py, ln)
        py -= 13.5
    c.setFillColor(theme.text_muted)
    c.setFont(fonts["sans"], 8.2)
    c.drawString(mx + 16, py + 1.0, f"Order #{record.order_id or '—'}  •  {record.date_formatted}")

    c.setFillColor(theme.text_main)
    c.setFont(fonts["sans_semi"], 9.8)
    c.drawRightString(mx + 324, hdr_bot - 21.0, str(record.quantity))
    c.drawRightString(mx + 416, hdr_bot - 21.0, f"${record.unit_price:,.2f}")
    c.setFont(fonts["sans_bold"], 9.8)
    c.drawRightString(right_x - 16, hdr_bot - 21.0, f"${record.subtotal:,.2f}")

    lower_top = tbl_bot - 22.0
    pay_w = 248.0
    sum_w = cw - pay_w - card_gap
    sum_x = mx + pay_w + card_gap
    sum_rows = [("Subtotal", f"${record.subtotal:,.2f}", theme.text_main)]
    if record.discount > 0:
        sum_rows.append(("Discount", f"-${record.discount:,.2f}", colors.HexColor("#374151")))
    if record.adjustment > 0:
        sum_rows.append(("Adjustment", f"${record.adjustment:,.2f}", theme.text_main))
    sum_rows.append(("Shipping", "$0.00", theme.text_muted))
    sum_rows.append(("Tax", "$0.00", theme.text_muted))
    lower_h = max(124.0, 74.0 + len(sum_rows) * 17.5)
    lower_bot = lower_top - lower_h

    c.setFillColor(theme.card_bg)
    c.setStrokeColor(theme.card_border)
    c.roundRect(mx, lower_bot, pay_w, lower_h, 8, stroke=1, fill=1)
    c.roundRect(sum_x, lower_bot, sum_w, lower_h, 8, stroke=1, fill=1)

    c.setFillColor(theme.text_muted)
    c.setFont(fonts["sans_bold"], 7.5)
    c.drawString(mx + 16, lower_top - 18, "PAYMENT DETAILS")
    pdy = lower_top - 38.0
    for lbl, val in (
        ("Payment Type", f"{record.payment_brand} ({record.payment_code})" if record.payment_code else record.payment_brand),
        ("Transaction Type", record.transaction_type or "—"),
        ("Entry Mode", record.entry_mode or "—"),
        ("Authorization Number", record.auth_number or "—"),
    ):
        c.setFillColor(theme.text_muted)
        c.setFont(fonts["sans"], 8.4)
        c.drawString(mx + 16, pdy, lbl)
        c.setFillColor(theme.text_main)
        c.setFont(fonts["sans_semi"], 8.5)
        c.drawRightString(mx + pay_w - 16, pdy, val)
        pdy -= 19.0

    c.setFillColor(theme.text_muted)
    c.setFont(fonts["sans_bold"], 7.5)
    c.drawString(sum_x + 16, lower_top - 18, "SUMMARY")
    sy = lower_top - 38.0
    for lbl, val, col in sum_rows:
        c.setFillColor(theme.text_muted)
        c.setFont(fonts["sans"], 8.8)
        c.drawString(sum_x + 16, sy, lbl)
        c.setFillColor(col)
        c.setFont(fonts["sans_semi"], 9.0)
        c.drawRightString(right_x - 16, sy, val)
        sy -= 17.5

    c.setStrokeColor(theme.card_border)
    c.line(sum_x + 16, lower_bot + 38.0, right_x - 16, lower_bot + 38.0)
    c.setFillColor(theme.text_main)
    c.setFont(fonts["sans_bold"], 10.0)
    c.drawString(sum_x + 16, lower_bot + 15.5, "Grand Total")
    c.setFont(fonts["sans_bold"], 13.5)
    c.drawRightString(right_x - 16, lower_bot + 14.5, f"${record.amount_paid:,.2f}")

    c.setStrokeColor(theme.card_border)
    c.line(mx, 84.0, right_x, 84.0)
    c.setFillColor(theme.text_main)
    c.setFont(fonts["sans_semi"], 9.5)
    c.drawString(mx, 64.0, "Thank you for your purchase.")
    c.setFillColor(theme.text_muted)
    c.setFont(fonts["sans"], 8.5)
    c.drawString(mx, 49.0, "This invoice serves as proof of payment.")
    c.setFillColor(colors.HexColor("#9CA3AF"))
    c.setFont(fonts["sans"], 8.0)
    c.drawRightString(right_x, 49.0, f"#{record.invoice_number}  •  Page 1 of 1")

    c.showPage()
    c.save()
    return output_path


def _active_fonts(base_fonts: Dict[str, str], font_override: str = "sans") -> Dict[str, str]:
    aliases = {"helvetica": "sans", "times": "serif", "courier": "mono"}
    fam = aliases.get(font_override, font_override)
    valid = ("sans", "serif", "mono", *GOOGLE_FONT_FAMILIES.keys())
    if fam not in valid:
        fam = "sans"
    return {
        "sans": base_fonts.get(fam, base_fonts["sans"]),
        "sans_bold": base_fonts.get(f"{fam}_bold", base_fonts["sans_bold"]),
        "sans_semi": base_fonts.get("sans_semi" if fam == "sans" else f"{fam}_bold", base_fonts["sans_bold"]),
        "sans_italic": base_fonts.get(f"{fam}_italic", base_fonts["sans_italic"]),
        "mono": base_fonts.get(fam, base_fonts["mono"]) if fam in ("mono", "jetbrains_mono") else base_fonts["mono"],
        "mono_bold": base_fonts.get(f"{fam}_bold", base_fonts["mono_bold"]) if fam in ("mono", "jetbrains_mono") else base_fonts["mono_bold"],
    }


def render_invoice_pdf(
    record: InvoiceRecord,
    output_path: str | Path,
    theme_override: str = "auto",
    logo_bytes: Optional[bytes] = None,
    logo_path: Optional[str | Path] = None,
    font_override: str = "sans",
) -> Path:
    base_fonts = _register_fonts()
    fonts = _active_fonts(base_fonts, font_override)
    theme = resolve_theme(record.dba_name, record.merchant_domain, override=theme_override)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    resolved_logo_bytes = logo_bytes
    if resolved_logo_bytes is None and logo_path:
        lp = Path(logo_path)
        if lp.is_file():
            resolved_logo_bytes = lp.read_bytes()

    if theme.key == "minimal":
        return _render_minimal(record, out, theme, resolved_logo_bytes, fonts)
    return _render_client_green(record, out, theme, resolved_logo_bytes, fonts)
