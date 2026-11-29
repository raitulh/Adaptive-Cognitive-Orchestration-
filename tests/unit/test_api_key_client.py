import pytest
from aco import ControlPlaneClient


def test_client_requires_credentials():
    with pytest.raises(ValueError):
        ControlPlaneClient(base_url="", api_key="")
