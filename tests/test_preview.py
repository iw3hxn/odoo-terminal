"""A page of a report on a narrow screen."""

from odooterm.preview import fit

PAGE = """\
My Company
                                                                Gemini Furniture
                                                                Via Industria 21


Date                                     Due date                        Salesperson
26-12-2026                               25-01-2027                      Mitchell Admin


Description                                                              Quantity       Price       Amount

[FURN_7777] Office chair                                                 2.00 Units     70.00     $ 140.00
Comfortable yellow chair for every day in the office

                                                       Total                                      $ 140.00

+1 555-555-5556 info@yourcompany.com http://www.example.com                                      Page 1 / 1
""".splitlines()


def test_fits_without_losing_text():
    lines = fit(PAGE, 76)
    assert max(map(len, lines)) <= 76
    assert [line.split() for line in lines] == [line.split() for line in PAGE]


def test_columns_stay_aligned():
    lines = fit(PAGE, 76)
    amounts = [line for line in lines if line.endswith(("Amount", "140.00"))]
    assert len(amounts) == 3 and len({len(line) for line in amounts}) == 1
    street, name = (next(line for line in lines if text in line) for text in ("Via", "Gemini"))
    assert street.index("Via") == name.index("Gemini")


def test_nothing_changes_when_there_is_room():
    assert fit(PAGE, 120) == PAGE
    assert fit([], 76) == []
    assert fit(["x" * 200], 76) == ["x" * 200]
