from sqlalchemy import URL, create_engine

import core.nhtsa as nhtsa


def _isolated_engine(tmp_path, monkeypatch):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "nhtsa.db")))
    monkeypatch.setattr(nhtsa, "get_engine", lambda: engine)
    return engine


def test_vin_decode_uses_cache_after_first_success(tmp_path, monkeypatch):
    engine = _isolated_engine(tmp_path, monkeypatch)
    calls = []

    def fake_fetch(url, params):
        calls.append((url, params))
        return {
            "Results": [
                {
                    "Make": "Chevrolet",
                    "Model": "Equinox",
                    "ModelYear": "2025",
                    "BodyClass": "Sport Utility Vehicle",
                }
            ]
        }

    monkeypatch.setattr(nhtsa, "_fetch_json", fake_fetch)
    first = nhtsa.decode_vin("1G1TEST000000001A")
    second = nhtsa.decode_vin("1g1test000000001a")

    assert first == second
    assert first["make"] == "Chevrolet"
    assert first["model_year"] == 2025
    assert len(calls) == 1
    engine.dispose()


def test_recall_lookup_is_cached_by_vehicle(tmp_path, monkeypatch):
    engine = _isolated_engine(tmp_path, monkeypatch)
    calls = []

    def fake_fetch(url, params):
        calls.append((url, params))
        return {"results": [{"NHTSA Campaign Number": "TEST-1"}]}

    monkeypatch.setattr(nhtsa, "_fetch_json", fake_fetch)
    first = nhtsa.get_vehicle_recalls(
        make="Chevrolet", model="Equinox", model_year=2025
    )
    second = nhtsa.get_vehicle_recalls(make="chevrolet", model="equInox", model_year=2025)

    assert first == second
    assert first["count"] == 1
    assert len(calls) == 1
    engine.dispose()


def test_nhtsa_timeout_returns_friendly_error(tmp_path, monkeypatch):
    engine = _isolated_engine(tmp_path, monkeypatch)

    def timeout(*_args, **_kwargs):
        raise nhtsa.NHTSARequestError("NHTSA is temporarily unavailable. Check your connection and try again.")

    monkeypatch.setattr(nhtsa, "_fetch_json", timeout)
    result = nhtsa.decode_vin("1G1TEST000000001A")

    assert result["status"] == "error"
    assert "temporarily unavailable" in result["error"]
    engine.dispose()


def test_vin_rejects_invalid_characters_without_network_call(monkeypatch):
    monkeypatch.setattr(
        nhtsa,
        "_fetch_json",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("network call")),
    )

    result = nhtsa.decode_vin("1G1TEST00000000I1")

    assert result["status"] == "error"
    assert "17 characters" in result["error"]
