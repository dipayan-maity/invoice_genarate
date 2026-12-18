"""
Visual themes for invoice PDF generation.
Supports:
  - Auto-detection by DBA/domain:
      * The Maximum Fuel Nutrition -> Maximum Fuel Green (client_green)
      * Luxe Glowing Derm          -> Luxe Coral-Rose (client_luxe)
      * Smiling Confidently/Dental -> Ocean Teal (client_teal)
      * Other / Corporate          -> Royal Navy (client_navy)
  - Custom hex color tinting (custom:#RRGGBB)
  - Enterprise Minimal (minimal)
"""

from __future__ import annotations

from dataclasses import dataclass
from reportlab.lib import colors


@dataclass(frozen=True)
class InvoiceTheme:
    key: str
    name: str
    primary_dark: colors.Color
    banner_mid: colors.Color
    accent: colors.Color
    accent_soft: colors.Color
    card_bg: colors.Color
    card_border: colors.Color
    text_main: colors.Color
    text_muted: colors.Color
    paid_bg: colors.Color
    paid_border: colors.Color
    paid_text: colors.Color
    table_header_bg: colors.Color
    table_stripe: colors.Color
    wave_light: colors.Color
    wave_mid: colors.Color
    wave_accent: colors.Color
    divider_tint: colors.Color
    heading_style: str = "sans"


def _mix(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int], t: float) -> colors.Color:
    r = int(round(rgb1[0] * (1 - t) + rgb2[0] * t))
    g = int(round(rgb1[1] * (1 - t) + rgb2[1] * t))
    b = int(round(rgb1[2] * (1 - t) + rgb2[2] * t))
    return colors.Color(r / 255.0, g / 255.0, b / 255.0)


