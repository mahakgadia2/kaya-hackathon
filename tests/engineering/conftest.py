import pytest

from equiva.engineering.fixtures import load_catalogue, load_system


@pytest.fixture
def cat():
    return load_catalogue()


@pytest.fixture
def system():
    return load_system()
