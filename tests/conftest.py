"""pytest-homeassistant-custom-component needs custom integrations enabled."""

import asyncio

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(request):
    """Custom integrations on; the recorder first, for tests marked `recorder`."""
    if request.node.get_closest_marker("recorder"):
        request.getfixturevalue("recorder_mock")
    request.getfixturevalue("enable_custom_integrations")
    yield


@pytest.fixture(autouse=True, scope="session")
def _start_the_dns_resolvers_thread():
    """Let pycares start its thread before any test counts the threads."""
    try:
        import pycares
    except ImportError:
        yield
        return
    channel = pycares.Channel()
    try:
        yield
    finally:
        channel.cancel()
