import pytest

from fin_analyzer.analytics import sentiment


@pytest.mark.official_lm
def test_master_csv_loader(tmp_path, monkeypatch):
    csv_file = tmp_path / "Loughran-McDonald_MasterDictionary_1993-2025.csv"
    csv_file.write_text(
        "Word,Negative,Positive,Uncertainty\n"
        "LOSS,2009,0,0\nACHIEVE,0,2009,0\nMAY,0,0,2009\nGROWTH,0,0,0\nTAX,2009,0,0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(sentiment, "_RESOURCES_DIR", tmp_path)
    monkeypatch.setattr(sentiment, "_OFFICIAL_CACHE", [])
    d = sentiment.load_lm_dictionary()
    assert "LOSS" in d.negative and "ACHIEVE" in d.positive and "MAY" in d.uncertainty
    assert "GROWTH" not in d.positive  # neutral in LM
    assert "TAX" not in d.negative  # accounting term excluded
    r = sentiment.tone("The loss may achieve growth.", d)
    assert (r.positive, r.negative, r.uncertainty) == (1, 1, 1)


@pytest.mark.official_lm
def test_falls_back_without_csv(tmp_path, monkeypatch):
    monkeypatch.setattr(sentiment, "_RESOURCES_DIR", tmp_path)
    monkeypatch.setattr(sentiment, "_OFFICIAL_CACHE", [])
    assert sentiment.load_lm_dictionary() is sentiment._DEFAULT_LM_DICTIONARY
