"""No page of the documentation states a real host, port or account (#79).

Readers keep connection details in their own service or password file, so
examples use placeholders such as ``<host>`` and ``<port>``.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted(
    [ROOT / "README.md", *(ROOT / "docs").glob("*.md"), *(ROOT / "docs").glob("*.rst")]
)

PLACEHOLDER = r"<[^<>\s]+>"
URL = re.compile(r"postgres(?:ql)?://([^/\s'\"]*)")
SETTING = re.compile(r"\b(host|port|user)\s*=\s*['\"]?([^,\s'\")]+)", re.IGNORECASE)
FORBIDDEN = re.compile(
    r"ubem_owner|localhost|127\.0\.0\.1|\b\d{1,3}(?:\.\d{1,3}){3}\b|(?<!EPSG):\d{4,5}\b"
)


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_page_states_no_connection_details(page):
    text = page.read_text(encoding="utf-8")
    assert not FORBIDDEN.findall(text)
    for authority in URL.findall(text):
        for part in re.split(r"[@:]", authority):
            assert re.fullmatch(PLACEHOLDER, part), authority
    for name, value in SETTING.findall(text):
        assert re.fullmatch(PLACEHOLDER, value), f"{name}={value}"
