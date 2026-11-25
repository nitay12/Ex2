"""Projector view: shows ONLY the QR fallback or poll results the lecturer
revealed - never attendance, flags or questions."""
from __future__ import annotations

import io

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from .. import totp
from ..config import phone_reachable_base
from ..context import Ctx, current_lesson, final_qr_active, loads, qr_visible, require_lecturer
from ..live import poll_rounds, revealed_poll

router = APIRouter(prefix="/api/projector")


def _qr_url(ctx: Ctx, request: Request, lesson: dict, now: float) -> tuple[str, float]:
    step = ctx.settings.qr_step_s
    code = totp.short_code(lesson["secret"], "qr", int(now // step))
    # A QR that says "localhost" can't be opened by a phone, so swap in the LAN address.
    base = ctx.settings.public_base_url or phone_reachable_base(str(request.base_url).rstrip("/"))
    return f"{base}/?qr={code}", step - (now % step)


@router.get("/state")
def projector_state(request: Request, ctx: Ctx = Depends(require_lecturer)):
    lesson = current_lesson(ctx)
    now = ctx.now()
    if not lesson:
        return {"mode": "idle", "title": None}
    out = {"title": lesson["title"], "mode": "idle"}
    if qr_visible(ctx, lesson, now):
        url, expires_in = _qr_url(ctx, request, lesson, now)
        out.update(mode="qr", qr={"url": url, "expires_in": expires_in,
                                  "final": final_qr_active(ctx, lesson, now) and not lesson["qr_open"]})
        return out
    poll = revealed_poll(ctx, lesson["id"])
    if poll:
        out.update(mode="poll", poll={"question": poll["question"],
                                      "options": loads(poll["options_json"], {}),
                                      "rounds": poll_rounds(ctx, poll, revealed_only=True)})
    return out


@router.get("/qr.svg")
def projector_qr(request: Request, ctx: Ctx = Depends(require_lecturer)):
    lesson = current_lesson(ctx)
    now = ctx.now()
    if not lesson or not qr_visible(ctx, lesson, now):
        return Response(status_code=404)
    import qrcode
    import qrcode.image.svg

    url, _ = _qr_url(ctx, request, lesson, now)
    img = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=20, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})
