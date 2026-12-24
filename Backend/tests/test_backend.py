"""Run from the Backend folder with:  python -m pytest"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile

import pytest

os.environ["YAACC_DATA_DIR"] = tempfile.mkdtemp()
os.environ["YAACC_ADMIN_SECRET"] = "test-secret"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backend  # noqa: E402

ADMIN = {"X-Admin-Secret": "test-secret"}


@pytest.fixture
def client():
    with backend.app.app_context():
        db = backend.get_db()
        db.execute("PRAGMA foreign_keys=OFF")
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            db.execute(f"DELETE FROM {table}")
        db.commit()
    return backend.app.test_client()


@pytest.fixture
def economy(monkeypatch):
    monkeypatch.setattr(backend, "UNLIMITED_MODE", "never")


class Player:
    def __init__(self, client, name):
        self.client, self.name = client, name
        res = client.post(f"/v2/account/authenticate/custom?username={name}", json={"id": f"device-{name}"})
        assert res.status_code == 200, res.json
        self.session = res.json
        self.headers = {"Authorization": f"Bearer {res.json['token']}"}
        self.id = backend.verify_jwt(res.json["token"])

    def call(self, method, path, **kw):
        return self.client.open(path, method=method, headers=self.headers, **kw)

    def rpc(self, name, payload=None):
        # The game sends RPC bodies as a JSON string containing JSON.
        res = self.call("POST", f"/v2/rpc/{name}", json=json.dumps(payload or {}))
        assert res.status_code == 200
        return json.loads(res.json["payload"])

    def wallet(self):
        return json.loads(self.call("GET", "/v2/account").json["wallet"])

    def friends(self):
        return {f["user"]["username"]: f["state"] for f in self.call("GET", "/v2/friend").json["friends"]}


def test_forged_and_refresh_tokens_are_rejected(client):
    p = Player(client, "Ann")
    head, body, sig = p.session["token"].split(".")
    claims = json.loads(base64.urlsafe_b64decode(body + "=="))
    claims["uid"] = "someone-else"
    forged = f"{head}.{backend.b64url(claims)}.{sig}"
    for token in (forged, "junk", "a.b.é", p.session["refresh_token"]):
        assert backend.verify_jwt(token) is None
    assert client.get("/v2/account", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_session_refresh(client):
    p = Player(client, "Ann")
    res = client.post("/v2/account/session/refresh", json={"token": p.session["refresh_token"]},
                      headers={"Authorization": "Basic ZGVmYXVsdGtleTo="})
    assert backend.verify_jwt(res.json["token"]) == p.id
    assert client.post("/v2/account/session/refresh", json={"token": "bad"}).status_code == 401


def test_dev_endpoints_closed_without_secret(client):
    body = {"oculus_username": "x", "discord_id": "1"}
    assert client.post("/AddUserToDevMenu", json=body).status_code == 401
    assert client.post("/AddUserToDevMenu", json=body, headers={"X-Dev-Secret": ""}).status_code == 401
    assert client.get("/canIuseDevMenu").json == {"allowed": False}


def test_friend_request_accept_block(client):
    a, b = Player(client, "Ann"), Player(client, "Bob")
    a.call("POST", f"/v2/friend?ids={b.id}")
    assert (a.friends(), b.friends()) == ({"Bob": 1}, {"Ann": 2})
    b.call("POST", "/v2/friend?usernames=Ann")
    assert (a.friends(), b.friends()) == ({"Bob": 0}, {"Ann": 0})
    codes = [n["code"] for n in a.call("GET", "/v2/notification").json["notifications"]]
    assert -3 in codes
    b.call("POST", f"/v2/friend/block?ids={a.id}")
    assert (a.friends(), b.friends()) == ({}, {"Ann": 3})
    a.call("POST", f"/v2/friend?ids={b.id}")
    a.call("DELETE", f"/v2/friend?ids={b.id}")
    assert (a.friends(), b.friends()) == ({}, {"Ann": 3})


def test_user_lookup_hides_private_fields(client):
    a = Player(client, "Ann")
    user = a.call("GET", f"/v2/user?ids={a.id}").json["users"][0]
    assert user["online"] and not {"ip", "custom_id"} & set(user)


def test_notifications_cursor_and_delete(client):
    a = Player(client, "Ann")
    first = a.call("GET", "/v2/notification").json
    assert len(first["notifications"]) == 1
    again = a.call("GET", f"/v2/notification?cacheable_cursor={first['cacheable_cursor']}").json
    assert again["notifications"] == []
    a.call("DELETE", f"/v2/notification?ids={first['notifications'][0]['id']}")
    assert a.call("GET", "/v2/notification").json["notifications"] == []


def test_login_streak(client, economy):
    p = Player(client, "Ann")
    start = p.wallet()["hardCurrency"]
    assert start == backend.WEEKDAY_STARTING_HARD + 100
    Player(client, "Ann")
    assert p.wallet()["hardCurrency"] == start
    yesterday = (backend.datetime.now(backend.timezone.utc) - backend.timedelta(days=1)).strftime("%Y-%m-%d")
    for last_day, streak in ((yesterday, 2), ("2020-01-01", 1)):
        with backend.app.app_context():
            backend.get_db().execute("UPDATE login_streaks SET last_day = ?", (last_day,))
            backend.get_db().commit()
        Player(client, "Ann")
        with backend.app.app_context():
            row = backend.get_db().execute("SELECT streak, best FROM login_streaks").fetchone()
        assert tuple(row) == (streak, 2)


def test_negative_amounts_cannot_mint_currency(client, economy):
    p = Player(client, "Ann")
    before = p.wallet()
    p.rpc("store.buy", {"price": -9999, "currency": "hard"})
    p.rpc("store.buyAvatar", {"price": -9999})
    p.rpc("purchase.researchPoints", {"amount": -500})
    p.rpc("mining.sell", {"items": [{"value": -5}, {"value": "junk"}]})
    assert p.wallet() == before


def test_research_and_upgrades_cost_points(client, economy):
    p = Player(client, "Ann")
    assert p.rpc("research.skill", {"nodeId": "skill_auto_reload_crossbow"})["wallet"]["researchPoints"] == 5
    assert p.rpc("research.skill", {"nodeId": "skill_auto_reload_crossbow"})["wallet"]["researchPoints"] == 5
    assert p.rpc("purchase.upgrade", {"upgradeID": "bp_1"})["wallet"]["researchPoints"] == 4
    assert p.rpc("purchase.upgrade", {"upgradeID": "bp_10"})["errorCode"] == "InsufficientFunds"


@pytest.mark.parametrize("mode", ["always", "never"])
def test_daily_mission_can_be_collected(client, monkeypatch, mode):
    monkeypatch.setattr(backend, "UNLIMITED_MODE", mode)
    p = Player(client, "Ann")
    p.rpc("dailyMission.reportProgress", {"missionID": "daily_reward", "progress": "1", "completed": True})
    assert p.rpc("dailyMission.collect", {"missionID": "daily_reward"})["succeeded"]
    assert p.rpc("dailyMission.collect", {"missionID": "daily_reward"})["errorCode"] == "MissionAlreadyCollected"


def test_scavenger_hunt_completes(client, monkeypatch):
    monkeypatch.setitem(backend.SCAVENGER_HUNT_SIZES, "hunt", 2)
    p = Player(client, "Ann")
    done = [p.rpc("scavengerHunt.report", {"scavengerHuntID": "hunt", "scavengerHuntItemID": i})["completed"] for i in "ab"]
    assert done == [False, True]
    assert p.rpc("scavengerHunt.collect", {"scavengerHuntID": "hunt"})["succeeded"]


def test_private_room_permissions(client):
    owner, member, stranger = (Player(client, n) for n in ("Own", "Mem", "Str"))
    owner.rpc("privateRooms.purchase", {"roomCode": "R"})
    assert owner.rpc("privateRooms.addMember", {"roomCode": "R", "targetUserID": member.id})["succeeded"]
    for action in ("addMember", "removeMember", "kickUser", "banUser"):
        args = {"roomCode": "R", "targetUserID": owner.id}
        assert stranger.rpc(f"privateRooms.{action}", args)["errorCode"] == "NotOwner"
    owner.rpc("privateRooms.update", {"roomCode": "R", "settings": {"membersCanModerate": True}})
    assert member.rpc("privateRooms.banUser", {"roomCode": "R", "targetUserID": stranger.id})["bannedUsers"] == [stranger.id]
    assert not member.rpc("privateRooms.banUser", {"roomCode": "R", "targetUserID": owner.id})["succeeded"]


def test_storage_privacy(client):
    a, b = Player(client, "Ann"), Player(client, "Bob")
    assert b.call("GET", f"/v2/storage/user_inventory/{a.id}").json["objects"] == []
    assert len(b.call("GET", f"/v2/storage/user_avatar/{a.id}").json["objects"]) == 1
    assert len(a.call("GET", f"/v2/storage/user_inventory/{a.id}").json["objects"]) > 1


def test_admin_needs_secret(client, monkeypatch):
    assert client.get("/admin/players").status_code == 401
    assert client.get("/admin/players", headers={"X-Admin-Secret": "é"}).status_code == 401
    monkeypatch.setattr(backend, "ADMIN_SECRET", "")
    assert client.get("/admin/players", headers={"X-Admin-Secret": ""}).status_code == 401
    assert b"Admin is off" in client.get("/admin").data


def test_admin_ban_and_unban(client):
    p = Player(client, "Ann")
    ban = lambda **kw: client.post("/admin/ban", json={"player": "ann", **kw}, headers=ADMIN)
    assert ban(hours="1.5").status_code == 400
    assert ban(hours="2", reason="cheating").status_code == 200
    assert p.call("GET", "/v2/account").status_code == 403
    res = client.post("/v2/account/authenticate/custom?username=Ann", json={"id": "device-Ann"})
    assert res.status_code == 403 and "cheating" in res.json["message"]
    client.post("/admin/unban", json={"player": "Ann"}, headers=ADMIN)
    assert p.call("GET", "/v2/account").status_code == 200


def test_admin_gift_promo_announce(client, economy):
    p = Player(client, "Ann")
    before = p.wallet()["hardCurrency"]
    client.post("/admin/gift", json={"player": "Ann", "hard": "50", "soft": ""}, headers=ADMIN)
    assert p.wallet()["hardCurrency"] == before + 50
    assert client.post("/admin/promo", json={"code": "x", "avatarItems": "nope"}, headers=ADMIN).status_code == 400
    client.post("/admin/promo", json={"code": "seal", "hard": 25, "maxRedemptions": ""}, headers=ADMIN)
    assert p.rpc("promo.redeem", {"code": "SEAL"})["rewardHardCurrency"] == 25
    assert p.rpc("promo.redeem", {"code": "SEAL"})["errorCode"] == "AlreadyRedeemed"
    client.post("/admin/promo/disable", json={"code": "seal"}, headers=ADMIN)
    assert Player(client, "Bob").rpc("promo.redeem", {"code": "SEAL"})["errorCode"] == "PromoCodeNotFound"
    assert client.post("/admin/announce", json={"message": "hi"}, headers=ADMIN).json["sentTo"] == 2
    assert len(client.get("/admin/players?q=an", headers=ADMIN).json["players"]) == 1


def test_public_pages(client):
    Player(client, "%3Cb%3Eevil")
    page = client.get("/").data
    assert b"&lt;b&gt;evil" in page and b"<b>evil" not in page
    assert client.get("/api/status").json["playersOnline"] == 1
    for board in backend.LEADERBOARDS:
        assert len(client.get(f"/api/leaderboard/{board}").json["entries"]) == 1
    assert client.get("/api/leaderboard/nope").status_code == 404


def test_game_data(client):
    boot = json.loads(client.get("/v2/rpc/clientBootstrap", headers={"X-Forwarded-Proto": "https"}).json["payload"])
    assert boot["gameDataURL"] == "https://localhost/game-data-prod.zip"
    assert client.get("/game-data-prod.zip").status_code == 200
    assert len(json.loads(client.get("/v2/storage/econ_gameplay_items").json["payload"])) > 400


def test_padded_urls_work(client):
    # Patched games pad the server URL with slashes to keep its length.
    res = client.post("http://localhost//////////v2/account/authenticate/steam?username=Ann", json={"id": "s"})
    assert res.status_code == 200 and res.json["created"]
    assert client.get("http://localhost/////admin/players").status_code == 401


@pytest.mark.parametrize("linked", [True, False])
def test_steam_account_linking(client, monkeypatch, linked):
    monkeypatch.setattr(backend, "STEAM_LINK_BY_IP", linked)
    quest = Player(client, "Ann")
    login = lambda: backend.verify_jwt(client.post("/v2/account/authenticate/steam?username=Bob",
                                                  json={"vars": {"deviceID": "pc"}}).json["token"])
    steam = login()
    assert (steam == quest.id) == linked
    assert login() == steam


def test_separate_steam_accounts(client, monkeypatch):
    monkeypatch.setattr(backend, "STEAM_LINK_BY_IP", False)

    def steam(device, name=""):
        res = client.post(f"/v2/account/authenticate/steam?username={name}", json={"vars": {"deviceID": device}}).json
        return backend.verify_jwt(res["token"]), res["created"]

    quest = Player(client, "Ann")
    ann, created = steam("pc", "Ann")
    assert created and ann != quest.id
    assert steam("pc", "Ann") == (ann, False)
    assert Player(client, "Ann").id == quest.id

    # Two players are called Ann, so admin actions need the ID.
    ban = lambda who: client.post("/admin/ban", json={"player": who}, headers=ADMIN).status_code
    assert ban("Ann") == 404
    assert ban(ann) == 200
    assert quest.call("GET", "/v2/account").status_code == 200

    nameless, _ = steam("pc2")
    names = lambda: quest.call("GET", f"/v2/user?ids={nameless}").json["users"][0]["username"]
    before = names()
    assert steam("pc2") == (nameless, False) and names() == before


def test_photon_auth_identifies_player(client, capsys):
    p = Player(client, "Ann")
    token = p.session["token"]
    auth = lambda **kw: client.post("/v2/auth/photon", **kw).json
    for kw in ({"query_string": {"token": token}}, {"json": {"t": token}}, {"data": {"t": token}},
               {"data": token}, {"headers": p.headers}):
        assert auth(**kw)["UserId"] == p.id
    # A bare ID proves nothing, so it must not be trusted.
    anon = auth(query_string={"userId": p.id})
    assert anon["ResultCode"] == 1 and anon["UserId"] != p.id
    log = capsys.readouterr().out
    assert "userId" in log and p.id not in log
    client.post("/admin/ban", json={"player": "Ann"}, headers=ADMIN)
    assert auth(query_string={"token": token})["ResultCode"] == 2


def test_voice_mutes(client):
    a, b, c = (Player(client, n) for n in ("Ann", "Bob", "Cat"))
    poll = lambda: client.post("/v2/voice/mutes", json={"users": [a.id, b.id, c.id, "stranger", 5]}).json
    mute = lambda **kw: client.post("/admin/mute", json=kw, headers=ADMIN)
    assert client.post("/admin/mute", json={"player": "Ann"}).status_code == 401
    assert poll() == []
    for bad in ("five", "²", "-1"):
        assert mute(player="Ann", minutes=bad).status_code == 400
    assert mute(player="Ann", minutes="5", reason="yelling").json["minutes"] == 5
    client.post("/admin/ban", json={"player": "Cat"}, headers=ADMIN)
    assert poll() == [a.id, c.id]
    assert a.call("GET", "/v2/account").status_code == 200
    assert "yelling" in a.call("GET", "/v2/notification").json["notifications"][-1]["subject"]
    muted = {p["username"]: p["voice_muted"] for p in client.get("/admin/players", headers=ADMIN).json["players"]}
    assert muted == {"Ann": 1, "Bob": 0, "Cat": 0}
    with backend.app.app_context():
        backend.get_db().execute("UPDATE voice_mutes SET expires_at = 1")
        backend.get_db().commit()
    assert poll() == [c.id]
    mute(player="Ann")
    assert poll() == [a.id, c.id]
    assert client.post("/admin/unmute", json={"player": "Ann"}, headers=ADMIN).json["wasMuted"]
    assert poll() == [c.id]
    for junk in ({}, {"users": "x"}, []):
        assert client.post("/v2/voice/mutes", json=junk).json == []


def test_reports(client):
    a, b, c = (Player(client, n) for n in ("Ann", "Bob", "Cat"))
    get = lambda: client.get("/admin/reports", headers=ADMIN).json["reports"]
    report = lambda who, target, reason="cheating": who.rpc("report.user", {"targetUserID": target, "reason": reason})
    report(a, b.id), report(a, b.id), report(c, b.id, 3)
    report(a, a.id), report(a, ""), report(a, None)
    rows = get()
    assert [(r["reporter"], r["target"], r["reason"], r["reported_by"]) for r in rows] == [
        ("Cat", "Bob", "3", 2), ("Ann", "Bob", "cheating", 2)]
    assert not rows[0]["target_banned"]
    client.post("/admin/ban", json={"player": "Bob"}, headers=ADMIN)
    assert get()[0]["target_banned"]
    assert client.post("/admin/reports/close", json={"player": "Bob"}, headers=ADMIN).json["closed"] == 2
    assert get() == []
    report(a, b.id)
    assert len(get()) == 1


def test_bad_payloads_do_not_crash_or_wipe(client, economy):
    p = Player(client, "Ann")
    p.rpc("preferences.set", {"masterVolume": 0.5})
    junk = [None, 1, -1, "x", True, [1], [{}], {"a": 1}]
    names = [str(r).rsplit("/", 1)[1] for r in backend.app.url_map.iter_rules()
             if str(r).startswith("/v2/rpc/") and "<" not in str(r) and "preferences.set" not in str(r)]
    keys = backend.TEXT_FIELDS | backend.ID_LIST_FIELDS | {"items", "settings", "amount", "price"}
    for name in names:
        for value in junk:
            p.call("POST", f"/v2/rpc/{name}", json={"payload": json.dumps(value)})
            p.rpc(name, {k: value for k in keys})
    p.rpc("preferences.set", {})
    p.call("POST", "/v2/rpc/preferences.set", json={"payload": "not json"})
    assert p.rpc("preferences.get") == {"masterVolume": 0.5}


def test_login_without_a_name_keeps_the_old_one(client):
    login = lambda: backend.verify_jwt(client.post("/v2/account/authenticate/device", json={"id": "d", "username": ""}).json["token"])
    first = login()
    name = lambda: Player(client, "Zed").call("GET", f"/v2/user?ids={first}").json["users"][0]["username"]
    before = name()
    assert before and login() == first and name() == before


def test_deleted_account_must_log_in_again(client):
    p = Player(client, "Ann")
    with backend.app.app_context():
        db = backend.get_db()
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("DELETE FROM users")
        db.commit()
    assert p.call("GET", "/v2/storage").status_code == 401
    res = p.call("POST", "/v2/account/authenticate/custom?username=Ann", json={"id": "device-Ann"})
    assert res.status_code == 200


def test_owned_items_are_not_charged_again(client, economy):
    p = Player(client, "Ann")
    item = "acc_ear_l_earring_banana"
    start = p.wallet()["hardCurrency"]
    p.rpc("purchase.avatarItems", {"itemIDs": [item, item]})
    before = p.wallet()
    assert start - before["hardCurrency"] == 400
    assert p.rpc("purchase.avatarItems", {"itemIDs": [item, item]})["wallet"] == before
    assert p.rpc("store.buyAvatar", {"itemId": item, "price": 400})["wallet"] == before


def test_server_and_player_game_data_match(client, economy):
    import zipfile
    with zipfile.ZipFile(backend.GAME_DATA_PATH) as z:
        items = {i["id"]: i for i in json.loads(z.read("econ_avatar_items.json"))}
        products = json.loads(z.read("econ_products.json"))
    assert all(backend.AVATAR_ITEMS[i] == item for i, item in items.items())
    assert {p["id"] for p in products} <= set(backend.IAP_REWARD_TABLE)
    p = Player(client, "Ann")
    before = p.wallet()["hardCurrency"]
    for _ in range(2):
        p.rpc("purchase.validate", {"product_id": "BATTLE_SHARK", "id": "t1"})
    assert p.wallet()["hardCurrency"] == before + 10000


def test_unsupported_calls_are_recorded_by_version(client):
    agent = "MetaQuest 1.90.3.0000_abc"
    res = client.post("/v2/account/authenticate/custom?username=Ann", json={"id": "a", "vars": {"clientUserAgent": agent}})
    token = res.json["token"]
    assert json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))["vrs"]["clientUserAgent"] == agent
    headers = {"Authorization": f"Bearer {token}"}
    for _ in range(2):
        client.post("/v2/rpc/new.thing", headers=headers, json={"payload": json.dumps({"amount": 5, "note": "private words"})})
    client.get("/v2/group", headers=headers)
    client.get("/wp-login.php")
    res = client.get("/admin/versions", headers=ADMIN)
    assert b"private words" not in res.data
    assert res.json["playersByVersion"] == {"1.90.3": 1}
    calls = {c["call"]: c for c in res.json["unsupportedCalls"]}
    assert set(calls) == {"POST /v2/rpc/new.thing", "GET /v2/group"}
    rpc = calls["POST /v2/rpc/new.thing"]
    assert (rpc["client"], rpc["count"], rpc["fields"]) == ("1.90.3", 2, {"amount": "int", "note": "str"})


def unsupported(client):
    return {c["call"]: c for c in client.get("/admin/versions", headers=ADMIN).json["unsupportedCalls"]}


def test_capture_only_the_chosen_player(client, monkeypatch):
    monkeypatch.setattr(backend, "CAPTURE_PLAYER", "ann")
    Player(client, "Ann").rpc("thing.a", {"pet": "from ann"})
    Player(client, "Bob").rpc("thing.a", {"pet": "from bob"})
    Player(client, "Bob").rpc("thing.b", {"pet": "from bob"})
    calls = unsupported(client)
    assert "from ann" in calls["POST /v2/rpc/thing.a"]["sample"]
    assert calls["POST /v2/rpc/thing.b"]["sample"] == ""


def test_test_replies(client):
    p = Player(client, "Ann")
    send = lambda rpc, reply: client.post("/admin/reply", json={"rpc": rpc, "reply": reply}, headers=ADMIN).status_code
    assert p.rpc("new.thing") == {}
    assert send("new.thing", '{"pets": [1]}') == 200
    assert p.rpc("new.thing") == {"pets": [1]}
    assert send("new.thing", "not json") == 400
    assert send("store.buy", "{}") == 400
    assert send("new.thing", "") == 200
    assert p.rpc("new.thing") == {}


def test_game_data_per_version(client, monkeypatch, tmp_path):
    (tmp_path / "game-data-1.98.zip").write_bytes(b"new")
    monkeypatch.setattr(backend, "SCRIPT_DIR", str(tmp_path))

    def url(agent):
        res = client.post("/v2/account/authenticate/custom?username=Ann", json={"id": "a", "vars": {"clientUserAgent": agent}})
        boot = client.post("/v2/rpc/clientBootstrap", headers={"Authorization": f"Bearer {res.json['token']}"})
        return json.loads(boot.json["payload"])["gameDataURL"]

    assert url("MetaQuest 1.75.0.0000_a").endswith("/game-data-prod.zip")
    assert url("MetaQuest 1.98.3.0000_a").endswith("/game-data-1.98.zip")
    assert url("MetaQuest 1.102.0.0000_a").endswith("/game-data-1.98.zip")
    assert url("strange").startswith("http")
    assert client.get("/game-data-1.98.zip").data == b"new"
    assert client.get("/game-data-1.50.zip").status_code == 404


def attest(player, monkeypatch, state, **details):
    """Run the whole attestation exchange with a stand-in for Meta's answer."""
    start = player.rpc("attest.start")
    now = backend.time.time()
    claims = {"request_details": {"nonce": start["nonce"], "exp": now + 86400, "timestamp": now, **details},
              "app_state": {"app_integrity_state": "NotRecognized"},
              "device_state": {"device_integrity_state": state}}
    monkeypatch.setattr(backend, "_verify_meta_token", lambda token: (True, claims))
    send = lambda: player.rpc("attest.check", {"attestID": start["attestID"], "attestData": "token"})
    first = send()["isValid"]
    assert not send()["isValid"], "an answer must only work once"
    return first


