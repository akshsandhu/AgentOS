import csv
import io
import zipfile

from xml.parsers import expat
from openpyxl import load_workbook


MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_EXPANDED_BYTES = 32 * 1024 * 1024
MAX_TABLE_BYTES = 8 * 1024 * 1024
MAX_WORKBOOK_CELLS = 500000


def reject_doctype(*args):

    raise ValueError(
        "Workbook XML must not contain a DTD or entity declaration."
    )


def check_archive(raw):

    if not raw or len(raw) > MAX_UPLOAD_BYTES:

        raise ValueError(
            "Excel file must contain 1 byte to 2 MiB."
        )

    try:

        with zipfile.ZipFile(io.BytesIO(raw)) as archive:

            entries = archive.infolist()

            if len(entries) > 1000:

                raise ValueError(
                    "Too many workbook archive entries."
                )

            if sum(
                item.file_size for item in entries
            ) > MAX_EXPANDED_BYTES:

                raise ValueError(
                    "Expanded workbook is larger than 32 MiB."
                )

            for item in entries:

                if item.flag_bits & 1:

                    raise ValueError(
                        "Encrypted workbooks are not supported."
                    )

                if not item.filename.lower().endswith(
                    (".xml", ".rels")
                ):

                    continue

                parser = expat.ParserCreate()

                parser.StartDoctypeDeclHandler = reject_doctype
                parser.EntityDeclHandler = reject_doctype
                parser.ExternalEntityRefHandler = reject_doctype

                with archive.open(item) as stream:

                    while True:

                        chunk = stream.read(65536)

                        if not chunk:
                            break

                        parser.Parse(chunk, False)

                parser.Parse(b"", True)

    except (
        zipfile.BadZipFile,
        expat.ExpatError,
        OSError,
        RuntimeError,
        NotImplementedError
    ) as exc:

        raise ValueError(
            "Invalid or unsupported Excel workbook."
        ) from exc


def cell_text(value):

    text = "" if value is None else str(value)

    if len(text) > 32767:

        raise ValueError(
            "An Excel cell exceeds the supported text length."
        )

    return text


def workbook_documents(meta, raw):

    check_archive(raw)

    try:

        workbook = load_workbook(
            io.BytesIO(raw),
            read_only=True,
            data_only=True,
            keep_links=False
        )

    except Exception as exc:

        raise ValueError(
            "Excel workbook could not be opened."
        ) from exc

    documents = []
    cells = 0
    total_bytes = 0

    try:

        visible = [
            sheet
            for sheet in workbook.worksheets
            if sheet.sheet_state == "visible"
        ]

        if len(visible) > 10:

            raise ValueError(
                "At most 10 visible worksheets are supported."
            )

        for sheet in visible:

            sheet.reset_dimensions()

            rows = sheet.iter_rows(values_only=True)

            first = next(rows, None)

            if first is None:
                continue

            header = [
                cell_text(value).strip()
                for value in first
            ]

            while header and not header[-1]:
                header.pop()

            if not header:

                raise ValueError(
                    f"Worksheet {sheet.title} requires a header in its first row."
                )

            width = len(header)

            if (
                width > 200
                or any(not value for value in header)
                or len(set(header)) != width
            ):

                raise ValueError(
                    f"Worksheet {sheet.title} requires 1–200 unique, nonempty headers."
                )

            buffer = io.StringIO()

            writer = csv.writer(buffer)

            writer.writerow(header)

            for number, row in enumerate(rows, start=1):

                if number > 25000:

                    raise ValueError(
                        f"Worksheet {sheet.title} exceeds 25,000 data records."
                    )

                if any(
                    value is not None and value != ""
                    for value in row[width:]
                ):

                    raise ValueError(
                        f"Worksheet {sheet.title} contains data beyond its headers."
                    )

                cells += width

                if cells > MAX_WORKBOOK_CELLS:

                    raise ValueError(
                        "Workbook exceeds 500,000 data cells."
                    )

                values = [
                    cell_text(value)
                    for value in row[:width]
                ]

                values += [""] * (width - len(values))

                writer.writerow(values)

                if total_bytes + buffer.tell() > MAX_TABLE_BYTES:

                    raise ValueError(
                        "Converted workbook exceeds 8 MiB."
                    )

            text = buffer.getvalue()

            total_bytes += len(text.encode("utf-8"))

            if total_bytes > MAX_TABLE_BYTES:

                raise ValueError(
                    "Converted workbook exceeds 8 MiB."
                )

            sheet_meta = {
                **meta,
                "name": f"{meta['name']}::{sheet.title}.csv",
                "workbook": meta["name"],
                "worksheet": sheet.title
            }

            documents.append(
                (sheet_meta, text)
            )

    except ValueError:

        raise

    except Exception as exc:

        raise ValueError(
            "Excel worksheet could not be read."
        ) from exc

    finally:

        workbook.close()

    if not documents:

        raise ValueError(
            "No readable visible worksheets with headers found."
        )

    return documents


def load_task_documents(store, file_ids):

    documents = []

    for fid in file_ids:

        meta = store.get_file(fid)

        if meta is None:

            raise KeyError(fid)

        if meta["name"].lower().endswith(".xlsx"):

            raw = (store.uploads / fid).read_bytes()

            documents.extend(
                workbook_documents(meta, raw)
            )

        else:

            documents.append(
                store.read_file(fid)
            )

    return documents