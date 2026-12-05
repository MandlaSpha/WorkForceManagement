"""White-label branding (BRAND-01..05): the product's name, the customer's logo and colours.

The product is sold to more than one contact centre, so nothing customer-specific is built in.
Each deployment names its own branding in environment variables (deploy/.env.example). Like the
feature switch, a mistake stops the application starting rather than shipping something that
breaks the login page or fails the contrast rules (NFR-08):

- a logo must be a same-origin path to an image the web container serves (no other host, so the
  page never loads anything from outside the deployment);
- a brand colour must keep white button text, and its own text on its tinted background, at
  WCAG AA (4.5:1) in the theme it is for; light and dark are set together or not at all;
- text settings are short, single-line plain text (the web app never renders them as HTML).

The values are not secret and not personal: they are served to anyone, signed in or not, because
the login page shows them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

DEFAULT_PRODUCT_NAME = "Workforce Management"

# Surfaces the brand colour is drawn on, from web/src/app/styles/index.css. Keep in step.
LIGHT_ON_BRAND = "#ffffff"  # --brand-contrast: text on a brand button
LIGHT_SURFACE = "#fbfbfc"  # --surface: the soft tint is mixed onto this
LIGHT_CANVAS = "#eceef2"  # --canvas: brand-coloured links sit on this
DARK_ON_BRAND = "#0c1020"
DARK_SURFACE = "#141a22"
DARK_CANVAS = "#0c0f14"
LIGHT_SOFT_MIX = 0.12  # share of the brand colour in --brand-soft
DARK_SOFT_MIX = 0.15

MIN_CONTRAST = 4.5
MAX_TEXT_LENGTH = 120

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
# A path on this site: no scheme, no host ("//x"), no parent steps, no query string.
_LOGO_PATH = re.compile(r"^/(?!/)[A-Za-z0-9._/-]+\.(png|svg|webp)$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class BrandingMisconfiguredError(ImproperlyConfigured):
    """A WFM_BRAND_* setting cannot be used. Raised at start-up so it never goes live."""


@dataclass(frozen=True)
class Palette:
    brand: str
    brand_soft: str


@dataclass(frozen=True)
class Branding:
    product_name: str
    customer_name: str
    logo_url: str | None
    logo_badge: str | None
    tagline: str | None
    footer: str | None
    light: Palette | None
    dark: Palette | None


# --- colour arithmetic (WCAG 2.1 relative luminance) ---------------------------------------


def _rgb(hex_colour: str) -> tuple[int, int, int]:
    h = hex_colour.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(c):02x}" for c in rgb)


def _luminance(hex_colour: str) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _rgb(hex_colour)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def mix(colour: str, onto: str, share: float) -> str:
    """`share` of `colour` laid over `onto`, as CSS color-mix in sRGB would."""
    c, o = _rgb(colour), _rgb(onto)
    r, g, b = (share * c[i] + (1 - share) * o[i] for i in range(3))
    return _hex((r, g, b))


# --- parsing ---------------------------------------------------------------------------------


def _text(name: str, value: str) -> str | None:
    text = value.strip()
    if not text:
        return None
    if len(text) > MAX_TEXT_LENGTH or _CONTROL.search(text):
        raise BrandingMisconfiguredError(
            f"{name} must be one line of at most {MAX_TEXT_LENGTH} characters."
        )
    return text


def _colour(name: str, value: str) -> str | None:
    text = value.strip()
    if not text:
        return None
    if not _HEX.match(text):
        raise BrandingMisconfiguredError(f"{name} must be a colour like #2a4fd0.")
    return text.lower()


def _palette(
    name: str, brand: str, *, on_brand: str, surface: str, canvas: str, soft_mix: float
) -> Palette:
    soft = mix(brand, surface, soft_mix)
    checks = {
        "button text on it": contrast(brand, on_brand),
        "it as text on its own tint": contrast(brand, soft),
        "it as text on the page background": contrast(brand, canvas),
    }
    failing = [f"{what} {ratio:.2f}:1" for what, ratio in checks.items() if ratio < MIN_CONTRAST]
    if failing:
        raise BrandingMisconfiguredError(
            f"{name}={brand} fails WCAG AA ({MIN_CONTRAST}:1): {'; '.join(failing)}. "
            "Pick a darker shade for the light theme or a lighter one for the dark theme."
        )
    return Palette(brand=brand, brand_soft=soft)


def parse_branding(env: dict[str, str]) -> Branding:
    """Read the WFM_BRAND_* settings. `env` maps each name to its raw value ("" when unset)."""
    product_name = _text("WFM_BRAND_PRODUCT_NAME", env.get("WFM_BRAND_PRODUCT_NAME", ""))
    customer_name = _text("WFM_BRAND_CUSTOMER_NAME", env.get("WFM_BRAND_CUSTOMER_NAME", ""))

    logo_url = env.get("WFM_BRAND_LOGO_URL", "").strip() or None
    if logo_url is not None and (not _LOGO_PATH.match(logo_url) or ".." in logo_url):
        raise BrandingMisconfiguredError(
            "WFM_BRAND_LOGO_URL must be a path on this site to a .png, .svg or .webp file, "
            "such as /brand/logo.svg. Other hosts are not allowed."
        )
    logo_badge = _colour("WFM_BRAND_LOGO_BADGE", env.get("WFM_BRAND_LOGO_BADGE", ""))
    if logo_badge and not logo_url:
        raise BrandingMisconfiguredError("WFM_BRAND_LOGO_BADGE is set but there is no logo.")

    light = _colour("WFM_BRAND_COLOR", env.get("WFM_BRAND_COLOR", ""))
    dark = _colour("WFM_BRAND_COLOR_DARK", env.get("WFM_BRAND_COLOR_DARK", ""))
    if bool(light) != bool(dark):
        raise BrandingMisconfiguredError(
            "Set WFM_BRAND_COLOR and WFM_BRAND_COLOR_DARK together, so both themes match."
        )

    light_palette = dark_palette = None
    if light and dark:
        light_palette = _palette(
            "WFM_BRAND_COLOR",
            light,
            on_brand=LIGHT_ON_BRAND,
            surface=LIGHT_SURFACE,
            canvas=LIGHT_CANVAS,
            soft_mix=LIGHT_SOFT_MIX,
        )
        dark_palette = _palette(
            "WFM_BRAND_COLOR_DARK",
            dark,
            on_brand=DARK_ON_BRAND,
            surface=DARK_SURFACE,
            canvas=DARK_CANVAS,
            soft_mix=DARK_SOFT_MIX,
        )

    return Branding(
        product_name=product_name or DEFAULT_PRODUCT_NAME,
        customer_name=customer_name or "",
        logo_url=logo_url,
        logo_badge=logo_badge,
        tagline=_text("WFM_BRAND_TAGLINE", env.get("WFM_BRAND_TAGLINE", "")),
        footer=_text("WFM_BRAND_FOOTER", env.get("WFM_BRAND_FOOTER", "")),
        light=light_palette,
        dark=dark_palette,
    )


@lru_cache(maxsize=8)
def _parse_cached(items: tuple[tuple[str, str], ...]) -> Branding:
    return parse_branding(dict(items))


def current_branding() -> Branding:
    """This deployment's branding. Read each time so a test can override the setting."""
    return _parse_cached(tuple(sorted(settings.WFM_BRANDING.items())))
