import json

import pytest

from odooterm import arch, expr


@pytest.mark.parametrize("text, names, result", [
    ("state in ('draft', 'sent')", {"state": "draft"}, True),
    ("not partner_id", {"partner_id": False}, True),
    ("a and b or c", {"a": 1, "b": 0, "c": 3}, 3),
    ("parent.state == 'sale'", {"parent": {"state": "sale"}}, True),
    ("qty > 2 and price * qty >= 10", {"qty": 3, "price": 4}, True),
    ("x if y else z", {"x": 1, "y": False, "z": 2}, 2),
    ("state != 'done' or not picking_ids", {"state": "done", "picking_ids": []}, True),
])
def test_evaluate(text, names, result):
    assert expr.evaluate(text, names) == result


@pytest.mark.parametrize("text", [
    "__import__('os').system('id')", "().__class__.__bases__", "open('/etc/passwd')", "[x for x in (1,)]",
    "(lambda: 1)()", "'{0.__class__}'.format(1)", "9**9**9",
])
def test_evaluate_is_safe(text):
    with pytest.raises(expr.ExprError):
        expr.evaluate(text, {}, lenient=False)


def test_booleans_as_text():
    assert expr.test("1") and expr.test("True") and expr.test(True)
    assert not expr.test("0") and not expr.test(None) and not expr.test("")


def test_join():
    left, right = [["a", "=", 1], ["b", "=", 2]], ["|", ["c", "=", 3], ["d", "=", 4]]
    assert expr.join(left, []) == ["&", *left]
    joined = expr.join(left, right)
    assert joined[-3:] == right and joined.count("&") == 2


def test_field_named_like_a_function():
    """A field ``date`` that is not known yet must not become the built-in ``date``."""
    text = "{'default_date': date, 'default_time': [time], 'default_qty': 2, 'default_day': context_today()}"
    known = arch.partial_context(text, {})
    assert set(known) == {"default_qty", "default_day"}
    json.dumps(known)
    assert expr.context(text)["default_date"] is False
    json.dumps(expr.context(text))
    assert expr.context(text, {"date": "2026-01-31"})["default_date"] == "2026-01-31"


def test_dates_become_text():
    assert expr.domain("[('d', '>=', datetime.date(2026, 1, 31) + relativedelta(months=1))]") == [["d", ">=", "2026-02-28"]]
