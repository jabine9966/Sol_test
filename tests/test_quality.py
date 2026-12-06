from sol_options_research.quality import grade_historical_evidence, valid_order_book


def test_no_historical_book_means_not_executable():
    grade = grade_historical_evidence(
        has_historical_bid_ask_depth=False,
        has_historical_trades=True,
        has_historical_mark_or_kline=True,
        has_data_gaps=False,
    )
    assert grade.grade == "B"
    assert grade.executable_historical_evidence is False


def test_data_gap_forces_grade_d():
    grade = grade_historical_evidence(
        has_historical_bid_ask_depth=True,
        has_historical_trades=True,
        has_historical_mark_or_kline=True,
        has_data_gaps=True,
    )
    assert grade.grade == "D"
    assert not grade.executable_historical_evidence


def test_reject_missing_or_crossed_book():
    assert not valid_order_book({"bids": [], "asks": []})
    assert not valid_order_book({"bids": [["10", "1"]], "asks": [["9", "1"]]})
    assert valid_order_book({"bids": [["9", "1"]], "asks": [["10", "1"]]})