def headset(client, name):
    return next(p["headset"] for p in client.get("/admin/players", headers=ADMIN).json["players"] if p["username"] == name)


def test_root_check_log_mode(client, monkeypatch):
    p = Player(client, "Ann")
    assert headset(client, "Ann") == "not checked"
    assert attest(p, monkeypatch, "NotTrusted")
    assert headset(client, "Ann") == "unlocked or modified system"
    assert attest(p, monkeypatch, "Basic") and headset(client, "Ann") == "possibly rooted"
    assert p.call("GET", "/v2/account").status_code == 200


def test_root_check_block_mode(client, monkeypatch):
    monkeypatch.setattr(backend, "ROOT_CHECK", "block")
    p = Player(client, "Ann")
    status = lambda: p.call("GET", "/v2/account").status_code
    assert not attest(p, monkeypatch, "Basic") and status() == 403
    assert attest(p, monkeypatch, "Advanced") and status() == 200
    assert not attest(p, monkeypatch, "NotTrusted") and status() == 403
    photon = lambda: client.post("/v2/auth/photon", query_string={"token": p.session["token"]}).json["ResultCode"]
    assert photon() == 2
    Player(client, "Ann")  # logging in still works, and doesn't lift the block
    assert status() == 403
    client.post("/admin/headset/allow", json={"player": "Ann"}, headers=ADMIN)
    assert status() == 200 and photon() == 1 and attest(p, monkeypatch, "NotTrusted")
    client.post("/admin/headset/reset", json={"player": "Ann"}, headers=ADMIN)
    assert status() == 403
    assert attest(p, monkeypatch, "Advanced") and status() == 200


