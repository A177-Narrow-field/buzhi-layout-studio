# 布置工坊 · AI 使用说明

目标：**让 AI 精准、可逆地改界面参考稿**——不是让 AI 凭空画，而是把“画布规格 + 每个模块的绝对坐标/文字/样式/交互意图/备注”交给它，改完再导入回布置工坊校验看效果。

> 本程序本身**不调用任何在线 AI、不联网、不上传工程**。只有你主动复制/导出的 Markdown/JSON 会被你交给哪个 AI，由你决定。

> **v1.3.1 · 交接说明预览与AI实际输入**：编辑器里的「AI 交接说明」为打开更快，首屏只显示轻量 Markdown 摘要；「布局 JSON（预览）」页会折叠超长字符串（特别是自己的背景图/透明图 dataURL）为占位说明，这只是屏幕阅读预览。**不要从预览页手动框选、保存去当完整数据**；请用「复制 AI 说明（含 JSON）」「只复制 JSON」或「导出 .md」——它们仍输出未删改的完整内容。把复制/导出的内容交给 AI；摘要本身不含完整节点JSON。多张自己的图片会让交接文件变大，这是内嵌原图的必要数据。

> **v1.4.0 · 精简界面、空白库控件与格阵**：软件的「精简/完整」只影响右侧显示什么，不改JSON字段/默认值，也不改交接说明。左侧库控件默认插入为空文字只是界面清理示例文案；**手写/修改JSON时不要假设缺字段会得到空文字**，`props.label/title/text` 等仍按格式文档默认值补全——要空白就明确写 `""`，要有内容就写目标文字。物品格阵是一个 `slot` 节点上的可选 `props.slotGrid:{rows,cols,gap,fixedSize,cellWidth,cellHeight}`：它重复同一格样式/图标/角标，不是把内容复制成27个可分别改的节点，也不会自动为每个格子换图标或数字。要让AI改格阵：改一个slot的slotGrid即可统一缩/放；若每格需要不同物品/数量，请在软件里拆成独立格子后导出（每个新slot无slotGrid）。固定大小建议让 `frame.width/height` 等于 `cols*cellWidth+(cols-1)*gap` 与 `rows*cellHeight+(rows-1)*gap`，具体范围/上限见格式文档。AI交接里若出现“拆成独立格子”是给编辑器的操作建议，不是已执行的修改。

> **v1.4.1 · 二态属性开关、默认2×2格阵与无数字空白进度条**：右侧「属性显示」是一个拨动开关——关=精简（默认）、开=完整；它只影响视图，不改JSON字段/值，也不改AI交接内容。左栏「插入时带示例文字」默认关时，插入的 `progress` 除了 `label:""`、`suffix:""`，还显式带 `showLabel:false` 和 `showValue:false`，因此图上看不到标签、右上数字或百分号，但 `value`（基础进度条仍为64，组合状态条为86/64/42）和样式保留，填充比例照旧。**手写/修改JSON时不要假设缺省就隐藏**：格式文档的缺省仍是 `showLabel:true/showValue:true/suffix:"%"`，需要无文字进度条要明确写 `"label":"","suffix":"","showLabel":false,"showValue":false`。点界面「拉伸成2×2物品格阵列」或让 `slotGrid` 缺行/列回退时现在是 `rows:2, cols:2`（共4格；44×44、gap4时 `frame` 应为92×92）；旧稿显式写的3×9、4×9等行列原样保留。`slotGrid` 在AI交接中会写明实际行列/总格/单格尺寸。
>
> **v1.4.0 · 精简界面、空白库控件与格阵**：软件的「精简/完整」只影响右侧显示什么，不改JSON字段/默认值，也不改交接说明。

```
在布置工坊里搭好/选示例 → 填 meta用途 + 给关键模块写 note/action/tooltip
        ↓
导出 → 给 AI 的交接说明…（含 Markdown + 完整 JSON）或“复制 AI 交接说明（含 JSON）”
        ↓
把整份说明或 JSON 贴给 AI，使用下面任一提示词
        ↓
AI 返回改好的完整 JSON（最好只贴 ```json 代码块）
        ↓
另存为 xxx.cui.json → 回到顶部「工程」→「导入 JSON…」→ 选择文件
        ↓
