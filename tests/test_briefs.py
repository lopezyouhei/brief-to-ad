import pytest
from pydantic import ValidationError

from brief_to_ad.briefs import load_sheet

HEADER = "id,product_name,product_description,audience,key_message,cta,duration_s,reference_images"


def test_sheet_rows_become_briefs(tmp_path):
    sheet = tmp_path / "briefs.csv"
    sheet.write_text(
        f"{HEADER},status\n"
        'a,Saltline,Electrolyte sachets,Runners,Salt matters,Buy,15,"a.png, b.png",ready\n'
        "b,Saltline,Electrolyte sachets,Runners,Salt matters,Buy,,,ready\n"
    )
    first, second = load_sheet(sheet)
    assert first.duration_s == 15
    assert [str(p) for p in first.reference_images] == ["a.png", "b.png"]
    assert second.duration_s == 20  # empty cell, so the default


def test_bad_row_says_what_is_wrong(tmp_path):
    sheet = tmp_path / "briefs.csv"
    sheet.write_text(f"{HEADER}\na,Saltline,Electrolyte sachets,Runners,Salt,Buy,90,\n")
    with pytest.raises(ValidationError, match="duration_s"):
        load_sheet(sheet)


def test_brief_cannot_read_files_outside_the_asset_root(settings):
    with pytest.raises(ValueError, match="outside"):
        settings.asset("../../etc/passwd")
