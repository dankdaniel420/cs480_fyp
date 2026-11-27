from datetime import datetime, timedelta

from app.domain.grid import site_of
from app.sources.blob import BlobMetricsSource, parse_cleaned_csv
from azure.core.exceptions import ResourceNotFoundError
from conftest import NEWEST, FakeContainer, cleaned_csv

HOST = "0236.zur.domain.net"


def _source(container: FakeContainer, refresh_seconds: int = 60) -> BlobMetricsSource:
    return BlobMetricsSource(container_client=container, window_hours=24, refresh_seconds=refresh_seconds)


def test_site_comes_from_the_host_name():
    assert site_of("4595.ldn.domain.net") == "ldn"
    assert site_of("standalone") == "unknown"


def test_parses_long_format_and_skips_unreadable_rows():
    text = cleaned_csv([(NEWEST, HOST, "Avg_CPU", 55.0)]) + f"{NEWEST.isoformat()},{HOST},Avg_CPU,not-a-number\n"

    assert parse_cleaned_csv(text) == [(NEWEST, HOST, "Avg_CPU", 55.0)]


def test_refresh_is_cached_then_picks_up_new_blobs():
    container = FakeContainer({"a.csv": cleaned_csv([(NEWEST, HOST, "Avg_CPU", 55.0)])})
    source = _source(container)

    source.hosts()
    source.hosts()
    assert container.lists == 1

    container.blobs["b.csv"] = cleaned_csv([(NEWEST, "4595.ldn.domain.net", "Avg_CPU", 12.0)])
    assert source.hosts() == [HOST]  # still inside the refresh window

    source._refreshed_at = None
    assert source.hosts() == [HOST, "4595.ldn.domain.net"]


def test_window_prunes_relative_to_the_newest_bucket():
    stale = NEWEST - timedelta(hours=25)
    container = FakeContainer(
        {
            "old.csv": cleaned_csv([(stale, "0145.lon.domain.net", "Avg_CPU", 1.0)]),
            "new.csv": cleaned_csv([(NEWEST, HOST, "Avg_CPU", 55.0)]),
        }
    )

    # NEWEST is months old and still kept; only what falls behind it goes.
    assert _source(container).hosts() == [HOST]


def test_a_blob_that_fails_to_download_is_retried_next_refresh():
    class Flaky(FakeContainer):
        failing = True

        def download_blob(self, name):
            if self.failing:
                raise ConnectionError("connection reset")
            return super().download_blob(name)

    container = Flaky({"a.csv": cleaned_csv([(NEWEST, HOST, "Avg_CPU", 55.0)])})
    source = _source(container, refresh_seconds=0)

    assert source.hosts() == []
    container.failing = False
    assert source.hosts() == [HOST]


def test_an_unreachable_container_is_unhealthy():
    class Unreachable(FakeContainer):
        def get_container_properties(self):
            raise ConnectionError("no route to host")

    assert _source(Unreachable({})).healthy() is False


def test_the_real_source_reads_the_configured_container(monkeypatch):
    from app import sources
    from app.api.deps import get_source

    opened = []

    class Service:
        def get_container_client(self, name):
            opened.append(name)
            return FakeContainer({})

    monkeypatch.setattr(sources.BlobServiceClient, "from_connection_string", lambda conn: opened.append(conn) or Service())
    get_source.cache_clear()

    assert isinstance(get_source(), BlobMetricsSource)
    assert opened == [sources.settings.blob_connection_string, "data-archive"]
    get_source.cache_clear()


def test_empty_or_missing_container_still_answers():
    class MissingContainer(FakeContainer):
        def list_blobs(self, include=None):
            raise ResourceNotFoundError("no container yet")

        def get_container_properties(self):
            raise ResourceNotFoundError("no container yet")

    for container in (FakeContainer({}), MissingContainer({})):
        source = _source(container)
        assert source.hosts() == []
        assert source.latest() == []
        assert source.healthy()


INJECTED = "20260501T000500Z/inject-3f2a.csv"
REAL = "20260501T000000Z/replay-002700.csv"


def test_a_demo_injection_overrides_the_real_reading_until_it_is_reset():
    container = FakeContainer(
        {
            REAL: cleaned_csv([(NEWEST, HOST, "Avg_CPU", 40.0)]),
            INJECTED: cleaned_csv([(NEWEST, HOST, "Avg_CPU", 95.0)]),
        }
    )
    source = _source(container)
    assert source.latest() == [(HOST, NEWEST, {"Avg_CPU": 95.0})]

    container.metadata[INJECTED] = {"demo_reset": "true"}

    assert source.reset() == 1
    assert source.latest() == [(HOST, NEWEST, {"Avg_CPU": 40.0})]


