import pytest

from promptlab.core.domain.template import (
    MissingVariablesError, PromptSections, content_hash, find_variables, is_reserved_name, malformed_placeholders,
    render, sections_from_dict, validate_variables,
)


def test_find_variables_order_and_dedup():
    assert find_variables("{{a}} {{ b }} {{a}} {{c_1}}") == ["a", "b", "c_1"]


def test_malformed_placeholders_detected():
    assert malformed_placeholders("hi {{ user input }} and {{ok}}") == ["{{ user input }}"]


def test_validate_reports_missing_unused_reserved():
    s = PromptSections(user_template="{{task}} {{api_key}}")
    report = validate_variables(s, {"extra": "1"})
    assert report.missing == ["task"]
    assert report.reserved == ["api_key"]
    assert report.unused == ["extra"]
    assert report.has_errors


def test_render_single_pass_no_recursive_expansion():
    s = PromptSections(user_template="{{a}} {{b}}")
    out = render(s, {"a": "{{b}}", "b": "X"})
    assert out.user == "{{b}} X"


def test_render_never_substitutes_reserved_names():
    s = PromptSections(user_template="key is {{api_key}}")
    out = render(s, {"api_key": "SECRET"})
    assert "SECRET" not in out.user and out.missing == ["api_key"]


def test_render_strict_raises_on_missing():
    with pytest.raises(MissingVariablesError):
        render(PromptSections(user_template="{{x}}"), {}, strict=True)


def test_render_composition():
    s = PromptSections(system="S", developer="D", context="C", user_template="U", constraints="K",
                       output_format="O", examples="E")
    out = render(s)
    assert out.system == "S\n\nD"
    assert out.user == "Context:\nC\n\nU\n\nConstraints:\nK\n\nExpected output format:\nO\n\nExamples:\nE"


def test_content_hash_ignores_whitespace_only_changes():
    a = PromptSections(system="hello  \r\nworld\n")
    b = PromptSections(system="hello\nworld")
    assert content_hash(a) == content_hash(b)
    assert content_hash(a) != content_hash(PromptSections(system="hello\nthere"))


def test_sections_from_dict_is_lenient():
    s = sections_from_dict({"system": "x", "bogus": 1, "context": 5})
    assert s.system == "x" and s.context == ""


@pytest.mark.parametrize("name", ["api_key", "MY_TOKEN", "db_password", "secret_value"])
def test_reserved_names(name):
    assert is_reserved_name(name)