布置工坊用 normalise_document 校验/补全 → 查看 → 手动保存到工程库（或继续调）
```

也可以在「导出 → 导出布局 JSON」只导出 `.cui.json` 给 AI；或者用「给 AI 交接说明」窗口的「导出 .md」保存文档。导入不会覆盖原文件，会作为当前新文档（状态为有改动）出现，记得再保存成工程。**导入前请先把当前未保存的工作存好**：如当前有未入库修改，程序会先询问。

### 哪些信息值得先写

- `meta.useCase`：这个界面给谁用、什么场景、输出比例/像素目标是参考还是实际。
- `meta.description`：整体风格、布局特征。
- 每个关键节点的 `name`：用可读的区域+作用命名。
- `note`：这个模块是什么、当前状态、正常/悬停/选中怎么变、不要动什么。
- 按钮/文本的 `action`、`tooltip`：将来真实程序中的操作意图。它只是标注，编辑器不会执行。
- 物品格的 `assetId/count`、进度条的 `value/label/suffix`：直接表达数据状态。

---

## 2. 提示词模板（可直接复制）

### 2.1 精确改颜色 / 文案 / 大小（推荐先小改）

```text
你是资深 UI 设计师，也熟悉“布置工坊”的 cuihom.ui-layout v1 布局 JSON。
下面是我导出的交接说明，请【只改】以下三点：
1）把主按钮「开始远征」的填充改成深蓝→青蓝渐变，文字改白色，保留它的位置/尺寸/圆角/阴影；
2）把副标题文案改成「每一次启航，都是新的潮汐。」；
3）把右下角“今日航线”卡片的标题保持暖白，但把进度条填充改成冷色青蓝。
其余内容、id、顺序、所有其他节点原样保留，不要删除任何节点，不要改 format/version。
只返回一个 ```json 代码块，里面是完整、UTF-8 可读、可被 json.loads 解析的布局文件；不要省略节点，不要写解释。
```

> 为什么要求“完整 JSON”：导入接口吃完整文档；只返回 patch 片段容易丢节点或把 `…` 当数据。JSON 很长时，可以分区域/分节点改，或先让 AI 只处理一个副本。

### 2.2 新增一个模块（如多一个菜单按钮）

