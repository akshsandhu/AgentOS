import csv
import io


def encode_csv(header, rows):

    buffer = io.StringIO()

    writer = csv.writer(buffer)

    writer.writerow(header)

    writer.writerows(rows)

    return buffer.getvalue()


def clean_csv(
    name,
    text,
    remove_exact_duplicates=True,
    required_columns=None
):

    required_columns = list(
        dict.fromkeys(required_columns or [])
    )

    try:

        reader = csv.reader(
            io.StringIO(text),
            strict=True
        )

        original_header = next(reader, None)

        if not original_header:

            raise ValueError("CSV has no header.")

        header = [
            value.strip()
            for value in original_header
        ]

        if (
            len(header) > 200
            or any(not value for value in header)
            or len(set(header)) != len(header)
        ):

            raise ValueError(
                "Dataset requires unique nonempty headers."
            )

        unknown = [
            column
            for column in required_columns
            if column not in header
        ]

        if unknown:

            raise ValueError(
                "Unknown required column: " + ", ".join(unknown)
            )

        required_indexes = [
            header.index(column)
            for column in required_columns
        ]

        cleaned = []
        quarantined = []
        seen = set()

        duplicate_count = 0
        missing_count = 0
        total = 0

        for number, row in enumerate(reader, start=1):

            if number > 25000:

                raise ValueError(
                    "Cleaning is limited to 25,000 data records."
                )

            if len(row) != len(header):

                raise ValueError(
                    f"Malformed data record {number}; "
                    "no cleaning output generated."
                )

            total += 1

            key = tuple(row)

            duplicate = key in seen

            seen.add(key)

            blank_columns = [
                header[index]
                for index in required_indexes
                if not row[index].strip()
            ]

            if remove_exact_duplicates and duplicate:

                duplicate_count += 1

                quarantined.append([
                    number,
                    "exact_duplicate",
                    *row
                ])

            elif blank_columns:

                missing_count += 1

                quarantined.append([
                    number,
                    "missing_required: " + ", ".join(blank_columns),
                    *row
                ])

            else:

                cleaned.append(row)

    except csv.Error as exc:

        raise ValueError(
            "Invalid CSV syntax; no cleaning output generated."
        ) from exc

    record_col = "_agentos_record"

    reason_col = "_agentos_reason"

    existing = {
        column.casefold()
        for column in header
    }

    while record_col.casefold() in existing:

        record_col += "_"

    existing.add(record_col.casefold())

    while reason_col.casefold() in existing:

        reason_col += "_"

    clean_text = encode_csv(
        original_header,
        cleaned
    )

    quarantine_text = encode_csv(
        [record_col, reason_col, *original_header],
        quarantined
    )

    if (
        len(clean_text.encode("utf-8"))
        + len(quarantine_text.encode("utf-8"))
    ) > 16 * 1024 * 1024:

        raise ValueError(
            "Cleaning output exceeds the 16 MiB limit."
        )

    return {

        "source": name,

        "summary": {
            "input_rows": total,
            "clean_rows": len(cleaned),
            "quarantined_rows": len(quarantined),
            "exact_duplicates_quarantined": duplicate_count,
            "missing_required_quarantined": missing_count,
            "required_columns": required_columns,
            "remove_exact_duplicates": remove_exact_duplicates
        },

        "clean_csv": clean_text,

        "quarantine_csv": quarantine_text
    }
