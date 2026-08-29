#!/usr/bin/env python3
"""电子元件库 AI 助手 (DeepSeek API)

零依赖: 仅用 Python 标准库调用 DeepSeek Chat Completions API (OpenAI 兼容)。

配置 (优先级: 环境变量 > 配置文件 ai_config.json):
  DEEPSEEK_API_KEY    API key (或运行 `python inv.py ai-config <key>` 写入配置文件)
  DEEPSEEK_API_URL    接口地址 (默认 https://api.deepseek.com/chat/completions, 可改用于测试/代理)
  DEEPSEEK_MODEL      模型名 (默认 deepseek-chat)

安全约定:
  - 只读工具 (查询/搜索/统计) 直接执行
  - 写工具 (入库/出库/新增) 必须经用户确认:
      Web 端: chat_web() 返回 need_confirm, 由前端弹确认卡片, 确认后带 confirm 重发
      CLI 端: chat_cli() 内部用 input() 询问 y/N
"""

import json, os, io, sys, contextlib, urllib.request, urllib.error
from pathlib import Path

API_URL = os.environ.get("DEEPSEEK_API_URL", "https://api.deepseek.com/chat/completions")
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
CONFIG_FILE = Path(__file__).parent / "ai_config.json"

# ---------------- 配置 ----------------

def get_api_key():
    key = os.environ.get("DEEPSEEK_API_KEY")
    if key:
        return key.strip()
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text("utf-8")).get("api_key", "").strip() or None
        except Exception:
            return None
    return None

def save_api_key(key):
    key = (key or "").strip()
    if not key:
        return False, "API key 不能为空"
    CONFIG_FILE.write_text(json.dumps({"api_key": key}, ensure_ascii=False, indent=2), "utf-8")
    return True, f"已保存到 {CONFIG_FILE}"

def is_configured():
    return bool(get_api_key())

# ---------------- DeepSeek 调用 ----------------

def _clean_surrogates(obj):
    """把孤立代理字符(非法Unicode)替换为 '?', 防止 JSON 序列化/API 报错。
    真实控制台输入不受影响; 管道/重定向等编码错乱场景需要兜底。"""
    if isinstance(obj, str):
        return obj.encode("utf-8", errors="replace").decode("utf-8")
    if isinstance(obj, list):
        return [_clean_surrogates(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _clean_surrogates(v) for k, v in obj.items()}
    return obj

def call_deepseek(messages, tools=None, api_key=None):
    key = api_key or get_api_key()
    if not key:
        raise RuntimeError("未配置 DeepSeek API key: 运行 `python inv.py ai-config <key>` 或设置环境变量 DEEPSEEK_API_KEY")
    body = _clean_surrogates({"model": MODEL, "messages": messages, "temperature": 0.3, "stream": False})
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"DeepSeek API 错误 {e.code}: {detail[:300]}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"网络错误: {e.reason}")
    try:
        return data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"API 返回异常: {json.dumps(data, ensure_ascii=False)[:300]}")

