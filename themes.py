"""
Visual themes for invoice PDF generation.
Supports:
  - Auto-detection by DBA/domain:
      * The Maximum Fuel Nutrition -> Forest Green Receipt (client_green)
      * Luxe Glowing Derm          -> Luxe Rose-Plum Receipt (client_luxe)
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
    if override and override != "auto" and override in THEMES:
        return THEMES[override]
    haystack = f"{dba_name} {domain}".lower()
    if any(k in haystack for k in ("luxe", "derm", "glow", "skin", "beauty")):
        return THEMES["client_luxe"]
    return THEMES["client_green"]