def test_bad_attestation_changes_nothing(client, monkeypatch):
    p = Player(client, "Ann")
    assert not attest(p, monkeypatch, "Advanced", nonce="wrong")
    assert not attest(p, monkeypatch, "Advanced", exp=1)
    assert headset(client, "Ann") == "not checked"


def test_test_mode(client, monkeypatch):
    real = Player(client, "Ann")
    monkeypatch.setattr(backend, "ROOT_CHECK", "block")
    monkeypatch.setattr(backend, "TEST_MODE", True)

    def login(device):
        res = client.post("/v2/account/authenticate/custom?username=Ann", json={"id": device})
        headers = {"Authorization": f"Bearer {res.json['token']}"}
        return headers, client.get("/v2/account", headers=headers).json["user"]

    headers, user = login("test-apk")
    assert user["id"] != real.id and user["username"] != "Ann"
    assert login("test-apk")[1]["username"] == user["username"]
    assert login("another")[1]["username"] != user["username"]
    check = lambda: json.loads(client.post("/v2/rpc/attest.check", headers=headers, json={}).json["payload"])["isValid"]
    assert check()
    assert b"Test mode is on" in client.get("/admin").data
    monkeypatch.setattr(backend, "TEST_MODE", False)
    assert not check()
    assert b"Test mode is on" not in client.get("/admin").data


