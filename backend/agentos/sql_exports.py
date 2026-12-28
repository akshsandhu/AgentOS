import math
import re

from io import BytesIO
from threading import Lock
from typing import Any, Literal
from xml.sax.saxutils import escape

from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, StrictBool

from PIL import Image, ImageDraw, ImageFont

from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle

from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    LongTable,
    TableStyle,
    Image as PDFImage,
    Spacer,
    PageBreak
)

from .report_exports import (
    text,
    excel_value,
    FONT_PATH,
    FONT_NAME
)


NOTICE = (
    "Export of the client-provided SQL result preview. "
    "The query was not re-executed or independently "
    "verified for this export."
)


PALETTE = [
    "#8065CC",
    "#37A883",
    "#DC9A45",
    "#4D94D2",
    "#CE72AC",
    "#A5A83E",
    "#6779D5",
    "#DB786E",
    "#48ACA4",
    "#A38ABA"
]


class ChartSettings(BaseModel):

    kind: Literal["bar", "line", "donut"]

    category_index: int = Field(
        ge=-1,
        le=199
    )

    measure_index: int = Field(
        ge=0,
        le=199
    )

    limit: Literal[10, 20, 50] = 20


class SQLSnapshot(BaseModel):

    sql: str = Field(
        min_length=1,
        max_length=12000
    )

    columns: list[str] = Field(
        min_length=1,
        max_length=200
    )

    rows: list[list[Any]] = Field(
        max_length=200
    )

    rows_truncated: StrictBool = False

    cells_truncated: StrictBool = False

    duration_seconds: float | None = None

    chart: ChartSettings | None = None


def validate_snapshot(s):

    if not s.sql.strip():
        raise ValueError("SQL query is empty.")

    if any(len(c) > 2000 for c in s.columns):
        raise ValueError("Column name too long.")

    for row in s.rows:

        if len(row) != len(s.columns):
            raise ValueError(
                "Result rows must match the column count."
            )

        for v in row:

            if v is not None and type(v) not in (
                str, bool, int, float
            ):
                raise ValueError(
                    "Only scalar result values are supported."
                )

            if isinstance(v, str) and len(v) > 2000:
                raise ValueError(
                    "Result cell exceeds the preview limit."
                )

            if isinstance(v, float) and not math.isfinite(v):
                raise ValueError(
                    "Non-finite result value."
                )

    if s.duration_seconds is not None and (
        not math.isfinite(s.duration_seconds)
        or s.duration_seconds < 0
    ):
        raise ValueError("Invalid execution duration.")

    if len(
        s.model_dump_json().encode("utf-8")
    ) > 2 * 1024 * 1024:

        raise ValueError(
            "Export snapshot exceeds 2 MiB."
        )

    c = s.chart

    if c and (
        c.measure_index >= len(s.columns)
        or c.category_index >= len(s.columns)
        or c.category_index == c.measure_index
    ):

        raise ValueError(
            "Invalid chart column selection."
        )


def numeric_value(value):

    if type(value) in (int, float):

        try:

            n = float(value)

            return n if math.isfinite(n) else None

        except OverflowError:

            return None

    if isinstance(value, str) and re.fullmatch(
        r"[+-]?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?",
        value.strip()
    ):

        n = float(value)

        return n if math.isfinite(n) else None

    return None


def chart_points(s):

    c = s.chart

    if not c:
        return []

    points = []

    limit = (
        min(c.limit, 10)
        if c.kind == "donut"
        else c.limit
    )

    for i, row in enumerate(s.rows, 1):

        raw = row[c.measure_index]

        n = numeric_value(raw)

        if n is None:
            continue

        label = (
            f"Row {i}"
            if c.category_index < 0
            else text(
                row[c.category_index]
                if row[c.category_index] is not None
                else "NULL",
                2000
            )
        )

        points.append(
            (i, label, n, raw)
        )

        if len(points) >= limit:
            break

    return points