```text
请基于这个 cuihom.ui-layout v1 JSON，在主菜单左侧“开始远征 / 继续旅程 / 设置”按钮列中新增一个同风格“制作人员”按钮：
- 插在“设置”之后（y 在设置按钮下方约 10px）、宽高和“设置”一致；
- 样式与“设置”相同（可用它的 style/props 复制），文案“制作人员”，action 为 "open_credits"；
- 生成唯一 id（n_ 前缀）；不要改变已有节点的 id、顺序或坐标；
- 不要超出 960×540 画布；输出完整 JSON（```json 代码块），并额外用一小段话列出你改了什么。
```

### 2.3 只改结构、不要嵌入图片干扰上下文

```text
这是一份 UI 参考布局 JSON。请先把任何 props.src 和 screen.background.image 视为不可见占位，不要编造/改写 base64 图片。
然后按下面的目标重新排布物品格区：……。
保持屏幕 640×360、保持屏幕约束/锚点逻辑一致（背包所有节点 center/middle）。输出完整 JSON，并给出你移动/新建节点的简短清单。
```

### 2.4 让 AI 当审查者 / 给建议，而不是直接改

```text
请作为 UI 审查者，基于这份交接说明从层级、对比度、间距对齐、11px 以下小字的可读性、按钮主次、HUD 安全边距、Minecraft GUI 参考尺寸角度列出最多 8 条可执行改进。
每条要指出节点 name/id 与建议的新值，不要改 JSON。之后我挑几条再让你改。
```

### 2.5 让 AI 生成“实际程序代码”时（可选）

交接说明的节点里有 `action/tooltip/note`，但没有绑定任何代码。可以另起任务让 AI 把 JSON 转成你的目标框架界面（例如 Java 的绘制代码、其他 GUI 库），并要求它：
- 画出画布背景、文字（字体/颜色/字号/对齐/换行）、圆角/切角/渐变/边框/阴影、像素槽位；
- 为 `action` 映射真实事件；
- 说明无法一对一还原的样式（例如柔和阴影、任意渐变角度需要目标框架怎样降级）。
**布置工坊不会把布局自动注入游戏。**

---

## 3. 给 AI 的硬规则（可一起贴）

1. 文件顶层 `format:"cuihom.ui-layout"`、`version:1` 不变；根字段为 `meta` / `screen` / `nodes`。
2. 节点只有 7 种合法 `type`：`panel`、`button`、`label`、`slot`、`image`、`progress`、`shape`。不要新建其他 type（会被导入拒绝）。
3. **绝对坐标**：`frame = {x,y,width,height}`，原点在屏幕左上，单位是设计 px；`width/height` 建议 8–20000 内，且别超出屏幕太多，除非故意出屏做动效参考。没有父子继承、没有自动布局、没有旋转。`nodes` 数组**越后越靠上**。
4. `id` 必须匹配 `^[A-Za-z0-9_\-]{1,64}$` 且整份唯一。改已有节点时**原样保留 id**；新增用 `n_xxxxxxxx`。缺失/重复模型会自动换 id，但那样你之后就无法按原 id 找到它。
5. `constraints.h ∈ {left,center,right,stretch}`，`constraints.v ∈ {top,middle,bottom,stretch}`。给分组的所有子节点用同一锚点，否则换比例时它们会散开。
6. 颜色只写 `#RRGGBB` 或 `#RRGGBBAA`（透明度最后）；`style.fill2` 可 `""` 表示用 `fill` 纯色而不是渐变。不要写 `rgb()/rgba()/标准颜色名`。
7. 不知道/不想改的 style/props 可以**省略**（导入时补该类型默认值）——但补默认值可能改变外观，因此“只改颜色”时应保留原样式对象。
8. 字体族只用 `sans` / `serif` / `mono`。字号不要低于 6；正文建议 ≥11，8–10px 仅用于不关键的 HUD/角注。
9. `slot.assetId` 只用这 12 个内置 id：`sword pickaxe apple potion torch gem book key bread chest ingot armor`。其他图标用 `glyph` 单字符或 `image` 节点。
10. `image.src` / `background.image` 是 dataURL；不明确要求不要修改，不要编造 base64，不要外链 http。空 `src` 是允许的占位。`count:null` 表示不显示数量。
11. `action/tooltip` 只是设计意图字符串，不是可执行代码；不要往 JSON 里塞脚本。
12. 最好返回**完整 JSON** 而不是删减版；如果必须给 patch，请明确说明并等我确认后再应用。
13. 不要改变 `format/version`；不要在 JSON 中使用注释、尾逗号、NaN、Infinity，字符串里的双引号/换行正确转义。
14. 不确定目标框架风格时，优先保留编辑器的视觉参数、把改动限制在少数节点，并说明取舍。
15. 看见 `slot.props.slotGrid`：它是可选的同尺寸重复格阵（v1.4.1界面默认启用/缺行列回退为2行×2列共4格，行列≤40、总格≤600、gap 0–24、单格8–400；旧稿显式行列原样保留）；没这个键就是普通单格。不要给未知/非slot节点加它；不需要改时原样保留。不要把它理解成独立格列表，也不能靠重复渲染的 `count` 给不同格子不同数量——每格角标相同。需要逐格独立图标时先拆格，或让AI以拆格后的JSON为准。固定外框公式、非固定均分与安全上限见 [布局文件格式.md](布局文件格式.md)。

---

## 4. 常见改动的定位方法