def cheat_flags(client):
    return {f["kind"]: f["count"] for f in client.get("/admin/cheats", headers=ADMIN).json["flags"]}


GAINS = [("mining.collect", {"hardCurrency": 80}, "hardCurrency"), ("mining.sell", {"items": [{"value": 80}]}, "softCurrency"),
         ("updateWalletSoftCurrency", {"amount": 80}, "softCurrency"), ("updateWalletResearchPoints", {"amount": 80}, "researchPoints")]


@pytest.mark.parametrize("rpc, payload, currency", GAINS)
def test_anticheat_money(client, economy, monkeypatch, rpc, payload, currency):
    monkeypatch.setattr(backend, "MAX_GAIN_PER_HOUR", 100)
    p = Player(client, "Ann")
    start = p.wallet()[currency]
    p.rpc(rpc, payload)
    assert cheat_flags(client) == {}
    p.rpc(rpc, payload)
    assert len(cheat_flags(client)) == 1 and p.wallet()[currency] == start + 160, "log mode only watches"
    monkeypatch.setattr(backend, "ANTICHEAT", "block")
    p.rpc(rpc, payload)
    assert p.wallet()[currency] == start + 160
    assert client.post("/admin/cheats/clear", json={"player": "Ann"}, headers=ADMIN).json["cleared"] == 1
    assert cheat_flags(client) == {}
    later = backend.time.time() + 3600
    monkeypatch.setattr(backend.time, "time", lambda: later)
    p.rpc(rpc, payload)
    assert p.wallet()[currency] == start + 240, "the limit resets every hour"


