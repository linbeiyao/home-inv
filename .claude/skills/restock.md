---
name: restock
description: 记录元件入库/补货，自动增加库存数量
---

# 入库 / 补货记录

用户补充了某个元件的库存后，增加对应数量。

## 使用场景

- "XX到了50片，入库"
- "补了10个XX"
- "买了新的XX"

## 操作步骤

1. 先调用 find-component 逻辑查找该元件
2. 如果只找到一个匹配，直接增加；如果找到多个，让用户确认是哪个
3. 增加数量后更新 `updated_at` 时间戳：

```sql
UPDATE components SET qty = qty + 数量, updated_at = datetime('now', 'localtime') WHERE id = 元件ID
```

4. 确认入库结果并告知用户更新前后的数量对比

## 注意事项

- 入库数量默认为 1，除非用户指定了具体数量
- 如果元件不存在，提示用户先用"新增元件"功能添加
