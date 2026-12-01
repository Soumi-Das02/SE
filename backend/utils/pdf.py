from io import BytesIO
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

TEAL_DARK = colors.HexColor("#0F766E")
TEAL_LIGHT = colors.HexColor("#CCFBF1")
SLATE_BG = colors.HexColor("#F8FAFC")
BORDER_GRAY = colors.HexColor("#CBD5E1")
TEXT_DARK = colors.HexColor("#0F172A")
TEXT_MUTED = colors.HexColor("#475569")


def _header_block(title: str, subtitle: str) -> list:
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "LabTitle",
        parent=styles["Heading1"],
        fontSize=18,
        textColor=colors.white,
        leading=22,
        spaceAfter=2,
    )
    sub_style = ParagraphStyle(
        "LabSub",
        parent=styles["Normal"],
        fontSize=9,
        textColor=TEAL_LIGHT,
        leading=12,
    )
    banner_data = [[
        Paragraph(f"<b>MedLab Diagnostics &amp; Pathology</b>", title_style),
    ], [
        Paragraph(f"{title} &bull; {subtitle}", sub_style),
    ]]
    banner = Table(banner_data, colWidths=[180 * mm])
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), TEAL_DARK),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (0, 0), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
            ]
        )
    )
    return [banner, Spacer(1, 8 * mm)]


