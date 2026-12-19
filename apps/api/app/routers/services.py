"""Public & Admin Services Router: Document Converters + Request a Service Workflow."""
from __future__ import annotations

import io
import uuid
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as xml_escape
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.authz.context import ScopeContext
from app.authz.guards import require_role
from app.authz.roles import Role
from app.core.errors import NotFound, ValidationError
from app.core.security import decode_token
from app.db.postgres import get_pg_connection


def _optional_user_uuid(request: Request) -> uuid.UUID | None:
    auth = request.headers.get("Authorization") or ""
    if not auth.lower().startswith("bearer "):
        return None
    try:
        payload = decode_token(auth.split(" ", 1)[1].strip())
        sub = payload.get("sub")
        return uuid.UUID(str(sub)) if sub else None
    except Exception:
        return None

router = APIRouter()
SuperAdminCtx = Depends(require_role(Role.SUPER_ADMIN))

MAX_CONVERTER_BYTES = 15 * 1024 * 1024

SERVICE_CATEGORIES = {
    "TRAINING": "Training Services",
    "CUSTOM_SOFTWARE": "Custom Software Development",
    "WEB_MOBILE": "Web & Mobile Applications",
    "AI_ML": "AI / ML Development",
    "AUTOMATION": "Automation",
    "IT_CONSULTING": "IT Consulting",
    "OTHER": "Other Technical Services",
}

VALID_SERVICE_STATUSES = {
    "SUBMITTED",
    "UNDER_REVIEW",
    "APPROVED",
    "REJECTED",
    "IN_PROGRESS",
    "COMPLETED",
}


class ServiceRequestCreate(BaseModel):
    requesterName: str = Field(..., min_length=2, max_length=160)
    requesterEmail: str = Field(..., min_length=4, max_length=255)
    phone: Optional[str] = Field(None, max_length=40)
    organization: Optional[str] = Field(None, max_length=200)
    serviceCategory: str = Field(..., min_length=2, max_length=60)
    title: str = Field(..., min_length=3, max_length=220)
    description: str = Field(..., min_length=10, max_length=5000)
    budgetRange: Optional[str] = Field(None, max_length=80)
    timeline: Optional[str] = Field(None, max_length=80)


class ServiceRequestUpdate(BaseModel):
    status: Optional[str] = None
    assignedToUserId: Optional[str] = None
    adminNotes: Optional[str] = Field(None, max_length=4000)
    adminResponse: Optional[str] = Field(None, max_length=4000)


# --------------------------------------------------------------------------- Document Converters
def _build_minimal_docx(paragraphs: list[str]) -> bytes:
    """Create a valid OOXML .docx document from extracted text paragraphs."""
    body_xml = "".join(
        f"<w:p><w:r><w:t xml:space=\"preserve\">{xml_escape(p)}</w:t></w:r></w:p>"
        for p in (paragraphs or ["(Empty document)"])
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body_xml}<w:sectPr/></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def _build_minimal_pptx(slides_text: list[list[str]]) -> bytes:
    """Create a valid OOXML .pptx presentation with one slide per PDF page."""
    if not slides_text:
        slides_text = [["Empty Presentation"]]
    buf = io.BytesIO()
    slide_overrides = []
    pres_sld_ids = []
    pres_rels = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for idx, lines in enumerate(slides_text, start=1):
            text_body = "".join(
                f"<a:p><a:r><a:rPr lang=\"en-US\" sz=\"1400\"/><a:t>{xml_escape(line[:300])}</a:t></a:r></a:p>"
                for line in (lines[:18] or [f"Page {idx}"])
            )
            slide_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
                'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                "<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"
                "<p:grpSpPr/>"
                "<p:sp><p:nvSpPr><p:cNvPr id=\"2\" name=\"Content\"/><p:cNvSpPr><a:spLocks noGrp=\"1\"/></p:cNvSpPr><p:nvPr/></p:nvSpPr>"
                "<p:spPr><a:xfrm><a:off x=\"457200\" y=\"457200\"/><a:ext cx=\"8229600\" cy=\"5943600\"/></a:xfrm>"
                "<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></p:spPr>"
                f"<p:txBody><a:bodyPr/><a:lstStyle/>{text_body}</p:txBody></p:sp>"
                "</p:spTree></p:cSld></p:sld>"
            )
            zf.writestr(f"ppt/slides/slide{idx}.xml", slide_xml)
            slide_overrides.append(
                f'<Override PartName="/ppt/slides/slide{idx}.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            )
            pres_sld_ids.append(f'<p:sldId id="{255 + idx}" r:id="rId{idx}"/>')
            pres_rels.append(
                f'<Relationship Id="rId{idx}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
                f'Target="slides/slide{idx}.xml"/>'
            )

        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
            + "".join(slide_overrides)
            + "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "ppt/presentation.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            f"<p:sldIdLst>{''.join(pres_sld_ids)}</p:sldIdLst>"
            '<p:sldSz cx="9144000" cy="6858000" type="screen4x3"/>'
            '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        )
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(pres_rels)
            + "</Relationships>",
        )
    return buf.getvalue()


