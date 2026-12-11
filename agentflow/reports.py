import hashlib
import json
from decimal import Decimal, InvalidOperation

from .warehouse import ROW_LIMIT


def snapshot(sql, result):
    evidence = {key: result[key] for key in ("columns", "rows", "truncated")}
    record = json.dumps({"sql": sql, "result": evidence}, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return hashlib.sha256(record.encode()).hexdigest()


def _number(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() else None
    except InvalidOperation:
        return None


def summarize(result):
    count = len(result["rows"])
    if not count:
        if result["truncated"]:
            return "The result exceeded the display size limit before any row could be shown.", []
        return "The query returned no results. Check the requested period and filters.", []
    column_count = len(result["columns"])
    text = f"The query returned {count} row{'s' if count != 1 else ''} across {column_count} column{'s' if column_count != 1 else ''}."
    facts = []
    for index in result["numeric"][:3]:
        values = [(row_no, _number(row[index])) for row_no, row in enumerate(result["rows"])]
        values = [(row_no, value) for row_no, value in values if value is not None]
        if not values:
            continue
        row_no, value = max(values, key=lambda entry: entry[1])
        facts.append({"type": "max", "column": index, "row": row_no, "value": str(value)})
        label = result["columns"][index].replace("_", " ")
        if count == 1:
            dimension = f" for {rows_label}" if (rows_label := result["rows"][0][0]) is not None and 0 not in result["numeric"] else ""
            text += f" {label.capitalize()} is {value}{dimension}."
        elif index != 0 and 0 not in result["numeric"]:
            text += f" The highest displayed {label} is {value} ({result['rows'][row_no][0]})."
    if result["truncated"]:
        text += " The displayed result was capped."
    return text, facts


def verify(sql, result, facts, digest):
    columns = result["columns"]
    rows = result["rows"]
    if not columns or len(rows) > ROW_LIMIT or any(len(row) != len(columns) for row in rows):
        return False
    if any(not 0 <= col < len(columns) for col in result["numeric"]):
        return False
    if snapshot(sql, result) != digest:
        return False
    for fact in facts:
        col, row = fact["column"], fact["row"]
        if fact["type"] != "max" or col not in result["numeric"] or not 0 <= row < len(rows):
            return False
        actual = _number(rows[row][col])
        observed = [_number(item[col]) for item in rows]
        if actual is None or actual != _number(fact["value"]) or actual != max(item for item in observed if item is not None):
            return False
    return True
