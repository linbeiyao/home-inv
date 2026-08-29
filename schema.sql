-- 电子元件库 数据库初始化脚本
-- 路径: C:\Users\Linbei\Desktop\电子元件库\inventory.db

-- 分类表
CREATE TABLE IF NOT EXISTS categories (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,        -- 分类名，如 电阻、电容、IC
    unit        TEXT NOT NULL DEFAULT '个'
);

-- 收纳盒/位置表
CREATE TABLE IF NOT EXISTS boxes (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,        -- 如 收纳盒1、收纳盒2
    rows        INTEGER NOT NULL DEFAULT 3,
    cols        INTEGER NOT NULL DEFAULT 8,
    desc        TEXT DEFAULT ''       -- 盒子备注说明
);

-- 元件表
CREATE TABLE IF NOT EXISTS components (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,        -- 元件名称
    spec        TEXT,                 -- 型号/规格
    package     TEXT,                 -- 封装
    qty         INTEGER DEFAULT 0,   -- 数量
    box_id      INTEGER,             -- 所属收纳盒
    row_pos     INTEGER,             -- 行号
    col_pos     INTEGER,             -- 列号
    category_id INTEGER,             -- 分类
    desc        TEXT,                -- 用途说明
    created_at  TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at  TEXT DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (box_id) REFERENCES boxes(id),
    FOREIGN KEY (category_id) REFERENCES categories(id)
);

-- 采购记录表（可选，记录购买信息）
CREATE TABLE IF NOT EXISTS purchases (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    component_id INTEGER,
    qty         INTEGER NOT NULL,
    price       REAL,
    shop        TEXT,
    order_date  TEXT,
    note        TEXT,
    created_at  TEXT DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (component_id) REFERENCES components(id)
);

-- 操作日志表（入库/出库/新增记录，由 inv.py / viewer.py 写入）
CREATE TABLE IF NOT EXISTS logs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    component_id   INTEGER,
    component_name TEXT,
    action         TEXT NOT NULL,      -- in / out / add
    qty_change     INTEGER NOT NULL,
    qty_before     INTEGER,
    qty_after      INTEGER,
    box_id         INTEGER,
    row_pos        INTEGER,
    col_pos        INTEGER,
    note           TEXT,
    created_at     TEXT
);

-- 索引
CREATE INDEX IF NOT EXISTS idx_comp_box ON components(box_id, row_pos, col_pos);
CREATE INDEX IF NOT EXISTS idx_comp_cat ON components(category_id);
CREATE INDEX IF NOT EXISTS idx_comp_name ON components(name);
