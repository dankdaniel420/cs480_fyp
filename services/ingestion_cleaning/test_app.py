import pandas as pd
from cleaning import clean_csv, clean_frame


def test_clean_csv_averages_and_derives(tmp_path):
    raw = pd.DataFrame(
        {
            "_time": ["2026-05-01T00:01:00Z", "2026-05-01T00:08:00Z"],
            "Avg_CPU: host1.sng.net": [50, 60],
            "memUsedGB: host1.sng.net": [4, 5],
            "memTotalGB: host1.sng.net": [10, 10],
        }
    )
    input_path = tmp_path / "raw.csv"
    output_path = tmp_path / "cleaned.csv"
    raw.to_csv(input_path, index=False)

    cleaned = clean_csv(pd.read_csv(input_path), output_path)

    assert output_path.exists()
    assert cleaned.loc[cleaned["metric_name"] == "Avg_CPU", "value"].iloc[0] == 55
    assert cleaned.loc[cleaned["metric_name"] == "memUsedPct", "value"].iloc[0] == 45
    assert cleaned["event_time"].nunique() == 1


def test_clean_frame_accepts_mock_splunk_data():
    raw = pd.DataFrame(
        {
            "_time": ["2026-05-01T00:01:00Z"],
            "Avg_CPU: mock.sng.net": [70],
        }
    )

    cleaned = clean_frame(raw)

    assert cleaned.iloc[0]["host_id"] == "mock.sng.net"
    assert list(cleaned.columns) == ["event_time", "host_id", "metric_name", "value"]
