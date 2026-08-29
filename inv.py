#!/usr/bin/env python3
"""电子元件库 CLI 管理工具
用法:
  python inv.py list [盒子ID]           列出元件
  python inv.py find <关键词>           搜索元件
  python inv.py pos <盒> <行> <列>      查看指定位置
  python inv.py in <盒> <行> <列> <数量> [备注]     入库(+数量)
  python inv.py out <盒> <行> <列> <数量> [备注]    出库(-数量)
  python inv.py add <名称> <规格> <封装> <数量> <盒> <行> <列> <分类>  新增元件
  python inv.py use <关键词> <数量> [备注]    按名称出库(自动定位)
  python inv.py restock <关键词> <数量> [备注] 按名称入库(自动定位)
  python inv.py low                     低库存提醒(≤3个)
  python inv.py unchecked               未盘点清单(qty=-1)
  python inv.py boxes                   查看所有盒子
  python inv.py cats                    查看所有分类
  python inv.py empty <盒>              查看盒子空位
  python inv.py log [条数]              查看最近操作日志
  python inv.py backup [保留份数]        备份数据库到 backups/ (默认保留20份)
  python inv.py ask [问题]               AI 库存助手 (真实终端答完可继续聊, exit 退出; 管道输入回答完即退出)
  python inv.py ai-config [key]          配置/查看 DeepSeek API key
"""

import sqlite3, sys, os

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inventory.db")

def query(sql, params=()):
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cur = conn.execute(sql, params)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def execute(sql, params=()):
    conn = sqlite3.connect(DB)
    cur = conn.execute(sql, params)
    conn.commit()
    conn.close()

def write_log(comp_id, name, action, change, before, after, box, row, col, note=""):
    execute("""INSERT INTO logs (component_id, component_name, action, qty_change,
               qty_before, qty_after, box_id, row_pos, col_pos, note, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,datetime('now','localtime'))""",
            (comp_id, name, action, change, before, after, box, row, col, note))

def cmd_list(box_id=None):
    if box_id:
        rows = query("""SELECT c.row_pos, c.col_pos, c.name, c.spec, c.qty, cat.name AS cat
                        FROM components c JOIN categories cat ON c.category_id=cat.id
                        WHERE c.box_id=? ORDER BY c.row_pos, c.col_pos""", (box_id,))
        print(f"盒子 {box_id}:")
        for r in rows:
            print(f"  R{r['row_pos']}C{r['col_pos']}: {r['name']} | {r['spec']} | qty={r['qty']} | {r['cat']}")
    else:
        for box in query("SELECT * FROM boxes ORDER BY id"):
            rows = query("""SELECT c.name, c.qty FROM components c WHERE c.box_id=? ORDER BY c.row_pos, c.col_pos""", (box['id'],))
            used = len(rows)
            total = box['rows'] * box['cols']
            print(f"\n盒子{box['id']} {box['name']} ({used}/{total}):")
            for r in rows:
                print(f"  {r['name']}: qty={r['qty']}")

def cmd_find(keyword):
    kw = f"%{keyword}%"
    rows = query("""SELECT c.name, c.spec, c.package, c.qty, cat.name AS cat, b.name AS box,
                           c.box_id, c.row_pos, c.col_pos
                    FROM components c
                    JOIN categories cat ON c.category_id=cat.id
                    JOIN boxes b ON c.box_id=b.id
                    WHERE c.name LIKE ? OR c.spec LIKE ? OR c.desc LIKE ?
                    ORDER BY c.box_id, c.row_pos, c.col_pos""", (kw, kw, kw))
    if rows:
        print(f"找到 {len(rows)} 条:")
        for r in rows:
            print(f"  [{r['box']} R{r['row_pos']}C{r['col_pos']}] {r['name']} | {r['spec']} | {r['package']} | qty={r['qty']} | {r['cat']}")
    else:
        print(f"未找到匹配 '{keyword}' 的元件")