def chart_image(s, points):

    if not s.chart:

        return None, "No chart selected."

    if not points:

        return None, "No valid numeric chart points."

    c = s.chart

    vals = [p[2] for p in points]

    if c.kind == "donut" and (
        min(vals) < 0 or max(vals) <= 0
    ):

        return None, (
            "Donut chart requires non-negative "
            "values and a positive total."
        )

    w = 1200

    h = (
        max(420, 160 + 40 * len(points))
        if c.kind == "bar"
        else 650
    )

    image = Image.new(
        "RGB",
        (w, h),
        "white"
    )

    draw = ImageDraw.Draw(image)

    def font(size):

        try:

            return ImageFont.truetype(
                str(FONT_PATH),
                size
            )

        except OSError:

            return ImageFont.load_default()

    f_title = font(32)

    f_body = font(20)

    f_small = font(16)

    ink = "#202437"

    muted = "#655B80"

    def label(
        x,
        y,
        value,
        max_width,
        f=f_body,
        color=ink
    ):

        value = (
            text(value, 2000)
            .replace("\n", " ")
            .replace("\r", " ")
        )

        if draw.textlength(
            value,
            font=f
        ) > max_width:

            value = value[:200]

            while value and draw.textlength(
                value + "...",
                font=f
            ) > max_width:

                value = value[:-1]

            value += "..."

        draw.text(
            (x, y),
            value,
            font=f,
            fill=color
        )

    def fmt(n):

        return format(n, ".7g")

    category = (
        "Result row"
        if c.category_index < 0
        else s.columns[c.category_index]
    )

    label(
        36,
        22,
        s.columns[c.measure_index] + " by " + category,
        1128,
        f_title
    )

    label(
        36,
        68,
        f"{c.kind.title()} chart | "
        f"{len(points)} of {len(s.rows)} returned rows",
        1128,
        f_small,
        muted
    )

    label(
        36,
        h - 33,
        "Returned preview only | No re-execution | "
        "Numeric plotting uses floating-point precision",
        1128,
        f_small,
        muted
    )

    scale = max(abs(v) for v in vals) or 1

    lo = min(
        0,
        min(v / scale for v in vals)
    )

    hi = max(
        0,
        max(v / scale for v in vals)
    )

    span = hi - lo or 1

    if c.kind == "bar":

        left = 290

        right = 1000

        zero = left + (
            (0 - lo) / span
        ) * (right - left)

        for j, (_, name, value, _) in enumerate(points):

            y = 110 + j * 40

            xx = left + (
                (value / scale - lo) / span
            ) * (right - left)

            label(36, y + 4, name, 236)

            draw.rectangle(
                (left, y, right, y + 27),
                fill="#F0EDF8"
            )

            if value != 0:

                draw.rectangle(
                    (
                        min(zero, xx),
                        y,
                        max(zero, xx),
                        y + 27
                    ),
                    fill=(
                        "#DB786E"
                        if value < 0
                        else PALETTE[0]
                    )
                )

            draw.line(
                (zero, y, zero, y + 27),
                fill="#9A95A5",
                width=1
            )

            label(
                1015,
                y + 4,
                fmt(value),
                150
            )

    elif c.kind == "line":

        left = 125
        right = 1160
        top = 120
        bottom = 555

        def px(i):

            if len(points) == 1:

                return (left + right) / 2

            return (
                left
                + i * (right - left)
                / (len(points) - 1)
            )

        def py(v):

            return (
                bottom
                - (v / scale - lo)
                / span
                * (bottom - top)
            )

        for j in range(
            5 if hi != lo else 1
        ):

            v = lo + (hi - lo) * j / 4

            y = bottom - (
                bottom - top
            ) * j / 4

            draw.line(
                (left, y, right, y),
                fill="#DEDCE7",
                width=1
            )

            label(
                18,
                y - 10,
                fmt(v * scale),
                100,
                f_small
            )

        coords = [
            (px(i), py(v))
            for i, v in enumerate(vals)
        ]

        if len(coords) > 1:

            draw.line(
                coords,
                fill=PALETTE[0],
                width=4
            )

        step = max(
            1,
            math.ceil(len(points) / 10)
        )

        for i, (x, y) in enumerate(coords):

            draw.ellipse(
                (x - 5, y - 5, x + 5, y + 5),
                fill=PALETTE[0]
            )

            if i % step == 0 or i == len(coords) - 1:

                label(
                    min(w - 110, max(18, x - 35)),
                    bottom + 10,
                    points[i][1],
                    90,
                    f_small
                )

    else:

        box = (60, 115, 540, 595)

        weights = [
            v / scale
            for v in vals
        ]

        total = sum(weights)

        start = -90.0

        for i, (_, name, value, _) in enumerate(points):

            pct = weights[i] / total * 100

            end = start + pct * 3.6

            if pct > 0:

                draw.pieslice(
                    box,
                    start=start,
                    end=end,
                    fill=PALETTE[i]
                )

            start = end

            yy = 130 + i * 43

            draw.rectangle(
                (600, yy, 620, yy + 20),
                fill=PALETTE[i]
            )

            label(
                636,
                yy,
                name,
                360
            )

            label(
                1030,
                yy,
                f"{pct:.1f}%",
                125
            )

        draw.ellipse(
            (180, 235, 420, 475),
            fill="white"
        )

        label(
            235,
            335,
            "Share",
            140,
            f_title
        )

        label(
            220,
            377,
            "of shown values",
            175,
            f_small
        )

    out = BytesIO()

    image.save(
        out,
        format="PNG"
    )

    return out.getvalue(), "Chart included."


