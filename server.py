#!/usr/bin/env python3
"""电子元件库 - 本地 Web 查看器
用法:
  python server.py                 # 默认 http://127.0.0.1:8080
  python server.py --port 9000     # 自定义端口
  python server.py --host 0.0.0.0  # 局域网可访问 (注意: 无鉴权, 仅建议可信网络)

API (写操作一律 POST):
  GET  /api/data                         全量数据 (components/boxes/categories)
  GET  /api/ai-status                    AI 助手是否已配置
  POST /api/update?id=&qty=              修改数量
  POST /api/add?name=&spec=&package=&qty=&box_id=&row_pos=&col_pos=&category_id=&desc=  新增元件
  POST /api/delete?id=                   删除元件
  POST /api/move?id=&box_id=&row_pos=&col_pos=  移动元件
  POST /api/chat  (JSON body {messages, confirm?})  AI 对话(工具调用, 写操作需确认)
"""

import sqlite3, json, http.server, urllib.parse, os, webbrowser, argparse
from pathlib import Path

DB = Path(__file__).parent / "inventory.db"

def query(db, sql, params=()):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    cur = conn.execute(sql, params)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def execute(db, sql, params=()):
    conn = sqlite3.connect(db)
    cur = conn.execute(sql, params)
    conn.commit()
    conn.close()

def write_log(comp_id, name, action, change, before, after, box, row, col, note=""):
    execute(DB, """INSERT INTO logs (component_id, component_name, action, qty_change,
               qty_before, qty_after, box_id, row_pos, col_pos, note, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,datetime('now','localtime'))""",
            (comp_id, name, action, change, before, after, box, row, col, note))

