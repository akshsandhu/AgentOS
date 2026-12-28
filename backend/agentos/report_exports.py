import json
import math
import re

from io import BytesIO
from pathlib import Path
from threading import Lock
from xml.sax.saxutils import escape

from fastapi import HTTPException
from fastapi.responses import Response

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import reportlab

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    LongTable,
    TableStyle,
    Spacer
)


PDF_ROWS = 100
EXCEL_ROWS = 2500
TEXT_LIMIT = 24000


FONT_NAME = "AgentOSExport"

FONT_PATH = (
    Path(reportlab.__file__).parent
    / "fonts"
    / "Vera.ttf"
)

if FONT_PATH.is_file():

    pdfmetrics.registerFont(
        TTFont(FONT_NAME, str(FONT_PATH))
    )

else:

    FONT_NAME = "Helvetica"


def text(value, limit=TEXT_LIMIT):

    if value is None:
        return "N/A"

    if isinstance(value, (dict, list, tuple)):

        value = json.dumps(
            value,
            ensure_ascii=False,
            default=str
        )

    value = re.sub(
        r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]",
        "",
        str(value)
    )

    if len(value) > limit:

        return value[:limit] + " [truncated]"

    return value


def chunks(value):

    value = text(value)

    return [
        value[i:i + 1200]
        for i in range(0, len(value), 1200)
    ] or [""]


