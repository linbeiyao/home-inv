---
name: checkout
description: 记录元件出库/使用，自动扣减库存数量
---

# 出库 / 使用记录

用户使用了某个元件后，扣减对应库存数量。

## 使用场景

- "用了2片XX"
- "XX用掉了一个"
- "取了一个XX"

## 操作步骤

1. 先调用 find-component 逻辑查找该元件，确认库存充足
2. 如果只找到一个匹配，直接扣减；如果找到多个，让用户确认是哪个
3. 扣减数量后更新 `updated_at` 时间戳：

```sql
UPDATE components SET qty = qty - 用量, updated_at = datetime('now', 'localtime') WHERE id = 元件ID AND qty >= 用量
```

4. 确认扣减结果并告知用户更新前后的数量对比

## 注意事项

- 扣减前检查库存是否充足，不足时提醒用户
- 用量默认为 1，除非用户指定了具体数量