def test_anticheat_wallet_update(client, economy, monkeypatch):
    monkeypatch.setattr(backend, "ANTICHEAT", "block")
    p = Player(client, "Ann")
    before = p.wallet()
    p.rpc("wallet.update", {"hardCurrency": 10**9})
    assert p.wallet() == before and cheat_flags(client)
    p.rpc("wallet.update", {"hardCurrency": 1})
    assert p.wallet()["hardCurrency"] == 1, "spending is always fine"


def test_anticheat_prices(client, economy, monkeypatch):
    item = next(i for i, d in backend.AVATAR_ITEMS.items() if 0 < d.get("hardPrice", 0) <= 1000)
    monkeypatch.setattr(backend, "ANTICHEAT", "block")
    p = Player(client, "Ann")
    before = p.wallet()["hardCurrency"]
    p.rpc("store.buyAvatar", {"itemId": item, "price": 0})
    assert before - p.wallet()["hardCurrency"] == backend.AVATAR_ITEMS[item]["hardPrice"]
    assert cheat_flags(client) == {"wrong price": 1}


def test_anticheat_unlimited_money_is_not_flagged(client, monkeypatch):
    monkeypatch.setattr(backend, "UNLIMITED_MODE", "always")
    p = Player(client, "Ann")
    p.rpc("wallet.update", {"hardCurrency": 10**9})
    p.rpc("mining.collect", {"hardCurrency": 10**9})
    assert cheat_flags(client) == {}


