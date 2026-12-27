import pytest

from ghostline.grading import _replaceable, precision


def test_precision_counts_shared_moments_for_both_and_missing_ones_as_wrong():
    key = [{"sketch": "s", "image": 1, "simple": 1, "mixed": 2}, {"sketch": "s", "image": 2, "mixed": 1}, {"sketch": "s", "image": 3, "simple": 2}]
    grades = [{"sketch": "s", "image": str(i), "similar": v} for i, v in ((1, "1"), (2, "Yes"), (3, "0"))]
    p = precision(grades, key, 4)
    assert p == {"simple": {"s": 0.25}, "mixed": {"s": 0.5}}


def test_a_pack_with_grades_or_other_files_is_never_replaced(tmp_path):
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "01.png").write_bytes(b"")
    sheet = tmp_path / "grades.csv"
    sheet.write_text("sketch,description,image,similar\ns,S,1,\n")
    _replaceable(tmp_path)
    sheet.write_text("sketch,description,image,similar\ns,S,1,0\n")
    with pytest.raises(SystemExit, match="already has grades"):
        _replaceable(tmp_path)
    sheet.write_text("sketch,description,image,similar\ns,S,1,\n")
    (tmp_path / "s" / "notes.txt").write_text("mine")
    with pytest.raises(SystemExit, match="notes.txt"):
        _replaceable(tmp_path)
