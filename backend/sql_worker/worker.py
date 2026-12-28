import csv
import io
import json
import math
import re
import sys

import duckdb


MAX_INPUT_BYTES = 8 * 1024 * 1024
MAX_RESULT_BYTES = 1024 * 1024
MAX_ROWS = 25000
MAX_CELLS = 500000
MAX_RESULTS = 200
MAX_SQL_LENGTH = 12000


def quote_identifier(value):

    return '"' + value.replace('"', '""') + '"'


def infer_type(column, values):

    nonempty = [
        v.strip()
        for v in values
        if v.strip()
    ]

    name = column.lower()

    if (
        not nonempty
        or name == "id"
        or name.endswith("_id")
        or name.startswith("id_")
    ):

        return "VARCHAR"

    if any(
        re.fullmatch(r"[+-]?0[0-9]+", v)
        for v in nonempty
    ):

        return "VARCHAR"

    if all(
        re.fullmatch(r"[+-]?[0-9]+", v)
        for v in nonempty
    ):

        if all(
            len(v.lstrip("+-")) <= 19
            and -(2**63) <= int(v) <= 2**63 - 1
            for v in nonempty
        ):

            return "BIGINT"

        return "VARCHAR"

    try:

        if all(
            math.isfinite(float(v))
            for v in nonempty
        ):

            return "DOUBLE"

    except (ValueError, OverflowError):

        pass

    return "VARCHAR"


def convert_value(value, dtype):

    if not value.strip():

        return None

    if dtype == "BIGINT":

        return int(value)

    if dtype == "DOUBLE":

        return float(value)

    return value


def read_table(text, remaining_cells):

    reader = csv.reader(
        io.StringIO(text),
        strict=True
    )

    header = next(reader, None)

    if not header:

        raise ValueError("Dataset has no header.")

    header = [
        c.strip()
        for c in header
    ]

    if (
        len(header) > 200
        or any(
            not c or len(c) > 128
            for c in header
        )
        or len({
            c.casefold()
            for c in header
        }) != len(header)
    ):

        raise ValueError(
            "Dataset requires 1–200 unique nonempty "
            "column names of up to 128 characters."
        )

    rows = []

    for number, row in enumerate(
        reader,
        start=1
    ):

        if number > MAX_ROWS:

            raise ValueError(
                "Dataset exceeds 25,000 records."
            )

        if len(row) != len(header):

            raise ValueError(
                f"Malformed data record {number}."
            )

        if number * len(header) > remaining_cells:

            raise ValueError(
                "Combined datasets exceed 500,000 cells."
            )

        rows.append(row)

    types = [

        infer_type(
            column,
            [row[i] for row in rows]
        )

        for i, column in enumerate(header)

    ]

    return header, rows, types


