import pytest
from app.config import Settings, _validate


def _settings(**overrides) -> Settings:
    defaults = {"service_name": "data", "environment": "test", "log_level": "INFO", "blob_connection_string": "x"}
    return Settings(**{**defaults, **overrides})


@pytest.mark.parametrize(
    ("overrides", "complaint"),
    [
        ({"blob_connection_string": ""}, "AZURE_STORAGE_CONNECTION_STRING must be set"),
        ({"window_hours": 0}, "DATA_WINDOW_HOURS must be at least 1"),
        ({"blob_refresh_seconds": -1}, "DATA_BLOB_REFRESH_SECONDS must not be negative"),
    ],
)
def test_bad_settings_stop_the_service_at_boot(overrides, complaint):
    with pytest.raises(RuntimeError, match=complaint):
        _validate(_settings(**overrides))


def test_good_settings_pass():
    _validate(_settings())


def test_default_retention_is_seven_days():
    assert _settings().window_hours == 168