def export_tables(job):

    r = job.get("result") or {}

    tables = []

    def add(
        name,
        headers,
        rows,
        widths,
        cell_limit=300
    ):

        tables.append((
            name,
            headers,
            rows,
            widths,
            cell_limit
        ))


    add(
        "Task summary",
        ["Field", "Value"],
        [
            ["Task ID", job.get("id")],

            ["Created", job.get("created")],

            ["Objective", job.get("question")],

            ["Status", job.get("status")],

            ["Mode", job.get("mode")],

            ["Engine", job.get("engine")],

            ["Review verdict", r.get("review_verdict")],

            ["Revision count", r.get("revision_count")],

            [
                "Selected files",
                len(job.get("file_ids") or [])
            ],

            [
                "Scope",
                "Saved workflow results only. Ad hoc SQL "
                "queries, charts and cleaning previews "
                "are not included."
            ],

            [
                "Interpretation",
                "Quality scores are structural metrics, "
                "not business-rule compliance. Outliers "
                "and review flags require investigation."
            ],

            [
                "Verification",
                "Generated narrative and code are not "
                "independently verified by this export."
            ]
        ],
        [24, 76],
        4500
    )


    profiles = []
    fields = []
    stats = []
    policies = []
    notes = []
    correlations = []


    for p in r.get("profiles") or []:

        source = p.get("source", "Unknown")

        if p.get("error"):

            notes.append([
                source,
                "Profile error",
                p["error"]
            ])

            continue


        quality = p.get("quality_components") or {}

        profiles.append([
            source,

            p.get("rows"),

            p.get("columns"),

            p.get("missing_cells"),

            p.get("duplicate_rows"),

            p.get("malformed_rows"),

            p.get("quality_score"),

            quality.get("completeness"),

            quality.get("non_duplicate_rows"),

            quality.get("row_format_validity"),

            p.get("truncated")
        ])


        for f in p.get("fields") or []:

            fields.append([
                source,

                f.get("name"),

                f.get("type"),

                f.get("missing"),

                f.get("missing_percent"),

                f.get("distinct"),

                f.get("identifier_candidate"),

                f.get("duplicate_identifier_rows"),

                f.get("top_values")
            ])


            if f.get("type") == "numeric":

                stats.append([
                    source,

                    f.get("name"),

                    f.get("min"),

                    f.get("max"),

                    f.get("mean"),

                    f.get("median"),

                    f.get("stddev"),

                    f.get("q1"),

                    f.get("q3"),

                    f.get("iqr_outlier_count"),

                    f.get("zscore_outlier_count"),

                    f.get("iqr_outlier_examples"),

                    f.get("zscore_outlier_examples")
                ])


        policy = p.get("policy_validation") or {}

        raw_policy = p.get("policy_validation")

        if isinstance(raw_policy, dict):

            policy_entries = [raw_policy]

        elif isinstance(raw_policy, list):

            policy_entries = [
                entry
                for entry in raw_policy
                if isinstance(entry, dict)
            ]

        else:

            policy_entries = []


        for policy in policy_entries:

            for rule in policy.get("rules") or []:

                policies.append([

                    source,

                    policy.get("policy"),

                    rule.get("id"),

                    rule.get("type"),

                    rule.get("column"),

                    rule.get("status"),

                    rule.get("count"),

                    rule.get("record_examples"),

                    rule.get("value_examples")

                ])


            notes.append([

                source,

                "Policy summary",

                {
                    key: policy.get(key)

                    for key in (
                        "policy",
                        "rows_checked",
                        "failed_rules",
                        "review_rules",
                        "not_evaluated_rules",
                        "truncated",
                        "malformed_rows"
                    )
                }

            ])


        for note in p.get("notes") or []:

            notes.append([
                source,
                "Methodology",
                note
            ])


        for entry in p.get("correlations") or []:

            correlations.append([
                source,
                entry
            ])


    add(
        "Data quality",
        [
            "Dataset",
            "Rows",
            "Columns",
            "Missing cells",
            "Duplicate rows",
            "Malformed rows",
            "Quality %",
            "Completeness %",
            "Non-duplicate %",
            "Format validity %",
            "Truncated"
        ],
        profiles,
        [22, 7, 7, 9, 9, 9, 8, 10, 10, 10, 8]
    )


    add(
        "Column profile",
        [
            "Dataset",
            "Column",
            "Type",
            "Missing",
            "Missing %",
            "Distinct",
            "ID candidate",
            "Duplicate IDs",
            "Top values"
        ],
        fields,
        [19, 15, 10, 8, 9, 8, 9, 10, 24]
    )


    add(
        "Numeric statistics",
        [
            "Dataset",
            "Column",
            "Min",
            "Max",
            "Mean",
            "Median",
            "Std dev",
            "Q1",
            "Q3",
            "IQR count",
            "Z count",
            "IQR examples",
            "Z examples"
        ],
        stats,
        [16, 12, 7, 7, 8, 8, 8, 7, 7, 8, 8, 12, 12]
    )


    add(
        "Policy validation",
        [
            "Dataset",
            "Policy",
            "Rule ID",
            "Type",
            "Column",
            "Status",
            "Count",
            "Data records",
            "Values"
        ],
        policies,
        [17, 16, 8, 13, 12, 9, 7, 12, 12]
    )


    add(
        "Methodology",
        ["Dataset", "Type", "Details"],
        notes,
        [20, 16, 64],
        1500
    )


    add(
        "Correlations",
        ["Dataset", "Stored correlation"],
        correlations,
        [30, 70],
        1000
    )


    evidence = []

    for e in r.get("evidence") or []:

        evidence.append([
            e.get("source"),

            e.get("page"),

            e.get("offset"),

            e.get("score"),

            e.get("excerpt")
        ])


    add(
        "Retrieved evidence",
        [
            "Source",
            "Page",
            "Offset",
            "Score",
            "Excerpt"
        ],
        evidence,
        [20, 7, 8, 8, 57],
        1500
    )


    narrative = []

    for key, label in [
        ("report", "Report"),
        ("review", "Review"),
        ("research", "Research"),
        ("plan", "Plan"),
        ("code", "Generated code")
    ]:

        if r.get(key):

            for i, part in enumerate(
                chunks(r[key]), 1
            ):

                narrative.append([
                    label,
                    i,
                    part
                ])


    add(
        "Agent outputs",
        [
            "Section",
            "Part",
            "Stored content"
        ],
        narrative,
        [18, 7, 75],
        1500
    )


    execution = r.get("execution")

    execution_rows = []

    if isinstance(execution, dict):

        for key in (
            "status",
            "exit_code",
            "duration_seconds",
            "code_hash",
            "message",
            "output"
        ):

            if key in execution:

                for part in chunks(execution[key]):

                    execution_rows.append([
                        key,
                        part
                    ])

        execution_rows.append([
            "Interpretation",
            "A successful process exit is not "
            "proof of correctness."
        ])


    repairs = r.get("execution_repairs") or []

    execution_rows.append([
        "Recorded repair count",
        len(repairs)
    ])


    add(
        "Execution",
        ["Field", "Value"],
        execution_rows,
        [25, 75],
        1500
    )


    return tables


