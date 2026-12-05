"""White-label branding (BRAND-01..05): one product, each customer's own name, logo and colours."""

from __future__ import annotations

import pytest
from django.test import Client

from wfm.accounts.models import Role, User
from wfm.core.branding import (
    DEFAULT_PRODUCT_NAME,
    BrandingMisconfiguredError,
    contrast,
    parse_branding,
)

GIJIMA = {
    "WFM_BRAND_PRODUCT_NAME": "Gijima WFM",
    "WFM_BRAND_CUSTOMER_NAME": "Gijima",
    "WFM_BRAND_LOGO_URL": "/gijima-logo.png",
    "WFM_BRAND_LOGO_BADGE": "#000000",
    "WFM_BRAND_TAGLINE": "Technology people",
    "WFM_BRAND_FOOTER": "A proudly South African company focused on customer service.",
    "WFM_BRAND_COLOR": "#2a4fd0",
    "WFM_BRAND_COLOR_DARK": "#7b95ff",
}


class TestParsing:
    def test_nothing_set_gives_the_neutral_product(self) -> None:
        b = parse_branding({})
        assert b.product_name == DEFAULT_PRODUCT_NAME
        assert b.customer_name == ""
        assert b.logo_url is None
        assert b.light is None
        assert b.dark is None

    def test_a_full_customer_configuration_is_accepted(self) -> None:
        b = parse_branding(GIJIMA)
        assert b.product_name == "Gijima WFM"
        assert b.logo_url == "/gijima-logo.png"
        assert b.light is not None
        assert b.light.brand == "#2a4fd0"
        assert b.dark is not None
        assert b.dark.brand == "#7b95ff"

    def test_the_built_in_colours_pass_the_same_rules(self) -> None:
        # Failure caught: a check so strict the product's own look could not be configured.
        b = parse_branding(GIJIMA)
        assert b.light is not None
        assert b.dark is not None
        assert contrast(b.light.brand, b.light.brand_soft) >= 4.5
        assert contrast(b.dark.brand, b.dark.brand_soft) >= 4.5

    @pytest.mark.parametrize(
        "url",
        [
            "https://cdn.example.com/logo.png",  # another host
            "//cdn.example.com/logo.png",  # scheme-relative: still another host
            "/brand/../secret.png",  # climbing out of the folder
            "/brand/logo.png?x=1",  # query strings could carry anything
            "/brand/logo.gif",  # not an allowed image type
            "javascript:alert(1)",
            "logo.png",  # relative to whatever page is open
        ],
    )
    def test_a_logo_must_be_an_image_on_this_site(self, url: str) -> None:
        with pytest.raises(BrandingMisconfiguredError, match="WFM_BRAND_LOGO_URL"):
            parse_branding({"WFM_BRAND_LOGO_URL": url})

    def test_a_brand_colour_that_fails_contrast_stops_the_app(self) -> None:
        # Yellow under white button text is unreadable (NFR-08).
        with pytest.raises(BrandingMisconfiguredError, match="fails WCAG AA") as caught:
            parse_branding({"WFM_BRAND_COLOR": "#f5c400", "WFM_BRAND_COLOR_DARK": "#7b95ff"})
        assert "button text" in str(caught.value)

    def test_a_dark_theme_colour_must_be_light_enough(self) -> None:
        with pytest.raises(BrandingMisconfiguredError, match="WFM_BRAND_COLOR_DARK"):
            parse_branding({"WFM_BRAND_COLOR": "#2a4fd0", "WFM_BRAND_COLOR_DARK": "#10182b"})

    def test_light_and_dark_colours_come_together(self) -> None:
        with pytest.raises(BrandingMisconfiguredError, match="together"):
            parse_branding({"WFM_BRAND_COLOR": "#2a4fd0"})

    def test_a_colour_must_be_a_six_digit_hex(self) -> None:
        with pytest.raises(BrandingMisconfiguredError, match="#2a4fd0"):
            parse_branding({"WFM_BRAND_COLOR": "blue", "WFM_BRAND_COLOR_DARK": "#7b95ff"})

    def test_a_badge_needs_a_logo(self) -> None:
        with pytest.raises(BrandingMisconfiguredError, match="no logo"):
            parse_branding({"WFM_BRAND_LOGO_BADGE": "#000000"})

    @pytest.mark.parametrize("value", ["x" * 121, "two\nlines", "tab\there"])
    def test_text_is_one_short_line(self, value: str) -> None:
        with pytest.raises(BrandingMisconfiguredError, match="one line"):
            parse_branding({"WFM_BRAND_TAGLINE": value})


@pytest.mark.django_db
class TestEndpoint:
    def _get(self, client: Client) -> dict[str, object]:
        response = client.get("/api/v1/system/branding")
        assert response.status_code == 200
        body: dict[str, object] = response.json()
        return body

    def test_anonymous_visitors_get_it_for_the_login_page(self, settings) -> None:  # type: ignore[no-untyped-def]
        settings.WFM_BRANDING = GIJIMA
        body = self._get(Client())
        assert body == {
            "productName": "Gijima WFM",
            "customerName": "Gijima",
            "logoUrl": "/gijima-logo.png",
            "logoBadge": "#000000",
            "tagline": "Technology people",
            "footer": "A proudly South African company focused on customer service.",
            "light": {"brand": "#2a4fd0", "brandSoft": "#e2e6f7"},
            "dark": {"brand": "#7b95ff", "brandSoft": "#232c43"},
        }

    @pytest.mark.parametrize("role", list(Role))
    def test_every_role_gets_the_same_answer(self, role: Role, settings) -> None:  # type: ignore[no-untyped-def]
        settings.WFM_BRANDING = GIJIMA
        user = User.objects.create_user(username=f"u-{role.value}", password="x", role=role)
        client = Client()
        client.force_login(user)
        assert self._get(client) == self._get(Client())

    def test_unset_branding_answers_with_the_neutral_product(self, settings) -> None:  # type: ignore[no-untyped-def]
        settings.WFM_BRANDING = {}
        body = self._get(Client())
        assert body["productName"] == DEFAULT_PRODUCT_NAME
        assert body["logoUrl"] is None
        assert body["light"] is None

    def test_it_is_not_a_write_and_takes_no_input(self) -> None:
        assert Client().post("/api/v1/system/branding").status_code == 405