def test_a_marked_injection_is_never_folded_even_on_a_plain_refresh():
    container = FakeContainer({INJECTED: cleaned_csv([(NEWEST, HOST, "Avg_CPU", 95.0)])})
    container.metadata[INJECTED] = {"demo_reset": "true"}

    assert _source(container).hosts() == []


def test_unmarked_injections_still_show_after_a_reset():
    other = "20260501T001000Z/inject-9b1c.csv"
    container = FakeContainer(
        {
            REAL: cleaned_csv([(NEWEST, HOST, "Avg_CPU", 40.0)]),
            INJECTED: cleaned_csv([(NEWEST, HOST, "Avg_CPU", 95.0)]),
            other: cleaned_csv([(NEWEST, HOST, "Avg_CPU", 70.0)]),
        }
    )
    container.metadata[INJECTED] = {"demo_reset": "true"}
    source = _source(container)

    assert source.reset() == 1
    assert source.latest() == [(HOST, NEWEST, {"Avg_CPU": 70.0})]


def test_reset_with_no_injections_hides_nothing():
    source = _source(FakeContainer({REAL: cleaned_csv([(NEWEST, HOST, "Avg_CPU", 40.0)])}))

    assert source.reset() == 0
    assert source.hosts() == [HOST]


def test_seven_days_are_kept_and_older_buckets_are_pruned():
    edge = NEWEST - timedelta(hours=168)
    beyond = edge - timedelta(minutes=15)
    rows = [(beyond, HOST, "Avg_CPU", 1.0), (edge, HOST, "Avg_CPU", 2.0), (NEWEST, HOST, "Avg_CPU", 3.0)]
    source = BlobMetricsSource(
        container_client=FakeContainer({"a.csv": cleaned_csv(rows)}), window_hours=168, refresh_seconds=60
    )

    assert [row["_time"] for row in source.series(HOST, beyond, NEWEST, ["Avg_CPU"])] == [edge, NEWEST]
    assert source.oldest_bucket(HOST) == edge
    assert source.oldest_bucket("nope.zur.domain.net") is None


def _day(end: datetime, host: str = HOST, value: float = 1.0) -> str:
    """A seed-sized batch: a day of buckets ending at `end`."""
    return cleaned_csv([(end - timedelta(minutes=15 * i), host, "Avg_CPU", value) for i in range(96)])


def test_a_replay_rewind_drops_the_earlier_pass():
    day_n = NEWEST
    seed_end = day_n - timedelta(days=3)
    after = seed_end + timedelta(minutes=15)
    container = FakeContainer(
        {
            "20260501T000000Z/seed.csv": _day(day_n),
            "20260502T000000Z/seed.csv": _day(seed_end, value=2.0),
            "20260502T000100Z/replay.csv": cleaned_csv([(after, HOST, "Avg_CPU", 3.0)]),
        }
    )
    source = BlobMetricsSource(container_client=container, window_hours=168, refresh_seconds=0)

    assert source.latest_bucket() == after
    times = [row["_time"] for row in source.series(HOST, day_n - timedelta(days=30), day_n, ["Avg_CPU"])]
    assert max(times) == after
    assert seed_end in times  # recent buckets of the new pass survive the prune


def test_a_rewind_arriving_live_is_cut_and_injections_survive_a_reset():
    seed_end = NEWEST - timedelta(days=3)
    container = FakeContainer({"20260501T000000Z/seed.csv": _day(NEWEST)})
    source = BlobMetricsSource(container_client=container, window_hours=168, refresh_seconds=0)
    assert source.latest_bucket() == NEWEST

    container.blobs["20260502T000000Z/seed.csv"] = _day(seed_end, value=2.0)
    container.blobs["20260502T000500Z/inject-1.csv"] = cleaned_csv([(seed_end, HOST, "Avg_CPU", 95.0)])
    container.blobs["20260502T001000Z/inject-2.csv"] = cleaned_csv([(seed_end, HOST, "Avg_CPU", 90.0)])
    assert source.latest_bucket() == seed_end
    assert source.latest() == [(HOST, seed_end, {"Avg_CPU": 90.0})]

    container.metadata["20260502T001000Z/inject-2.csv"] = {"demo_reset": "true"}
    assert source.reset() == 1
    assert source.latest() == [(HOST, seed_end, {"Avg_CPU": 95.0})]


def test_a_single_bucket_pull_behind_the_newest_never_cuts():
    container = FakeContainer({"a.csv": _day(NEWEST)})
    source = BlobMetricsSource(container_client=container, window_hours=168, refresh_seconds=0)
    source.hosts()

    container.blobs["b.csv"] = cleaned_csv([(NEWEST - timedelta(hours=2), HOST, "Avg_CPU", 9.0)])

    assert source.latest_bucket() == NEWEST
    assert len(source.series(HOST, NEWEST - timedelta(days=1), NEWEST, ["Avg_CPU"])) == 96