def load_table(
    connection,
    table,
    text,
    remaining_cells
):

    header, rows, types = read_table(
        text,
        remaining_cells
    )

    definitions = ", ".join(

        f"{quote_identifier(name)} {dtype}"

        for name, dtype in zip(
            header,
            types
        )

    )

    connection.execute(

        f"CREATE TABLE {quote_identifier(table)} "

        f"({definitions})"

    )

    placeholder = (
        "("
        + ", ".join("?" for _ in header)
        + ")"
    )

    batch_size = max(
        1,
        min(500, 10000 // len(header))
    )

    for start in range(
        0,
        len(rows),
        batch_size
    ):

        batch = rows[
            start:start + batch_size
        ]

        parameters = [

            convert_value(value, dtype)

            for row in batch

            for value, dtype in zip(
                row,
                types
            )

        ]

        sql = (

            f"INSERT INTO {quote_identifier(table)} VALUES "

            + ", ".join(
                [placeholder] * len(batch)
            )

        )

        connection.execute(
            sql,
            parameters
        )

    return {

        "table": table,

        "rows": len(rows),

        "columns": [

            {
                "name": name,
                "type": dtype
            }

            for name, dtype in zip(
                header,
                types
            )

        ]

    }, len(rows) * len(header)


def display_cell(value):

    if value is None or isinstance(value, bool):

        return value, False

    if (
        isinstance(value, int)
        and abs(value) <= 2**53 - 1
    ):

        return value, False

    if (
        isinstance(value, float)
        and math.isfinite(value)
    ):

        return value, False

    text = str(value)

    if len(text) > 2000:

        return text[:2000] + "…", True

    return text, False


def run_query(payload):

    if not isinstance(payload, dict):

        raise ValueError(
            "Request must be a JSON object."
        )

    query = payload.get("sql")

    tables = payload.get("tables")

    if (
        not isinstance(query, str)
        or not query.strip()
        or len(query) > MAX_SQL_LENGTH
    ):

        raise ValueError(
            "Enter a SQL query of 1–12,000 characters."
        )

    if (
        not isinstance(tables, list)
        or not 1 <= len(tables) <= 10
    ):

        raise ValueError(
            "Select 1 to 10 datasets."
        )

    connection = duckdb.connect(

        database=":memory:",

        config={

            "enable_external_access": "false",

            "autoload_known_extensions": "false",

            "autoinstall_known_extensions": "false",

            "allow_unsigned_extensions": "false",

            "memory_limit": "256MB",

            "threads": "1"

        }

    )

    try:

        schemas = []

        remaining_cells = MAX_CELLS

        for i, dataset in enumerate(
            tables,
            start=1
        ):

            if not isinstance(dataset, dict):

                raise ValueError(
                    "Invalid dataset."
                )

            source = dataset.get("source")

            text = dataset.get("text")

            if (
                not isinstance(source, str)
                or not isinstance(text, str)
            ):

                raise ValueError(
                    "Dataset needs a source name "
                    "and CSV text."
                )

            schema, cells = load_table(

                connection,

                f"t{i}",

                text,

                remaining_cells

            )

            remaining_cells -= cells

            schema["source"] = source

            schemas.append(schema)

        connection.execute(
            "SET lock_configuration = true"
        )

        statements = connection.extract_statements(
            query
        )

        if (
            len(statements) != 1
            or statements[0].type
            != duckdb.StatementType.SELECT
        ):

            raise ValueError(
                "Only one SELECT or read-only "
                "CTE query is allowed."
            )

        cursor = connection.execute(query)

        columns = [
            d[0]
            for d in cursor.description
        ]

        if len(columns) > 200:

            raise ValueError(
                "SQL result exceeds 200 columns."
            )

        raw_rows = cursor.fetchmany(
            MAX_RESULTS + 1
        )

        results = []

        cell_truncated = False

        for row in raw_rows[:MAX_RESULTS]:

            result_row = []

            for cell in row:

                value, truncated = display_cell(cell)

                cell_truncated = (
                    cell_truncated or truncated
                )

                result_row.append(value)

            results.append(result_row)

        return {

            "status": "success",

            "tables": schemas,

            "columns": columns,

            "rows": results,

            "returned_rows": len(results),

            "rows_truncated": (
                len(raw_rows) > MAX_RESULTS
            ),

            "cells_truncated": cell_truncated

        }

    finally:

        connection.close()


def main():

    try:

        raw = sys.stdin.buffer.read(
            MAX_INPUT_BYTES + 1
        )

        if (
            not raw
            or len(raw) > MAX_INPUT_BYTES
        ):

            raise ValueError(
                "Request exceeds the 8 MiB input limit."
            )

        payload = json.loads(raw)

        result = run_query(payload)

        output = json.dumps(

            result,

            ensure_ascii=False,

            allow_nan=False

        ).encode("utf-8")

        if len(output) > MAX_RESULT_BYTES:

            raise ValueError(
                "Result exceeds 1 MiB. "
                "Select fewer columns or rows."
            )

    except Exception as exc:

        output = json.dumps({

            "status": "failed",

            "message": str(exc)[:1000]

        }).encode("utf-8")

    sys.stdout.buffer.write(
        output + b"\n"
    )


if __name__ == "__main__":

    main()