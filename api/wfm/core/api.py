from __future__ import annotations

from django.http import HttpRequest
from ninja import Router, Schema

from wfm.accounts.models import Role

from . import telemetry
from .branding import current_branding
from .errors import ApiError
from .features import CORE
from .permissions import RoleSessionAuth
from .tasks import ping

router = Router(tags=["system"])


class WorkerPingOut(Schema):
    ok: bool
    apiTraceId: str  # noqa: N815 - camelCase on the wire
    workerTraceId: str  # noqa: N815


@router.post(
    "/ping-worker",
    auth=RoleSessionAuth(Role.ADMIN, feature=CORE),
    response=WorkerPingOut,
    summary="Round trip through the background worker",
)
def ping_worker(request: HttpRequest) -> WorkerPingOut:
    """Is the worker alive, and does trace context survive the queue? Both trace ids should match
    when tracing is on."""
    try:
        result = ping.delay().get(timeout=5)
    except Exception:
        raise ApiError(
            503, "worker.unavailable", "Worker unavailable", "The background worker did not answer."
        ) from None
    return WorkerPingOut(
        ok=True, apiTraceId=telemetry.trace_id_hex(), workerTraceId=result["trace_id"]
    )


class PaletteOut(Schema):
    brand: str
    brandSoft: str  # noqa: N815


class BrandingOut(Schema):
    productName: str  # noqa: N815
    customerName: str  # noqa: N815
    logoUrl: str | None = None  # noqa: N815
    logoBadge: str | None = None  # noqa: N815
    tagline: str | None = None
    footer: str | None = None
    light: PaletteOut | None = None
    dark: PaletteOut | None = None


@router.get(
    "/branding",
    auth=None,
    response=BrandingOut,
    summary="This deployment's product name, logo and colours",
)
def branding(request: HttpRequest) -> BrandingOut:
    """Public on purpose: the login page shows the logo before anyone signs in. Nothing here is
    secret or personal (BRAND-02)."""
    b = current_branding()
    return BrandingOut(
        productName=b.product_name,
        customerName=b.customer_name,
        logoUrl=b.logo_url,
        logoBadge=b.logo_badge,
        tagline=b.tagline,
        footer=b.footer,
        light=PaletteOut(brand=b.light.brand, brandSoft=b.light.brand_soft) if b.light else None,
        dark=PaletteOut(brand=b.dark.brand, brandSoft=b.dark.brand_soft) if b.dark else None,
    )
