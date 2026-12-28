import csv
import io
import json
import re


RULE_BLOCK = re.compile(
    r"^[ \t]*```agentos-rules[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*\r?$",
    re.MULTILINE | re.DOTALL
)

RULE_TYPES = {
    "not_blank",
    "unique",
    "exact_duplicates",
    "review_equals",
    "iqr_review"
}


def read_records(text, row_limit=25000):

    reader = csv.reader(
        io.StringIO(text),
        strict=True
    )

    header = [
        value.strip()
        for value in next(reader, [])
    ]

    records = []

    for number, row in enumerate(reader, start=1):

        if number > row_limit:
            break

        if len(row) == len(header):
            records.append((number, row))

    return header, records


def evaluate_rule(rule, header, records, profile):

    rule_id = rule["id"]
    kind = rule["type"]
    column = rule.get("column")

    result = {
        "id": rule_id,
        "type": kind,
        "column": column,
        "status": "not_evaluated",
        "count": None,
        "record_examples": [],
        "value_examples": []
    }

    if not records:

        result["reason"] = "No valid records."

        return result

    if kind != "exact_duplicates" and column not in header:

        result["reason"] = "Column not found."

        return result

    if kind == "iqr_review":

        field = next(
            (
                f for f in profile.get("fields", [])
                if f["name"] == column
            ),
            {}
        )

        count = field.get("iqr_outlier_count")

        if count is None:

            result["reason"] = "IQR check was not evaluated."

            return result

        result["count"] = count

        result["value_examples"] = field.get(
            "iqr_outlier_examples",
            []
        )

        result["status"] = "review" if count else "clear"

        return result

    index = (
        header.index(column)
        if kind != "exact_duplicates"
        else None
    )

    matches = []
    seen = set()

    for number, row in records:

        value = (
            row[index].strip()
            if index is not None
            else None
        )

        if kind == "not_blank":

            matched = value == ""

        elif kind == "unique":

            matched = bool(value) and value in seen

            if value:
                seen.add(value)

        elif kind == "exact_duplicates":

            key = tuple(row)

            matched = key in seen

            seen.add(key)

        elif kind == "review_equals":

            matched = value == rule["value"]

        else:

            matched = False

        if matched:

            matches.append(number)

    result["count"] = len(matches)

    result["record_examples"] = matches[:10]

    if kind == "review_equals":

        result["status"] = "review" if matches else "clear"

    else:

        result["status"] = "fail" if matches else "pass"

    return result


def validate_policies(name, text, profile, documents):

    if profile.get("error"):
        return []

    header, records = read_records(text)

    output = []

    for meta, content in documents:

        policy_name = meta["name"]

        if not policy_name.lower().endswith((".md", ".txt")):
            continue

        blocks = RULE_BLOCK.findall(content)

        if not blocks:
            continue

        try:

            if len(blocks) != 1:

                raise ValueError(
                    "Use exactly one agentos-rules block."
                )

            config = json.loads(blocks[0])

            if not isinstance(config, dict):

                raise ValueError(
                    "Rules must be a JSON object."
                )

            dataset = config.get("dataset")

            if not isinstance(dataset, str) or not dataset.strip():

                raise ValueError(
                    "A dataset name is required."
                )

            if dataset.lower() != name.lower():
                continue

            rules = config.get("rules")

            if (
                not isinstance(rules, list)
                or not 1 <= len(rules) <= 40
            ):

                raise ValueError(
                    "Provide 1 to 40 rules."
                )

            ids = set()

            for rule in rules:

                if not isinstance(rule, dict):

                    raise ValueError(
                        "Each rule must be an object."
                    )

                rule_id = rule.get("id")
                kind = rule.get("type")

                if (
                    not isinstance(rule_id, str)
                    or not rule_id.strip()
                    or rule_id in ids
                ):

                    raise ValueError(
                        "Rule IDs must be unique nonempty strings."
                    )

                ids.add(rule_id)

                if (
                    not isinstance(kind, str)
                    or kind not in RULE_TYPES
                ):

                    raise ValueError(
                        "Unsupported rule type."
                    )

                if kind != "exact_duplicates" and (
                    not isinstance(rule.get("column"), str)
                    or not rule["column"].strip()
                ):

                    raise ValueError(
                        "Column name is required."
                    )

                if (
                    kind == "review_equals"
                    and not isinstance(rule.get("value"), str)
                ):

                    raise ValueError(
                        "review_equals requires a string value."
                    )

            results = [
                evaluate_rule(
                    rule,
                    header,
                    records,
                    profile
                )
                for rule in rules
            ]

            output.append({
                "policy": policy_name,
                "rules": results,
                "rows_checked": len(records),

                "truncated": bool(
                    profile.get("truncated")
                ),

                "malformed_rows": profile.get(
                    "malformed_rows",
                    0
                ),

                "failed_rules": sum(
                    r["status"] == "fail"
                    for r in results
                ),

                "review_rules": sum(
                    r["status"] == "review"
                    for r in results
                ),

                "not_evaluated_rules": sum(
                    r["status"] == "not_evaluated"
                    for r in results
                )
            })

        except (ValueError, TypeError, RecursionError) as exc:

            output.append({
                "policy": policy_name,
                "error": str(exc)
            })

    return output


def profile_csv_with_policy(name, text, documents):

    from .analytics import profile_csv

    profile = profile_csv(name, text)

    profile["policy_validation"] = validate_policies(
        name,
        text,
        profile,
        documents
    )

    return profile
