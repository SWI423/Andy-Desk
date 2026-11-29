"""
数据访问层 db.py
职责：连接管理 + 建表 + 通用查询封装
所有写操作集中在同一把锁上，避免桌面多线程写冲突
"""

import os
import sqlite3
import threading
from datetime import datetime

from config import DB_PATH, ensure_dirs

_LOCK = threading.RLock()
_CONN = None


def get_conn() -> sqlite3.Connection:
    """获取全局连接（WAL 模式 + 行工厂）"""
    global _CONN
    if _CONN is None:
        ensure_dirs()
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        _CONN = sqlite3.connect(DB_PATH, check_same_thread=False)
        _CONN.row_factory = sqlite3.Row
        _CONN.execute("PRAGMA journal_mode=WAL")
        _CONN.execute("PRAGMA foreign_keys=ON")
    return _CONN


def execute(sql: str, params: tuple = ()) -> int:
    """执行写语句：INSERT 返回 lastrowid，其余返回受影响行数（DELETE 不能用 lastrowid）"""
    with _LOCK:
        conn = get_conn()
        cur = conn.execute(sql, params)
        conn.commit()
        verb = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else ""
        if verb in ("INSERT", "REPLACE"):
            return cur.lastrowid or cur.rowcount
        return cur.rowcount


def executemany(sql: str, seq) -> int:
    with _LOCK:
        conn = get_conn()
        cur = conn.executemany(sql, seq)
        conn.commit()
        return cur.rowcount


def query(sql: str, params: tuple = ()) -> list:
    """查询，返回 list[dict]"""
    with _LOCK:
        rows = get_conn().execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def query_one(sql: str, params: tuple = ()):
    rows = query(sql, params)
    return rows[0] if rows else None


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


SCHEMA = """
-- ================= 记忆层 L2：事件流水（append-only）=================
CREATE TABLE IF NOT EXISTS chat_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT    NOT NULL,
    role        TEXT    NOT NULL,
    content     TEXT    NOT NULL,
    ts          TEXT    NOT NULL,
    importance  REAL    NOT NULL DEFAULT 0.0,
    summarized  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_events_session_ts ON chat_events(session_id, ts);
CREATE INDEX IF NOT EXISTS idx_events_summarized ON chat_events(summarized);

-- ================= 记忆层 L2 向量索引（embedding-3，float32 BLOB）=================
CREATE TABLE IF NOT EXISTS event_vectors (
    event_id   INTEGER PRIMARY KEY,
    model      TEXT    NOT NULL,
    dim        INTEGER NOT NULL,
    vec        BLOB    NOT NULL,          -- 单位向量，numpy float32 tobytes
    created_at TEXT    NOT NULL,
    FOREIGN KEY (event_id) REFERENCES chat_events(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_vectors_model ON event_vectors(model);

-- ================= 记忆层 L3：结构化事实 =================
CREATE TABLE IF NOT EXISTS semantic_facts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    subject      TEXT NOT NULL DEFAULT 'user',
    predicate    TEXT NOT NULL,
    object       TEXT NOT NULL,
    domain       TEXT,
    confidence   REAL NOT NULL DEFAULT 0.8,
    source_event_id INTEGER,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    block        TEXT NOT NULL DEFAULT 'human',   -- persona/human/projects/episodic/procedural
    source       TEXT NOT NULL DEFAULT 'rule',    -- rule/model/user/import
    status       TEXT NOT NULL DEFAULT 'active',  -- active/disabled/superseded
    valid_from   TEXT,
    valid_to     TEXT,
    superseded_by INTEGER
);
CREATE INDEX IF NOT EXISTS idx_facts_pred ON semantic_facts(predicate);
CREATE INDEX IF NOT EXISTS idx_facts_domain ON semantic_facts(domain);

-- 每次事实内容变化都留一条修订，保证“旧值何时被替换”可追溯
CREATE TABLE IF NOT EXISTS memory_revisions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    fact_id     INTEGER NOT NULL,
    old_object  TEXT,
    new_object  TEXT,
    old_confidence REAL,
    new_confidence REAL,
    reason      TEXT NOT NULL DEFAULT 'update',
    changed_at  TEXT NOT NULL,
    FOREIGN KEY (fact_id) REFERENCES semantic_facts(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_revisions_fact ON memory_revisions(fact_id, changed_at);

-- ================= 知识空间：文档与片段 =================
CREATE TABLE IF NOT EXISTS knowledge_docs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    space       TEXT NOT NULL DEFAULT '课程',
    title       TEXT NOT NULL,
    filename    TEXT NOT NULL,
    path        TEXT,
    sha256      TEXT NOT NULL,
    chars       INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_knowledge_space_sha
    ON knowledge_docs(space, sha256);
CREATE INDEX IF NOT EXISTS idx_knowledge_space ON knowledge_docs(space);

CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id      INTEGER NOT NULL,
    seq         INTEGER NOT NULL,
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    FOREIGN KEY (doc_id) REFERENCES knowledge_docs(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON knowledge_chunks(doc_id, seq);

-- ================= 摘要层（V1.0 启用）=================
CREATE TABLE IF NOT EXISTS session_summary (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    summary     TEXT NOT NULL,
    covered_until_event_id INTEGER,
    ts          TEXT NOT NULL
);

-- ================= 任务层 =================
CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    domain      TEXT NOT NULL DEFAULT 'life',
    status      TEXT NOT NULL DEFAULT 'todo',
    priority    INTEGER NOT NULL DEFAULT 2,
    due_at      TEXT,
    progress    INTEGER NOT NULL DEFAULT 0,
    parent_id   INTEGER,
    source      TEXT NOT NULL DEFAULT 'manual',
    notes       TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    FOREIGN KEY (parent_id) REFERENCES tasks(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_tasks_domain_status ON tasks(domain, status);
CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(due_at);
CREATE INDEX IF NOT EXISTS idx_tasks_parent ON tasks(parent_id);

CREATE TABLE IF NOT EXISTS task_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id    INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    payload    TEXT,
    ts         TEXT NOT NULL,
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_task_events_task ON task_events(task_id, ts);

-- ================= 提醒层 =================
CREATE TABLE IF NOT EXISTS reminders (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    content       TEXT NOT NULL,
    rule_type     TEXT NOT NULL DEFAULT 'daily',   -- once / daily / weekly
    rule_expr     TEXT NOT NULL,                   -- once: "2026-11-26 09:00"; daily: "07:30"; weekly: "1 09:00"
    next_fire_at  TEXT,
    enabled       INTEGER NOT NULL DEFAULT 1,
    last_fired_at TEXT,
    missed_count  INTEGER NOT NULL DEFAULT 0,
    task_id       INTEGER,
    created_at    TEXT NOT NULL,
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_reminder_next ON reminders(next_fire_at, enabled);

-- ================= 用户画像（轻量 KV）=================
CREATE TABLE IF NOT EXISTS user_profile (
    key   TEXT PRIMARY KEY,
    value TEXT,
    updated_at TEXT
);

-- ================= 审计日志（P2-2）：谁在什么时候调了什么、是否确认 =================
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    turn_id     TEXT,
    user        TEXT,
    source      TEXT NOT NULL DEFAULT 'agent',   -- agent/cli/gui/tool/script
    tool        TEXT NOT NULL,
    permission  TEXT NOT NULL DEFAULT 'read',
    args_digest TEXT,                            -- 脱敏后的参数摘要，不含密钥明文
    decision    TEXT NOT NULL,                   -- allow/confirm/deny/auto
    executed    INTEGER NOT NULL DEFAULT 0,      -- 是否真的执行了
    ok          INTEGER,                         -- 1 成功 / 0 失败
    error       TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts DESC);
CREATE INDEX IF NOT EXISTS idx_audit_tool ON audit_log(tool, ts DESC);

-- ================= 定时例程（P2-6）：每天最多跑一次，重复不打扰 =================
CREATE TABLE IF NOT EXISTS routine_runs (
    name      TEXT PRIMARY KEY,
    run_date  TEXT NOT NULL,
    fired_at  TEXT NOT NULL,
    status    TEXT NOT NULL DEFAULT 'shown'     -- shown/skipped/error
);
"""


