import csv
import io
import math
import re

import numpy as np
import pandas as pd


def is_identifier(name):
    return bool(
        re.search(
            r"(^id$|_id$|^id_|^identifier$)",
            name.lower()
        )
    )


def finite_number(value):
    value = float(value)
    return value if math.isfinite(value) else None


def numeric_details(values, identifier):

    data = values.to_numpy(dtype=float)

    scale = float(np.max(np.abs(data))) or 1.0
    scaled = data / scale

    q1, median, q3 = np.quantile(
        scaled, [0.25, 0.5, 0.75]
    )

    avg = float(np.mean(scaled))
    std = float(np.std(scaled))
    iqr = q3 - q1

    result = {
        "min": finite_number(data.min()),
        "max": finite_number(data.max()),
        "mean": finite_number(avg * scale),
        "median": finite_number(median * scale),
        "stddev": finite_number(std * scale),
        "q1": finite_number(q1 * scale),
        "q3": finite_number(q3 * scale),
        "iqr_outlier_count": None,
        "zscore_outlier_count": None,
        "iqr_outlier_examples": [],
        "zscore_outlier_examples": []
    }

    if identifier or len(data) < 4:
        return result

    if iqr > 0:

        mask = (
            (scaled < q1 - 1.5 * iqr)
            |
            (scaled > q3 + 1.5 * iqr)
        )

        result["iqr_outlier_count"] = int(mask.sum())

        result["iqr_outlier_examples"] = [
            float(v) for v in data[mask][:5]
        ]

    if std > 0:

        mask = np.abs((scaled - avg) / std) > 3

        result["zscore_outlier_count"] = int(mask.sum())

        result["zscore_outlier_examples"] = [
            float(v) for v in data[mask][:5]
        ]

    return result


def profile_csv(name, text, row_limit=25000):

    reader = csv.reader(
        io.StringIO(text),
        strict=True
    )

    try:

        header = next(reader, None)

        if not header:
            return {
                "source": name,
                "error": "CSV has no header."
            }

        header = [value.strip() for value in header]

        if (
            len(header) > 200
            or len(set(header)) != len(header)
            or any(not value for value in header)
        ):
            return {
                "source": name,
                "error": (
                    "CSV requires 1–200 unique, "
                    "nonempty column names."
                )
            }

        rows = []
        malformed = 0
        truncated = False

        for index, row in enumerate(reader):

            if index >= row_limit:
                truncated = True
                break

            if len(row) != len(header):
                malformed += 1
                continue

            rows.append(row)

    except csv.Error:
        return {
            "source": name,
            "error": "Invalid CSV syntax."
        }

    df = pd.DataFrame(rows, columns=header)

    nrows = len(df)
    duplicates = int(df.duplicated().sum())

    fields = []
    numeric_columns = {}
    missing_total = 0

    for name_col in header:

        cleaned = df[name_col].astype(str).str.strip()

        values = cleaned[cleaned.ne("")]

        missing = nrows - len(values)

        missing_total += missing

        identifier = is_identifier(name_col)

        field = {
            "name": name_col,
            "missing": int(missing),
            "missing_percent": (
                round(100 * missing / nrows, 2)
                if nrows
                else None
            ),
            "distinct": int(values.nunique()),
            "identifier_candidate": identifier
        }

        if identifier:

            field["duplicate_identifier_rows"] = int(
                values.duplicated().sum()
            )

        numeric = pd.to_numeric(
            values,
            errors="coerce"
        )

        if (
            len(values)
            and numeric.notna().all()
            and np.isfinite(
                numeric.to_numpy(dtype=float)
            ).all()
        ):

            field["type"] = "numeric"

            field.update(
                numeric_details(numeric, identifier)
            )

            if not identifier and len(numeric_columns) < 20:

                numeric_columns[name_col] = numeric.astype(
                    float
                )

        else:

            field["type"] = "text"

            field["top_values"] = [
                [str(v), int(c)]
                for v, c in values.value_counts().head(3).items()
            ]

        fields.append(field)

    scores = None
    quality_score = None

    if nrows:

        scores = {
            "completeness": round(
                100 * (
                    1 - missing_total / (nrows * len(header))
                ),
                2
            ),
            "non_duplicate_rows": round(
                100 * (1 - duplicates / nrows),
                2
            ),
            "row_format_validity": round(
                100 * nrows / (nrows + malformed),
                2
            )
        }

        quality_score = round(
            sum(scores.values()) / len(scores),
            2
        )

    correlations = []

    if len(numeric_columns) >= 2:

        corr_df = pd.DataFrame(numeric_columns)

        for col in corr_df:

            scale = corr_df[col].abs().max()

            if pd.notna(scale) and scale > 0:
                corr_df[col] = corr_df[col] / scale

        matrix = corr_df.corr(min_periods=3)

        for i, left in enumerate(matrix.columns):

            for right in matrix.columns[i + 1:]:

                coefficient = finite_number(
                    matrix.loc[left, right]
                )

                if coefficient is not None:

                    correlations.append({
                        "column_a": left,
                        "column_b": right,
                        "pearson_r": round(coefficient, 4)
                    })

        correlations.sort(
            key=lambda item: abs(item["pearson_r"]),
            reverse=True
        )

    return {
        "source": name,
        "rows": nrows,
        "columns": len(header),
        "duplicate_rows": duplicates,
        "malformed_rows": malformed,
        "truncated": truncated,
        "fields": fields,
        "missing_cells": missing_total,
        "quality_score": quality_score,
        "quality_components": scores,
        "correlations": correlations[:10],
        "profile_engine": "pandas_numpy",
        "notes": [
            "Only blank or whitespace-only cells are counted as missing.",
            "Exact duplicates use original cell strings.",
            "Quality score averages completeness, non-duplicate row rate and valid row format; it is not a business-rule compliance score.",
            "Outliers are statistical candidates only; null counts mean the method was not evaluated.",
            "Identifier candidates are inferred by column name and excluded from anomaly and correlation checks.",
            "Correlations are limited to the first 20 non-identifier numeric fields and the 10 strongest pairs."
        ]
    }