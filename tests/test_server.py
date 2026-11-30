from shared.schemas import Policy
from app.security import sign_policy, verify_policy

POLICY = Policy(version=1, child_id="1", schedule=[[True] * 48 for _ in range(7)])


def ev(key, **kw):
    base = dict(idem_key=key, ts=1700000000, device_id="1", child_id="1",
                type="app_start", subject="chrome.exe", duration_sec=0, policy_id=1)
    return {**base, **kw}


def test_health(client):
    assert client.get("/health").json() == {"ok": True}


def test_events_idempotent(client, auth):
    body = {"events": [ev("key-00001"), ev("key-00002")]}
    assert client.post("/events", json=body, headers=auth).json()["accepted"] == 2
    r = client.post("/events", json=body, headers=auth).json()
    assert r == {"accepted": 0, "duplicates": 2}


def test_events_wrong_device(client, auth):
    r = client.post("/events", json={"events": [ev("key-00009", device_id="99")]}, headers=auth)
    assert r.status_code == 403


def test_events_requires_auth(client):
    assert client.post("/events", json={"events": []}).status_code == 401
    assert client.post("/events", json={"events": []}, headers={"Authorization": "Bearer dev-1"}).status_code == 401


def test_events_reject_url_subject(client, auth):
    for bad in ("https://example.com/a", "example.com/path", "C:\\Games\\game.exe"):
        r = client.post("/events", json={"events": [ev("key-00010", subject=bad)]}, headers=auth)
        assert r.status_code == 422, bad


def test_heartbeat(client, auth):
    hb = dict(device_id="1", agent_ts=1, used_sec=0, policy_version=0)
    r = client.post("/heartbeat", json=hb, headers=auth).json()
    assert r["commands"] == [] and r["policy_version"] == 0


def test_policy_signature():
    sp = sign_policy(POLICY, "k")
    assert verify_policy(sp, "k")
    assert not verify_policy(sp, "wrong")
    sp.policy.quota_weekday_min = 999
    assert not verify_policy(sp, "k")


def test_policy_rejects_bad_schedule():
    import pytest
    with pytest.raises(ValueError):
        Policy(version=1, child_id="1", schedule=[[True] * 47] * 7)
