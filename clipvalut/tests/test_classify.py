import pytest

from clipvault.core.classify import ContentKind, classify


def test_classify_empty():
    assert classify("") == ContentKind.TEXT
    assert classify("   ") == ContentKind.TEXT


@pytest.mark.parametrize("url", [
    "https://example.com",
    "http://example.com/path?q=1",
    "ftp://files.example.com/a/b",
])
def test_classify_url(url):
    assert classify(url) == ContentKind.URL


@pytest.mark.parametrize("email", [
    "someone@example.com",
    "first.last+tag@sub.example.co.uk",
])
def test_classify_email(email):
    assert classify(email) == ContentKind.EMAIL


@pytest.mark.parametrize("path", [
    "/usr/local/bin/python3",
    "/home/user/docs/file.txt",
])
def test_classify_unix_path(path):
    assert classify(path) == ContentKind.PATH


def test_classify_windows_path():
    assert classify(r"C:\Users\test\Documents\file.txt") == ContentKind.PATH


def test_classify_plain_text():
    assert classify("just some plain text") == ContentKind.TEXT


def test_classify_multiline_plain():
    assert classify("line one\nline two\nline three") == ContentKind.MULTILINE


def test_classify_code():
    code = (
        "def foo():\n"
        "    return 1\n"
        "\n"
        "class Bar:\n"
        "    def method(self):\n"
        "        pass\n"
    )
    assert classify(code) == ContentKind.CODE


def test_classify_js_code():
    code = (
        "function add(a, b) {\n"
        "  return a + b;\n"
        "}\n"
        "const x = add(1, 2);\n"
    )
    assert classify(code) == ContentKind.CODE


def test_classify_single_code_hint_stays_multiline():
    # Only one hint line shouldn't be enough to call it code.
    text = "some notes\nimport this one time\nmore notes\nand more"
    assert classify(text) == ContentKind.MULTILINE
