# 布局对照：同一份 model.json，改前 / 改后

**这是示例对照，不是正式案例结果。** 两份 SVG 都由 `make_schematic.py` 从
`../wnt-canonical/model.json` 渲染，除渲染器版本外输入完全相同。

| 文件 | 说明 |
|---|---|
| `before-wnt.svg` | 渲染器 v3：`compartments` 缺省即退化为一行平铺，标题被顶层色带压住 |
| `after-wnt.svg` | 当前渲染器：四层区室带、标题占位、节点类型图例 |

## 改了什么

1. **区室层级**：v3 在 `model.compartments` 缺省时退化为一行平铺，整张图没有胞外/膜/胞质/
   核的层次；现在按实体 `type` 自动推断四带，只保留实际用到的带。
2. **类型名归一**：v3 用 `co_receptor` 匹配，而模型里写的是 `co-receptor`，跨膜共受体与
   转录因子推断全部落空、被推进 `cytoplasm`；现在连字符/下划线/空格归一后再匹配。
3. **标题不再被压**：v3 先画标题、后画区室底色，顶层色带把标题下半盖住；现在标题高度
   在布图前先占位。
4. **反馈边可见**：v3 的回边直连，横穿整排节点、被节点遮住，看图等于没有反馈环；现在在
   源节点所在带内预留轨道，从节点下方绕行再指回上游。（对照见下条命令，以 RTK 示例为准）
5. **图例**：v3 只解释箭头类型，节点颜色无说明；现在多一行 `node type` 色块图例，且类别
   颜色由 `symbols.json:type_colors` 固定（不同类别不撞色）。

## 怎么复核（无需改动画布就能跑）

```bash
# 改后：区室图层应出现四个带
python scripts/make_schematic.py examples/wnt-canonical/model.json -o /tmp/after-wnt.svg
grep -o 'data-compartment-id="[^"]*"' /tmp/after-wnt.svg | sort -u
# 改前基线里没有这一行输出
grep -c 'data-compartment-id' examples/layout-comparison/before-wnt.svg

# 反馈环：RTK 的回边 ERK -> SOS 应落在带内轨道，且不与中间节点重叠
python scripts/make_schematic.py examples/rtk-mapk/model.json -o /tmp/after-rtk.svg
grep -o 'data-from="ERK" data-to="SOS"[^>]*data-axis="[^"]*"' /tmp/after-rtk.svg
```