def stream_deepseek(messages, tools=None, api_key=None):
    """流式调用 DeepSeek (SSE)。生成器, yield 事件:
      {"type": "text", "content": str}        文本增量 (实时打印/渲染)
      {"type": "done", "message": {...}}       完整 assistant message (含 tool_calls)
    工具调用的 id/name/arguments 是分片传输的, 在此累加拼接。"""
    key = api_key or get_api_key()
    if not key:
        raise RuntimeError("未配置 DeepSeek API key: 运行 `python inv.py ai-config <key>` 或设置环境变量 DEEPSEEK_API_KEY")
    body = _clean_surrogates({"model": MODEL, "messages": messages, "temperature": 0.3, "stream": True})
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    try:
        resp = urllib.request.urlopen(req, timeout=120)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"DeepSeek API 错误 {e.code}: {detail[:300]}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"网络错误: {e.reason}")

    content_parts = []
    tool_calls = {}  # index -> {id, type, function:{name, arguments}}

    try:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                chunk = json.loads(payload)
                delta = chunk["choices"][0]["delta"]
            except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                continue
            if delta.get("content"):
                content_parts.append(delta["content"])
                yield {"type": "text", "content": delta["content"]}
            for tc in delta.get("tool_calls") or []:
                idx = tc.get("index", 0)
                slot = tool_calls.setdefault(idx, {"id": None, "type": "function",
                                                   "function": {"name": "", "arguments": ""}})
                if tc.get("id"):
                    slot["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    slot["function"]["name"] += fn["name"]
                if fn.get("arguments"):
                    slot["function"]["arguments"] += fn["arguments"]
    finally:
        resp.close()

    message = {"role": "assistant", "content": "".join(content_parts)}
    if tool_calls:
        message["tool_calls"] = [tool_calls[i] for i in sorted(tool_calls)]
    yield {"type": "done", "message": message}

# ---------------- 工具定义 ----------------

SYSTEM_PROMPT = """你是「电子元件库」的库存管理助手，帮助用户管理本地电子元件库存。

库存规则：
- 元件存放在 收纳盒(盒子) 的网格格子里，位置用 盒-行-列 表示，每个格子最多一种元件
- qty = -1 表示"未盘点"，qty = 0 表示"用完"
- 元件有 名称、规格(spec)、封装(package)、数量(qty)、分类(category) 等字段

工具使用规则：
1. 用户问"有没有/在哪里/库存多少/帮我找"→ 用 find_components 搜索（名称/规格/用途都行）
2. 用户问"哪些快用完了"→ list_low_stock；"没盘点的"→ list_unchecked
3. 入库/出库/新增 是写操作，会弹确认框给用户确认后再真正执行；先执行，确认框由系统弹出
4. 执行写操作后，用中文简洁汇报结果（元件、数量、位置、操作前后数量）
5. 找不到元件时，把找到的相近结果列出来，请用户确认是哪一种
6. 新增元件前先用 empty_slots 找空位，或询问用户放哪个位置
7. 一律用简体中文回答，简洁、口语化，不用客套话"""

TOOLS = [
    {"type": "function", "function": {
        "name": "find_components",
        "description": "按关键词搜索元件(匹配名称/规格/用途说明)，返回元件位置、库存、规格。用户问有没有/在哪里/多少时用这个",
        "parameters": {"type": "object", "properties": {"keyword": {"type": "string", "description": "搜索关键词，如 1N4007、电阻、稳压"}}, "required": ["keyword"]}}},
    {"type": "function", "function": {
        "name": "list_low_stock",
        "description": "列出低库存元件(数量≤3)，用于回答哪些快用完了",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "list_unchecked",
        "description": "列出所有未盘点元件(qty=-1)",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "list_boxes",
        "description": "列出所有收纳盒及其占用情况",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "list_categories",
        "description": "列出所有元件分类",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "get_recent_logs",
        "description": "查看最近的操作日志(入库/出库/新增/移动/删除)",
        "parameters": {"type": "object", "properties": {"limit": {"type": "integer", "description": "条数，默认10"}}}}},
    {"type": "function", "function": {
        "name": "empty_slots",
        "description": "查看某个盒子有哪些空格子，新增元件前使用",
        "parameters": {"type": "object", "properties": {"box_id": {"type": "integer", "description": "盒子ID"}}, "required": ["box_id"]}}},
    {"type": "function", "function": {
        "name": "stock_in",
        "description": "按名称自动定位入库(+数量)。写操作，会请求用户确认。找不到唯一匹配时返回候选列表",
        "parameters": {"type": "object", "properties": {
            "keyword": {"type": "string", "description": "元件名称关键词"},
            "qty": {"type": "integer", "description": "入库数量"},
            "note": {"type": "string", "description": "备注(可选)"}},
            "required": ["keyword", "qty"]}}},
    {"type": "function", "function": {
        "name": "stock_out",
        "description": "按名称自动定位出库(-数量)。写操作，会请求用户确认。库存不足会被拒绝",
        "parameters": {"type": "object", "properties": {
            "keyword": {"type": "string", "description": "元件名称关键词"},
            "qty": {"type": "integer", "description": "出库数量"},
            "note": {"type": "string", "description": "用途备注(可选)"}},
            "required": ["keyword", "qty"]}}},
    {"type": "function", "function": {
        "name": "add_component",
        "description": "新增一个元件到指定格子。写操作，会请求用户确认。格子必须为空，分类不存在会自动创建",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "元件名称"},
            "spec": {"type": "string", "description": "规格/型号(可选)"},
            "package": {"type": "string", "description": "封装(可选)"},
            "qty": {"type": "integer", "description": "数量"},
            "box_id": {"type": "integer", "description": "盒子ID"},
            "row_pos": {"type": "integer", "description": "行号(1开始)"},
            "col_pos": {"type": "integer", "description": "列号(1开始)"},
            "category": {"type": "string", "description": "分类名，如 电阻/电容/IC/芯片/二极管 等"},
            "desc": {"type": "string", "description": "用途说明(可选)"}},
            "required": ["name", "qty", "box_id", "row_pos", "col_pos", "category"]}}},
]

WRITE_TOOLS = {"stock_in", "stock_out", "add_component"}

# ---------------- 工具执行 ----------------

