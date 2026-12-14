"""The Meta boundary of the read-only Instagram connection, without a database
and without a network: token encryption, the live implementation driven by an
injected fake ``fetch``, error classification, settings validation, and the
sync domain run against the built-in mock."""

import copy
import urllib.parse

import pytest
from pydantic import ValidationError

from glowlabs.config import Settings
from glowlabs.domain import instagram_sync
from glowlabs.integrations.meta import crypto
from glowlabs.integrations.meta.api import (
    LiveMeta,
    MetaError,
    classify_error,
)
from glowlabs.integrations.meta.mock import MockMeta

ORG, BRAND = "org-1", "brand-1"
APP_ID, SECRET, CONFIG, REDIRECT = "1234567890", "s3cr3t-app-secret", "cfg-1", "https://glow.example/cb"
TOKEN = "EAAB-live-token-value"
IG = "17840000000000001"
BOTH = ["instagram_basic", "instagram_manage_insights"]


# --- crypto -------------------------------------------------------------------------


def test_token_round_trip_and_two_encryptions_differ():
    key = crypto.new_key()
    first = crypto.encrypt_token(key, TOKEN, org_id=ORG, brand_id=BRAND)
    second = crypto.encrypt_token(key, TOKEN, org_id=ORG, brand_id=BRAND)
    assert first != second and TOKEN.encode() not in first
    assert crypto.decrypt_token(key, first, org_id=ORG, brand_id=BRAND) == TOKEN
    assert crypto.decrypt_token(key, memoryview(second), org_id=ORG, brand_id=BRAND) == TOKEN


@pytest.mark.parametrize("org,brand", [("org-2", BRAND), (ORG, "brand-2")])
def test_a_ciphertext_moved_to_another_owner_does_not_decrypt(org, brand):
    key = crypto.new_key()
    stored = crypto.encrypt_token(key, TOKEN, org_id=ORG, brand_id=BRAND)
    with pytest.raises(crypto.TokenCipherError):
        crypto.decrypt_token(key, stored, org_id=org, brand_id=brand)


def test_wrong_key_and_tampered_ciphertext_fail():
    key = crypto.new_key()
    stored = crypto.encrypt_token(key, TOKEN, org_id=ORG, brand_id=BRAND)
    with pytest.raises(crypto.TokenCipherError):
        crypto.decrypt_token(crypto.new_key(), stored, org_id=ORG, brand_id=BRAND)
    for index in (len(stored) - 1, 5, 20):
        tampered = bytearray(stored)
        tampered[index] ^= 0x01
        with pytest.raises(crypto.TokenCipherError):
            crypto.decrypt_token(key, bytes(tampered), org_id=ORG, brand_id=BRAND)
    with pytest.raises(crypto.TokenCipherError):
        crypto.decrypt_token(key, b"\x02" + stored[1:], org_id=ORG, brand_id=BRAND)
    with pytest.raises(crypto.TokenCipherError):
        crypto.decrypt_token(key, b"short", org_id=ORG, brand_id=BRAND)


def test_key_problem():
    import base64

    assert crypto.key_problem(crypto.new_key()) is None
    assert crypto.key_problem("") == "missing" and crypto.key_problem("   ") == "missing"
    assert crypto.key_problem("not base64 !!!") == "not base64"
    assert crypto.key_problem(base64.b64encode(b"x" * 16).decode()) == "not 32 bytes"
    assert crypto.key_problem(base64.b64encode(b"x" * 33).decode()) == "not 32 bytes"
    with pytest.raises(crypto.TokenCipherError):
        crypto.encrypt_token("bad", TOKEN, org_id=ORG, brand_id=BRAND)


# --- LiveMeta with a recording fake fetch -------------------------------------------------


