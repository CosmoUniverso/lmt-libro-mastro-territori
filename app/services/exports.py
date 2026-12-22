import csv
import io
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def circulation_as_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2, default=_json_default)


def circulation_as_csv(report: dict) -> str:
    output = io.StringIO()
    fieldnames = [
        "book",
        "territory_number",
        "territory_title",
        "zone_name",
        "checkouts_6m",
        "checkouts_12m",
        "checkouts_all_time",
        "returns_6m",
        "returns_12m",
        "returns_all_time",
        "open_assignments",
        "last_checkout_at",
        "last_return_at",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in report["territories"]:
        writer.writerow(
            {
                **row,
                "last_checkout_at": _iso(row["last_checkout_at"]),
                "last_return_at": _iso(row["last_return_at"]),
            }
        )
    return output.getvalue()


def circulation_as_pdf(report: dict, *, timezone_name: str = "Europe/Rome") -> bytes:
    """Genera un PDF multipagina leggibile e stampabile del report completo."""
    output = io.BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=12 * mm,
        bottomMargin=13 * mm,
        title="LMT - Report completo percorrenza territori",
        author="LMT - Libro Mastro Territori",
        subject="Uscite, rientri e stato corrente dei territori",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "LmtTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=17,
        leading=20,
        alignment=TA_LEFT,
        spaceAfter=5 * mm,
    )
    heading_style = ParagraphStyle(
        "LmtHeading",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        spaceBefore=3 * mm,
        spaceAfter=2 * mm,
    )
    small_style = ParagraphStyle(
        "LmtSmall",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=7.2,
        leading=9,
    )
    table_header_style = ParagraphStyle(
        "LmtTableHeader",
        parent=small_style,
        fontName="Helvetica-Bold",
        textColor=colors.white,
        alignment=TA_CENTER,
        leading=8,
    )
    table_cell_style = ParagraphStyle(
        "LmtTableCell",
        parent=small_style,
        alignment=TA_LEFT,
        leading=8,
    )

    timezone = ZoneInfo(timezone_name)
    book = report.get("filters", {}).get("book", "ordinary")
    book_label = "commerciali" if book == "commercial" else "ordinari"
    as_of = _to_local(report["as_of"], timezone)
    period_6m = report["period_6m"]
    period_12m = report["period_12m"]
    totals = report["totals"]

    story = [
        Paragraph(f"LMT - Report percorrenza territori {book_label}", title_style),
        Paragraph(
            f"Libro mastro: territori {book_label}. Situazione al {as_of.strftime('%d/%m/%Y %H:%M')} ({timezone_name}). "
            "Ogni assegnazione conta una sola uscita, anche quando comprende copia fisica e digitale.",
            styles["BodyText"],
        ),
        Spacer(1, 4 * mm),
        Paragraph("Riepilogo generale", heading_style),
    ]

    summary_data = [
        [
            _p("Indicatore", table_header_style),
            _p("6 mesi", table_header_style),
            _p("12 mesi", table_header_style),
            _p("Totale storico", table_header_style),
        ],
        ["Uscite", totals["checkouts_6m"], totals["checkouts_12m"], totals["checkouts_all_time"]],
        ["Rientri completati", totals["returns_6m"], totals["returns_12m"], totals["returns_all_time"]],
        ["Territori movimentati", totals["territories_with_checkouts_6m"], totals["territories_with_checkouts_12m"], "-"],
        ["Assegnazioni ancora aperte", "-", "-", totals["open_assignments"]],
        ["Territori mai usciti", "-", "-", totals["territories_never_checked_out"]],
        ["Territori inclusi", "-", "-", totals["territories_total"]],
    ]
    summary = Table(summary_data, colWidths=[72 * mm, 38 * mm, 38 * mm, 38 * mm], repeatRows=1)
    summary.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324d")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
                ("ALIGN", (1, 1), (-1, -1), "CENTER"),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#94a3b8")),
                ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f8fafc")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.extend(
        [
            summary,
            Spacer(1, 3 * mm),
            Paragraph(
                "Intervalli: ultimi 6 mesi dal "
                f"{_to_local(period_6m['from'], timezone).strftime('%d/%m/%Y')} al "
                f"{_to_local(period_6m['to'], timezone).strftime('%d/%m/%Y')}; ultimi 12 mesi dal "
                f"{_to_local(period_12m['from'], timezone).strftime('%d/%m/%Y')} al "
                f"{_to_local(period_12m['to'], timezone).strftime('%d/%m/%Y')}.",
                small_style,
            ),
            PageBreak(),
            Paragraph("Dettaglio per territorio", heading_style),
        ]
    )

    headers = [
        "Terr.",
        "Zona",
        "Uscite<br/>6m",
        "Uscite<br/>12m",
        "Uscite<br/>tot.",
        "Rientri<br/>6m",
        "Rientri<br/>12m",
        "Rientri<br/>tot.",
        "Aperte",
        "Ultima uscita",
        "Ultimo rientro",
    ]
    detail_data = [[_p(value, table_header_style, allow_markup=True) for value in headers]]
    for row in report["territories"]:
        detail_data.append(
            [
                str(row["territory_number"]),
                _p(row["zone_name"], table_cell_style),
                row["checkouts_6m"],
                row["checkouts_12m"],
                row["checkouts_all_time"],
                row["returns_6m"],
                row["returns_12m"],
                row["returns_all_time"],
                row["open_assignments"],
                _format_local(row["last_checkout_at"], timezone),
                _format_local(row["last_return_at"], timezone),
            ]
        )
    detail_data.append(
        [
            _p("TOTALE", table_header_style),
            "",
            totals["checkouts_6m"],
            totals["checkouts_12m"],
            totals["checkouts_all_time"],
            totals["returns_6m"],
            totals["returns_12m"],
            totals["returns_all_time"],
            totals["open_assignments"],
            "",
            "",
        ]
    )

    detail = Table(
        detail_data,
        repeatRows=1,
        colWidths=[18 * mm, 43 * mm, 15 * mm, 15 * mm, 16 * mm, 15 * mm, 15 * mm, 16 * mm, 13 * mm, 29 * mm, 29 * mm],
    )
    detail_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324d")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 1), (-1, -1), 6.8),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (2, 0), (8, -1), "CENTER"),
        ("ALIGN", (9, 0), (10, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#17324d")),
        ("TEXTCOLOR", (0, -1), (-1, -1), colors.white),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
    ]
    for index in range(1, len(detail_data) - 1):
        if index % 2 == 0:
            detail_style.append(("BACKGROUND", (0, index), (-1, index), colors.HexColor("#f1f5f9")))
    detail.setStyle(TableStyle(detail_style))
    story.append(detail)

    document.build(story, onFirstPage=_page_footer, onLaterPages=_page_footer, canvasmaker=_InvariantCanvas)
    return output.getvalue()


class _InvariantCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("invariant", 1)
        super().__init__(*args, **kwargs)


def _page_footer(pdf_canvas, document) -> None:
    pdf_canvas.saveState()
    pdf_canvas.setFont("Helvetica", 7)
    pdf_canvas.setFillColor(colors.HexColor("#475569"))
    pdf_canvas.drawString(10 * mm, 7 * mm, "LMT - Libro Mastro Territori")
    pdf_canvas.drawRightString(
        landscape(A4)[0] - 10 * mm,
        7 * mm,
        f"Pagina {pdf_canvas.getPageNumber()}",
    )
    pdf_canvas.restoreState()


def _p(
    value: object,
    style: ParagraphStyle,
    *,
    allow_markup: bool = False,
) -> Paragraph:
    text = str(value) if allow_markup else escape(str(value))
    return Paragraph(text, style)


def _to_local(value: datetime, timezone: ZoneInfo) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo("UTC"))
    return value.astimezone(timezone)


def _format_local(value: datetime | None, timezone: ZoneInfo) -> str:
    if value is None:
        return "Mai"
    return _to_local(value, timezone).strftime("%d/%m/%Y")


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value else ""


def _json_default(value):
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(type(value).__name__)
