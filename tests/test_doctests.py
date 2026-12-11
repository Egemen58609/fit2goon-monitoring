"""Draait de voorbeelden (doctests) uit de docstrings van de modules."""
import doctest

import pytest

import charts
import formatting


@pytest.mark.parametrize("module", [charts, formatting])
def test_doctests(module):
    result = doctest.testmod(module, verbose=False)
    assert result.attempted > 0, "geen doctests gevonden"
    assert result.failed == 0
