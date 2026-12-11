"""Validity wording is derived from the numbers; dataset loading fails clearly on LFS pointers."""
import pytest

from ftw import collect, validity
from ftw.collect import DatasetUnavailableError
from ftw.dataset import Dataset


def _val(pre=None, inc=None, back=(None, None, None)):
    comp, sport, fin = back
    return {
        "oot": {"pre_t1_ppg_t": pre, "inc_t1_ppg_t": inc, "back_tm1_ppg_t": comp},
        "oot_sporting": {"back_tm1_ppg_t": sport},
        "oot_financial": {"back_tm1_ppg_t": fin},
    }


# ---- conclusion follows the incremental (above PPG_y) and pre-window t-values ----
def test_conclusion_pre_window_signal_but_no_incremental_gain():
    c = validity.interpret(_val(pre=2.8, inc=-0.61))["conclusion"]
    assert "no better than their current-season results already imply" in c
    assert "+2.80" in c and "-0.61" in c


def test_conclusion_incremental_signal_says_scores_forecast():
    c = validity.interpret(_val(pre=3.0, inc=2.5))["conclusion"]
    assert "also forecast extra league-table gains" in c and "+2.50" in c


def test_conclusion_negative_incremental_signal():
    c = validity.interpret(_val(pre=0.5, inc=-2.4))["conclusion"]
    assert "did worse the following season" in c


def test_conclusion_no_signal_anywhere():
    c = validity.interpret(_val(pre=1.0, inc=0.3))["conclusion"]
    assert "do not forecast extra league-table gains" in c


def test_conclusion_without_data():
    assert validity.interpret({})["conclusion"].startswith("Not enough")


# ---- backwards check note names exactly the axes whose |t| >= 2 ----
def test_backwards_note_flags_only_failing_axis():
    n = validity.interpret(_val(back=(-0.37, -1.47, 2.34)))
    assert n["backwards_failing"] == ["Financial"]
    assert n["backwards_note"].startswith('The Financial score "predicts" the season before')
    assert "+2.34" in n["backwards_note"] and "likely" in n["backwards_note"]
    assert n["backwards_note"].endswith("Composite and Sporting pass.")


def test_backwards_note_when_every_axis_passes():
    n = validity.interpret(_val(back=(-0.37, -1.47, 1.2)))
    assert n["backwards_failing"] == []
    assert n["backwards_note"].startswith("No score")
    assert "Financial" not in n["backwards_note"]


def test_backwards_note_two_failures_including_negative():
    n = validity.interpret(_val(back=(0.4, -2.1, 2.5)))
    assert n["backwards_failing"] == ["Sporting", "Financial"]
    assert "negatively related" in n["backwards_note"]
    assert "their signal" in n["backwards_note"] and n["backwards_note"].endswith("Composite passes.")


def test_backwards_note_absent_without_data():
    assert validity.interpret(_val(pre=1.0, inc=0.3))["backwards_note"] is None


# ---- dataset loading ----
def test_load_dataset_missing_file_returns_none(tmp_path):
    assert collect.load_dataset(tmp_path / "dataset.pkl") is None


def test_load_dataset_roundtrip(tmp_path):
    p = tmp_path / "dataset.pkl"
    collect.save_dataset(Dataset(seasons=[2019, 2020]), p)
    assert collect.load_dataset(p).seasons == [2019, 2020]


def test_load_dataset_lfs_pointer_raises_clear_error(tmp_path):
    p = tmp_path / "dataset.pkl"
    p.write_bytes(b"version https://git-lfs.github.com/spec/v1\n"
                  b"oid sha256:" + b"0" * 64 + b"\nsize 19223236\n")
    with pytest.raises(DatasetUnavailableError, match="Git LFS pointer.*git lfs pull"):
        collect.load_dataset(p)


@pytest.mark.parametrize("content", [b"not a pickle at all", b"\x80\x05\x95\x10\x00"])
def test_load_dataset_corrupt_file_raises_clear_error(tmp_path, content):
    p = tmp_path / "dataset.pkl"
    p.write_bytes(content)
    with pytest.raises(DatasetUnavailableError, match="truncated or corrupt"):
        collect.load_dataset(p)
