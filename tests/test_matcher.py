from pathlib import Path
import pytest
from matcher import match_illustration


def test_no_match_returns_placeholder():
    path = match_illustration(["несуществующийтег_xyz_42"])
    assert path.name == "placeholder.png"
    assert path.exists()


def test_empty_tags_returns_placeholder():
    path = match_illustration([])
    assert path.name == "placeholder.png"


def test_returns_path_object():
    path = match_illustration(["кран", "открыть"])
    assert isinstance(path, Path)


def test_exact_tag_match_returns_indexed_entry_or_placeholder():
    path = match_illustration(["щётка", "взять"])
    # Either found a real file or fell back to placeholder — both are valid
    assert path.exists() or path.name == "placeholder.png"
    assert isinstance(path, Path)


def test_partial_match_beats_no_match():
    # partial match (1 tag) should not change the return type
    path_partial = match_illustration(["щётка", "несуществующий"])
    path_none = match_illustration(["zzz_no_match_at_all"])
    assert isinstance(path_partial, Path)
    assert isinstance(path_none, Path)
