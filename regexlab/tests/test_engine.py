import re

from regexlab.core.engine import MAX_MATCHES, SafeMatcher, evaluate


def test_matches_with_named_and_numbered_groups():
    res = evaluate(r"(?P<user>\w+)@(\w+)", "", "bob@site and amy@corp")
    assert [(m.start, m.end) for m in res.matches] == [(0, 8), (13, 21)]
    assert res.matches[0].groups == [("user", "bob"), (None, "site")]


def test_flags_and_optional_group():
    assert len(evaluate("abc", "i", "ABC abc").matches) == 2
    assert evaluate("(a)|(b)", "", "b").matches[0].groups == [(None, None), (None, "b")]
    assert len(evaluate("^x", "m", "x\nx").matches) == 2


def test_replacement_and_its_errors():
    assert evaluate(r"(\w+)@(\w+)", "", "bob@site", r"\2:\1").replaced == "site:bob"
    assert evaluate("a", "", "aaa", "").replaced == ""  # empty replacement deletes matches
    assert "Replacement" in evaluate("a", "", "a", r"\5").error


def test_invalid_pattern_and_empty_pattern():
    assert evaluate("(unclosed", "", "x").error
    res = evaluate("", "", "x")
    assert not res.matches and not res.error


def test_match_cap():
    res = evaluate("a", "", "a" * (MAX_MATCHES + 50))
    assert len(res.matches) == MAX_MATCHES and res.truncated


def test_safe_matcher_normal_and_catastrophic():
    matcher = SafeMatcher(timeout=0.6)
    try:
        assert len(matcher.run("a", "", "banana").matches) == 3
        bomb = matcher.run(r"(a+)+$", "", "a" * 40 + "b")
        assert bomb.timed_out
        assert len(matcher.run("n", "", "banana").matches) == 2  # process respawned
    finally:
        matcher.close()
    assert matcher.run("a", "", "a").error  # closed matchers refuse work