def cmd_pos(box, row, col):
    r = query("""SELECT c.name, c.spec, c.package, c.qty, c.desc, cat.name AS cat
                 FROM components c JOIN categories cat ON c.category_id=cat.id
                 WHERE c.box_id=? AND c.row_pos=? AND c.col_pos=?""", (box, row, col))
    if r:
        r = r[0]
        print(f"盒子{box} R{row}C{col}:")
        print(f"  名称: {r['name']}")
        print(f"  规格: {r['spec']}")
        print(f"  封装: {r['package']}")
        print(f"  数量: {r['qty']}")
        print(f"  分类: {r['cat']}")
        if r['desc']:
            print(f"  备注: {r['desc']}")
    else:
        print(f"盒子{box} R{row}C{col}: (空)")

def cmd_stock(op, box, row, col, qty, note=""):
    if qty <= 0:
        print("错误: 数量必须大于0")
        return
    r = query("SELECT id, name, qty FROM components WHERE box_id=? AND row_pos=? AND col_pos=?", (box, row, col))
    if not r:
        print(f"错误: 盒子{box} R{row}C{col} 位置为空")
        return
    comp_id, name, old = r[0]['id'], r[0]['name'], r[0]['qty']
    base = old if old >= 0 else 0  # -1 表示未盘点，按 0 计算
    change = qty if op == 'in' else -qty
    new = base + change
    if new < 0:
        print(f"错误: 库存不足！当前: {old if old >= 0 else '未盘点'}，需要: {qty}")
        return
    execute("UPDATE components SET qty=?, updated_at=datetime('now','localtime') WHERE box_id=? AND row_pos=? AND col_pos=?", (new, box, row, col))
    write_log(comp_id, name, op, change, old, new, box, row, col, note)
    action = "入库" if op == 'in' else "出库"
    extra = f" ({note})" if note else ""
    print(f"{action}: {name} | {old} → {new} ({'+' if change>0 else ''}{change}){extra}")

def cmd_add(name, spec, package, qty, box, row, col, cat_name):
    cat = query("SELECT id FROM categories WHERE name=?", (cat_name,))
    if not cat:
        execute("INSERT INTO categories (name, unit) VALUES (?, '个')", (cat_name,))
        cat = query("SELECT id FROM categories WHERE name=?", (cat_name,))
    cat_id = cat[0]['id']

    exist = query("SELECT id FROM components WHERE box_id=? AND row_pos=? AND col_pos=?", (box, row, col))
    if exist:
        print(f"错误: 盒子{box} R{row}C{col} 已有元件")
        return

    execute("""INSERT INTO components (name, spec, package, qty, box_id, row_pos, col_pos, category_id, desc)
               VALUES (?,?,?,?,?,?,?,?,?)""", (name, spec, package, qty, box, row, col, cat_id, ''))
    comp = query("SELECT id FROM components WHERE box_id=? AND row_pos=? AND col_pos=?", (box, row, col))
    write_log(comp[0]['id'], name, 'add', qty, 0, qty, box, row, col, f"新增 {cat_name}")
    print(f"新增: {name} @ 盒子{box} R{row}C{col} qty={qty} [{cat_name}]")

def cmd_boxes():
    for b in query("SELECT * FROM boxes ORDER BY id"):
        used = query("SELECT COUNT(*) AS n FROM components WHERE box_id=?", (b['id'],))[0]['n']
        total = b['rows'] * b['cols']
        print(f"盒子{b['id']} {b['name']}: {used}/{total} ({total-used} 空)")
        if b.get('desc'):
            print(f"  {b['desc']}")

def cmd_cats():
    for c in query("SELECT * FROM categories ORDER BY id"):
        print(f"  ID={c['id']:2d} | {c['name']} ({c['unit']})")