| 想改什么 | 在哪里 |
|---|---|
| 全屏背景色/渐变/图片 | `screen.background.from,to,angle,type,image,imageOpacity` |
| 改变画布大小而不手工挪所有模块 | 让编辑器界面里改比例（会走第 5 节重排）；若让 AI 直接改 `screen.width/height`，它必须自己重算所有 `frame`，**不推荐**。 |
| 某个按钮颜色/边角/边框 | 该 `button` 节点的 `style.fill/fill2/border/borderWidth/corner/radius`（corner=square/round/cut），文字色 `props.textColor`；按键帽看 `props.hotkey`，动作名 `props.action` |
| 面板标题/颜色 | `panel.props.title/subtitle/titleColor/subtitleColor/titleSize/...`；背景用 `style.fill/fill2/...` |
| 普通文字内容/字号/居中 | `label.props.text/fontSize/color/align/valign/lineHeight` |
| 物品格图标/数量/金边 | `slot.props.assetId/count`，`style.border/borderWidth/fill` |
| 原版 MC 浅灰凸起 / 物品格凹入 | `style.bevel:true` + `style.bevelStyle:"raised"`（面板/按钮）或 `"recessed"`（18×18槽位）；配 `radius:0,fill:"#c6c6c6"` / `#8b8b8b`、面板/按钮 `border:"#000000",borderWidth:1`、凹槽透明边框。改回柔和高光用 `"soft"`。旧节点缺省等同 soft。 |
| 进度条值/填充色 | `progress.props.value/label/suffix/showLabel/showValue`，`style.fill/fill2/track` |
| 圆/光斑/椭圆 | `shape.props.shape:"ellipse"` + `style.fill/fill2/opacity/border` + `frame` |
| 图层前后顺序 | 调整 `nodes` 数组顺序（后=前）；锁定装饰背景用 `locked:true` |
| 只给某模块加说明 | `note`；不会显示在画面 |

**示例**：新增一个同风格按钮（片段，放入 `nodes` 数组并确保 id 唯一）：

```json
{
  "id": "n_credits01", "type": "button", "name": "次按钮 · 制作人员",
  "frame": {"x": 74, "y": 498, "width": 238, "height": 40},
  "constraints": {"h": "left", "v": "bottom"},
  "visible": true, "locked": false, "lockAspect": false, "note": "打开制作人员名单",
  "style": {"fill": "#102b34", "fill2": "#0c212a", "gradientAngle": 180, "border": "#2b5660", "borderWidth": 1, "radius": 11, "corner": "round", "bevel": false, "bevelStyle": "soft", "shadow": false, "opacity": 100},
  "props": {"label": "制作人员", "icon": "›", "action": "open_credits", "tooltip": "查看制作人员", "align": "center", "textColor": "#d6ebe6", "fontSize": 14, "fontFamily": "sans", "fontWeight": 600, "letterSpacing": 0.8}
}
```

不够确定的字段可以省略，让 `normalise_document` 补；但颜色/位置/宽高明确写出更好。

---

## 5. 导入后会发生什么 / 如何检查 AI 的活

1. App「工程 → 导入 JSON…」读取文件 → `json.loads` → `M.normalise_document`。
2. 若顶层不合法：弹「导入失败」原因（比如 `format` 错、`version` 太新、`type` 不认识、节点超过 1000），**当前文档不变**。
3. 若成功：补默认/夹范围/修复 id 后加载为当前文档；状态显示“有改动 · 即将自动保存”（只在程序旁边写草稿，不会覆盖你的工程库原文件）。**原工程只有在显式保存时才会被覆盖并写备份**。
4. 检查建议：
   - 看图层列表数量和名称是否与预期一致；
   - 逐项点选改动节点看右侧数值/颜色；
   - 检查是否误删/多复制节点；
   - 用预览（Esc 退出）看视觉；
   - 切换屏幕比例测试约束（建议先存副本）；
   - 对不满意的一步按 `Ctrl+Z` 可整体撤销本次导入（导入作为一步历史）；保存后原工程上一版在备份里。
5. 不要直接把 AI 输出命名成 `用户数据/工程/xxx.json` 期待热更新：程序不会监听工程目录；请走导入或重启后从工程库打开。

> **自动修复不保证视觉不跑**：例如 AI 把 `fill` 写成 `red`，模型会悄悄换成该类型默认色，导入仍“成功”；把 `width` 写成 `1` 会被夹到 `8`。所以要求 AI 遵守格式、导回后目检是必要的。

---

## 6. 上下文 / 体积提示

- 完整 JSON 会包含每个节点所有 style/props 默认字段（即使用户没改），比最简手写版长；这是为了编辑器可预测、AI 读得全。一个 30 节点示例的 AI 说明约 3 万字符；48 节点的背包更长（实际长度以导出为准）。
- 若 AI 上下文有限：先导出 **仅 JSON**；分批让它只改某个区域；或复制一份让 AI 只返回涉及节点的修改片段，再由你或人工合并。不要把大 base64 图片反复贴给模型——可在临时副本中把图片节点的 `src` 清空、`background.image` 设为 `""` 后只讨论结构，回来再取消/重新选图。
- `note`、`name` 写得越可读，AI 越不需要猜；颜色用一致的命名风格（如 fill/fill2）也能减少误改。

