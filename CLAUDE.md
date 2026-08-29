# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Local web-based electronic component inventory manager. Single-file Python server + single-file HTML frontend + SQLite database. No frameworks, no build step, no package dependencies outside Python stdlib.

## Commands

```bash
python server.py              # Web 查看器 http://localhost:8080
python viewer.py              # PyQt6 可视化桌面查看器（网格视图，点击看详情）
python inv.py list [box_id]   # 命令行查库存
python inv.py find <keyword>  # Search by name/spec
python inv.py pos <盒> <行> <列>   # Query a specific position
python inv.py in <盒> <行> <列> <数量> [备注]   # Stock in (+qty)
python inv.py out <盒> <行> <列> <数量> [备注]  # Stock out (-qty)
python inv.py add <名称> <规格> <封装> <数量> <盒> <行> <列> <分类>  # Add new component
python inv.py use <关键词> <数量> [备注]     # Stock out by name (auto-locate)
python inv.py restock <关键词> <数量> [备注]  # Stock in by name (auto-locate)
python inv.py low                      # Low stock alert (≤3)
python inv.py unchecked                # List unchecked items (qty=-1)
python inv.py boxes           # Show box usage
python inv.py cats            # List categories
python inv.py empty <盒>      # Show empty slots in a box
python inv.py log [条数]      # Show recent operation log
python inv.py backup [份数]   # Backup DB to backups/ (keep last N, default 20)
python inv.py ask [问题]      # AI 库存助手 (真实终端答完可继续聊, exit 退出; 管道输入回答完即退出; 写操作需 y/N 确认)
python inv.py ai-config [key] # 配置/查看 DeepSeek API key (存入 ai_config.json)
```

**重要约定**: `qty = -1` 表示"未盘点"，`qty = 0` 表示"用完"；出库不允许把库存减成负数。

**IMPORTANT**: Always use `inv.py` for inventory operations. Do NOT write ad-hoc Python SQLite scripts — `inv.py` is the single CLI entry point. If `inv.py` is missing a feature, extend it rather than bypassing it.

## Architecture

- **server.py** — Python HTTP server. Treats `index.html` as the only static asset (served for any non-API path). Default binds `127.0.0.1:8080`; use `python server.py --host 0.0.0.0` to expose on LAN (no auth — trusted networks only). API:
  - `GET /api/data` → JSON dump of components, boxes, categories
  - `POST /api/update?id=&qty=` → updates component quantity and `updated_at` timestamp
  - `POST /api/add?name=&spec=&package=&qty=&box_id=&row_pos=&col_pos=&category_id=&desc=` → adds a component to a slot (slot must be empty)
  - `POST /api/delete?id=` → deletes a component (writes a `del` log entry)
  - `POST /api/move?id=&box_id=&row_pos=&col_pos=` → moves a component (target slot must be empty)
  - `POST /api/chat` (JSON `{messages, confirm?}`) → AI 对话，**SSE 流式响应**（`data: {json}\n\n`，事件类型 `text`/`done`/`need_confirm`/`error`）。服务端跑工具调用循环；只读工具直接执行，写工具（入库/出库/新增）返回 `need_confirm` 事件，前端弹确认卡片后带 `confirm` 重发才会真正执行（`cancelled: true` 表示用户取消）。`done` 事件带 `messages` 快照供前端保存历史。服务器用 `ThreadingHTTPServer`，聊天流式期间其他请求不阻塞。
  - `GET /api/ai-status` → AI 是否已配置（不泄露 key）
  - All mutations are POST with form-encoded bodies and write a `logs` entry; GET `/api/update` returns 405.
- **ai.py** — DeepSeek API 助手（纯 stdlib `urllib`，零依赖）。API key 从环境变量 `DEEPSEEK_API_KEY` 或 `ai_config.json` 读取（`python inv.py ai-config <key>` 写入；**ai_config.json 含密钥，勿提交/勿外发**）。可用 `DEEPSEEK_API_URL` / `DEEPSEEK_MODEL` 覆盖接口和模型（默认 `deepseek-chat`）。所有对话均**流式**（`stream_deepseek` 解析 SSE，工具调用参数分片累加拼接）；工具调用复用 `inv.py` 的 `cmd_*` 函数（`redirect_stdout` 捕获输出）；写操作在 `WRITE_TOOLS` 集合中，必须确认。CLI 端打字机逐字输出。
- **index.html** — All frontend logic. Fetches `/api/data` on load, re-renders client-side on search/filter. Quantity changes call POST `/api/update` and mutate the in-memory `data` object; add/delete/move call their POST endpoints then fully reload. Clicking an empty cell opens the add dialog; the component modal has move/delete buttons. Bottom-right 🤖 button opens the AI chat panel (confirm cards for write ops).
- **inventory.db** — SQLite database. Schema defined in `schema.sql`, seed data in `migrate.sql`. Box positions are 1-indexed (`row_pos`, `col_pos`).
- **schema.sql** / **migrate.sql** — Reference files only, not loaded at runtime. The database is pre-populated and server expects it to exist.
- **backups/** — Created by `inv.py backup`; timestamped DB snapshots, old ones pruned automatically.

## Data Model

- `boxes.rows × boxes.cols` defines each box's grid dimensions (currently 3×8 = 24 slots per box)
- Components are positioned via `(box_id, row_pos, col_pos)` — at most one component per slot
- `categories.unit` stores the unit of measure (e.g., "个", "米"), though the UI currently assumes "个"
- `purchases` table exists in schema but is not surfaced in the UI