def metadata(job, s, chart_note):

    return [
        ["Task ID", job.get("id")],

        ["Returned rows", len(s.rows)],

        ["Columns", len(s.columns)],

        ["Rows truncated", s.rows_truncated],

        ["Cells truncated", s.cells_truncated],

        ["Reported duration (s)", s.duration_seconds],

        ["Chart", chart_note],

        ["Scope", NOTICE],

        ["SQL query", s.sql]
    ]


def build_xlsx(
    job,
    s,
    points,
    png,
    chart_note
):

    wb = Workbook()

    wb.remove(wb.active)

    def add_sheet(
        name,
        headers,
        rows
    ):

        ws = wb.create_sheet(name)

        for r, row in enumerate(
            [headers, *rows],
            1
        ):

            for j, value in enumerate(row, 1):

                cell = ws.cell(r, j)

                cell.value = excel_value(value)

                if isinstance(cell.value, str):

                    cell.data_type = "s"

                cell.alignment = Alignment(
                    vertical="top",
                    wrap_text=True
                )

                if r == 1:

                    cell.fill = PatternFill(
                        "solid",
                        fgColor="29244B"
                    )

                    cell.font = Font(
                        bold=True,
                        color="FFFFFF"
                    )

                elif r % 2 == 0:

                    cell.fill = PatternFill(
                        "solid",
                        fgColor="F2F0FA"
                    )

        ws.freeze_panes = "A2"

        ws.auto_filter.ref = (
            f"A1:{get_column_letter(len(headers))}"
            f"{ws.max_row}"
        )

        for j in range(1, len(headers) + 1):

            ws.column_dimensions[
                get_column_letter(j)
            ].width = (
                60
                if name == "Summary" and j == 2
                else 22
            )

        ws.row_dimensions[1].height = 28

        return ws

    summary = add_sheet(
        "Summary",
        ["Field", "Value"],
        metadata(job, s, chart_note)
    )

    for row in range(
        2,
        summary.max_row + 1
    ):

        summary.row_dimensions[row].height = 48

    add_sheet(
        "SQL results",
        s.columns,
        s.rows
    )

    if points:

        add_sheet(
            "Chart data",
            [
                "Result row",
                "Category",
                "Plot value",
                "Original value"
            ],
            [
                [i, category, n, original]
                for i, category, n, original in points
            ]
        )

    if png:

        ws = wb.create_sheet("Chart")

        img = ExcelImage(
            BytesIO(png)
        )

        ratio = min(
            1,
            1000 / img.width
        )

        img.width = int(
            img.width * ratio
        )

        img.height = int(
            img.height * ratio
        )

        ws.add_image(
            img,
            "A1"
        )

    out = BytesIO()

    wb.save(out)

    return out.getvalue()


