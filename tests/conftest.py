import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]

URL = os.environ.get("ODOO_TEST_URL", "http://127.0.0.1:8919")
DB = os.environ.get("ODOO_TEST_DB", "demo")


@pytest.fixture(scope="session")
def session():
    from odooterm.rpc import Session
    try:
        urllib.request.urlopen(f"{URL}/web/login", timeout=5).close()
    except (urllib.error.URLError, OSError):
        pytest.skip(f"geen testserver op {URL}")
    found = Session(URL, DB)
    found.login("admin", "admin")
    yield found
    found.logout()


@pytest.fixture
def driver(session, tmp_path):
    from harness import Driver
    return Driver(session, tmp_path)