def run_cmd(fn, *args):
    """调用 inv.py 的 cmd_* 函数并捕获其 print 输出作为工具结果"""
    import inv
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            fn(*args)
    except Exception as e:
        return f"工具执行失败: {e}"
    return buf.getvalue().strip() or "(无输出)"

def execute_tool(name, args):
    import inv
    a = args or {}
    impl = {
        "find_components": lambda: run_cmd(inv.cmd_find, str(a["keyword"])),
        "list_low_stock": lambda: run_cmd(inv.cmd_low),
        "list_unchecked": lambda: run_cmd(inv.cmd_unchecked),
        "list_boxes": lambda: run_cmd(inv.cmd_boxes),
        "list_categories": lambda: run_cmd(inv.cmd_cats),
        "get_recent_logs": lambda: run_cmd(inv.cmd_log, int(a.get("limit", 10))),
        "empty_slots": lambda: run_cmd(inv.cmd_empty, int(a["box_id"])),
        "stock_in": lambda: run_cmd(inv.cmd_restock, str(a["keyword"]), int(a["qty"]), str(a.get("note", ""))),
        "stock_out": lambda: run_cmd(inv.cmd_use, str(a["keyword"]), int(a["qty"]), str(a.get("note", ""))),
        "add_component": lambda: run_cmd(inv.cmd_add,
                                         str(a["name"]), str(a.get("spec", "")), str(a.get("package", "")),
                                         int(a["qty"]), int(a["box_id"]), int(a["row_pos"]), int(a["col_pos"]),
                                         str(a["category"])),
    }
    if name not in impl:
        return f"未知工具: {name}"
    return impl[name]()

def format_operation(name, args):
    """把写操作格式化成给人看的一句话 (纯文本, 兼容 GBK 控制台)"""
    a = args or {}
    if name == "stock_in":
        return f"[入库] {a.get('qty')} 个「{a.get('keyword')}」" + (f"（备注：{a.get('note')}）" if a.get("note") else "")
    if name == "stock_out":
        return f"[出库] {a.get('qty')} 个「{a.get('keyword')}」" + (f"（用途：{a.get('note')}）" if a.get("note") else "")
    if name == "add_component":
        return (f"[新增] 元件「{a.get('name')}」×{a.get('qty')} "
                f"到 盒{a.get('box_id')}-行{a.get('row_pos')}-列{a.get('col_pos')}，分类：{a.get('category')}")
    return f"{name}: {json.dumps(a, ensure_ascii=False)}"

# ---------------- Web 端对话循环 ----------------