class FakeFetch:
    """Answers by the last path segment(s); records every request."""

    def __init__(self, **answers):
        self.calls: list[tuple[str, dict]] = []
        self.answers = {
            "oauth/access_token": (200, {"access_token": TOKEN, "token_type": "bearer"}),
            "debug_token": (200, {"data": {"is_valid": True, "app_id": APP_ID, "expires_at": 0,
                                           "scopes": ["instagram_manage_insights", "instagram_basic"]}}),
            "me": (200, {"client_business_id": "biz-9", "id": "sys-1"}),
            "me/assigned_instagram_accounts": (200, {"data": [{"id": IG, "username": "cafe"}, {"nope": 1}]}),
            f"{IG}": (200, {"id": IG, "username": "cafe", "followers_count": 5}),
            f"{IG}/media": (200, {"data": [{"id": "m1"}, "garbage", {"id": "m2"}]}),
            "m1/insights": (200, {"data": [{"name": "reach", "values": [{"value": 9}]},
                                           {"name": "views", "values": []}, {"values": [{"value": 1}]}]}),
        }
        self.answers.update(answers)

    def __call__(self, url, params):
        self.calls.append((url, dict(params)))
        base = "https://graph.facebook.com/v27.0/"
        assert url.startswith(base), url
        return self.answers[url.removeprefix(base)]

    def paths(self):
        return [url.removeprefix("https://graph.facebook.com/v27.0/") for url, _ in self.calls]


def live(fetch=None) -> LiveMeta:
    return LiveMeta(app_id=APP_ID, app_secret=SECRET, config_id=CONFIG, redirect_uri=REDIRECT,
                    graph_version="v27.0", fetch=fetch or FakeFetch())


def test_authorization_url_has_exactly_the_documented_parameters_and_no_scope():
    url = live().authorization_url(state="st-1")
    parsed = urllib.parse.urlsplit(url)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == "https://www.facebook.com/dialog/oauth"
    query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    assert {k: v[0] for k, v in query.items()} == {
        "client_id": APP_ID, "config_id": CONFIG, "redirect_uri": REDIRECT,
        "response_type": "code", "state": "st-1"}
    assert "scope" not in query


def test_exchange_code_calls_the_three_documented_endpoints_in_order():
    fetch = FakeFetch()
    grant = live(fetch).exchange_code("the-code")
    assert fetch.paths() == ["oauth/access_token", "debug_token", "me"]
    assert fetch.calls[0][1] == {"client_id": APP_ID, "client_secret": SECRET,
                                 "redirect_uri": REDIRECT, "code": "the-code"}
    assert fetch.calls[1][1] == {"input_token": TOKEN, "access_token": f"{APP_ID}|{SECRET}"}
    assert fetch.calls[2][1] == {"fields": "client_business_id", "access_token": TOKEN}
    assert grant.access_token == TOKEN and grant.client_business_id == "biz-9"
    assert grant.scopes == ("instagram_basic", "instagram_manage_insights")  # from debug_token, sorted
    assert grant.expires_at is None and grant.expiry_known is True  # expires_at 0: does not expire


def test_a_dated_expiry_is_kept_and_a_missing_one_is_unknown():
    dated = FakeFetch(debug_token=(200, {"data": {"is_valid": True, "app_id": APP_ID,
                                                  "expires_at": 1893456000, "scopes": []}}))
    grant = live(dated).exchange_code("c")
    assert (grant.expires_at, grant.expiry_known) == (1893456000, True)
    unknown = FakeFetch(debug_token=(200, {"data": {"is_valid": True, "app_id": APP_ID}}))
    grant = live(unknown).exchange_code("c")
    assert (grant.expires_at, grant.expiry_known, grant.scopes) == (None, False, ())


def test_an_invalid_token_or_another_apps_token_is_rejected():
    invalid = FakeFetch(debug_token=(200, {"data": {"is_valid": False, "app_id": APP_ID}}))
    with pytest.raises(MetaError) as exc:
        live(invalid).exchange_code("c")
    assert exc.value.code == "meta_token_invalid"
    foreign = FakeFetch(debug_token=(200, {"data": {"is_valid": True, "app_id": "999", "scopes": []}}))
    with pytest.raises(MetaError) as exc:
        live(foreign).exchange_code("c")
    assert exc.value.code == "meta_request_rejected"
    assert "me" not in foreign.paths()  # nothing more is asked with a foreign token
    no_token = FakeFetch(**{"oauth/access_token": (200, {"token_type": "bearer"})})
    with pytest.raises(MetaError) as exc:
        live(no_token).exchange_code("c")
    assert exc.value.code == "meta_request_rejected"