def generate_lab_report_pdf(order, patient, doctor, results: Iterable, samples: Iterable) -> bytes:
    """Generate a formatted diagnostic laboratory test report PDF."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )
    styles = getSampleStyleSheet()
    elements = _header_block("OFFICIAL LABORATORY TEST REPORT", f"Order {order.order_id}")

    sample_ids = ", ".join(s.sample_id for s in samples) if samples else "N/A"
    referring_doc = doctor.name if doctor else "Self / Walk-in"

    info_data = [
        ["Patient ID:", patient.patient_id, "Order ID:", order.order_id],
        ["Patient Name:", patient.name, "Order Date:", order.order_date.strftime("%d-%b-%Y %H:%M")],
        ["Age / Gender:", f"{patient.age} yrs / {patient.gender}", "Sample ID(s):", sample_ids],
        ["Phone:", patient.phone, "Referred By:", referring_doc],
    ]
    info_table = Table(info_data, colWidths=[30 * mm, 60 * mm, 30 * mm, 60 * mm])
    info_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_BG),
                ("BOX", (0, 0), (-1, -1), 0.75, BORDER_GRAY),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TEXTCOLOR", (0, 0), (-1, -1), TEXT_DARK),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.extend([info_table, Spacer(1, 7 * mm)])

    table_rows = [["Test Name", "Observed Value", "Unit", "Reference Range", "Flag"]]
    flag_styles = []
    results_list = list(results)
    for idx, res in enumerate(results_list, start=1):
        test = res.test
        ref_range = f"{test.ref_min:g} - {test.ref_max:g}"
        table_rows.append(
            [
                test.test_name,
                f"{res.result_value:g}",
                test.unit,
                ref_range,
                res.flag,
            ]
        )
        if res.flag == "High":
            flag_styles.append(("TEXTCOLOR", (4, idx), (4, idx), colors.HexColor("#DC2626")))
        elif res.flag == "Low":
            flag_styles.append(("TEXTCOLOR", (4, idx), (4, idx), colors.HexColor("#D97706")))
        else:
            flag_styles.append(("TEXTCOLOR", (4, idx), (4, idx), colors.HexColor("#16A34A")))

    results_table = Table(table_rows, colWidths=[64 * mm, 30 * mm, 25 * mm, 38 * mm, 23 * mm])
    base_style = [
        ("BACKGROUND", (0, 0), (-1, 0), TEAL_DARK),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9.5),
        ("FONTSIZE", (0, 1), (-1, -1), 9),
        ("ALIGN", (1, 1), (1, -1), "RIGHT"),
        ("ALIGN", (3, 1), (4, -1), "CENTER"),
        ("FONTNAME", (4, 1), (4, -1), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_BG]),
        ("BOX", (0, 0), (-1, -1), 0.75, BORDER_GRAY),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]
    results_table.setStyle(TableStyle(base_style + flag_styles))
    elements.extend([results_table, Spacer(1, 10 * mm)])

    approver_name = "Authorized Signatory"
    approval_dt = ""
    if results_list:
        first_approved = next((r for r in results_list if r.approver), None)
        if first_approved and first_approved.approver:
            approver_name = first_approved.approver.name
        if results_list[0].approval_date:
            approval_dt = results_list[0].approval_date.strftime("%d-%b-%Y %H:%M")

    sig_style = ParagraphStyle("Sig", parent=styles["Normal"], fontSize=9, textColor=TEXT_DARK, leading=13)
    muted_style = ParagraphStyle("Muted", parent=styles["Normal"], fontSize=8, textColor=TEXT_MUTED)
    elements.append(
        Paragraph(
            f"<b>Approval Status:</b> Approved<br/>"
            f"<b>Verified &amp; Approved By:</b> {approver_name}<br/>"
            f"<b>Approval Timestamp:</b> {approval_dt or 'N/A'}",
            sig_style,
        )
    )
    elements.append(Spacer(1, 6 * mm))
    elements.append(
        Paragraph(
            "Note: This is an electronically verified diagnostic report generated by MedLab Diagnostics.",
            muted_style,
        )
    )

    doc.build(elements)
    return buffer.getvalue()


def generate_invoice_pdf(invoice, order, patient, items: Iterable) -> bytes:
    """Generate a printable billing invoice PDF."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )
    styles = getSampleStyleSheet()
    elements = _header_block("DIAGNOSTIC BILLING INVOICE", f"Invoice {invoice.invoice_id}")

    info_data = [
        ["Invoice ID:", invoice.invoice_id, "Invoice Date:", invoice.invoice_date.strftime("%d-%b-%Y %H:%M")],
        ["Order ID:", order.order_id, "Payment Status:", invoice.payment_status],
        ["Patient ID:", patient.patient_id, "Payment Mode:", invoice.payment_mode or "Pending"],
        ["Patient Name:", patient.name, "Phone:", patient.phone],
        ["Address:", patient.address, "", ""],
    ]
    info_table = Table(info_data, colWidths=[30 * mm, 60 * mm, 32 * mm, 58 * mm])
    info_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_BG),
                ("BOX", (0, 0), (-1, -1), 0.75, BORDER_GRAY),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                ("SPAN", (1, 4), (3, 4)),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, 3), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TEXTCOLOR", (0, 0), (-1, -1), TEXT_DARK),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.extend([info_table, Spacer(1, 7 * mm)])

    rows = [["#", "Test Code", "Test Name", "Sample Type", "Amount (INR)"]]
    for idx, item in enumerate(items, start=1):
        t = item.test
        rows.append([str(idx), t.test_id, t.test_name, t.sample_type, f"Rs. {t.price:,.2f}"])

    items_table = Table(rows, colWidths=[12 * mm, 26 * mm, 76 * mm, 32 * mm, 34 * mm])
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), TEAL_DARK),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (0, 0), (0, -1), "CENTER"),
                ("ALIGN", (4, 0), (4, -1), "RIGHT"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_BG]),
                ("BOX", (0, 0), (-1, -1), 0.75, BORDER_GRAY),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.extend([items_table, Spacer(1, 6 * mm)])

    balance_due = max(0.0, round(invoice.amount - invoice.amount_paid, 2))
    totals_data = [
        ["Total Billed Amount:", f"Rs. {invoice.amount:,.2f}"],
        ["Amount Paid:", f"Rs. {invoice.amount_paid:,.2f}"],
        ["Balance Due:", f"Rs. {balance_due:,.2f}"],
    ]
    totals_table = Table(totals_data, colWidths=[140 * mm, 40 * mm])
    totals_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("BACKGROUND", (0, 2), (-1, 2), TEAL_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.75, BORDER_GRAY),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.extend([totals_table, Spacer(1, 8 * mm)])
    muted_style = ParagraphStyle("MutedInv", parent=styles["Normal"], fontSize=8, textColor=TEXT_MUTED)
    elements.append(Paragraph("Thank you for choosing MedLab Diagnostics. Please retain this invoice for your records.", muted_style))

    doc.build(elements)
    return buffer.getvalue()