---

## 7. 关于 Minecraft 的 AI 任务提示

```text
背景：我在做 Minecraft **原版灰**容器/背包的参考稿，基于“布置工坊”示例 05「原版灰 · 工作台与背包」，画布 640×360（1080p GUI 缩放 3 的虚拟坐标）。示例里的 02「旅者行囊」是暗色 RPG 风格化设计，不要把它当原版外观。这不是游戏内实机画面，是供实现参考的设计稿；没有 Mojang 官方贴图/位图字体。
任务：[具体改动，如“把 3×9 背包扩展到 4×9，增加内部滚动条预留区，保持 36×36 槽位、4px 间距、右/下不超出主面板”]
约束：原版灰面板/按钮保持 fill #c6c6c6、实色（fill2 空）、radius 0、bevel true + bevelStyle raised、黑色 1px 边框、shadow false；物品格保持 18×18、fill #8b8b8b、radius 0、bevel true + bevelStyle recessed、透明边框，9列相邻格间距18；文字深灰 #303030（正文可 #555555），不要用暗色黄铜/金色/霓虹；不要改 screen 尺寸；所有节点保持 center/middle 约束；不要新增重复 id 或改关键 action/tooltip；不要编造图片来源，图标 assetId 只用现有内置名。若我要的是暗色风格化皮肤，再按旧约束“切角/黄铜描边/36×36”执行。
输出：完整 cuihom.ui-layout v1 JSON + 你在实现时对目标模组需要保留/降级的样式说明。
```
**如果任务是“浅灰模组/白底功能面板，不要背包格”**（对应用户最后发的截图观感）：用示例06「浅灰模组 · 契魂台点数面板（无物品格）」（v1.0.3起，沿用至v1.2.0，示例库第3个，640×480，12节点，**0个slot**）。它是3个panel（`fill:#c6c6c6`实色raised外框；`fill:#000000,bevelStyle:recessed`黑经验长条576×34；`fill:#000000,border:#a0a0a0,borderWidth:3,bevel:false`黑数值槽224×60）+3个button（`fill:#757575→#636363`、黑2px框、raised、圆角0、高56、浅色`#f2f2f2`大字17px，宽272/272/352）+6个label（标题`#3f3f3f`23px、常规深灰17–18px、「1」浅色23px）。要求AI不要擅自加回物品格，不把黑槽当成SVG坏块改掉，不编造纹理图片，保留全部节点center/middle；白底版本把外框底色改为`#ffffff/#f2f2f2`并保持深字。只输出布局参考，不是可运行模组代码。旧的深色暂停菜单已被替换，不要引用它。

**v1.3.0 自定义背景与自己的图片（新增字段`screen.background.imageFit`）：**
- **自定义背景属于画布，不是前景节点**：`screen.background.image`是可选的自己本地图片的dataURL，位于所有`nodes[]`后方；`imageFit`是`"cover"`（默认/旧稿缺省：等比最大缩放居中裁切，旧观感）、`"contain"`（等比完整居中留空，空白露出底色或透明）、`"stretch"`（非等比铺满）；`imageOpacity`0–100控制图片整体透明。不要把它和`nodes[]`里`type:"image"`（`props.src`、`props.fit`为contain/cover/fill、frame可移动可缩放）混为一处。
- **透明底+自己的背景图有效**：`background.type:"transparent"`只表示不铺渐变/纯色，仍会绘制`background.image`并保留源图alpha；无底色且无图片/模块的地方才透明。PNG与SVG一致（SVG用preserveAspectRatio slice/meet/none，opacity同源）；不要为实现“透明底+自己的图”强行把底色改成白色/黑色实底。`background.image`非空时画布编辑视图不显示“画布还是空的”大提示卡。
- 工具里“设为画布背景”会把一个已含`props.src`的前景image节点**移出**`nodes[]`，将该src写入`background.image`，并映射`props.fit` contain/cover/fill→`background.imageFit` contain/cover/stretch、`style.opacity`→`imageOpacity`。这是数据迁移不是复制：旧节点不再在nodes里，AI交接应按背景+剩余节点读取；用户撤销后背景/节点都恢复。固定背景图不参与约束/选中/模板/图层列表。导入/拖放自定义背景仍需本地白名单图片≤6MB，透明/半透明PNG保留alpha；JPG/GIF首帧等限制同图片层。

