from datetime import date

from recall.core import Store, schedule

DAY = date(2026, 1, 10)


def test_schedule():
    assert schedule(2.5, 0, 2) == (2.5, 1)
    assert schedule(2.5, 4, 2) == (2.5, 10)
    assert schedule(1.3, 9, 0) == (1.3, 0)


def test_review_flow_and_csv(tmp_path):
    store = Store()
    deck = store.add_deck("d")
    store.save_card(deck, "q", "a", today=DAY)
    store.review(store.due(deck, DAY)[0][0], 2, DAY)
    assert store.due(deck, DAY) == []
    assert store.summary(DAY)["streak"] == 1
    store.export_csv(deck, tmp_path / "x.csv")
    assert store.import_csv(deck, tmp_path / "x.csv") == 1
    store.delete_deck(deck)
    assert store.summary(DAY)["cards"] == 0