def chat_web_stream(client_messages, confirm=None):
    """Web 流式对话。生成器, yield 事件:
      {"type": "text", "content": str}                      文本增量 (前端打字机渲染)
      {"type": "done", "reply": str, "messages": [...]}     正常结束
      {"type": "need_confirm", "name", "args", "tool_call_id", "display",
       "partial_reply", "messages"}                         写操作需用户确认
    异常会直接抛出, 由调用方转成 error 事件。"""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + list(client_messages)

    if confirm:
        # 用户确认/取消了写操作: 把历史中未确认的写 tool_call 剔除(保留已执行的只读调用), 再注入结果
        for m in messages:
            if m.get("role") == "assistant" and m.get("tool_calls"):
                m["tool_calls"] = [tc for tc in m["tool_calls"]
                                   if tc["function"]["name"] not in WRITE_TOOLS
                                   or tc.get("id") == confirm.get("tool_call_id")]
        if confirm.get("cancelled"):
            result = "用户取消了该操作"
        else:
            try:
                result = execute_tool(confirm["name"], confirm["args"])
            except Exception as e:
                result = f"执行失败: {e}"
        messages.append({"role": "tool", "tool_call_id": confirm.get("tool_call_id", "c0"), "content": result})

    while True:
        text_parts = []
        msg = None
        for ev in stream_deepseek(messages, tools=TOOLS):
            if ev["type"] == "text":
                text_parts.append(ev["content"])
                yield ev
            else:
                msg = ev["message"]
        if msg is None:
            raise RuntimeError("流式调用未返回完整消息")

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            reply = "".join(text_parts) or msg.get("content") or "(无回复)"
            yield {"type": "done", "reply": reply, "messages": messages[1:]}
            return

        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls})

        # 区分读写: 只读立即执行; 写操作需确认
        read_calls = [tc for tc in tool_calls if tc["function"]["name"] not in WRITE_TOOLS]
        write_calls = [tc for tc in tool_calls if tc["function"]["name"] in WRITE_TOOLS]

        for tc in read_calls:
            try:
                args = json.loads(tc["function"]["arguments"] or "{}")
                result = execute_tool(tc["function"]["name"], args)
            except Exception as e:
                result = f"工具执行失败: {e}"
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result})

        if write_calls:
            tc = write_calls[0]
            try:
                args = json.loads(tc["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            yield {
                "type": "need_confirm",
                "name": tc["function"]["name"],
                "args": args,
                "tool_call_id": tc["id"],
                "display": format_operation(tc["function"]["name"], args),
                "partial_reply": "".join(text_parts),
                "messages": messages[1:],
            }
            return

def chat_web(client_messages, confirm=None):
    """非流式包装(兼容): 收集流式事件返回结果。
    返回: {"reply": str, "messages": [...]} 或 {"need_confirm": {...}, "partial_reply": str, "messages": [...]}"""
    reply = ""
    messages = None
    nc = None
    for ev in chat_web_stream(client_messages, confirm):
        if ev["type"] == "text":
            reply += ev["content"]
        elif ev["type"] == "done":
            reply = ev["reply"] or reply
            messages = ev["messages"]
        elif ev["type"] == "need_confirm":
            nc = ev
            messages = ev["messages"]
    if nc:
        return {"need_confirm": {
                    "name": nc["name"], "args": nc["args"],
                    "tool_call_id": nc["tool_call_id"], "display": nc["display"]},
                "partial_reply": nc["partial_reply"], "messages": messages}
    return {"reply": reply, "messages": messages}

# ---------------- CLI 对话 ----------------

def _read_line(prompt):
    """读取一行输入; EOF/Ctrl+C 返回 None"""
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return None

def _is_exit(s):
    return s.lower() in ("exit", "quit", "退出", "再见")

def chat_cli(question=None):
    """CLI 入口。
    - 真实终端(交互式): 答完保持对话, 输入 exit/退出 结束
    - 管道/重定向(脚本): 回答完即退出, 不会挂住等待输入
    - 写操作(入库/出库/新增)弹 y/N 确认; 无输入时不会主动调用 AI"""
    api_key = get_api_key()
    if not api_key:
        print("未配置 DeepSeek API key。请运行: python inv.py ai-config <你的key>")
        print("或设置环境变量 DEEPSEEK_API_KEY")
        return 2

    # 控制台输出容错: 模型回复可能含 emoji 等, GBK 终端直接 print 会崩
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass

    # 是否持续对话: 真实终端(有 stdin TTY)或没给问题时保持多轮
    interactive = (question is None) or sys.stdin.isatty()

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    if question:
        messages.append({"role": "user", "content": question})
    else:
        # 交互模式: 先等用户输入, 不主动调用 AI
        print("AI 库存助手已启动。输入问题开始（例如：有哪些元件快用完了？），输入 exit 退出。")
        user = _read_line("你: ")
        if user is None:
            print("\n再见！")
            return 0
        if not user or _is_exit(user):
            print("再见！")
            return 0
        messages.append({"role": "user", "content": user})

    while True:
        # 流式获取回复: 文本增量实时打印(打字机), 工具调用参数后台累加
        msg = None
        printed = 0
        for ev in stream_deepseek(messages, tools=TOOLS):
            if ev["type"] == "text":
                sys.stdout.write(ev["content"])
                sys.stdout.flush()
                printed += len(ev["content"])
            else:
                msg = ev["message"]
        if msg is None:
            print("(无回复)")
            return 0
        if printed:
            sys.stdout.write("\n")
            sys.stdout.flush()

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            content = "".join(msg.get("content") or "").strip()
            if not printed and content:      # 极端情况: 没有增量但 message 有内容
                print(content)
            if not interactive:
                return 0
            user = _read_line("\n你: ")
            if user is None:
                print()
                return 0
            if not user:
                continue
            if _is_exit(user):
                print("再见！")
                return 0
            messages.append({"role": "user", "content": user})
            continue

        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls})
        for tc in tool_calls:
            name = tc["function"]["name"]
            try:
                args = json.loads(tc["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            if name in WRITE_TOOLS:
                display = format_operation(name, args)
                ans = _read_line(f"\n🤖 想执行: {display}\n确认? [y/N]: ")
                if ans is None:
                    print()
                    return 0
                if ans.lower() not in ("y", "yes", "确认", "确定"):
                    messages.append({"role": "tool", "tool_call_id": tc["id"], "content": "用户取消了该操作"})
                    continue
            try:
                result = execute_tool(name, args)
            except Exception as e:
                result = f"执行失败: {e}"
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result})

if __name__ == "__main__":
    sys.exit(chat_cli(sys.argv[1] if len(sys.argv) > 1 else None))