def cmd_empty(box_id):
    box = query("SELECT * FROM boxes WHERE id=?", (box_id,))
    if not box:
        print(f"盒子 {box_id} 不存在")
        return
    b = box[0]
    occupied = set()
    for r in query("SELECT row_pos, col_pos FROM components WHERE box_id=?", (box_id,)):
        occupied.add((r['row_pos'], r['col_pos']))
    print(f"盒子{box_id} {b['name']} ({b['rows']}x{b['cols']}) 空位:")
    for row in range(1, b['rows'] + 1):
        empty_cols = [str(c) for c in range(1, b['cols'] + 1) if (row, c) not in occupied]
        if empty_cols:
            print(f"  R{row}: C{', C'.join(empty_cols)}")

def _find_one(keyword):
    """按名称模糊查找，唯一匹配时返回元件，多个匹配时提示选择，无匹配返回None"""
    kw = f"%{keyword}%"
    rows = query("""SELECT c.id, c.name, c.spec, c.qty, c.box_id, c.row_pos, c.col_pos, b.name AS box
                    FROM components c JOIN boxes b ON c.box_id=b.id
                    WHERE c.name LIKE ? ORDER BY c.box_id, c.row_pos, c.col_pos""", (kw,))
    if not rows:
        print(f"未找到匹配 '{keyword}' 的元件")
        return None
    if len(rows) == 1:
        return rows[0]
    print(f"找到 {len(rows)} 个匹配，请用更精确的关键词:")
    for i, r in enumerate(rows, 1):
        print(f"  {i}. {r['name']} | {r['spec']} | qty={r['qty']} | {r['box']} R{r['row_pos']}C{r['col_pos']}")
    return None

def cmd_use(keyword, qty, note=""):
    r = _find_one(keyword)
    if r:
        cmd_stock('out', r['box_id'], r['row_pos'], r['col_pos'], qty, note)

def cmd_restock(keyword, qty, note=""):
    r = _find_one(keyword)
    if r:
        cmd_stock('in', r['box_id'], r['row_pos'], r['col_pos'], qty, note)

def cmd_low():
    rows = query("""SELECT c.name, c.spec, c.qty, b.name AS box, c.row_pos, c.col_pos
                    FROM components c JOIN boxes b ON c.box_id=b.id
                    WHERE c.qty > 0 AND c.qty <= 3 ORDER BY c.qty""")
    if rows:
        print(f"低库存元件 ({len(rows)} 种 ≤3个):")
        for r in rows:
            print(f"  {r['name']} | {r['spec']} | qty={r['qty']} | {r['box']} R{r['row_pos']}C{r['col_pos']}")
    else:
        print("没有低库存元件")

def cmd_unchecked():
    rows = query("""SELECT c.name, c.spec, b.name AS box, c.row_pos, c.col_pos
                    FROM components c JOIN boxes b ON c.box_id=b.id
                    WHERE c.qty = -1 ORDER BY c.box_id, c.row_pos, c.col_pos""")
    if rows:
        print(f"未盘点元件 ({len(rows)} 种):")
        for r in rows:
            print(f"  {r['name']} | {r['spec']} | {r['box']} R{r['row_pos']}C{r['col_pos']}")
    else:
        print("所有元件已盘点")

def cmd_log(limit=20):
    rows = query("""SELECT * FROM logs ORDER BY id DESC LIMIT ?""", (limit,))
    if not rows:
        print("暂无操作日志")
        return
    print(f"最近 {len(rows)} 条操作记录:")
    for r in rows:
        action_map = {'in': '入库', 'out': '出库', 'add': '新增', 'move': '移动', 'del': '删除'}
        act = action_map.get(r['action'], r['action'])
        loc = f"盒{r['box_id']}R{r['row_pos']}C{r['col_pos']}" if r['box_id'] else ''
        note = f" | {r['note']}" if r.get('note') else ''
        print(f"  [{r['created_at']}] {act} {r['component_name']} "
              f"{'+' if r['qty_change']>0 else ''}{r['qty_change']} "
              f"({r['qty_before']}→{r['qty_after']}) {loc}{note}")