def _migrate_semantic_facts(conn: sqlite3.Connection) -> None:
    """给旧库补 Phase 1 记忆块字段，并把历史事实归档到合理类别。"""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(semantic_facts)").fetchall()}
    is_legacy = "block" not in cols
    additions = {
        "block": "TEXT NOT NULL DEFAULT 'human'",
        "source": "TEXT NOT NULL DEFAULT 'rule'",
        "status": "TEXT NOT NULL DEFAULT 'active'",
        "valid_from": "TEXT",
        "valid_to": "TEXT",
        "superseded_by": "INTEGER",
    }
    for name, ddl in additions.items():
        if name not in cols:
            conn.execute(f"ALTER TABLE semantic_facts ADD COLUMN {name} {ddl}")

    conn.execute(
        """UPDATE semantic_facts SET block = CASE
               WHEN predicate = 'name' THEN 'persona'
               WHEN predicate = 'project' OR predicate LIKE 'project_%' THEN 'projects'
               WHEN predicate IN ('exam_anchor','work_anchor','schedule_anchor','event','decision') THEN 'episodic'
               WHEN predicate IN ('procedure','rule','workflow','assistant_preference') THEN 'procedural'
               ELSE 'human' END
           WHERE block IS NULL OR block = '' OR block = 'human'"""
    ) if is_legacy else None
    conn.execute(
        "UPDATE semantic_facts SET valid_from = COALESCE(valid_from, created_at)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_facts_block_status ON semantic_facts(block, status)"
    )


def init_db() -> bool:
    """建表（幂等）"""
    with _LOCK:
        conn = get_conn()
        conn.executescript(SCHEMA)
        _migrate_semantic_facts(conn)
        conn.commit()
    return True


def health_check() -> bool:
    try:
        query("SELECT 1 AS ok")
        return True
    except Exception:
        return False


if __name__ == "__main__":
    init_db()
    print(f"数据库已初始化: {DB_PATH}")
    for t in query("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        print(" -", t["name"])