def test_reads_hit_the_documented_endpoints_with_the_documented_fields():
    fetch = FakeFetch()
    meta = live(fetch)
    assert meta.list_accounts(TOKEN) == [{"id": IG, "username": "cafe"}]
    assert meta.get_profile(TOKEN, IG)["id"] == IG
    assert [m["id"] for m in meta.list_media(TOKEN, IG, 1)] == ["m1"]
    assert meta.media_insights(TOKEN, "m1", ("reach", "views")) == {"reach": 9}
    assert fetch.paths() == ["me/assigned_instagram_accounts", IG, f"{IG}/media", "m1/insights"]
    assert fetch.calls[0][1] == {"fields": "id,username", "access_token": TOKEN}
    assert fetch.calls[1][1]["fields"] == ("id,username,name,biography,profile_picture_url,"
                                           "followers_count,follows_count,media_count")
    assert fetch.calls[2][1]["fields"] == ("id,caption,media_type,media_product_type,permalink,timestamp,"
                                           "like_count,comments_count")
    assert fetch.calls[2][1]["limit"] == "1"
    assert fetch.calls[3][1] == {"metric": "reach,views", "access_token": TOKEN}


def test_no_request_is_a_write_or_touches_publishing_messaging_comments_or_subscriptions():
    fetch = FakeFetch()
    meta = live(fetch)
    meta.authorization_url(state="s")
    meta.exchange_code("c")
    meta.list_accounts(TOKEN)
    meta.get_profile(TOKEN, IG)
    meta.list_media(TOKEN, IG, 25)
    meta.media_insights(TOKEN, "m1", ("reach",))
    assert fetch.calls  # the fetch signature has no method: it can only be a GET
    for url, _params in fetch.calls:
        lowered = url.lower()
        for forbidden in ("publish", "messages", "comments", "subscribed_apps", "media_publish"):
            assert forbidden not in lowered, url
    import inspect

    from glowlabs.integrations.meta import api

    source = inspect.getsource(api)
    assert 'method="GET"' in source
    for verb in ("POST", "DELETE", "PUT", "PATCH"):
        assert f'method="{verb}"' not in source


# --- classify_error ------------------------------------------------------------------


def body(code, subcode=None):
    return {"error": {"code": code, "error_subcode": subcode, "message": "x"}}


@pytest.mark.parametrize("subcode", [None, 458, 460, 463, 467])
def test_code_190_means_the_token_is_no_longer_usable(subcode):
    err = classify_error(400, body(190, subcode))
    assert (err.code, err.retryable, err.meta_code, err.meta_subcode) == ("meta_token_invalid", False, 190, subcode)


@pytest.mark.parametrize("status,code", [(400, 4), (400, 17), (400, 613), (400, 80002), (429, None), (400, 32)])
def test_rate_limits_are_retryable(status, code):
    err = classify_error(status, body(code) if code is not None else None)
    assert (err.code, err.retryable) == ("meta_rate_limited", True)


@pytest.mark.parametrize("code", [10, 200, 250, 299])
def test_permission_errors(code):
    err = classify_error(403, body(code))
    assert (err.code, err.retryable) == ("meta_permission_missing", False)


def test_server_errors_are_retryable_and_the_rest_is_rejected():
    err = classify_error(500, None)
    assert (err.code, err.retryable) == ("meta_unavailable", True)
    for status, payload in ((400, body(100)), (400, body(300)), (404, None), (400, {"x": 1})):
        err = classify_error(status, payload)
        assert (err.code, err.retryable) == ("meta_request_rejected", False)


def test_error_messages_never_carry_the_token_or_the_secret():
    leaky = {"error": {"code": 190, "message": f"Invalid OAuth access token {TOKEN} {SECRET}"}}
    fetch = FakeFetch(**{"oauth/access_token": (400, leaky), "me/assigned_instagram_accounts": (400, leaky)})
    meta = live(fetch)
    for call in (lambda: meta.exchange_code("c"), lambda: meta.list_accounts(TOKEN)):
        with pytest.raises(MetaError) as exc:
            call()
        for rendered in (str(exc.value), repr(exc.value), repr(exc.value.args)):
            assert TOKEN not in rendered and SECRET not in rendered and "c" != rendered


# --- settings ------------------------------------------------------------------------


