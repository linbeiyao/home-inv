---
name: find-by-position
description: 按盒子、行、列位置反查该位置存放的是什么元件
---

# 位置查询

查询某个盒子、第几行、第几列位置上存放的是什么元件。

## 使用场景

- "第二行第三列是什么"
- "元件盒1 第1行第5列放的什么"
- "这个位置空着吗"

## 操作步骤

1. 如果用户没指定盒子名称，查询所有盒子中该位置对应的元件
2. 指定了盒子则精确匹配 `boxes.name`

```sql
SELECT c.id, c.name, c.spec, c.package, c.qty, b.name as box_name,
       c.row_pos, c.col_pos, c.desc
FROM components c
LEFT JOIN boxes b ON c.box_id = b.id
WHERE c.row_pos = 行号 AND c.col_pos = 列号
-- 如果指定了盒子: AND b.name LIKE '%盒子名%'
```

3. 展示该位置的元件详情。如果为空，提示该位置为空位
4. 如果该位置在不同盒子中有多个元件，全部列出

## 注意事项

- 行和列是 1 索引的
- 一个位置最多放一个元件（唯一约束 `(box_id, row_pos, col_pos)`）
