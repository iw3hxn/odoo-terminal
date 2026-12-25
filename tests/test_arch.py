from odooterm import arch

MODELS = {"m": {"fields": {
    "name": {"type": "char", "string": "Naam"}, "state": {"type": "selection", "string": "Status", "selection": []},
    "line_ids": {"type": "one2many", "string": "Regels", "relation": "l"},
    "user_ids": {"type": "many2many", "string": "Gebruikers", "relation": "u"}, "data": {"type": "json", "string": "D"}}},
    "l": {"fields": {"qty": {"type": "float", "string": "Aantal"}}}}


def build(xml):
    root = arch.parse(xml)
    fields = arch.collect_fields(root, "m", MODELS)
    return arch.build_form(root, fields), fields


def test_text_in_a_wizard_is_shown():
    form, _ = build('<form>Let op!<br/>Dit is definitief.<footer><button name="ok" type="object" string="OK"/></footer></form>')
    text = " ".join(i.text for i in form.items if isinstance(i, arch.TextItem))
    assert "Let op!" in text and "definitief" in text
    assert [b.label for b in form.footer] == ["OK"]


def test_lines_and_tags():
    _, fields = build('<form><field name="line_ids"><list><field name="qty"/></list></field>'
                      '<field name="user_ids" widget="iets_grafisch"/></form>')
    assert arch.spec(fields)["line_ids"]["fields"] == {"qty": {}}
    assert fields["user_ids"].sub is None and arch.spec(fields)["user_ids"]["fields"] == {"display_name": {}}


def test_technical_columns_are_skipped():
    root = arch.parse('<list><field name="name"/><field name="data"/><field name="state" column_invisible="1"/></list>')
    names = [c.name for c in arch.list_columns(root, MODELS["m"]["fields"], arch.collect_fields(root, "m", MODELS), "m")]
    assert names == ["name"]


def test_fields_in_an_odoo_20_column_element():
    root = arch.parse("""<list><field name="a"/><column string="Beide"><field name="b"/>
        <field name="c" optional="hide"/></column><column column_invisible="1"><field name="d"/></column></list>""")
    metas = {name: {"type": "char", "string": name.upper()} for name in "abcd"}
    assert [(c.name, c.optional) for c in arch.list_columns(root, metas)] == [("a", False), ("b", False), ("c", True)]