**v1.2.0 软件行为与边界（不改布局JSON字段）：**
- 顶栏「设置」/`Ctrl+,`打开的是**布置工坊软件自己的总设置**：显示参考网格、拖动吸附、自动保存草稿，存在软件数据目录的`设置.json`，下次启动继续生效。它不是`button.props.hotkey`（按钮键帽只是可选设计标注），也不是任何工程/模块的样式或事件绑定，不会写进`.cui.json`、PNG/SVG或AI交接JSON。要改工程数据仍应显式编辑/导入布局。
- 图片文件可拖入画布落点或窗口（每张透明底独立`image`层，alpha保留；多张错位、一次撤销）；模块/控件/组合/用户模板卡片可拖入画布按落点摆放。拖入只是GUI输入方式，保存出的数据仍是正常`nodes[]`/模板结构，不新增字段；AI读取/生成工程不需要模拟拖放。v1.3.0在画布工具栏加青色的「自定义背景」直接设整张画布背景，紫色「导入图片」仍是自己的独立前景层；二者不要混淆。
- 属性栏自身是「内容与文字→外观样式→位置尺寸→图层/备注→底部响应约束」，进度条的标签/数值/后缀/最大值属于`props`（不是`style`），别把v1.1.0那版外观在前的试验排序当成数据字段顺序。

**v1.1.0 交接新增字段与 UX 约定：**
- **方正边角**优先写`style.corner:"square"`（半径被忽略，建议同时`radius:0`）；旧稿`round`/`cut`且radius0视觉上仍是直角，不要误判为错误。圆角`round`、切角`cut`才使用radius。原版灰/浅灰模组等内置预设现在多显式square；要保持凸起/凹入硬边，别改成圆角。AI实现时可忽略square分支中的radius；具体路径/边框沿用原像素设计。
- `button.props.hotkey`是右侧键帽的**显示文本**，如`"E"`/`"Enter"`，最多24字符；无该字段或空串则没有键帽。它和`action`/`tooltip`/`note`都是设计标注，不是实际绑定。其它软件通常把**界面显示与事件逻辑分开**：设计师标注“快捷键E + save_point”；游戏代码注册按键回调（如原版`KeyMapping`/`Screen.keyPressed`或对应加载器API），判断焦点/界面打开/冷却/可用条件后才执行保存、扣点或关闭；按钮点击则走`Button.onPress`一类事件。请AI按目标框架给出事件绑定建议，不要把本工具的JSON或导出PNG当成可执行热键，也不要在本编辑器里声称已绑定。
- `image.props.src`带PNG alpha时，透明区域必须真正透出下层背景，半透明像素按源alpha混合；不要补底色`#0f1722`/白色矩形或当全不透明。新导入层默认`style.fill:"#00000000",borderWidth:0,radius:0,corner:"square",shadow:false,opacity:100`、`fit:"contain"`；整层淡化用`style.opacity`（作用于图像及其可选底色/边框整体），源图本身的alpha不要改写成全255。背景图淡化用`screen.background.imageOpacity`。SVG中图片是内嵌dataURL，要保留alpha；GIF只首帧。
- 属性栏的展示顺序只是GUI组织：数据字段没有重命名（旧`action/tooltip/radius/corner:round|cut`仍兼容）。只有`style.corner`多了`square`，按钮`props`多了`hotkey`。若AI生成这些字段，重新导入工具即可验证/继续编辑。

拿到结果后导回布置工坊检查，再决定是否写入真实模组代码；本软件不会替你加载游戏或修改模组。v1.0.1 起的 `bevelStyle` 只控制本工具 PNG/SVG 外观，**不是** Minecraft GUI sprite/九宫格输出；如果目标真是可运行模组，还需说明 Java/Bedrock、加载器/版本，由开发者另行实现，本工具只交布局与视觉参考。

---

## 8. 相关文档

- 字段、范围、默认值、约束公式、模型校验：[布局文件格式.md](布局文件格式.md)
- 整体使用与示例：[README.md](../UI界面编辑器/README.md)
- 工程实现与打包验证：[开发文档.md](开发文档.md) · [验证记录.md](验证记录.md)