def make(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def live_kwargs(**over):
    base = {"meta_mode": "live", "meta_token_key": crypto.new_key(), "meta_app_id": APP_ID,
            "meta_app_secret": SECRET, "meta_config_id": CONFIG, "meta_redirect_uri": REDIRECT}
    base.update(over)
    return base


def test_unknown_meta_mode_is_rejected_and_unset_is_fine():
    with pytest.raises(ValidationError, match="GLOWLABS_META_MODE"):
        make(meta_mode="bogus")
    assert make().meta_mode is None and make(meta_mode="  ").meta_mode is None


def test_mock_needs_a_valid_key():
    with pytest.raises(ValidationError, match="GLOWLABS_META_TOKEN_KEY: missing"):
        make(meta_mode="mock")
    with pytest.raises(ValidationError, match="GLOWLABS_META_TOKEN_KEY: not base64"):
        make(meta_mode="mock", meta_token_key="%%%")
    assert make(meta_mode="mock", meta_token_key=crypto.new_key()).meta_mode == "mock"


def test_live_names_every_missing_variable():
    with pytest.raises(ValidationError) as exc:
        make(meta_mode="live", meta_token_key=crypto.new_key())
    text = str(exc.value)
    for name in ("META_APP_ID", "META_APP_SECRET", "META_CONFIG_ID", "META_REDIRECT_URI"):
        assert f"GLOWLABS_{name}" in text
    with pytest.raises(ValidationError) as exc:
        make(**live_kwargs(meta_app_secret=""))
    assert "GLOWLABS_META_APP_SECRET" in str(exc.value) and "GLOWLABS_META_APP_ID" not in str(exc.value)


def test_live_needs_https_and_a_version_name():
    with pytest.raises(ValidationError, match="https://"):
        make(**live_kwargs(meta_redirect_uri="http://glow.example/cb"))
    with pytest.raises(ValidationError, match="v27.0"):
        make(**live_kwargs(meta_graph_version="27.0"))
    assert make(**live_kwargs()).meta_mode == "live"


def test_callback_url_live_is_the_configured_one_and_mock_is_derived():
    assert make(**live_kwargs(public_base_url="https://other.example")).meta_callback_url == REDIRECT
    mock = make(meta_mode="mock", meta_token_key=crypto.new_key(), public_base_url="https://app.example/")
    assert mock.web_base_url == "https://app.example"
    assert mock.meta_callback_url == "https://app.example/api/v1/meta/oauth/callback"
    default = make(meta_mode="mock", meta_token_key=crypto.new_key())
    assert default.meta_callback_url == default.web_base_url + "/api/v1/meta/oauth/callback"


# --- run_sync / result_problem on the mock -----------------------------------------------

MOCK = MockMeta(dialog_url="", redirect_uri="")


def sync(scenario="ok", scopes=None, ig=IG):
    return instagram_sync.run_sync(meta=MOCK, token=f"mock-token-{scenario}", ig_user_id=ig,
                                   scopes=BOTH if scopes is None else scopes)


def test_ok_scenario_has_values_or_reasons_never_both_nor_neither():
    result = sync()
    assert instagram_sync.result_problem(result, ig_user_id=IG) is None
    assert (result["source"], result["synthetic"], result["read_only"]) == ("mock", True, True)
    assert result["insights_permission"] is True and result["scopes"] == sorted(BOTH)
    assert result["profile"]["followers_count"] == 1840 and result["profile"]["unavailable"] == {}
    first, second, third = result["media"]
    assert len(result["media"]) == 3
    assert first["metrics"] == {"like_count": 212, "comments_count": 18, "reach": 5400, "views": 7300,
                                "saved": 61, "shares": 40, "total_interactions": 331,
                                "ig_reels_avg_watch_time": 6200}
    assert first["unavailable"] == {}
    assert second["metrics"]["views"] is None and second["unavailable"] == {"views": "not_returned_by_api"}
    assert second["metrics"]["reach"] == 1900
    assert third["metrics"]["like_count"] is None and third["unavailable"]["like_count"] == "not_returned_by_api"
    assert third["metrics"]["comments_count"] == 2
    insight_names = ("reach", "views", "saved", "shares", "total_interactions")
    assert all(third["unavailable"][n] == "request_failed" for n in insight_names)
    for item in result["media"]:
        for name, value in item["metrics"].items():
            assert (value is None) != (name not in item["unavailable"]), (item["ig_media_id"], name)
    assert "mock-token" not in repr(result)


def test_basic_scenario_has_no_insights_but_keeps_likes_and_comments():
    result = sync("basic", scopes=["instagram_basic"])
    assert instagram_sync.result_problem(result) is None
    assert result["insights_permission"] is False
    for item in result["media"]:
        assert all(r == "permission_not_granted" for k, r in item["unavailable"].items()
                   if k not in ("like_count", "comments_count"))
        assert item["metrics"]["comments_count"] is not None
        assert item["metrics"]["reach"] is None
    assert result["media"][0]["metrics"]["like_count"] == 212


def test_revoked_scenario_raises_a_token_error():
    with pytest.raises(MetaError) as exc:
        sync("revoked")
    assert exc.value.code == "meta_token_invalid" and not exc.value.retryable
    with pytest.raises(MetaError) as exc:
        instagram_sync.run_sync(meta=MOCK, token="not-a-mock-token", ig_user_id=IG, scopes=BOTH)
    assert exc.value.code == "meta_token_invalid"


def test_a_profile_outside_the_authorization_is_an_error():
    with pytest.raises(MetaError):
        sync(ig="17840000000000099")


def test_an_unsupported_media_type_is_marked_not_supported():
    class Odd(MockMeta):
        def list_media(self, token, ig_user_id, limit):
            return [{"id": "x1", "media_type": "IMAGE", "media_product_type": "STORY", "like_count": 1}]

    result = instagram_sync.run_sync(meta=Odd(dialog_url="", redirect_uri=""), token="mock-token-ok",
                                     ig_user_id=IG, scopes=BOTH)
    (item,) = result["media"]
    assert item["unavailable"]["reach"] == "not_supported_for_media_type"
    assert instagram_sync.result_problem(result) is None


def tamper(change):
    result = copy.deepcopy(sync())
    change(result)
    return result


def test_result_problem_accepts_valid_and_rejects_tampering():
    assert instagram_sync.result_problem(sync("basic", scopes=["instagram_basic"])) is None
    assert instagram_sync.result_problem("nope") == "unexpected_schema_version"
    assert instagram_sync.result_problem(tamper(lambda r: r.update(schema_version="x"))) == "unexpected_schema_version"
    cases = {
        "value and reason": lambda r: r["media"][0]["unavailable"].update(reach="request_failed"),
        "neither": lambda r: r["media"][0]["metrics"].update(reach=None),
        "synthetic on live": lambda r: r.update(source="live"),
        "not synthetic on mock": lambda r: r.update(synthetic=False),
        "unknown source": lambda r: r.update(source="other", synthetic=False),
        "not read only": lambda r: r.update(read_only=False),
        "too many": lambda r: r.update(media=[dict(copy.deepcopy(r["media"][0]), ig_media_id=f"m{i}")
                                              for i in range(26)]),
        "duplicate": lambda r: r["media"].append(copy.deepcopy(r["media"][0])),
        "unknown reason": lambda r: r["media"][1]["unavailable"].update(views="because"),
        "negative": lambda r: r["media"][0]["metrics"].update(reach=-1),
        "boolean": lambda r: r["media"][0]["metrics"].update(reach=True),
        "profile count lost": lambda r: r["profile"].update(followers_count=None),
        "profile reason without null": lambda r: r["profile"]["unavailable"].update(follows_count="x"),
        "no profile id": lambda r: r["profile"].update(ig_user_id=5),
        "media not a list": lambda r: r.update(media={}),
    }
    for label, change in cases.items():
        assert instagram_sync.result_problem(tamper(change)) == "invalid_result", label
    assert instagram_sync.result_problem(sync(), ig_user_id="17840000000000002") == "invalid_result"
    assert instagram_sync.result_problem(sync(), ig_user_id=IG) is None
    assert instagram_sync.result_problem(sync()) is None  # 25 media is the allowed edge
    edge = tamper(lambda r: r.update(media=[dict(copy.deepcopy(r["media"][0]), ig_media_id=f"m{i}")
                                            for i in range(25)]))
    assert instagram_sync.result_problem(edge) is None
