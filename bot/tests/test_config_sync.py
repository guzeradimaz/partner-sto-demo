"""public/data/config.json - копия bot/config.json: виджет, эмулятор и бот считают по одним данным."""
import json

from .conftest import BOT

PUBLIC = BOT.parent / "public" / "data" / "config.json"


def test_public_copy_matches(raw):
    assert PUBLIC.exists(), "запустите: python -m partner_bot.sync_config"
    assert json.loads(PUBLIC.read_text(encoding="utf-8")) == raw


def test_config_is_consistent(raw):
    sids = {s["id"] for s in raw["services"]}
    for p in raw["posts"]:
        assert set(p["services"]) <= sids
    assert 2 <= len(raw["posts"]) <= 3
    assert [s["id"] for s in raw["statuses"]] == ["accepted", "diag", "approval", "parts", "ready"]
    assert sorted(raw["reminders_min"], reverse=True) == [1440, 60]


def test_dry_check_without_tokens(monkeypatch, tmp_path):
    from partner_bot import main
    monkeypatch.setenv("DB_PATH", str(tmp_path / "x.db"))
    assert main.check() == 0
