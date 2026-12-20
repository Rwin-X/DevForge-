import json

import pytest

from promptlab.core.errors import ValidationFailure
from promptlab.core.services.dataset_io import CaseData, export_csv, neutralize, parse_csv, parse_json, restore


def test_csv_import_columns_and_row_errors(tmp_path):
    f = tmp_path / "d.csv"
    f.write_text('question,language,expected_output,category,tags,metadata\n'
                 '"What is 2+2?",en,4,math,a;b,"{""k"": 1}"\n'
                 ',,,,,\n'
                 'ok,fr,,,,not-json\n', encoding="utf-8")
    report = parse_csv(f)
    assert len(report.cases) == 1
    case = report.cases[0]
    assert case.input_variables == {"question": "What is 2+2?", "language": "en"}
    assert case.expected_output == "4" and case.tags == ["a", "b"] and case.metadata == {"k": 1}
    assert [(i.row, "no input variables" in i.message or "metadata" in i.message) for i in report.issues] == [(2, True), (3, True)]


def test_csv_header_problems_are_file_level(tmp_path):
    f = tmp_path / "d.csv"
    f.write_text("api_key,2bad\nx,y\n", encoding="utf-8")
    report = parse_csv(f)
    assert not report.ok and all(i.row == 0 for i in report.issues) and len(report.issues) == 2


def test_json_import_shapes_and_validation(tmp_path):
    f = tmp_path / "d.json"
    f.write_text(json.dumps({"cases": [
        {"input_variables": {"q": "a"}, "expected_output": "b", "tags": "x;y", "category": "c"},
        {"q": "flat", "n": 3, "flag": True},
        {"q": {"nested": 1}},
        "not an object",
        {"input_variables": {"password": "p"}},
    ]}), encoding="utf-8")
    report = parse_json(f)
    assert len(report.cases) == 2
    assert report.cases[1].input_variables == {"q": "flat", "n": "3", "flag": "true"}
    assert {i.row for i in report.issues} == {3, 4, 5}


@pytest.mark.parametrize("content,suffix", [("{broken", ".json"), ("", ".csv"), ("\xff\xfe", ".csv")])
def test_unparseable_files_do_not_crash(tmp_path, content, suffix):
    f = tmp_path / f"x{suffix}"
    f.write_bytes(content.encode("latin-1"))
    from promptlab.core.services.dataset_io import parse_file
    report = parse_file(f)
    assert not report.ok and report.issues


def test_oversized_and_unsupported_files(tmp_path, monkeypatch):
    from promptlab.core.services import dataset_io
    monkeypatch.setattr(dataset_io, "MAX_FILE_BYTES", 10)
    f = tmp_path / "big.csv"
    f.write_text("a\n" + "x" * 100)
    assert "larger" in dataset_io.parse_file(f).issues[0].message
    g = tmp_path / "x.txt"
    g.write_text("a")
    assert "Unsupported" in dataset_io.parse_file(g).issues[0].message
    assert "does not exist" in dataset_io.parse_file(tmp_path / "missing.csv").issues[0].message


def test_formula_neutralization_roundtrip(tmp_path):
    cases = [CaseData({"q": "=SUM(A1)"}, "@cmd", "+x", ["t"], {}), CaseData({"q": "-5"}, "-bad", "", [], {})]
    f = tmp_path / "o.csv"
    export_csv(cases, f)
    text = f.read_text()
    assert "'=SUM(A1)" in text and "\n-5," in text and "'-bad" in text
    back = parse_csv(f).cases
    assert back[0].input_variables["q"] == "=SUM(A1)" and back[0].expected_output == "@cmd"
    assert neutralize("plain") == "plain" and restore("'plain") == "'plain"


def test_dataset_service_crud_and_export_roundtrip(ctx, tmp_path):
    ds = ctx.datasets.create("My set")
    with pytest.raises(ValidationFailure):
        ctx.datasets.create("My set")
    c = ctx.datasets.add_case(ds.id, CaseData({"q": "one"}, "1", "cat", ["T"]))
    assert c.tags == ["t"]
    ctx.datasets.update_case(c.id, CaseData({"q": "uno"}, "1", "cat2"))
    assert ctx.datasets.categories(ds.id) == ["cat2"]
    for suffix in (".json", ".csv"):
        path = tmp_path / f"out{suffix}"
        assert ctx.datasets.export(ds.id, path) == 1
        report = ctx.datasets.preview_import(path)
        other = ctx.datasets.create(f"copy{suffix}")
        assert ctx.datasets.import_cases(other.id, report) == 1
        assert ctx.datasets.list_cases(other.id)[0].input_variables == {"q": "uno"}
    with pytest.raises(ValidationFailure):
        ctx.datasets.add_case(ds.id, CaseData({}, None))
    assert ctx.datasets.delete_cases([c.id]) == 1
    ctx.datasets.delete(ds.id)
    assert all(d.name != "My set" for d in ctx.datasets.list())
