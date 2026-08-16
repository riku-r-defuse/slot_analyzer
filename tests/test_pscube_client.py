from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from curl_cffi.requests.exceptions import HTTPError

from slot_analyzer.config import ScrapingConfig
from slot_analyzer.pscube_client import CurlCffiClient, RETRYABLE_STATUS_CODES


def _scraping_config() -> ScrapingConfig:
    return ScrapingConfig(
        request_interval_sec=0.0,
        timeout_sec=5,
        user_agent="test-agent",
    )


def _http_error(status: int) -> HTTPError:
    response = MagicMock()
    response.status_code = status
    return HTTPError(f"HTTP {status}", response=response)


def test_retryable_status_codes_include_403() -> None:
    assert 403 in RETRYABLE_STATUS_CODES


@patch("slot_analyzer.pscube_client.time.sleep")
def test_get_retries_on_403_then_succeeds(mock_sleep) -> None:
    client = CurlCffiClient(
        _scraping_config(),
        warmup_urls=(),
        max_retries=3,
        retry_backoff_sec=0.0,
    )
    ok_response = MagicMock()
    ok_response.raise_for_status.return_value = None

    with patch.object(client._session, "get", side_effect=[_http_error(403), ok_response]) as mock_get:
        response = client.get("https://example.com/api")

    assert response is ok_response
    assert mock_get.call_count == 2
    assert mock_sleep.call_count == 1


@patch("slot_analyzer.pscube_client.time.sleep")
def test_get_warms_up_before_request(mock_sleep) -> None:
    client = CurlCffiClient(
        _scraping_config(),
        warmup_urls=("https://example.com/shop",),
        max_retries=1,
    )
    ok_response = MagicMock()
    ok_response.raise_for_status.return_value = None

    with patch.object(client._session, "get", return_value=ok_response) as mock_get:
        client.get("https://example.com/api")

    assert mock_get.call_count == 2
    assert mock_get.call_args_list[0].args[0] == "https://example.com/shop"