class Handler(http.server.SimpleHTTPRequestHandler):
    # ---------- 路由 ----------
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path == "/api/data":
            self.send_json({
                "components": query(DB, """
                    SELECT c.*, cat.name AS category_name,
                           '盒'||c.box_id||'-行'||c.row_pos||'-列'||c.col_pos AS location
                    FROM components c
                    JOIN categories cat ON c.category_id = cat.id
                    ORDER BY c.box_id, c.row_pos, c.col_pos
                """),
                "boxes": query(DB, "SELECT * FROM boxes"),
                "categories": query(DB, "SELECT * FROM categories"),
            })
        elif url.path == "/api/update":
            self.send_json({"ok": False, "error": "/api/update 请使用 POST 请求"}, status=405)
        elif url.path == "/api/ai-status":
            try:
                import ai
                self.send_json({"ok": True, "configured": ai.is_configured(), "model": ai.MODEL})
            except Exception as e:
                self.send_json({"ok": False, "error": str(e)})
        else:
            self.send_html()

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        length = int(self.headers.get("Content-Length", 0) or 0)
        body = self.rfile.read(length).decode("utf-8") if length else ""
        try:
            if url.path == "/api/chat":
                self.api_chat(body)
                return
            params = urllib.parse.parse_qs(body)
            if url.path == "/api/update":
                self.api_update(params)
            elif url.path == "/api/add":
                self.api_add(params)
            elif url.path == "/api/delete":
                self.api_delete(params)
            elif url.path == "/api/move":
                self.api_move(params)
            else:
                self.send_json({"ok": False, "error": "未知接口"})
        except ValueError as e:
            self.send_json({"ok": False, "error": str(e)})
        except Exception as e:
            self.send_json({"ok": False, "error": f"服务器错误: {e}"})

    def api_chat(self, body):
        import ai
        try:
            data = json.loads(body) if body else {}
        except json.JSONDecodeError:
            self._sse({"type": "error", "error": "无效的 JSON"})
            return
        if not ai.is_configured():
            self._sse({"type": "error", "error": "AI 助手未配置。请在命令行运行: python inv.py ai-config <你的key>"})
            return
        # SSE 流式响应
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            for ev in ai.chat_web_stream(data.get("messages") or [], confirm=data.get("confirm")):
                self._sse(ev)
        except Exception as e:
            self._sse({"type": "error", "error": str(e)})

    def _sse(self, ev):
        payload = json.dumps(ev, ensure_ascii=False)
        self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
        self.wfile.flush()

    # ---------- 工具 ----------
    def _get(self, params, key, default=""):
        v = params.get(key, [default])
        return v[0] if v else default

    def _int(self, params, key, required=True):
        raw = self._get(params, key).strip()
        if raw == "":
            if required:
                raise ValueError(f"缺少参数 {key}")
            return None
        try:
            return int(raw)
        except ValueError:
            raise ValueError(f"参数 {key} 不是有效整数")

    def _check_slot(self, box_id, row, col, exclude_id=None):
        """校验位置在盒子范围内且未被占用 (可排除自身, 用于移动)"""
        box = query(DB, "SELECT * FROM boxes WHERE id=?", (box_id,))
        if not box:
            raise ValueError(f"盒子 {box_id} 不存在")
        b = box[0]
        if not (1 <= row <= b["rows"] and 1 <= col <= b["cols"]):
            raise ValueError(f"位置超出盒子{box_id}范围 ({b['rows']}x{b['cols']})")
        if exclude_id is not None:
            exist = query(DB, """SELECT id FROM components
                                 WHERE box_id=? AND row_pos=? AND col_pos=? AND id != ?""",
                          (box_id, row, col, exclude_id))
        else:
            exist = query(DB, """SELECT id FROM components
                                 WHERE box_id=? AND row_pos=? AND col_pos=?""",
                          (box_id, row, col))
        if exist:
            raise ValueError(f"盒{box_id}-行{row}-列{col} 已有元件，不能占用")

    # ---------- 接口实现 ----------
    def api_update(self, params):
        cid = self._int(params, "id")
        qty = self._int(params, "qty")
        execute(DB, "UPDATE components SET qty=?, updated_at=datetime('now','localtime') WHERE id=?",
                (qty, cid))
        self.send_json({"ok": True})

    def api_add(self, params):
        name = self._get(params, "name").strip()
        if not name:
            raise ValueError("缺少名称")
        box_id = self._int(params, "box_id")
        row = self._int(params, "row_pos")
        col = self._int(params, "col_pos")
        cat = self._int(params, "category_id")
        qty = self._int(params, "qty", required=False) or 0
        self._check_slot(box_id, row, col)
        if not query(DB, "SELECT id FROM categories WHERE id=?", (cat,)):
            raise ValueError(f"分类 {cat} 不存在")
        if qty < 0:
            raise ValueError("数量不能为负数")
        execute(DB, """INSERT INTO components (name, spec, package, qty, box_id, row_pos, col_pos, category_id, desc)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                (name, self._get(params, "spec").strip(), self._get(params, "package").strip(),
                 qty, box_id, row, col, cat, self._get(params, "desc").strip()))
        comp = query(DB, "SELECT id FROM components WHERE box_id=? AND row_pos=? AND col_pos=?",
                     (box_id, row, col))[0]
        write_log(comp["id"], name, "add", qty, 0, qty, box_id, row, col, "Web 新增")
        self.send_json({"ok": True})

    def api_delete(self, params):
        cid = self._int(params, "id")
        r = query(DB, "SELECT id, name, qty, box_id, row_pos, col_pos FROM components WHERE id=?", (cid,))
        if not r:
            raise ValueError(f"元件 {cid} 不存在")
        c = r[0]
        execute(DB, "DELETE FROM components WHERE id=?", (cid,))
        write_log(cid, c["name"], "del", -c["qty"], c["qty"], 0, c["box_id"], c["row_pos"], c["col_pos"], "Web 删除")
        self.send_json({"ok": True})

    def api_move(self, params):
        cid = self._int(params, "id")
        r = query(DB, "SELECT id, name, qty, box_id, row_pos, col_pos FROM components WHERE id=?", (cid,))
        if not r:
            raise ValueError(f"元件 {cid} 不存在")
        c = r[0]
        box_id = self._int(params, "box_id")
        row = self._int(params, "row_pos")
        col = self._int(params, "col_pos")
        self._check_slot(box_id, row, col, exclude_id=cid)
        execute(DB, """UPDATE components SET box_id=?, row_pos=?, col_pos=?,
                       updated_at=datetime('now','localtime') WHERE id=?""",
                (box_id, row, col, cid))
        write_log(cid, c["name"], "move", 0, c["qty"], c["qty"], box_id, row, col,
                  f"{c['box_id']}-{c['row_pos']}-{c['col_pos']} → {box_id}-{row}-{col}")
        self.send_json({"ok": True})

    # ---------- 响应 ----------
    def send_html(self):
        html = Path(__file__).parent / "index.html"
        data = html.read_text("utf-8") if html.exists() else "<h1>index.html not found</h1>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(data.encode("utf-8"))

    def send_json(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False, indent=2)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data.encode("utf-8"))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="电子元件库 Web 查看器")
    parser.add_argument("--host", default="127.0.0.1",
                        help="监听地址 (默认 127.0.0.1; 局域网访问用 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8080, help="端口 (默认 8080)")
    args = parser.parse_args()

    host = args.host if args.host != "0.0.0.0" else "localhost"
    url = f"http://{host}:{args.port}"
    print(f"=== 电子元件库 Web 查看器 ===")
    print(f"打开浏览器访问: {url}")
    print(f"按 Ctrl+C 停止服务")
    if args.host != "0.0.0.0":
        webbrowser.open(url)
    # ThreadingHTTPServer: 聊天流式期间其他请求(如改数量)不被阻塞
    http.server.ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