def _render_lines_to_pdf(title: str, sections: list[list[str]]) -> bytes:
    """Render extracted document lines/tables into a clean multi-page PDF."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 48
    c.setFont("Helvetica-Bold", 12)
    c.drawString(42, y, title[:90])
    y -= 22
    c.setFont("Helvetica", 9.5)
    for sec_idx, lines in enumerate(sections):
        if sec_idx > 0 and y < height - 100:
            c.showPage()
            y = height - 48
            c.setFont("Helvetica", 9.5)
        for line in lines:
            for chunk_start in range(0, max(1, len(line)), 95):
                if y < 48:
                    c.showPage()
                    y = height - 48
                    c.setFont("Helvetica", 9.5)
                c.drawString(42, y, line[chunk_start : chunk_start + 95])
                y -= 13
        y -= 8
    c.save()
    return buf.getvalue()


@router.post("/convert/{conversion_type}")
async def convert_document(
    conversion_type: str,
    file: UploadFile = File(...),
) -> Response:
    """Convert documents across PDF, Word (DOCX), Excel (XLSX), PowerPoint (PPTX), and Images."""
    ctype = conversion_type.strip().lower()
    raw = await file.read(MAX_CONVERTER_BYTES + 1)
    if not raw:
        raise ValidationError("Uploaded file is empty.")
    if len(raw) > MAX_CONVERTER_BYTES:
        raise ValidationError("File size exceeds 15 MB limit.")

    fname = (file.filename or "document").rsplit(".", 1)[0][:60] or "converted"

    if ctype == "pdf-to-image":
        import fitz
        doc = fitz.open(stream=raw, filetype="pdf")
        if doc.page_count == 0:
            raise ValidationError("PDF contains no pages.")
        if doc.page_count == 1:
            png = doc[0].get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes("png")
            return Response(content=png, media_type="image/png", headers={"Content-Disposition": f'attachment; filename="{fname}.png"'})
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
            for i in range(min(doc.page_count, 50)):
                zf.writestr(f"page_{i+1}.png", doc[i].get_pixmap(matrix=fitz.Matrix(1.75, 1.75)).tobytes("png"))
        return Response(content=zbuf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{fname}_pages.zip"'})

    if ctype == "image-to-pdf":
        import fitz
        from PIL import Image
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        img_bytes = io.BytesIO()
        img.save(img_bytes, format="PNG")
        pdf = fitz.open()
        rect = fitz.Rect(0, 0, img.width, img.height)
        page = pdf.new_page(width=img.width, height=img.height)
        page.insert_image(rect, stream=img_bytes.getvalue())
        return Response(content=pdf.tobytes(), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{fname}.pdf"'})

    if ctype == "pdf-to-word":
        import fitz
        doc = fitz.open(stream=raw, filetype="pdf")
        paras: list[str] = []
        for page in doc:
            for line in page.get_text("text").splitlines():
                if line.strip():
                    paras.append(line.strip())
        out_bytes = _build_minimal_docx(paras)
        return Response(
            content=out_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{fname}.docx"'},
        )

    if ctype == "pdf-to-excel":
        import fitz
        import openpyxl
        doc = fitz.open(stream=raw, filetype="pdf")
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Extracted PDF"
        for p_idx, page in enumerate(doc, start=1):
            for l_idx, line in enumerate(page.get_text("text").splitlines(), start=1):
                if line.strip():
                    cols = [c.strip() for c in line.split("  ") if c.strip()] or [line.strip()]
                    ws.append([p_idx, l_idx, *cols])
        out = io.BytesIO()
        wb.save(out)
        return Response(
            content=out.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{fname}.xlsx"'},
        )

    if ctype == "pdf-to-ppt":
        import fitz
        doc = fitz.open(stream=raw, filetype="pdf")
        slides = [[l.strip() for l in page.get_text("text").splitlines() if l.strip()] for page in doc]
        out_bytes = _build_minimal_pptx(slides)
        return Response(
            content=out_bytes,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            headers={"Content-Disposition": f'attachment; filename="{fname}.pptx"'},
        )

    if ctype == "word-to-pdf":
        lines: list[str] = []
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                xml_data = zf.read("word/document.xml")
            root = ET.fromstring(xml_data)
            lines = ["".join(p.itertext()).strip() for p in root.iter() if p.tag.endswith("}p") and "".join(p.itertext()).strip()]
        except Exception as exc:
            raise ValidationError("Invalid DOCX file.") from exc
        return Response(content=_render_lines_to_pdf(fname, [lines or ["(Empty DOCX)"]]), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{fname}.pdf"'})

    if ctype == "excel-to-pdf":
        import openpyxl
        try:
            wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
        except Exception as exc:
            raise ValidationError("Invalid XLSX file.") from exc
        sections: list[list[str]] = []
        for sheet in wb.worksheets[:10]:
            s_lines = [f"[Sheet: {sheet.title}]"]
            for row in sheet.iter_rows(values_only=True):
                vals = [str(v) if v is not None else "" for v in row]
                if any(vals):
                    s_lines.append(" | ".join(vals))
            sections.append(s_lines)
        return Response(content=_render_lines_to_pdf(fname, sections or [["(Empty Workbook)"]]), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{fname}.pdf"'})

    if ctype == "ppt-to-pdf":
        slides_sections: list[list[str]] = []
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                slide_names = sorted([n for n in zf.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")])
                for idx, sn in enumerate(slide_names, start=1):
                    root = ET.fromstring(zf.read(sn))
                    texts = [el.text.strip() for el in root.iter() if el.tag.endswith("}t") and el.text and el.text.strip()]
                    slides_sections.append([f"Slide {idx}:", *(texts or ["(No text)"])])
        except Exception as exc:
            raise ValidationError("Invalid PPTX file.") from exc
        return Response(content=_render_lines_to_pdf(fname, slides_sections or [["(Empty Presentation)"]]), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{fname}.pdf"'})

    raise ValidationError(f"Unsupported conversion type: {conversion_type}")


# --------------------------------------------------------------------------- Request a Service Workflow
@router.post("/requests")
async def submit_service_request(
    payload: ServiceRequestCreate,
    request: Request,
) -> dict[str, Any]:
    """Submit a public or authenticated IT/Training/AI service request."""
    cat = payload.serviceCategory.strip().upper()
    if cat not in SERVICE_CATEGORIES:
        raise ValidationError(f"Invalid serviceCategory. Must be one of: {', '.join(sorted(SERVICE_CATEGORIES))}")

    user_uuid = _optional_user_uuid(request)
    tracking = f"SRV-{uuid.uuid4().hex[:8].upper()}"

    async with get_pg_connection() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO service_requests (
                user_id, tracking_code, requester_name, requester_email, phone, organization,
                service_category, title, description, budget_range, timeline, status
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, 'SUBMITTED')
            RETURNING id, tracking_code, service_category, title, status, created_at
            """,
            user_uuid,
            tracking,
            payload.requesterName.strip(),
            payload.requesterEmail.strip().lower(),
            payload.phone,
            payload.organization,
            cat,
            payload.title.strip(),
            payload.description.strip(),
            payload.budgetRange,
            payload.timeline,
        )
    return {"success": True, "data": {**dict(row), "id": str(row["id"]), "created_at": row["created_at"].isoformat()}}


