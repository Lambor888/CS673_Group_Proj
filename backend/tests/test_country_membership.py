import io
import json
from urllib.error import URLError
from urllib.parse import parse_qs, urlparse

import pytest

from app.modules.location import country
from app.modules.location.service import LocationError


@pytest.fixture(autouse=True)
def mock_google(monkeypatch):
    monkeypatch.setattr(country.settings, 'google_maps_api_key', 'test-secret')
    # No test may use a real key, make a paid request, or depend on the network.
    monkeypatch.setattr(country, 'urlopen', lambda *a, **kw: pytest.fail('Unexpected Google request'))


def country_result(code):
    return {
        'types': ['country', 'political'],
        'address_components': [
            {'short_name': 'US', 'types': ['administrative_area_level_1']},
            {'short_name': code, 'long_name': 'Country display name', 'types': ['political', 'country']},
        ],
    }


def reply(monkeypatch, data):
    monkeypatch.setattr(country, 'urlopen', lambda *a, **kw: io.StringIO(json.dumps(data)))


@pytest.mark.parametrize(('actual', 'expected'), [('US', True), ('CA', False)])
def test_checks_country_component_and_sends_coordinates_without_target_filter(monkeypatch, actual, expected):
    calls = []

    def request(url, timeout):
        parsed = urlparse(url)
        assert parsed.scheme == 'https' and parsed.netloc == 'maps.googleapis.com'
        assert parsed.path == '/maps/api/geocode/json'
        assert parse_qs(parsed.query) == {
            'latlng': ['40.7128,-74.006'], 'result_type': ['country'],
            'language': ['en'], 'key': ['test-secret'],
        }
        assert timeout == 4
        calls.append(url)
        return io.StringIO(json.dumps({'status': 'OK', 'results': [country_result(actual)]}))

    monkeypatch.setattr(country, 'urlopen', request)
    assert country.is_location_in_country(40.7128, -74.006, ' us ') is expected
    assert len(calls) == 1


def test_checks_all_country_results_and_ignores_non_country_results(monkeypatch):
    reply(monkeypatch, {'status': 'OK', 'results': [
        {'types': ['locality']}, country_result('CA'), country_result('US'),
    ]})
    assert country.is_location_in_country(40, -74, 'US') is True


def test_no_country_found_is_false(monkeypatch):
    reply(monkeypatch, {'status': 'ZERO_RESULTS', 'results': []})
    assert country.is_location_in_country(0, 0, 'US') is False


@pytest.mark.parametrize(('lat', 'lng'), [
    (-90, -180), (90, 180), (0, 0),
])
def test_valid_coordinate_limits(monkeypatch, lat, lng):
    reply(monkeypatch, {'status': 'ZERO_RESULTS', 'results': []})
    assert country.is_location_in_country(lat, lng, 'US') is False


@pytest.mark.parametrize(('lat', 'lng'), [
    (91, 0), (-91, 0), (0, 181), (0, -181),
    (float('nan'), 0), (0, float('nan')), (float('inf'), 0), (0, -float('inf')),
    (True, 0), (0, False), ('40', 0), (0, None),
])
def test_invalid_coordinates_do_not_call_google(lat, lng):
    with pytest.raises(LocationError, match='Coordinates'):
        country.is_location_in_country(lat, lng, 'US')


@pytest.mark.parametrize('code', ['', 'USA', 'U1', None, ['US']])
def test_invalid_country_code_does_not_call_google(code):
    with pytest.raises(LocationError, match='two-letter'):
        country.is_location_in_country(40, -74, code)


def test_missing_key_does_not_call_google(monkeypatch):
    monkeypatch.setattr(country.settings, 'google_maps_api_key', ' ')
    with pytest.raises(LocationError, match='GOOGLE_MAPS_API_KEY'):
        country.is_location_in_country(40, -74, 'US')


@pytest.mark.parametrize('status', ['REQUEST_DENIED', 'OVER_QUERY_LIMIT', 'UNKNOWN_ERROR', 'INVALID_REQUEST'])
def test_api_errors_raise_instead_of_marking_the_country_wrong(monkeypatch, status):
    reply(monkeypatch, {'status': status, 'error_message': 'secret: test-secret'})
    with pytest.raises(LocationError) as error:
        country.is_location_in_country(40, -74, 'US')
    assert 'test-secret' not in str(error.value)


@pytest.mark.parametrize('failure', [URLError('key=test-secret'), TimeoutError('key=test-secret')])
def test_network_errors_do_not_expose_key(monkeypatch, failure):
    def offline(*a, **kw):
        raise failure

    monkeypatch.setattr(country, 'urlopen', offline)
    with pytest.raises(LocationError, match='Unable to reach') as error:
        country.is_location_in_country(40, -74, 'US')
    assert 'test-secret' not in str(error.value)
    assert error.value.__suppress_context__


@pytest.mark.parametrize('data', [
    [], {}, {'status': []}, {'status': 'OK'}, {'status': 'OK', 'results': []},
    {'status': 'OK', 'results': [None]},
    {'status': 'OK', 'results': [{'types': 'country'}]},
    {'status': 'OK', 'results': [{'types': ['country'], 'address_components': None}]},
    {'status': 'OK', 'results': [{'types': ['country'], 'address_components': []}]},
    {'status': 'OK', 'results': [{'types': ['country'], 'address_components': [None]}]},
    {'status': 'OK', 'results': [country_result(None)]},
    {'status': 'OK', 'results': [country_result('USA')]},
])
def test_malformed_success_is_an_error_not_a_negative_match(monkeypatch, data):
    reply(monkeypatch, data)
    with pytest.raises(LocationError, match='invalid country data'):
        country.is_location_in_country(40, -74, 'US')


def test_invalid_json_does_not_expose_response(monkeypatch):
    monkeypatch.setattr(country, 'urlopen', lambda *a, **kw: io.StringIO('test-secret'))
    with pytest.raises(LocationError) as error:
        country.is_location_in_country(40, -74, 'US')
    assert 'test-secret' not in str(error.value)
