---
name: add-component
description: 新增电子元件到数据库，指定名称、型号、封装、位置等信息
---

# 新增元件

将一个新的电子元件录入库存数据库。

## 使用场景

- "新买了一包XX，帮我登记"
- "加一个新元件"
- "把这个元件录进去"

## 操作步骤

1. 从用户输入中提取以下信息：
   - **name**（必填）：元件名称
   - **spec**（必填）：型号/规格
   - **package**：封装类型
   - **qty**：初始库存数量（默认 1）
   - **box_id + row_pos + col_pos**：存放位置（必填）
   - **category_id**：分类（可选）
   - **desc**：描述/备注

2. 如果用户未指定盒子名称，先查询所有盒子让用户选择：

```sql
SELECT id, name, rows, cols FROM boxes
```

3. 检查目标位置是否已被占用：

```sql
SELECT COUNT(*) FROM components WHERE box_id = ? AND row_pos = ? AND col_pos = ?
```

4. 插入新元件：

```sql
INSERT INTO components (name, spec, package, qty, box_id, row_pos, col_pos, category_id, desc)
VALUES ('名称', '型号', '封装', 数量, 盒子ID, 行, 列, 分类ID, '描述')
```

5. 确认录入结果

## 注意事项

- name 和 spec 不能为空
- 目标位置不能和其他元件冲突
- 尽量让用户提供完整的型号信息，方便后续搜索