@router.get("/requests/track")
async def track_service_request(
    trackingCode: str = Query(..., min_length=4),
    email: str = Query(..., min_length=4),
) -> dict[str, Any]:
    """Track a submitted service request using trackingCode + requesterEmail."""
    async with get_pg_connection() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, tracking_code, requester_name, requester_email, organization,
                   service_category, title, description, status, admin_response, created_at, updated_at
            FROM service_requests
            WHERE UPPER(tracking_code) = UPPER($1) AND LOWER(requester_email) = LOWER($2)
            """,
            trackingCode.strip(),
            email.strip(),
        )
        if not row:
            raise NotFound("Service request not found for the provided tracking code and email.")
        d = dict(row)
        d["id"] = str(d["id"])
        d["created_at"] = d["created_at"].isoformat()
        d["updated_at"] = d["updated_at"].isoformat()
        return {"success": True, "data": d}


@router.get("/requests/my")
async def my_service_requests(ctx: ScopeContext = Depends(require_role(Role.STUDENT, Role.TRAINER, Role.HOD, Role.ADMIN, Role.SUPER_ADMIN))) -> dict[str, Any]:
    """List service requests submitted by the authenticated user."""
    u_uuid = uuid.UUID(str(ctx.user_id))
    async with get_pg_connection() as conn:
        rows = await conn.fetch(
            """
            SELECT id, tracking_code, service_category, title, description, status, admin_response, created_at, updated_at
            FROM service_requests
            WHERE user_id = $1
            ORDER BY created_at DESC
            """,
            u_uuid,
        )
        items = [{**dict(r), "id": str(r["id"]), "created_at": r["created_at"].isoformat(), "updated_at": r["updated_at"].isoformat()} for r in rows]
        return {"success": True, "data": items}


@router.get("/admin/requests")
async def admin_list_service_requests(
    status: Optional[str] = Query(None),
    ctx: ScopeContext = SuperAdminCtx,
) -> dict[str, Any]:
    """Super Admin view of submitted platform service requests."""
    async with get_pg_connection() as conn:
        rows = await conn.fetch(
            """
            SELECT sr.*, u_a.name AS assigned_to_name
            FROM service_requests sr
            LEFT JOIN users u_a ON u_a.id = sr.assigned_to_user_id
            WHERE ($1::text IS NULL OR sr.status = UPPER($1::text))
            ORDER BY sr.created_at DESC
            """,
            status,
        )
        items = []
        for r in rows:
            d = dict(r)
            d["id"] = str(d["id"])
            if d.get("user_id"):
                d["user_id"] = str(d["user_id"])
            if d.get("assigned_to_user_id"):
                d["assigned_to_user_id"] = str(d["assigned_to_user_id"])
            d["created_at"] = d["created_at"].isoformat()
            d["updated_at"] = d["updated_at"].isoformat()
            items.append(d)
        return {"success": True, "data": items}


@router.patch("/admin/requests/{request_id}")
async def admin_update_service_request(
    request_id: str,
    payload: ServiceRequestUpdate,
    ctx: ScopeContext = SuperAdminCtx,
) -> dict[str, Any]:
    """Super Admin assignment, status transition, internal notes & user response."""
    try:
        r_uuid = uuid.UUID(request_id)
    except (ValueError, TypeError):
        raise NotFound("Invalid service request ID.")

    new_status = payload.status.strip().upper() if payload.status else None
    if new_status and new_status not in VALID_SERVICE_STATUSES:
        raise ValidationError(f"Invalid status. Must be one of: {', '.join(sorted(VALID_SERVICE_STATUSES))}")

    assigned_uuid = None
    if payload.assignedToUserId:
        try:
            assigned_uuid = uuid.UUID(payload.assignedToUserId)
        except (ValueError, TypeError):
            raise ValidationError("Invalid assignedToUserId.")

    async with get_pg_connection() as conn:
        row = await conn.fetchrow(
            """
            UPDATE service_requests
            SET status = COALESCE($2, status),
                assigned_to_user_id = COALESCE($3, assigned_to_user_id),
                admin_notes = COALESCE($4, admin_notes),
                admin_response = COALESCE($5, admin_response),
                updated_at = NOW()
            WHERE id = $1
            RETURNING id, tracking_code, status, assigned_to_user_id, admin_notes, admin_response, updated_at
            """,
            r_uuid,
            new_status,
            assigned_uuid,
            payload.adminNotes,
            payload.adminResponse,
        )
        if not row:
            raise NotFound("Service request not found.")
        d = dict(row)
        d["id"] = str(d["id"])
        if d.get("assigned_to_user_id"):
            d["assigned_to_user_id"] = str(d["assigned_to_user_id"])
        d["updated_at"] = d["updated_at"].isoformat()
        return {"success": True, "data": d}