def build_custom_theme(hex_str: str) -> InvoiceTheme:
    h = hex_str.lstrip("#")
    if len(h) != 6:
        return THEMES["client_navy"]
    try:
        base = (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return THEMES["client_navy"]
    white = (255, 255, 255)
    black = (15, 23, 32)
    return InvoiceTheme(
        key=f"custom:#{h.upper()}",
        name=f"Custom (#{h.upper()})",
        primary_dark=_mix(base, black, 0.45),
        banner_mid=_mix(base, black, 0.22),
        accent=_mix(base, white, 0.0),
        accent_soft=_mix(base, white, 0.84),
        card_bg=_mix(base, white, 0.95),
        card_border=_mix(base, white, 0.78),
        text_main=colors.HexColor("#1F2937"),
        text_muted=colors.HexColor("#4B5563"),
        paid_bg=_mix(base, white, 0.90),
        paid_border=_mix(base, white, 0.72),
        paid_text=_mix(base, black, 0.45),
        table_header_bg=_mix(base, black, 0.38),
        table_stripe=_mix(base, white, 0.88),
        wave_light=_mix(base, white, 0.88),
        wave_mid=_mix(base, white, 0.68),
        wave_accent=_mix(base, white, 0.35),
        divider_tint=_mix(base, white, 0.25),
        heading_style="sans",
    )


THEMES: dict[str, InvoiceTheme] = {
    "client_green": InvoiceTheme(
        key="client_green",
        name="Maximum Fuel Green (Logo Match)",
        primary_dark=colors.HexColor("#2B4F0D"),
        banner_mid=colors.HexColor("#4D7C12"),
        accent=colors.HexColor("#6AA40C"),
        accent_soft=colors.HexColor("#E7F2D4"),
        card_bg=colors.HexColor("#F7FAF3"),
        card_border=colors.HexColor("#DCE6CD"),
        text_main=colors.HexColor("#1F2937"),
        text_muted=colors.HexColor("#4B5563"),
        paid_bg=colors.HexColor("#EFF6E4"),
        paid_border=colors.HexColor("#D2E3B8"),
        paid_text=colors.HexColor("#2B4F0D"),
        table_header_bg=colors.HexColor("#335B10"),
        table_stripe=colors.HexColor("#EDF3E4"),
        wave_light=colors.HexColor("#EEF5E2"),
        wave_mid=colors.HexColor("#CEE2AE"),
        wave_accent=colors.HexColor("#9AC45A"),
        divider_tint=colors.HexColor("#5B8433"),
        heading_style="sans",
    ),
    "client_luxe": InvoiceTheme(
        key="client_luxe",
        name="Luxe Coral-Rose (Logo Match)",
        primary_dark=colors.HexColor("#722B30"),
        banner_mid=colors.HexColor("#9E4449"),
        accent=colors.HexColor("#C25C61"),
        accent_soft=colors.HexColor("#F8E5E6"),
        card_bg=colors.HexColor("#FCF8F8"),
        card_border=colors.HexColor("#ECD5D7"),
        text_main=colors.HexColor("#1F2937"),
        text_muted=colors.HexColor("#5C4B4D"),
        paid_bg=colors.HexColor("#FAF0F1"),
        paid_border=colors.HexColor("#E5C5C8"),
        paid_text=colors.HexColor("#722B30"),
        table_header_bg=colors.HexColor("#7A3035"),
        table_stripe=colors.HexColor("#F5E9EA"),
        wave_light=colors.HexColor("#FBEFF0"),
        wave_mid=colors.HexColor("#F1CFD2"),
        wave_accent=colors.HexColor("#D88A8E"),
        divider_tint=colors.HexColor("#A8595E"),
        heading_style="sans",
    ),
    "client_teal": InvoiceTheme(
        key="client_teal",
        name="Ocean Teal (Dental / Wellness)",
        primary_dark=colors.HexColor("#0F4C5C"),
        banner_mid=colors.HexColor("#16697A"),
        accent=colors.HexColor("#1B8A9C"),
        accent_soft=colors.HexColor("#DFF2F4"),
        card_bg=colors.HexColor("#F4FAFB"),
        card_border=colors.HexColor("#CCE4E8"),
        text_main=colors.HexColor("#1F2937"),
        text_muted=colors.HexColor("#4B5B60"),
        paid_bg=colors.HexColor("#EAF6F7"),
        paid_border=colors.HexColor("#C1E2E6"),
        paid_text=colors.HexColor("#0F4C5C"),
        table_header_bg=colors.HexColor("#135869"),
        table_stripe=colors.HexColor("#E9F4F5"),
        wave_light=colors.HexColor("#EAF7F8"),
        wave_mid=colors.HexColor("#C2E4E8"),
        wave_accent=colors.HexColor("#66B5C2"),
        divider_tint=colors.HexColor("#3D8A99"),
        heading_style="sans",
    ),
    "client_navy": InvoiceTheme(
        key="client_navy",
        name="Royal Navy (Corporate)",
        primary_dark=colors.HexColor("#1B365D"),
        banner_mid=colors.HexColor("#2B548C"),
        accent=colors.HexColor("#3B73B9"),
        accent_soft=colors.HexColor("#E3ECF7"),
        card_bg=colors.HexColor("#F6F9FC"),
        card_border=colors.HexColor("#D2DFEE"),
        text_main=colors.HexColor("#1F2937"),
        text_muted=colors.HexColor("#4B5563"),
        paid_bg=colors.HexColor("#EDF3FA"),
        paid_border=colors.HexColor("#C7D9EE"),
        paid_text=colors.HexColor("#1B365D"),
        table_header_bg=colors.HexColor("#224270"),
        table_stripe=colors.HexColor("#EBF1F8"),
        wave_light=colors.HexColor("#ECF2FA"),
        wave_mid=colors.HexColor("#C8DAF0"),
        wave_accent=colors.HexColor("#76A0D4"),
        divider_tint=colors.HexColor("#4E79B0"),
        heading_style="sans",
    ),
    "minimal": InvoiceTheme(
        key="minimal",
        name="Enterprise Minimal (White & Gray)",
        primary_dark=colors.HexColor("#111827"),
        banner_mid=colors.HexColor("#374151"),
        accent=colors.HexColor("#374151"),
        accent_soft=colors.HexColor("#F3F4F6"),
        card_bg=colors.HexColor("#F7F7F7"),
        card_border=colors.HexColor("#E5E7EB"),
        text_main=colors.HexColor("#111827"),
        text_muted=colors.HexColor("#6B7280"),
        paid_bg=colors.HexColor("#F3F4F6"),
        paid_border=colors.HexColor("#D1D5DB"),
        paid_text=colors.HexColor("#111827"),
        table_header_bg=colors.HexColor("#F7F7F7"),
        table_stripe=colors.HexColor("#FFFFFF"),
        wave_light=colors.HexColor("#FFFFFF"),
        wave_mid=colors.HexColor("#FFFFFF"),
        wave_accent=colors.HexColor("#FFFFFF"),
        divider_tint=colors.HexColor("#E5E7EB"),
        heading_style="sans",
    ),
}


def resolve_theme(dba_name: str, domain: str = "", override: str = "auto") -> InvoiceTheme:
    if override and override.startswith("custom:#"):
        return build_custom_theme(override.split(":", 1)[1])
    if override and override != "auto" and override in THEMES:
        return THEMES[override]
    haystack = f"{dba_name} {domain}".lower()
    if any(k in haystack for k in ("luxe", "derm", "glow", "skin", "beauty")):
        return THEMES["client_luxe"]
    if any(k in haystack for k in ("smiling", "smile", "teeth", "dental", "white", "steadfast")):
        return THEMES["client_teal"]
    if any(k in haystack for k in ("fuel", "nutrition")):
        return THEMES["client_green"]
    return THEMES["client_green"]
