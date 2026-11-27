import pandas as pd
from forecaster.scorer import score_new
from forecaster.state import StateStore
from test_bundle import make_bundle, make_host_df


def test_nothing_new_or_nothing_buffered_scores_nothing():
    bundle = make_bundle(make_host_df())
    key = {(pd.Timestamp("2026-08-01 00:00:00", tz="UTC"), "h1")}

    assert score_new(StateStore(), bundle, set()).empty
    assert score_new(StateStore(), bundle, key).empty


def test_only_the_new_rows_of_warmed_up_hosts_are_scored():
    from test_state import make_long

    times = pd.date_range("2026-08-01", periods=6, freq="15min", tz="UTC")
    store = StateStore(min_rows=4)
    store.ingest_long(make_long(times[:4], ("h1",)))
    new = store.ingest_long(make_long(times[4:], ("h1", "h2")))  # h2 has only 2 rows: still warming up

    scored = score_new(store, make_bundle(make_host_df()), new)

    assert set(scored["host"]) == {"h1"}
    assert list(scored["_time"]) == list(times[4:])