def build_sql_pdf(
    job,
    s,
    png,
    chart_note
):

    buffer = BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=30,
        rightMargin=30,
        topMargin=42,
        bottomMargin=36,
        title="AgentOS SQL analysis"
    )

    body = ParagraphStyle(
        "body",
        fontName=FONT_NAME,
        fontSize=9,
        leading=12,
        splitLongWords=1
    )

    heading = ParagraphStyle(
        "heading",
        parent=body,
        fontSize=19,
        leading=24,
        textColor=colors.HexColor("#453478"),
        spaceAfter=10
    )

    header = ParagraphStyle(
        "header",
        parent=body,
        textColor=colors.white
    )

    def para(
        value,
        style=body,
        limit=2000
    ):

        if isinstance(value, float):

            value = format(value, ".7g")

        return Paragraph(
            escape(
                text(value, limit)
            ).replace("\n", "<br/>"),
            style
        )

    story = [

        para(
            "AgentOS | SQL analysis export",
            heading
        ),

        para(NOTICE),

        Spacer(1, 10)
    ]

    for key, value in metadata(
        job,
        s,
        chart_note
    )[:-2]:

        story.append(
            para(key + ": " + text(value))
        )

        story.append(
            Spacer(1, 4)
        )

    story.append(
        para(
            "Executed SQL (client-provided)",
            heading
        )
    )

    story.append(
        para(
            s.sql,
            limit=12000
        )
    )

    if png:

        story.append(
            PageBreak()
        )

        story.append(
            para(
                "Selected chart",
                heading
            )
        )

        img = PDFImage(
            BytesIO(png)
        )

        ratio = min(
            doc.width / img.imageWidth,
            390 / img.imageHeight
        )

        img.drawWidth = img.imageWidth * ratio

        img.drawHeight = img.imageHeight * ratio

        story.append(img)

        story.append(
            para(
                "The PNG download preserves "
                "a larger chart image."
            )
        )

    story.append(
        PageBreak()
    )

    story.append(
        para(
            "SQL result preview",
            heading
        )
    )

    story.append(
        para(
            "PDF displays at most 100 rows and "
            "10 columns; long cells may be shortened. "
            "Use Excel for all returned preview "
            "rows and columns."
        )
    )

    story.append(
        Spacer(1, 8)
    )

    shown = min(
        10,
        len(s.columns)
    )

    matrix = [

        [
            para(c, header, 120)
            for c in s.columns[:shown]
        ]

    ]

    for row in s.rows[:100]:

        matrix.append([

            para(v, limit=200)

            for v in row[:shown]

        ])

    table = LongTable(
        matrix,
        colWidths=[
            doc.width / shown
        ] * shown,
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
                5
            ),

            (
                "BOTTOMPADDING",
                (0, 0),
                (-1, -1),
                5
            )

        ])
    )

    story.append(table)

    def footer(canvas, document):

        canvas.setFont(
            FONT_NAME,
            9
        )

        canvas.drawString(
            30,
            18,
            "AgentOS | SQL result snapshot"
        )

        canvas.drawRightString(
            landscape(A4)[0] - 30,
            18,
            f"Page {document.page}"
        )

    doc.build(
        story,
        onFirstPage=footer,
        onLaterPages=footer
    )

    return buffer.getvalue()


def register_sql_export_routes(app, store):

    lock = Lock()

    @app.post("/api/jobs/{jid}/sql-export/{kind}")
    def sql_export(
        jid: str,
        kind: str,
        snapshot: SQLSnapshot
    ):

        if kind not in {"pdf", "xlsx", "png"}:

            raise HTTPException(
                400,
                "Choose pdf, xlsx or png."
            )

        job = store.get_job(jid)

        if not job:

            raise HTTPException(
                404,
                "Task not found."
            )

        if job.get("status") != "completed":

            raise HTTPException(
                400,
                "A completed task is required."
            )

        try:

            validate_snapshot(snapshot)

        except ValueError as exc:

            raise HTTPException(
                422,
                str(exc)
            ) from exc

        if not lock.acquire(blocking=False):

            raise HTTPException(
                409,
                "Another SQL export is in progress."
            )

        try:

            points = chart_points(snapshot)

            png, note = chart_image(
                snapshot,
                points
            )

            if kind == "png":

                if not png:

                    raise HTTPException(
                        400,
                        note
                    )

                data = png

                media = "image/png"

            elif kind == "xlsx":

                data = build_xlsx(
                    job,
                    snapshot,
                    points,
                    png,
                    note
                )

                media = (
                    "application/vnd.openxmlformats-"
                    "officedocument.spreadsheetml.sheet"
                )

            else:

                data = build_sql_pdf(
                    job,
                    snapshot,
                    png,
                    note
                )

                media = "application/pdf"

            return Response(
                content=data,
                media_type=media,
                headers={
                    "Content-Disposition":
                        f'attachment; filename="agentos_sql.{kind}"',

                    "Cache-Control": "no-store"
                }
            )

        finally:

            lock.release()