def cmd_backup(keep=20):
    """备份数据库到 backups/ 目录, 自动清理只保留最近 keep 份"""
    from datetime import datetime
    backup_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backups")
    os.makedirs(backup_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = os.path.join(backup_dir, f"inventory-{ts}.db")
    n = 1
    while os.path.exists(dst):   # 同秒备份时加后缀避免覆盖
        n += 1
        dst = os.path.join(backup_dir, f"inventory-{ts}-{n}.db")
    src = sqlite3.connect(DB)
    dst_conn = sqlite3.connect(dst)
    src.backup(dst_conn)   # SQLite 在线备份, 保证一致性快照
    dst_conn.close()
    src.close()
    print(f"备份完成: {dst}")
    files = sorted(f for f in os.listdir(backup_dir)
                   if f.startswith("inventory-") and f.endswith(".db"))
    for f in files[:-keep] if len(files) > keep else []:
        os.remove(os.path.join(backup_dir, f))
    print(f"backups/ 现有 {len(files)} 份, 保留最近 {min(len(files), keep)} 份")

def cmd_ai_config(key=None):
    """配置/查看 DeepSeek API key (存入 ai_config.json)"""
    import ai
    if key:
        ok, msg = ai.save_api_key(key)
        print(msg)
        return 0 if ok else 1
    if ai.is_configured():
        print(f"已配置 DeepSeek API key (model={ai.MODEL})")
        print(f"接口: {ai.API_URL}")
    else:
        print("未配置 DeepSeek API key")
        print("用法: python inv.py ai-config <你的key>")
    return 0

def cmd_ask(question=None):
    """AI 库存助手。真实终端下问答后保持对话(exit 退出); 管道输入回答完即退出"""
    import ai
    try:
        return ai.chat_cli(question)
    except Exception as e:
        print(f"错误: {e}")
        return 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)

    cmd = sys.argv[1]
    try:
        if cmd == "list":
            cmd_list(sys.argv[2] if len(sys.argv) > 2 else None)
        elif cmd == "find" and len(sys.argv) >= 3:
            cmd_find(sys.argv[2])
        elif cmd == "pos" and len(sys.argv) >= 5:
            cmd_pos(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
        elif cmd == "in" and len(sys.argv) >= 6:
            note = sys.argv[6] if len(sys.argv) > 6 else ""
            cmd_stock('in', int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), note)
        elif cmd == "out" and len(sys.argv) >= 6:
            note = sys.argv[6] if len(sys.argv) > 6 else ""
            cmd_stock('out', int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), note)
        elif cmd == "add" and len(sys.argv) >= 10:
            cmd_add(sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]),
                    int(sys.argv[6]), int(sys.argv[7]), int(sys.argv[8]), sys.argv[9])
        elif cmd == "boxes":
            cmd_boxes()
        elif cmd == "cats":
            cmd_cats()
        elif cmd == "empty" and len(sys.argv) >= 3:
            cmd_empty(int(sys.argv[2]))
        elif cmd == "log":
            limit = int(sys.argv[2]) if len(sys.argv) > 2 else 20
            cmd_log(limit)
        elif cmd == "use" and len(sys.argv) >= 4:
            note = sys.argv[4] if len(sys.argv) > 4 else ""
            cmd_use(sys.argv[2], int(sys.argv[3]), note)
        elif cmd == "restock" and len(sys.argv) >= 4:
            note = sys.argv[4] if len(sys.argv) > 4 else ""
            cmd_restock(sys.argv[2], int(sys.argv[3]), note)
        elif cmd == "low":
            cmd_low()
        elif cmd == "unchecked":
            cmd_unchecked()
        elif cmd == "backup":
            keep = int(sys.argv[2]) if len(sys.argv) > 2 else 20
            cmd_backup(keep)
        elif cmd == "ai-config":
            sys.exit(cmd_ai_config(sys.argv[2] if len(sys.argv) > 2 else None))
        elif cmd == "ask":
            question = sys.argv[2] if len(sys.argv) > 2 else None
            sys.exit(cmd_ask(question))
        else:
            print(f"未知命令或参数不足: {' '.join(sys.argv[1:])}")
            print(__doc__)
    except Exception as e:
        print(f"错误: {e}")
