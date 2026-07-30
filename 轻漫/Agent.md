# 兜米轻漫 Agent 说明

## 目标

制作抖音静态图文轻漫，不做动画。风格休闲、放松、治愈，以日常小情绪和轻幽默为主，不说教、不煽情。

## 固定 IP

- 名字：兜米（Doumi），原创拟人小貘。
- 造型：直立豆形身体，大头短肢；炭灰棕身体；奶油色脸和肚皮；右耳橙色折角；青绿色肚兜。
- 五官：黑色椭圆眼、短圆鼻管；斜侧面时嘴在鼻管根部旁边。
- 能力：把暂时处理不了的不开心收进肚兜。
- 固定句：先放我兜里。
- 商业方向：角色必须保持可制作毛绒娃娃，结构圆润、简单、可缝制。

角色锚点：

- 四分之三视图：`WechatIMG417.jpg`
- 正面、侧面、背面三视图：`WechatIMG418.jpg`

禁止改成鸟类、四足动物、写实貘、熊猫、水豚或普通熊；禁止 3D、复杂服装和高光塑料质感。

## 剧集规则

- 每集 4-9 页，默认 7 页。
- 每页固定上下两个横向漫画块，中间留白分隔。
- 每格只表达一个动作或情绪，场景简洁。
- 常用节奏：情绪钩子 → 轻松尝试 → 小幽默 → 疲惫 → 温柔转折 → 肚兜动作 → 余味。
- 可以使用一团灰云代表不开心；同一格只能出现一团，避免重复。
- 画面不得生成文字、气泡、标签或水印。用户自行在剪映添加文案。

## 生图流程

1. 使用 `imagegen2` 前先读取当前环境中的 `SKILL.md`。
2. 用户已授权本项目使用 `imagegen2` CLI 后备方式及其内置服务配置。
3. 使用 `gpt-image-2` 编辑模式，以角色锚点作为每个任务的 Image 1，避免纯文本生图导致角色漂移。
4. 默认 `1024x1536`、`quality=medium`，每页直接生成上下两格。
5. 同时最多运行 3 个任务，按 `3 + 3 + ...` 分批。
6. 中间文件放 `work/imagegen/episodeXX/`；无文字成稿按集数放在 `01集/01.png`、`02集/01.png` 等目录中。
7. 出图后检查：角色配色、橙色折耳、青绿肚兜、鼻口位置、昼夜连续性、灰云数量和上下两格结构。仅补有明显错误的页。

基础提示词骨架：

```text
Use Image 1 as the exact Doumi character anchor. Preserve identity, proportions, colors, orange folded-ear accent, turquoise belly pocket, short tapir trunk, mouth beside the trunk in three-quarter view, thick soft outline and flat 2D style. Create one portrait page with exactly two horizontal comic panels. [top scene] [bottom scene]. Calm healing mood, simple scenery. No text, speech bubbles, labels, watermark, extra characters or duplicate emotion cloud.
```

## 已完成

- 第一集：《先放我兜里》
- 7 页无文字成稿：`01集/`

后续以用户最新指令为准。先给精简分镜；用户要求直接出图时，不重复确认剧情。