def test_anticheat_request_speed(client, monkeypatch):
    monkeypatch.setattr(backend, "MAX_REQUESTS_PER_MINUTE", 3)
    monkeypatch.setattr(backend, "_request_counts", {"minute": 0, "players": {}})
    now = backend.time.time()
    monkeypatch.setattr(backend.time, "time", lambda: now)
    p = Player(client, "Ann")
    calls = lambda: [p.call("GET", "/v2/account").status_code for _ in range(5)]
    assert calls() == [200] * 5 and cheat_flags(client) == {"too many requests": 1}
    monkeypatch.setattr(backend, "ANTICHEAT", "block")
    assert calls() == [429] * 5
    assert Player(client, "Bob").call("GET", "/v2/account").status_code == 200


def test_companion(client):
    p, friend = Player(client, "Ann"), Player(client, "<b>Bob")
    p.call("POST", "/v2/friend", query_string={"ids": friend.id})
    friend.call("POST", "/v2/friend", query_string={"ids": p.id})
    phone, other = backend.app.test_client(), backend.app.test_client()
    link = lambda who, code: who.post("/companion/link", data={"code": code}).status_code
    code = p.rpc("mobile.getPairingCode")["pairingCode"]
    assert link(phone, "WRONG") == 400 and b"Your code" in phone.get("/companion").data
    assert link(phone, code.lower()) == 303
    assert link(other, code) == 400, "a code works once"
    page = phone.get("/companion").text
    assert "Ann" in page and "&lt;b&gt;Bob" in page and "<b>Bob" not in page
    assert "Ann" not in other.get("/companion").text
    assert phone.get("/v2/account").status_code == 401, "the link is not a game login"
    client.post("/admin/ban", json={"player": "Ann", "reason": "<i>spam"}, headers=ADMIN)
    assert "You are banned" in phone.get("/companion").text
    assert phone.post("/companion/unlink").status_code == 303
    assert "Your code" in phone.get("/companion").text


