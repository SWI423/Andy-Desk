"""路径解耦 P3-1：程序目录 / 用户数据目录分离、旧数据迁移、目录创建"""

import os

import config


def test_paths_report_keys():
    info = config.paths_report()
    for key in ("app_dir", "user_data_dir", "data_dir", "log_dir", "db_path",
                "capabilities_dir", "mcp_config", "frozen"):
        assert key in info
    assert info["db_path"] == os.path.join(info["data_dir"], "baymax.db")
    assert info["data_dir"].startswith(info["user_data_dir"])
    assert info["capabilities_dir"] == os.path.join(info["user_data_dir"], "capabilities")


def test_source_run_keeps_repo_layout():
    """源码运行时用户数据仍落在仓库根，保证已有 data/logs 不变"""
    if config.paths_report()["frozen"]:
        return
    assert os.path.normcase(config.USER_DATA_DIR) == os.path.normcase(config.APP_DIR)
    assert config.BASE_DIR == config.APP_DIR


def test_migrate_legacy_copies_without_deleting(tmp_path, monkeypatch):
    app = tmp_path / "app"
    user = tmp_path / "user"
    (app / "data").mkdir(parents=True)
    (app / "logs").mkdir(parents=True)
    (app / "data" / "baymax.db").write_text("old-db", encoding="utf-8")
    (app / "logs" / "andy.log").write_text("old-log", encoding="utf-8")
    (user / "data").mkdir(parents=True)
    (user / "data" / "keep.txt").write_text("mine", encoding="utf-8")
    monkeypatch.setattr(config, "APP_DIR", str(app))
    monkeypatch.setattr(config, "USER_DATA_DIR", str(user))

    moved = config.migrate_legacy_data()
    assert len(moved) == 2
    assert (user / "data" / "baymax.db").read_text(encoding="utf-8") == "old-db"
    assert (app / "data" / "baymax.db").exists()          # 只复制，不删除源
    assert (user / "data" / "keep.txt").read_text(encoding="utf-8") == "mine"


def test_migrate_legacy_skips_existing_target(tmp_path, monkeypatch):
    app = tmp_path / "app"
    user = tmp_path / "user"
    (app / "data").mkdir(parents=True)
    (user / "data").mkdir(parents=True)
    (app / "data" / "baymax.db").write_text("old", encoding="utf-8")
    (user / "data" / "baymax.db").write_text("new", encoding="utf-8")
    monkeypatch.setattr(config, "APP_DIR", str(app))
    monkeypatch.setattr(config, "USER_DATA_DIR", str(user))
    assert config.migrate_legacy_data() == []
    assert (user / "data" / "baymax.db").read_text(encoding="utf-8") == "new"


def test_migrate_legacy_noop_when_same_dir(tmp_path, monkeypatch):
    same = tmp_path / "same"
    (same / "data").mkdir(parents=True)
    (same / "data" / "baymax.db").write_text("x", encoding="utf-8")
    monkeypatch.setattr(config, "APP_DIR", str(same))
    monkeypatch.setattr(config, "USER_DATA_DIR", str(same))
    assert config.migrate_legacy_data() == []


def test_ensure_dirs_creates_layout(tmp_path, monkeypatch):
    root = tmp_path / "user"
    monkeypatch.setattr(config, "USER_DATA_DIR", str(root))
    monkeypatch.setattr(config, "DATA_DIR", str(root / "data"))
    monkeypatch.setattr(config, "LOG_DIR", str(root / "logs"))
    monkeypatch.setattr(config, "CAPABILITIES_DIR", str(root / "capabilities"))
    config.ensure_dirs()
    for path in (root / "data", root / "logs", root / "capabilities"):
        assert path.is_dir()
    for sub in ("mcp", "skills", "recipes", "plugins"):
        assert (root / "capabilities" / sub).is_dir()


def test_permission_defaults_are_conservative():
    assert config.PERMISSION_POLICY["read"] == "allow"
    assert config.PERMISSION_POLICY["account"] == "deny"
    assert config.APPROVAL_MODE in ("ask", "auto")
