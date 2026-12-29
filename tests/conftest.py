import pytest


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True, scope="session")
def mock_bluetooth_adapters():
    """Bluetooth is not used here; the stock fixture needs a matching habluetooth."""
    yield