def test_companion_codes_expire_and_are_replaced(client, monkeypatch):
    Player(client, "Ann")
    make = lambda: client.post("/admin/companion", json={"player": "Ann"}, headers=ADMIN).json["code"]
    phone = backend.app.test_client()
    old, new = make(), make()
    assert phone.post("/companion/link", data={"code": old}).status_code == 400
    later = backend.time.time() + 301
    monkeypatch.setattr(backend.time, "time", lambda: later)
    assert phone.post("/companion/link", data={"code": new}).status_code == 400
    assert client.post("/v2/rpc/mobile.getPairingCode", json={}).status_code == 401


def test_money_is_earned_by_default(client):
    assert backend.UNLIMITED_MODE == "never" and not client.get("/api/status").json["unlimitedMoney"]
    start = Player(client, "Ann").wallet()
    assert start["softCurrency"] == backend.WEEKDAY_STARTING_SOFT and start["hardCurrency"] < 10_000


def test_gameplay_items_cost_money(client):
    p = Player(client, "Ann")
    item = next(i for i in backend.ITEMS_CATALOG if i["price"] > 200)
    buy = lambda **payload: p.rpc("purchase.gameplayItems", payload)
    assert buy(itemIDs=[item["id"]])["errorCode"] == "InsufficientFunds"
    p.rpc("mining.sell", {"items": [{"value": item["price"] * 3}]})
    before = p.wallet()["softCurrency"]
    assert buy(itemIDs=[item["id"]] * 2)["wallet"]["softCurrency"] == before - 2 * item["price"]
    assert buy(itemID=item["id"])["wallet"]["softCurrency"] == before - 3 * item["price"]
    assert buy(mystery=1)["succeeded"]
    calls = client.get("/admin/versions", headers=ADMIN).json["unsupportedCalls"]
    assert any("purchase.gameplayItems" in c["call"] for c in calls)


def cosmetics(player):
    objects = player.call("GET", "/v2/storage/user_inventory").json["objects"]
    return set(json.loads(next(o["value"] for o in objects if o["key"] == "avatar"))["items"])


OUTFIT = "outfit_animatronic_blue"


def test_only_sold_cosmetics_are_locked(client):
    owned   = cosmetics(Player(client, "Ann"))
    priced  = {i for i, d in backend.AVATAR_ITEMS.items() if d.get("hardPrice")}
    parts   = {s for i in priced for s in backend.AVATAR_ITEMS[i].get("subItemsFlat", [])}
    bundled = {i for pack in backend.IAP_REWARD_TABLE.values() for i in pack["avatarItems"]}
    assert owned & (priced | parts | bundled) <= backend.STARTER_AVATAR_ITEMS, "nothing sold is given away"
    assert set(backend.AVATAR_ITEMS) - owned <= priced | parts | bundled, "nothing is locked that can't be sold"
    assert [i for i in owned if backend.AVATAR_ITEMS[i]["type"] == "Animal"] == ["animal_gorilla"]
    assert backend.STARTER_AVATAR_ITEMS <= owned
    print(len(owned), "free,", len(set(backend.AVATAR_ITEMS) - owned), "locked")


