"""能力目录 P3-2：四类插槽、默认配方、技能读取边界、插件版本校验"""

import json
import os

import pytest

from core import capabilities


@pytest.fixture
def caps(tmp_path, monkeypatch):
    root = tmp_path / "capabilities"
    monkeypatch.setattr(capabilities, "CAPABILITIES_DIR", str(root))
    monkeypatch.setattr(capabilities, "STATE_PATH", str(root / "capabilities_state.json"))
    capabilities.ensure_layout(seed=True)
    return root


def test_layout_creates_four_slots(caps):
    for sub in capabilities.SUBDIRS:
        assert (caps / sub).is_dir()
    assert (caps / "recipes" / "morning_brief.yaml").is_file()
    assert (caps / "recipes" / "deadline_watch.yaml").is_file()
    assert (caps / "recipes" / "interview_prep.yaml").is_file()
    assert (caps / "skills" / "复习冲刺" / "SKILL.md").is_file()
    assert (caps / "plugins" / "example_plugin" / "plugin.json").is_file()


def test_ensure_layout_is_idempotent(caps):
    created = capabilities.ensure_layout(seed=True)["created"]
    assert created == []


def test_recipes_parse(caps):
    names = {r["name"]: r for r in capabilities.recipes()}
    assert set(names) == {"morning_brief", "deadline_watch", "interview_prep"}
    assert names["morning_brief"]["build"] == "overview"
    assert names["deadline_watch"]["schedule"]["type"] == "interval"
    assert names["interview_prep"]["keyword"] == "面试"
    assert capabilities.recipe("morning_brief")["title"] == "早间简报"
    assert capabilities.recipe("nope") is None


def test_skill_catalog_and_read(caps):
    catalog = capabilities.skill_catalog()
    assert "复习冲刺" in catalog
    res = capabilities.read_skill("复习冲刺")
    assert res["ok"] is True
    assert "考前 24 小时" in res["body"]
    assert "name:" not in res["body"]          # front matter 已剥离


def test_read_skill_rejects_bad_names(caps):
    assert capabilities.read_skill("")["ok"] is False
    assert capabilities.read_skill("../secret")["ok"] is False
    assert capabilities.read_skill("a/b")["ok"] is False
    missing = capabilities.read_skill("不存在的技能")
    assert missing["ok"] is False
    assert "复习冲刺" in missing["available"]


def test_parse_front_matter():
    meta, body = capabilities.parse_front_matter(
        "---\nname: 甲\ndescription: 乙\nversion: 2\n---\n正文")
    assert meta == {"name": "甲", "description": "乙", "version": "2"}
    assert body.strip() == "正文"
    meta, body = capabilities.parse_front_matter("没有头")
    assert meta == {} and body == "没有头"


def test_disable_hides_skill_from_catalog(caps):
    assert capabilities.set_enabled("skill", "复习冲刺", False)["ok"] is True
    assert capabilities.is_enabled("skill", "复习冲刺") is False
    assert "复习冲刺" not in capabilities.skill_catalog()
    capabilities.set_enabled("skill", "复习冲刺", True)
    assert "复习冲刺" in capabilities.skill_catalog()


def test_scan_counts_and_errors(caps):
    data = capabilities.scan()
    assert data["counts"] == {"mcp": 0, "skill": 1, "recipe": 3, "plugin": 1}
    assert data["errors"] == []
    assert data["dir"] == str(caps)


def test_incompatible_plugin_is_disabled_not_crashing(caps):
    plugin = caps / "plugins" / "future_plugin"
    plugin.mkdir()
    (plugin / "plugin.json").write_text(json.dumps({
        "name": "future_plugin", "api_version": 99, "entry": "main.py",
    }), encoding="utf-8")
    data = capabilities.scan()
    item = [i for i in data["items"] if i.get("name") == "future_plugin"][0]
    assert item["compatible"] is False
    assert item["enabled"] is False
    assert any("不兼容" in e for e in data["errors"])


def test_broken_recipe_reports_error(caps):
    (caps / "recipes" / "broken.yaml").write_text("name: [未闭合", encoding="utf-8")
    items = [r for r in capabilities.recipes() if r["path"].endswith("broken.yaml")]
    assert items and items[0]["error"]


def test_mcp_servers_are_listed(caps):
    (caps / "mcp" / "servers.json").write_text(json.dumps({
        "mcpServers": {"demo": {"command": "python", "args": ["server.py"],
                                "enabled": True, "allow_write": False}}
    }), encoding="utf-8")
    data = capabilities.scan(mcp_status={"servers": {"demo": {}}, "errors": []})
    mcp = [i for i in data["items"] if i["kind"] == "mcp"]
    assert len(mcp) == 1
    assert mcp[0]["configured"] is True and mcp[0]["connected"] is True


def test_health_check(caps):
    assert capabilities.health_check() is True
