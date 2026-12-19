import pandas as pd

from data_generator.generate_history import build, inject_anomalies

AS_OF = 1_797_681_600.0  # 2026-12-19T12:00:00Z


def make(seed=42):
    tables = build(3000, seed, AS_OF, 540)
    return tables, inject_anomalies(tables, seed)


def test_same_seed_gives_same_data():
    (a, counts_a), (b, counts_b) = make(), make()
    assert counts_a == counts_b
    for name in a:
        pd.testing.assert_frame_equal(a[name], b[name])


def test_other_seed_gives_other_data():
    assert not make(1)[0]["tickets"]["created_at"].equals(make(2)[0]["tickets"]["created_at"])


def test_nothing_is_dated_after_extraction():
    tables, _ = make()
    for name in ("tickets", "ticket_events", "feedbacks"):
        for column in [c for c in tables[name] if c.endswith("_at")]:
            dates = pd.to_datetime(tables[name][column], errors="coerce", utc=True)
            assert dates.max().timestamp() <= AS_OF


def test_no_personal_data_columns():
    tables, _ = make()
    assert not {"email", "full_name", "phone", "password_hash"} & set(tables["users"].columns)
