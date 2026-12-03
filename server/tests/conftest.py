import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[2]
# `import server` (repo root) and `import stepstitch_service` (service/ package).
for p in (str(_ROOT), str(_ROOT / "service")):
    if p not in sys.path:
        sys.path.insert(0, p)


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _no_real_browser_probe(monkeypatch):
    """/admin/status starts the browser probe in a background thread. Unpatched, that spawns
    a real ``npx`` that outlives the test and writes the module-global cache. Use a fast
    fake, and join anything still running so no thread or cache entry leaks. A test that
    needs a particular probe patches ``_browser_present_blocking`` itself."""
    try:
        from stepstitch_service.host import host as host_mod
    except Exception:       # a suite that cannot import the host has nothing to guard
        yield
        return
    monkeypatch.setattr(host_mod, "_browser_present_blocking", lambda project_dir=None: False)
    yield
    host_mod._wait_for_browser_probes()
    host_mod._reset_browser_cache()
    host_mod._browser_generation.clear()
