---
name: find-component
description: 按名称、型号或描述查找电子元件的存放位置和库存信息
---

# 查元件位置

根据用户提供的关键词，查询电子元件的存放位置（哪个盒子、第几行第几列）、库存数量和规格信息。

## 使用场景

- "XX芯片放哪里了"
- "查一下XX的库存"
- "有没有XX型号的元件"

## 操作步骤

1. 将用户输入的关键词转为小写，同时用中文和英文分别搜索 `name`、`spec`、`desc` 字段
2. 连接 `boxes` 表获取盒子名称

```sql
SELECT c.id, c.name, c.spec, c.package, c.qty, b.name as box_name,
       c.row_pos, c.col_pos, c.desc
FROM components c
LEFT JOIN boxes b ON c.box_id = b.id
WHERE c.name LIKE '%关键词%' OR c.spec LIKE '%关键词%' OR c.desc LIKE '%关键词%'
```

3. 将结果格式化为表格展示：ID、名称、型号/规格、封装、库存、位置（盒子-行-列）、描述
4. 若无结果，尝试模糊匹配相近词，或用英文关键词再搜一次