def test_admin_can_give_a_bundle(client):
    p = Player(client, "Ann")
    before = p.wallet()["hardCurrency"]
    give = lambda bundle: client.post("/admin/bundle", json={"player": "Ann", "bundle": bundle}, headers=ADMIN)
    assert give("").status_code == give("nope").status_code == 404
    assert give("DUCK_BUNDLE").json["ok"]
    assert "animal_duck" in cosmetics(p) and p.wallet()["hardCurrency"] == before + 10000
    listed = {b["id"]: b for b in client.get("/admin/bundles", headers=ADMIN).json["bundles"]}
    assert listed["DUCK_BUNDLE"]["name"] == "Metal Duck Bundle" and len(listed["DUCK_BUNDLE"]["animals"]) == 2
    assert give(listed["WINTERFOX_BUNDLE"]["name"]).json["bundle"] == "WINTERFOX_BUNDLE"


def test_claiming_a_paid_pack_is_flagged(client, monkeypatch):
    p = Player(client, "Ann")
    before = p.wallet()
    monkeypatch.setattr(backend, "ANTICHEAT", "block")
    assert not p.rpc("purchase.validate", {"sku": "DUCK_BUNDLE", "id": "1"})["valid"]
    assert p.wallet() == before and "animal_duck" not in cosmetics(p)
    assert cheat_flags(client) == {"claimed a paid pack": 1}


@pytest.mark.parametrize("extra", [[], backend.AVATAR_ITEMS[OUTFIT]["subItemsFlat"]])
def test_buying_an_outfit_includes_its_parts(client, extra):
    p = Player(client, "Ann")
    before = p.wallet()["hardCurrency"]
    res = p.rpc("purchase.avatarItems", {"itemIDs": [OUTFIT, *extra]})
    assert before - res["wallet"]["hardCurrency"] == backend.AVATAR_ITEMS[OUTFIT]["hardPrice"]
    assert {OUTFIT, *backend.AVATAR_ITEMS[OUTFIT]["subItemsFlat"]} <= cosmetics(p)
    Player(client, "Ann")
    assert OUTFIT in cosmetics(p), "still owned after logging in again"


def test_cosmetics_need_enough_money(client):
    p = Player(client, "Ann")
    p.rpc("wallet.update", {"hardCurrency": 5})
    assert p.rpc("purchase.avatarItems", {"itemIDs": [OUTFIT]})["errorCode"] == "InsufficientFunds"
    assert p.rpc("store.buyAvatar", {"itemId": OUTFIT, "price": 2160})["errorCode"] == "InsufficientFunds"
    assert OUTFIT not in cosmetics(p) and p.wallet()["hardCurrency"] == 5


def test_existing_cosmetics_are_kept(client, monkeypatch):
    monkeypatch.setattr(backend, "UNLIMITED_MODE", "always")
    everything = cosmetics(Player(client, "Ann"))
    assert everything == set(backend.AVATAR_ITEMS)
    monkeypatch.setattr(backend, "UNLIMITED_MODE", "never")
    assert cosmetics(Player(client, "Ann")) == everything


def test_editing_own_inventory_is_flagged(client, monkeypatch):
    p = Player(client, "Ann")
    write = lambda items: p.call("PUT", "/v2/storage", json={"objects": [
        {"collection": "user_inventory", "key": "avatar", "value": json.dumps({"items": items})}]})
    write(sorted(cosmetics(p)))
    assert cheat_flags(client) == {}
    monkeypatch.setattr(backend, "ANTICHEAT", "block")
    write([OUTFIT])
    assert OUTFIT not in cosmetics(p) and cheat_flags(client) == {"edited own inventory": 1}


@pytest.mark.parametrize("env, header, volume", [
    ({}, "X-Forwarded-For", True),
    ({"RAILWAY_ENVIRONMENT_ID": "x"}, "X-Real-IP", False),
    ({"RAILWAY_ENVIRONMENT_ID": "x", "RAILWAY_VOLUME_MOUNT_PATH": "VOLUME"}, "X-Real-IP", True),
    ({"RENDER": "true", "YAACC_DATA_DIR": "VOLUME"}, "CF-Connecting-IP", True),
    ({"FLY_APP_NAME": "x", "YAACC_DATA_DIR": "VOLUME"}, "Fly-Client-IP", True),
])
def test_hosts(tmp_path, env, header, volume):
    # A copy, so that running without a volume doesn't write into the repo.
    source = os.path.dirname(os.path.abspath(backend.__file__))
    shutil.copytree(source, tmp_path / "app", ignore=shutil.ignore_patterns("*.db*", ".jwt_secret*", "tests", "__pycache__"))
    env = {k: str(tmp_path / "volume") if v == "VOLUME" else v for k, v in env.items()}
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("YAACC_", "XERA_", "RAILWAY_", "RENDER", "FLY_"))}
    code = """
import backend as b
with b.app.test_request_context(headers={b.CLIENT_IP_HEADER: '1.2.3.4, 10.0.0.1', 'X-Other': 'x'}):
    ip = b.get_client_ip()
print('RESULT', b.CLIENT_IP_HEADER, ip, not b.DATA_WARNING)"""
    out = subprocess.run([sys.executable, "-c", code], cwd=tmp_path / "app", env={**clean, **env}, capture_output=True, text=True)
    assert f"RESULT {header} 1.2.3.4 {volume}" in out.stdout, out.stderr
    if str(tmp_path / "volume") in env.values():
        assert (tmp_path / "volume" / "Data.db").exists() and not (tmp_path / "app" / "Data.db").exists()
