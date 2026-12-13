"""Evenings started by tests do not start the shots process (CLIP on the GPU,
card A4) or the sound process (AST and beat_this, card A5) unless a test asks
for them; ./smoke runs both in tools/smoke_c1.py. The same for the brain
(moments and the Redactor, card A6)."""
import os

os.environ.setdefault("GREFFIER_SHOTS", "0")
os.environ.setdefault("GREFFIER_AUDIO", "0")
os.environ.setdefault("GREFFIER_BRAIN", "0")
os.environ.setdefault("GREFFIER_RENDER", "0")  # A8: the render process
os.environ.setdefault("GREFFIER_PEOPLE", "0")  # A9: people detection at edit time (tests that need it turn it on)
# A6: recordings of the Redactor made by tests never land in ~/hackstage-date
os.environ.setdefault("GREFFIER_RECORDINGS", os.path.join(
    os.environ.get("TMPDIR", "/tmp"), f"greffier-test-recordings-{os.getpid()}"))


# ---------------------------------------------------------------- paid calls (review A6, no. 1)
# A test that makes a real call to the Claude API runs only with `--real-calls`
# typed on the pytest command line of that run, plus D8 "da" and the key. The
# switch is read from the invocation itself: an inherited environment
# (GREFFIER_D8, ANTHROPIC_API_KEY, PYTEST_ADDOPTS) or `addopts` cannot turn it on.
# Without it every test run is forced offline: no key, recorded answers, and
# GREFFIER_NO_CALLS for every process the tests start.
import pytest  # noqa: E402


def pytest_addoption(parser):
    parser.addoption("--real-calls", action="store_true", default=False,
                     help="run the tests that call the Claude API (costs money; D8 must be „da”)")


def real_calls_requested(config) -> bool:
    return "--real-calls" in [str(a) for a in config.invocation_params.args]


def pytest_configure(config):
    config.addinivalue_line("markers", "real_call: calls the Claude API; only with --real-calls")
    if not real_calls_requested(config):
        from engine.moments.editor import force_offline
        force_offline()


def pytest_collection_modifyitems(config, items):
    from engine.moments.editor import live_allowed
    if real_calls_requested(config):
        ok, why = live_allowed()
        skip = None if ok else pytest.mark.skip(reason=f"--real-calls, dar {why}")
    else:
        skip = pytest.mark.skip(reason="cere un apel real: doar cu --real-calls în linia de comandă "
                                       "a rulării, D8 „da” și cheia (STATE-A.md)")
    if skip is not None:
        for item in items:
            if "real_call" in item.keywords:
                item.add_marker(skip)


# AW: the one spend ledger of every test run is its own file, never data/ledger.db
os.environ.setdefault("GREFFIER_LEDGER", os.path.join(
    os.environ.get("TMPDIR", "/tmp"), f"greffier-test-ledger-{os.getpid()}.db"))


# A15: the connection check before each request never touches the network in tests
# (a test of the offline path replaces `claude._probe` itself)
@pytest.fixture(autouse=True)
def _net_up(monkeypatch):
    from engine.core import claude
    monkeypatch.setattr(claude, "_probe", lambda: (True, ""))
    claude._NET.clear()
    yield
    claude._NET.clear()