def excel_value(value):

    if value is None:
        return None

    if isinstance(value, bool):
        return value

    if isinstance(value, int) and abs(value) < 10**15:
        return value

    if isinstance(value, float) and math.isfinite(value):
        return value

    return text(value, 24000)


def build_excel(job):

    wb = Workbook()

    wb.remove(wb.active)


    for name, headers, rows, widths, _ in export_tables(job):

        ws = wb.create_sheet(name)

        ws.append(headers)

        ws.freeze_panes = "A2"


        for cell in ws[1]:

            cell.fill = PatternFill(
                "solid",
                fgColor="29244B"
            )

            cell.font = Font(
                bold=True,
                color="FFFFFF"
            )

            cell.alignment = Alignment(
                wrap_text=True,
                vertical="center"
            )


        ws.row_dimensions[1].height = 30


        for row in rows[:EXCEL_ROWS]:

            row_num = ws.max_row + 1

            for i, value in enumerate(row, 1):

                cell = ws.cell(row_num, i)

                cell.value = excel_value(value)


                if isinstance(cell.value, str):

                    cell.data_type = "s"


                cell.alignment = Alignment(
                    vertical="top",
                    wrap_text=True
                )


                if row_num % 2 == 0:

                    cell.fill = PatternFill(
                        "solid",
                        fgColor="F2F0FA"
                    )


            longest = max(
                (
                    len(str(v or ""))
                    for v in row
                ),
                default=0
            )


            ws.row_dimensions[row_num].height = min(
                400,
                max(
                    24,
                    16 * (longest // 65 + 1)
                )
            )


        if not rows:

            ws.append([
                "No stored records."
            ])


        if len(rows) > EXCEL_ROWS:

            ws.append([
                f"Export limited to {EXCEL_ROWS} "
                f"of {len(rows)} rows."
            ])


        for i, width in enumerate(widths, 1):

            ws.column_dimensions[
                get_column_letter(i)
            ].width = min(
                100,
                max(13, width * 1.2)
            )


        ws.auto_filter.ref = (
            f"A1:{get_column_letter(len(headers))}"
            f"{ws.max_row}"
        )


    meta = wb["Task summary"]

    meta.append([
        "Export limits",
        "At most 2,500 entries per sheet and 24,000 "
        "characters per stored text value. Very long "
        "cells may require expanding row height."
    ])

    meta.append([
        "Precision",
        "Excel numeric cells retain standard spreadsheet "
        "precision. Large integer values are stored as text."
    ])


    buffer = BytesIO()

    wb.save(buffer)

    return buffer.getvalue()


def build_pdf(job):

    buffer = BytesIO()

    page_size = landscape(A4)


    doc = SimpleDocTemplate(
        buffer,

        pagesize=page_size,

        leftMargin=30,

        rightMargin=30,

        topMargin=48,

        bottomMargin=42,

        title="AgentOS - Task Report",

        author="AgentOS"
    )


    body = ParagraphStyle(
        "Body",

        fontName=FONT_NAME,

        fontSize=8.3,

        leading=11,

        textColor=colors.HexColor("#202437"),

        splitLongWords=1
    )


    header = ParagraphStyle(
        "Header",

        parent=body,

        textColor=colors.white,

        fontSize=8.5,

        leading=11
    )


    heading = ParagraphStyle(
        "Heading",

        fontName=FONT_NAME,

        fontSize=15,

        leading=20,

        textColor=colors.HexColor("#453478"),

        spaceBefore=14,

        spaceAfter=8,

        keepWithNext=True
    )


    title = ParagraphStyle(
        "Title",

        parent=heading,

        fontSize=25,

        leading=30
    )


    def paragraph(
        value,
        style=body,
        limit=300
    ):

        if (
            isinstance(value, float)
            and math.isfinite(value)
        ):

            value = format(value, ".7g")


        return Paragraph(

            escape(
                text(value, limit)
            ).replace("\n", "<br/>"),

            style
        )


    story = [

        Paragraph(
            "AgentOS | Analytical task report",
            title
        ),

        paragraph(
            "Saved workflow evidence, computed profiles "
            "and recorded agent outputs."
        ),

        Spacer(1, 8)
    ]


    for (
        name,
        headers,
        rows,
        weights,
        cell_limit
    ) in export_tables(job):


        story.append(
            Paragraph(
                escape(name),
                heading
            )
        )


        if not rows:

            story.append(
                paragraph("No stored records.")
            )

            continue


        if len(rows) > PDF_ROWS:

            story.append(

                paragraph(
                    f"Showing first {PDF_ROWS} of "
                    f"{len(rows)} entries. "
                    "See Excel for more."
                )

            )


        matrix = [

            [
                paragraph(h, header)
                for h in headers
            ]

        ]


        for row in rows[:PDF_ROWS]:

            matrix.append([

                paragraph(v, body, cell_limit)

                for v in row

            ])


        widths = [

            doc.width * w / sum(weights)

            for w in weights

        ]


        table = LongTable(
            matrix,

            colWidths=widths,

            repeatRows=1,

            splitByRow=1,

            splitInRow=1
        )


        table.setStyle(

            TableStyle([

                (
                    "BACKGROUND",
                    (0, 0),
                    (-1, 0),
                    colors.HexColor("#29244B")
                ),

                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [
                        colors.HexColor("#F2F0FA"),
                        colors.white
                    ]
                ),

                (
                    "VALIGN",
                    (0, 0),
                    (-1, -1),
                    "TOP"
                ),

                (
                    "TOPPADDING",
                    (0, 0),
                    (-1, -1),
                    6
                ),

                (
                    "BOTTOMPADDING",
                    (0, 0),
                    (-1, -1),
                    6
                ),

                (
                    "LEFTPADDING",
                    (0, 0),
                    (-1, -1),
                    5
                ),

                (
                    "RIGHTPADDING",
                    (0, 0),
                    (-1, -1),
                    5
                ),

                (
                    "LINEBELOW",
                    (0, 0),
                    (-1, 0),
                    0.5,
                    colors.HexColor("#453478")
                )

            ])

        )


        story.append(table)


    story.append(

        Paragraph(
            "Export limitations",
            heading
        )

    )


    story.append(

        paragraph(

            "PDF tables are capped at 100 entries each. "
            "Long cells are shortened, with truncation marked. "
            "Agent outputs are capped at 24,000 characters "
            "per section. PDF numeric display uses up to "
            "seven significant digits. The bundled font has "
            "limited script coverage. No new computation "
            "or verification was performed.",

            limit=1500
        )

    )


    def page_footer(canvas, document):

        canvas.saveState()

        canvas.setFont(
            FONT_NAME,
            9
        )

        canvas.setFillColor(
            colors.HexColor("#655B80")
        )

        canvas.drawString(
            30,
            page_size[1] - 27,
            "AgentOS | Local analytical workspace"
        )

        canvas.drawRightString(
            page_size[0] - 30,
            23,
            f"Page {document.page}"
        )

        canvas.restoreState()


    doc.build(
        story,

        onFirstPage=page_footer,

        onLaterPages=page_footer
    )


    return buffer.getvalue()


def register_report_exports(app, store):

    lock = Lock()


    @app.get("/api/jobs/{jid}/export/{kind}")
    def export_report(
        jid: str,
        kind: str
    ):

        if kind not in {"pdf", "xlsx"}:

            raise HTTPException(
                400,
                "Choose pdf or xlsx."
            )


        job = store.get_job(jid)


        if not job:

            raise HTTPException(
                404,
                "Task not found."
            )


        if (
            job.get("status") != "completed"
            or not job.get("result")
        ):

            raise HTTPException(
                400,
                "Export requires a completed task."
            )


        if not lock.acquire(blocking=False):

            raise HTTPException(
                409,
                "Another report is being generated."
            )


        try:

            if kind == "pdf":

                data = build_pdf(job)

                media = "application/pdf"

            else:

                data = build_excel(job)

                media = (
                    "application/vnd.openxmlformats-"
                    "officedocument.spreadsheetml.sheet"
                )


            return Response(

                content=data,

                media_type=media,

                headers={

                    "Content-Disposition":
                        f'attachment; filename="agentos_report.{kind}"',

                    "Cache-Control": "no-store"

                }

            )

        finally:

            lock.release()