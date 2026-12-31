[English](README.md) | 中文

# ComfyUI-Code2Video

**模型生成的画面和代码画出来的动态图形，在同一张图里。** 这里的片子就是 ComfyUI 节点，和你的扩散模型在同一个工作流里。
采样器刚出的图和视频、TTS 节点念的旁白、模型估出来的深度图，直接连进片子，当图层、音轨和 3D 用；片子的画面、遮罩和
3D 通道也能接着连给下一个模型。跑一次工作流，素材生成出来，标题、字幕、图表和 3D 叠上去，成片也渲染好了。

https://github.com/user-attachments/assets/b4bc41dd-3e04-4686-92ee-9f22787acf88

这部片子的每一帧都由节点包的节点合成，片子是 Agent 搭出来的。全片两分钟，带声音；英文版在[英文 README](README.md) 里。

用 ComfyUI 节点搭动态图形和短视频。一个合成是一棵图层树（文字、形状、图片、视频、图表、字幕、粒子、3D 场景、Lottie
动画、着色器），图层上可以加变换、关键帧、效果、遮罩和转场，合成里还能放音轨，也可以用代码图层（Code Layer）写 JavaScript 画一个图层。渲染合成（Render Composition）把它渲染成
H.264 MP4，音轨混好一起写进去，也可以输出透明底的 WebM，叠在别的视频上；渲染单帧（Render Frames）和渲染图层（Render Layer）输出 IMAGE / MASK，接到工作流的其他节点上。

默认在 Python 里渲染（原生渲染器：Skia 画矢量和图片，HarfBuzz 排字，ANGLE 跑 GLSL 效果，pygfx 画 3D，ThorVG 播
Lottie）。另一个后端是无头 Chrome：用 three.js 的代码图层由它画，也拿它做对照。
同一台电脑上装了 Blender，3D 场景还可以用 Cycles 做路径追踪渲染。

## 能做什么

- **图层**：背景、文字（任意字体；一个文字图层里可以分段设颜色、粗细、斜体、字体、字号、底色和下划线；路径文字、
  可变字体、渐变、打字机光标、从右到左的文字）、带语法着色的代码面板（源代码图层（Source Code）节点，Pygments 配色）、矢量轮廓的 LaTeX 公式（公式图层（Math Layer）：描线出现、分项上色、一项一个图层，也能用手绘笔触和排线填充）、形状（铅笔、蜡笔、粉笔笔触和排线填充，适合手绘讲解片；路径、裁切、虚线、
  变形、渐变）、图片、视频、字幕（SRT / VTT，卡拉 OK 高亮，重点词可以放大、换颜色）、图表（柱、线、面积、饼、环等，带高亮和提示卡；同一张
  图里的数据可以随时间变形）、计数器、光标、标注、设备样机、路线图、地图区域（随包带 Natural Earth 的世界各国边界，
  也可以用你自己的 GeoJSON 或 SVG；领土逐块填色、随时间变色）、粒子、频谱 / 波形、着色器、Lottie、代码（JavaScript 画 2D 画布）、3D 场景、分组、预合成和序列。
- **动画**：变换、带缓动曲线的关键帧、振荡器、弹簧、数学表达式、跟随音频的数值、进出场预设、文字动画（Text Animator）（按字、
  词、行，也能在 3D 里动）、运动路径、带视差的镜头、时间重映射、重复器和回声、测量其他图层的锚点、分组布局。
- **效果**：74 个效果（模糊、辉光、调色和 LUT、扭曲、故障、光效）、自定义 GLSL 效果、效果堆栈、调整图层、遮罩和轨道蒙版、
  运动模糊（单个图层或整帧）、26 种混合模式，序列场景之间可以用 70 个 GL 转场。
- **3D**：glTF / GLB（含动画片段、蒙皮和变形目标）、OBJ、STL、PLY、基本体、挤出的文字和 SVG、带阴影的灯光
  （按灯的大小出柔和的接触阴影）、缝隙和接触处的环境光遮蔽、自带的环境（摄影棚、有窗的房间、阴天、晴天、日落、夜晚街灯、室内灯光，供金属和玻璃反射）或自己的环境贴图（HDR 文件保留完整亮度，天空可以随场景时间变化）、鱼眼镜头（视角最大 360 度）、景深、泛光（自发光材质和粒子周围会有光晕）、色调映射；3D 通道（3D Passes）节点输出深度、法线、物体编号、环境光遮蔽和阴影通道，可以交给生成模型。
  装了 Blender，同一个场景可以交给 Cycles 做路径追踪：物体互相映照，光线在物体之间反弹，玻璃和液体有折射，面光投下柔和的影子；`.blend` 模型自带的着色器节点和修改器都会保留。烘焙好的布料、液体、烟、刚体和几何节点会跟着片子的时间播放，文件可以是 `.blend`、Alembic、USD 或 OpenVDB。
- **统一的镜头和胶片**：镜头与胶片（Lens and Film）在 3D 场景的光上计算眩光、柔度、色差、畸变、暗角、光晕、影调曲线和颗粒，整部片子用同一套。
- **3D 粒子**：3D 粒子发射器（3D Particle Emitter）能在场景里放火星、余烬、萤火虫或浮尘。每颗粒子在一块区域里生成，往上飘或往下落，
  被湍流吹得打转，大小和颜色随寿命变化，最后淡出，还会闪烁；被场景里的物体挡住就看不见。任意一帧都能单独渲染。
- **3D 组件和标签**：3D 组（3D Group）让一组零件整体移动，零件各自的动画照样进行；glTF 里有名字的零件可以单独换色、隐藏、
  移动，也能做爆炸图；二维标签和对焦框通过定位点（Anchor）节点跟住某个点或零件，被挡住时隐藏；3D 实例（3D Instances）用一个基本体
  画出成千上万的方块或粒子（网格、圆环、波浪、依次出现）；挤出深度、倒角和文字内容都能做动画。
- **用脚本建模**：3D 脚本模型（3D Script Model）用节点包自带的 Sculta 引擎，从一小段 Sculta 脚本生成模型（回转、扫掠、放样、
  布尔、倒角、螺纹、齿轮）；脚本里有名字的零件、分组、轴心和材质都能像普通 glTF 一样用 parts_json、explode 和
  定位点控制。语言说明见 `skills/code2video/references/sculta.md`。
- **3D 材质**：粗糙度、金属度和法线贴图（可平铺），现成的拉丝金属、划痕金属和水泥表面，清漆、布料绒光、拉丝高光，玻璃，圆角屏幕和有厚度的
  设备机身（设备样机（Device Mockup）的 3D 输出），只显示阴影的地面（叠在二维背景上），距离雾和聚光灯照出的光柱。二次元角色可以用
  卡通着色：场景灯光照出明暗两色，接到的投影变成暗部色而不是发黑，还有边缘光、matcap 和描边，每个材质单独设置；
  VRM 的 MToon 材质和不受光的 glTF 材质按文件里的设置读取；直通或预乘透明混合让层层叠起的发片保持实心，边缘仍然柔和。
- **音频**：音轨支持增益、淡入淡出、闪避、高低频切除、混响和限幅；声音可以跟着图层或 3D 对象左右移动、由近到远；节拍网格（Beat Grid）、词语时间（Word Timings）和音频频段可以驱动任何能做动画的数值；
  拍点时间（Beat Time）算出第 N 拍的时间和几拍的长度，直接接到图层的开始时间和时长上，片子就能卡着拍子剪；关键帧（Keyframes）的时间也可以按音乐的拍数来写。

## 用 Code2Video 做的片子

下面每部片子都由一个新开的 Agent 会话做完：给它一份写好的请求，中途没有人回答问题。右边是请求里描述画面的那一段原文，左边的用时是整个会话的时间，包括渲染。
每部片子都可以在这一页里直接播放。

想用哪条提示词，就点开“完整提示词”，把全文发给连上节点包的 Agent（连接方法见[接上你自己的 Agent](#接上你自己的-agent)），再按你的片子改内容。

<table>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/85004ed9-1700-45f0-9fa7-c619647d24f0

<b>香水瓶的产品镜头</b><br>片长 0:08 · 一次请求 · 4 分 16 秒
</td>
<td valign="top">
<p>One perfume bottle standing on a turntable: a clear glass bottle holding a coloured liquid, closed with a metal cap. The bottle turns on the turntable. During the shot the camera pushes in once, from a view of the whole bottle to a closer view. The background is soft, diffuse light. The bottle carries no real brand name or logo.</p>
<p><a href="docs/comparison/R1.md">完整提示词</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/a90ec688-c134-4ff0-963f-c60ec9eff775

<b>一镜到底的多米诺骨牌</b><br>片长 0:15 · 一次请求 · 24 分 26 秒
</td>
<td valign="top">
<p>A long line of about a hundred dominoes in three colours set up on a workbench. The first domino is tipped by a small steel ball that rolls down a short ramp. The line then falls in a wave: along the front edge of the bench, in a curve around a stack of three books, up and over a low wooden ramp, through a tight spiral, and on to the last domino, which falls against a small brass desk bell and makes its striker move.</p>
<p>The whole film must be a single continuous shot from the moment the ball starts to roll until the bell is struck: no cuts, no dissolves, no jumps in time. We want the viewer to travel with the falling wave all the way and never lose sight of where it is.</p>
<p><a href="docs/prompts/domino-run.md">完整提示词</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/3cbf90d6-91e2-4fa3-8873-36988c35a86a

<b>数据片：共享单车的一周</b><br>片长 0:45 · 一次请求 · 7 分 23 秒
</td>
<td valign="top">
<p>The story of the week as the data tells it: how rides rise and fall through a day, how weekdays differ from the weekend, which hours and days stand out. The film uses at least three different kinds of chart. Every number that appears on screen agrees with the CSV file (as a value in it or a value computed from it); rounded numbers are correct roundings. On-screen text is in English.</p>
<p><a href="docs/comparison/R3.md">完整提示词</a> · 随请求提供：<a href="docs/comparison/R3-bike-share-hourly.csv">CSV 数据文件</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/9cf0fd5a-fcff-4326-bb9c-99f7b9b8f479

<b>夜晚的摩天轮</b><br>片长 0:12 · 一次请求 · 17 分 14 秒
</td>
<td valign="top">
<p>A large Ferris wheel on an empty fairground after dark. The wheel has a steel A-frame support, a rim with spokes, and sixteen closed cabins in alternating colours that hang level as the wheel turns. Rows of small bulbs run along the rim and the spokes and change colour in a pattern that travels around the wheel. Below it are a ticket booth, a few closed stalls with striped awnings and a string of pennants. The fairground is empty; nobody is in the picture. The film should feel festive and a little magical.</p>
<p><a href="docs/prompts/ferris-wheel.md">完整提示词</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/78f70c36-9c8f-4d48-951f-343f1718836e

<b>风筝节的片头动画</b><br>片长 0:10 · 一次请求 · 5 分 56 秒
</td>
<td valign="top">
<p>Flat two-dimensional graphics only, in five bright colours on a pale blue background, in the style of a cut-paper poster. A single diamond kite rises from the bottom of the frame on a thin string, its tail of small bows trailing behind it. More kites follow in different flat shapes (diamonds, deltas, a round one, a long streamer kite), each swaying on its own string, until the frame is full of them. A gust then pushes them all to one side, and as they swing back they settle around an open space in the middle, where the words "Kite Day" appear with the line "Harbour Field, first Sunday of May" under them. The movement should be light and bouncy.</p>
<p><a href="docs/prompts/kite-day.md">完整提示词</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/344b983a-ade0-43a7-aaab-c8c169d1b7f7

<b>蜂蜜淋吐司</b><br>片长 0:10 · 一次请求 · 6 分 51 秒
</td>
<td valign="top">
<p>A spoon held above a slice of toast. Honey runs off the spoon in a stream, lands on the toast and spreads out over its surface. The shot is close, as in a food commercial.</p>
<p><a href="docs/comparison/R6.md">完整提示词</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/f83bc73b-61d0-47c9-8eb7-2b5fdb66f062

<b>带旁白的科普片：指南针为什么指北</b><br>片长 3:00 · 一次请求 · 22 分 18 秒
</td>
<td valign="top">
<p>The narration is supplied and is used as it is, uncut and in order. The picture explains what the narration says, section by section, in step with the voice: the compass needle as a small magnet, the Earth as a magnet and where its field comes from, the field as a shield against particles from the Sun, why the needle's north pole points north, why the needle dips at high latitudes, the difference between magnetic north and true north (including the quotation from Shen Kuo), the drift of the magnetic north pole, and field reversals as recorded in rock. On-screen text is in Chinese. Add background music under the narration; the narration stays clearly audible throughout.</p>
<p><a href="docs/comparison/R2.md">完整提示词</a> · 随请求提供：<a href="docs/comparison/R2-narration-script.md">旁白文稿</a>和它的录音（要用这条提示词，先把文稿录成或合成一段旁白）</p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/5773a4f8-de79-4dba-8e7f-aa45837a9682

<b>八音盒</b><br>片长 0:20 · 一次请求 · 17 分 55 秒 · <a href="#用-blender-渲染-3d-场景">Blender 引擎</a>
</td>
<td valign="top">
<p>The mechanism of a music box, close enough to see it work: a cylinder studded with pins turns, and the pins pluck the teeth of a metal comb. Each time a pin plucks a tooth, that tooth sounds its note. Picture and sound come from one and the same list of note events: every pluck seen is heard at that moment at that tooth's pitch, and every note heard has its visible pluck. The tune is your own choice of a short melody.</p>
<p>No audio is supplied and no recorded samples are used: you create the sound yourself.</p>
<p><a href="docs/comparison/R5.md">完整提示词</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/5f004bf1-58a8-4914-afad-a108a0ac54b7

<b>一首短诗的动态排版</b><br>片长 0:30 · 一次请求 · 6 分 42 秒
</td>
<td valign="top">
<p>The poem in Chinese and in English, side by side. The Chinese text is set vertically (characters top to bottom, lines running right to left); the English text is set horizontally. The poem appears line by line: each Chinese line arrives together with its English line, and lines already shown stay on screen, so that the whole poem in both languages is readable at the end. Title and author appear in both languages. Text is the subject of the film; any imagery stays behind it.</p>
<p><a href="docs/comparison/R4.md">完整提示词</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/f6debee5-149e-46a3-93aa-243b781e61d8

<b>不锈钢风动雕塑</b><br>片长 0:15 · 一次请求 · 8 分 27 秒
</td>
<td valign="top">
<p>A sculpture about five metres tall standing on a low stone plinth in a paved courtyard, with a plain building wall and two rows of clipped hedges behind it. The sculpture is made of mirror-polished stainless steel: a slender mast carrying two sets of curved blades, twelve in each set, arranged like the ribs of a sphere. The wind turns the two sets slowly in opposite directions, so the blades pass through each other's gaps and the outline of the sphere seems to open and close. The steel reflects the sky, the paving and the building. The film should feel calm and precise.</p>
<p><a href="docs/prompts/wind-sculpture.md">完整提示词</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/6b309860-5921-4047-94fd-41e9adf481ea

<b>沙漏</b><br>片长 0:08 · 一次请求 · 31 分 30 秒 · <a href="#用-blender-渲染-3d-场景">Blender 引擎</a>
</td>
<td valign="top">
<p>An hourglass standing on a wooden table: two clear glass bulbs joined by a narrow neck, held between two round brass end plates by three thin brass posts. The upper bulb is almost full of fine pale sand. The sand runs through the neck in a thin stream and builds a small cone in the lower bulb, while the surface of the sand above sinks into a dimple. The film should feel quiet and unhurried.</p>
<p><a href="docs/prompts/hourglass.md">完整提示词</a></p>
</td>
</tr>
</table>

香水瓶、共享单车、蜂蜜、指南针、八音盒和短诗的请求来自[对比测试](docs/comparison.md)（英文），这里的八音盒是后来用 Blender 引擎另做的一部。其余的请求在 [docs/prompts](docs/prompts)。

## 和其他用代码做视频的项目对比

2026-12-27，我们拿同样的七道片子题目，测了六个让 AI Agent 写代码做视频的项目，其中一个就是这个节点包。每部片子都新开一个 Claude Code 会话，用 Claude Opus 5.6，
限 60 分钟、120 轮，中途没有人回答问题。做完后对照题目逐项检查：格式、画面上的文字和数字、音符、标签，还有题目要求出现的东西。

| 项目 | 交付的片子 | 检查项全对的片子 | 七个会话的花费 |
|---|---|---|---|
| [bloodshot](https://github.com/anomalyco/bloodshot) | 5 / 7 | 5 / 7 | $39.72 |
| [ComfyUI-Code2Video](https://github.com/jtydhr88/ComfyUI-Code2Video) | 7 / 7 | 7 / 7 | $18.07 |
| [HyperFrames](https://github.com/heygen-com/hyperframes) | 6 / 7 | 6 / 7 | $22.02 |
| [nanolize 技能](https://github.com/NVlabs/nanolize) | 7 / 7 | 6 / 7 | $10.33 |
| [OpenKatana](https://github.com/rk0neki/OpenKatana) | 7 / 7 | 7 / 7 | $21.16 |
| [Remotion](https://github.com/remotion-dev/remotion) | 7 / 7 | 7 / 7 | $15.90 |

“交付的片子”一列少的三部，都是会话到了 60 分钟上限，其中一部的文件夹里留有较早的一版。花费是模型用量按牌价折算的，和用什么电脑无关。每部片子只有一次结果，
都在同一台装有 RTX 5090 的工作站上做出。换了模型、版本或题目，结果会不一样。

题目原文、测试的版本和每个会话的结果见 [docs/comparison.md](docs/comparison.md)（英文）。

## 安装

1. 把这个文件夹放进 `ComfyUI/custom_nodes/`（例如 `git clone https://github.com/jtydhr88/ComfyUI-Code2Video ComfyUI/custom_nodes/ComfyUI-Code2Video`）。
2. 在 ComfyUI 的 Python 环境里执行：

   ```
   pip install -r requirements.txt
   ```

   用 ComfyUI Manager 安装时会自动执行这一步。原生渲染器也在里面，需要 Python 3.11 及以上：skia-python、uharfbuzz、
   uniseg、babel、shapely，3D 用的 pygfx / wgpu，Lottie 用的 thorvg-python，Windows 上还有给 Skia GPU 栅格用的
   moderngl。Python 3.10 上全部由 Chrome 渲染，所以要按下一步装好 Chrome。
3. 可选：装 Google Chrome 或 Chromium，用于 three.js 代码图层和 Chrome 后端。插件会到
   常见的安装目录（Windows、macOS）和 PATH（Linux）里找它。
4. 可选：要用语音转写（Transcribe (Whisper)）节点，先在 ComfyUI 用的 Python 里执行 `pip install openai-whisper`，
   再把 Whisper 模型文件放进 `ComfyUI/models/whisper` 或 `~/.cache/whisper`。节点读的是 OpenAI Whisper 原版的
   `.pt` 文件，直接放在这个文件夹里，文件名就是节点里的选项：`small.pt` 对应 `small`。
   执行 `python -c "import whisper; whisper.load_model('small')"` 会把它下载到 `~/.cache/whisper`。
   模板 Captions from Speech 用 `base.pt`；Narrated Survey Explainer、Lyric Video 和
   Captions for Vertical Video 用 `small.pt`。放好文件后重启 ComfyUI。
5. 重启 ComfyUI。节点在 **Code2Video** 分类下。
6. 在 ComfyUI 的 **设置 > Comfy > Nodes 2.0** 里打开 **现代节点设计（Nodes 2.0）**。插件节点上的表单、预览和编辑器都是为它做的。

| 平台 | 原生渲染器 |
|---|---|
| Windows x64 | 2D 用 GPU 栅格，3D 用 Direct3D 12 / Vulkan |
| Linux x64 / aarch64 | 2D 用 CPU 栅格，3D 用 Vulkan（Mesa 的 lavapipe 也能用，慢一些） |
| macOS（Apple Silicon、Intel） | 原生依赖包支持 Python 3.11-3.14 |

Linux 上的依赖包有 x64 和 aarch64 两种 wheel。渲染器要用系统里的 `libGL.so.1`、`libEGL.so.1` 和 `libexpat.so.1`，
服务器或容器里没有的话，在 Debian 和 Ubuntu 上这样装：

```
apt install libgl1 libegl1 libexpat1
```

3D 用显卡的 Vulkan 驱动；没有显卡的机器用 Mesa 的 lavapipe（`apt install mesa-vulkan-drivers`）。要用 Chrome 后端，
请安装 Google Chrome 官方的安装包。自己解压的 Chromium 在 Ubuntu 24.04 上会被 AppArmor 挡住沙盒，需要加
`--no-sandbox`：在 PATH 里放一个名为 `chromium` 的脚本，用这个参数启动它。

## 用法

1. 建图层（文字图层（Text Layer）、形状图层（Shape Layer）、图片图层（Image Layer）等），给它们加变换（Transform）、关键帧 / 属性动画（Animate）、效果（Effect）。
2. 把图层接到 **合成（Composition）** 节点上（尺寸、帧率、时长、背景、音轨）。
3. 接一个 **检查合成（Check Composition）** 看问题，每条都附了改法，然后接 **渲染合成**。

现成的工作流在 ComfyUI 模板浏览器的 **ComfyUI-Code2Video** 下，每个都有封面：人名条（Lower Third）、标题（Title）、字幕（Captions）、
图表（Chart）、标注（Callout）、转场（Transition）、设备框（Device）、背景（Background）、3D 镜头和整片。挑一个打开，在
**合成参数（Composition Params）** 节点的表单里改文字、颜色和数字，在加载图像、加载视频和加载音频节点里换图片、视频和声音，再点运行。节点都按它在片子里的角色起了名，
比如 Headline（大标题）、Photo 3（照片 3）。同样的文件也在 `example_workflows/` 文件夹里（拖到画布上即可）。打开示例时，
插件会把它用到的图片、视频、声音和模型从 `examples/media/` 复制到 ComfyUI 的 input 文件夹，文件名不变，示例打开就能跑；
input 里已有的同名文件保持原样。`examples/api/` 里是同一批工作流的 API 格式，给脚本和 Agent 用，提交前先把
`examples/media/` 里的文件复制到 input 文件夹。用 `c2v_` 工具的 Agent 可以在 `c2v_nodes` 里按名字取示例，
示例用到的文件由插件放进 input 文件夹。每个节点、类型和参数在 `docs/` 里都有说明。

渲染节点用原生渲染器画，遇到需要浏览器的图层就用 Chrome。

### 用你自己的文件

凡是要填文件的输入，右边都有一个上传按钮和一个文件列表。点上传按钮，从电脑里选一个文件，它会存进 ComfyUI 的 input 文件夹并直接选中；
点箭头，会列出 input 文件夹里格式相符的文件，可以搜索。图片、视频（视频图层（Video Layer））、声音（音轨（Audio Track））、字体、3D 模型、Lottie 文件、
地图文件（GeoJSON、SVG）、LUT（效果）和代码图层用到的文件都这样选。模型存到 `input/3d`，字体存到 `input/fonts`。
上传 `.gltf` 时，在同一个对话框里把它旁边的文件一起选上。
也可以直接输入：子文件夹里的路径、`plates/frame_%04d.png` 这样的编号序列，或者用 `output:...` 指定输出文件夹里的文件。

### 合成参数上的表单

片子里可以改的文字、颜色、数字和开关都放在 **合成参数** 里。节点上是一张表单，每个参数一栏，图层里写 `{{name}}`
就能引用。要增加、改名或删除参数，切到同一个节点的 **JSON** 页，写法是
`{"title": {"type": "string", "default": "你好", "label": "标题"}}`：`label` 是这一栏的名字，`doc` 是鼠标悬停时的说明；
`"labels": {"en": "Title"}` 和 `"docs": {"en": "The first line"}` 写其他语言的名字和说明，表单按 ComfyUI 的界面语言显示，自带的模板也是这样。公式图层的公式里同样可以引用参数，
比如 `2 \times {{angle}}^\circ`。**表单值（Form Value）** 节点把表单里的一栏交给任意节点用；**数据表（Table）** 节点读取粘贴进表单的表格（每行一项：名字加几个数字），
图表、合计和标签都可以从它取数。合成节点上的预览打开时，画面会跟着你打的字变，时间线上的文字图层显示的就是画面上的字。

### 节点上的编辑器

节点上的设置都有对应的控件：选好效果，它的参数就以滑杆和取色器列出来；列表可以逐行添加、排序；坐标有 x、y 两栏；
图层、动画片段、地区和属性的名称从列表里选，本机安装的字体也都在列表里。
节点只显示当前形状、样式或模式用得到的输入，换一个选项，对应的输入就会出来。

插件还带了几个大的可视化编辑器，默认都是关的，对应的输入显示成普通的文本框或下拉列表。
需要哪个，就在 ComfyUI 的 **设置 > Code2Video > 编辑器** 里打开哪个：

| 设置 | 打开后多出什么 |
|---|---|
| 在合成上显示预览和时间线 | 合成节点里的播放器和时间线；拖动时间条会改图层的起点和时长，标注的目标、光标的路径这类位置可以直接在画面里点选 |
| 显示关键帧表格和曲线图 | 关键帧节点上的表格和曲线图 |
| 显示缓动曲线编辑器 | 所有缓动输入上的曲线，带预设、贝塞尔手柄、阶梯和弹簧 |
| 显示渐变编辑器 | 支持渐变的填充输入上，取色器旁边多一条渐变条 |
| 显示路径编辑器 | 在路径动画、文字、形状和遮罩的路径输入上画点、改点 |
| 显示 GLSL 代码编辑器 | 着色器图层和自定义效果上的语法高亮和行号 |

改完设置，之后添加的节点和打开的工作流会按新设置显示；当前打开的工作流要刷新页面才会更新。开关编辑器不影响节点里的值，
工作流照常打开，渲染结果也相同。

### 长片

长片按段来搭：每段是自己的合成加渲染合成（在画布上是一个子图），再用 ComfyUI 自带的
**拼接视频（Concatenate Video）** 把各段视频接起来，**保存视频（Save Video）** 存成整片。整片的声音由 **混音（Mix Audio）** 混好，接到拼接视频的
`complete_audio`，旁白和配乐就能跨过段与段的接缝连续播放。改了其中一段再提交，ComfyUI 只重渲这一段，
接片几秒就完。只要其他段的 MP4 还在输出文件夹里，重启 ComfyUI 之后也是这样；想重渲没改过的段，就把它的 MP4 移出去。
一直在画面上的图层（台标、日期、进度条）只做一次，接到每一段；随整片时间变化的图层放进一个按整片秒数打
关键帧的图层组（Group），每段用时间重映射（Time Remap）接进去，`offset` 填这一段的起点。每段的长度要是整数帧。
模板 **Long Film in Sections** 是一部四段的片子。

### 用 Blender 渲染 3D 场景

电脑上装了 [Blender](https://www.blender.org/) 4.5 LTS 或 5.x，3D 场景就能交给它的路径追踪渲染器 Cycles 来画：物体之间互相映照，光打到一个物体上，会带着它的颜色
照到旁边的物体，玻璃和液体能折射、映出周围的东西，面光投下的影子是柔和的。画一帧要一秒以上。

- **让插件找到 Blender**：用官方安装程序装的 Blender，装在哪个盘都能自动找到（macOS 上放在“应用程序”里就行）。解压版或从商店装的，把 `blender` 加进 PATH，
  或者在启动 ComfyUI 之前把环境变量 `C2V_BLENDER` 设成 Blender 可执行文件的路径。
- **只换一个场景**：把 3D 场景节点的 `engine` 设成 `blender`。`samples` 管画质，数值越大画面越干净，也越慢。
- **整片都换**：平时用快的引擎做，出成片时把 **渲染合成** 的 `engine_3d` 设成 `blender`，片子里的 3D 场景就全由 Blender 来画，各个场景节点上的设置不变。
  **渲染单帧** 也有这个输入，可以先看几帧。
- **出片后再改也快**：画好的 3D 画面会留着，改标题、换声音、调 2D 图层、换色调映射或改 **镜头与胶片** 的设置时，花的时间和渲染 2D 片子一样。成片里由
  Blender 画的帧存在 `ComfyUI/output/code2video/<片名>/shots/`，每个镜头一个文件夹，画面有改动就多一个版本，会一直留到你自己删除。
- **灯光和玻璃**：灯光穿过玻璃能在后面聚成亮斑（`caustics`），一盏灯可以只照指定名字的对象（`only`），窗框、百叶可以只留影子、不进画面（`seen_by_camera`）。
  玻璃叠得多时加大 `bounces`，画面就不会发黑；`clamp` 用来去掉零星的白点。
- **雾、霾和烟**：`.blend` 和 OpenVDB 文件里的体积由场景的灯光和环境照亮，也会遮淡后面的东西，包括天空。`volume_bounces` 决定光在里面接着散射多少次，`noise_threshold` 决定画得多干净。
  体积发出的光单独存成一层，放在每一帧旁边，镜头出完以后还能用脚本重新调雾的颜色和浓淡。
- **近景的表面**：皮肤和蜡那种透光（`subsurface`），真正凸起的表面（`displacement`），还有任何对象都能用的使用痕迹：磨损的边缘、积尘、指纹和划痕、不均匀的光泽。
- **你的 `.blend` 文件**：3D 模型（3D Model）节点读它和读 GLB 一样，有名字的零件和烘焙好的动画都能用。用 Blender 引擎画时，文件自带的材质和修改器都在；摄影机和灯光用 3D 场景里的。
- **文件里会动的东西**：烘焙好的布料、软体、液体、烟、刚体和模拟节点，跟着场景时间变化的几何节点，以及修改器和材质上的关键帧，都会在片子里播放，3D 模型的
  速度、偏移和循环对它们同样有效。快的引擎画出同样的形状；烟和其他体积由 Blender 来画。
- **别的 3D 软件的文件**：3D 模型通过电脑上的 Blender 打开 Alembic（`.abc`）、USD（`.usd`、`.usda`、`.usdc`、`.usdz`）和 OpenVDB（`.vdb`）。带编号的 VDB 序列选第一个文件。

## 接上你自己的 Agent

想要什么片子，跟 AI Agent 说一声，由它来做，标题、人名条、图表、字幕、宣传片和长片都可以。节点包在 ComfyUI 里提供一个
MCP 接口，共十个工具，用来查制作指南和节点、写片子、改片子、用脚本在 Blender 里建模、检查、看画面、渲染和交付。

**在 ComfyUI 文件夹里用 Claude Code。** 装好节点包后第一次启动 ComfyUI，它会在 ComfyUI 文件夹里写一个 `.mcp.json`，里面是接口地址。
在这个文件夹新开一个 Claude Code 会话，问到 `code2video` 服务器时选同意，再说你要什么，比如：“给 Ada Moreau 做一条 6 秒的人名条，
职业是海洋生物学家，叠在 clip.mp4 上”。如果文件夹里原本就有 `.mcp.json`，里面的条目会原样保留，请改用下面的命令。
删掉节点包以后，`.mcp.json` 里的 `code2video` 条目还在，需要手动删除。

**节点包文件夹以外的文件。** 节点包还会在 ComfyUI 文件夹里写下面这些内容，删掉节点包后它们会留下：

| 位置 | 内容 |
|---|---|
| `input/c2v_*` | 你打开过的示例用到的图片、视频、声音和模型 |
| `input/code2video/<film>/models/` | Agent 给片子建的 `.blend` 模型 |
| `input/code2video/assets/` | 已发布的模型版本，供多个场景或多部片子使用 |
| `output/code2video/` | 渲染出的视频，以及交付的片子和它们的工作流 |
| `user/default/code2video/` | Agent 正在做的片子，以及 `.mcp.json` 已写过的记录 |
| `user/default/workflows/Code2Video/` | 已交付片子的工作流 |
| `user/__code2video/` | 缓存：转换后的 3D 模型（`models/`，最多 10 GB，可在设置 > Code2Video > 3D 软件里改）、画好的代码图层、渲染记录、语音转写结果、解压后的字体、编译好的节拍分析代码 |
| `temp/code2video/` | 本次运行的素材和预览；ComfyUI 启动时会清空 `temp` |

**在任何文件夹里用 Claude Code**，每台电脑执行一次：

```
claude mcp add --transport http --scope user code2video http://127.0.0.1:8188/api/code2video/mcp
```

**Codex**：

```
codex mcp add code2video --url http://127.0.0.1:8188/api/code2video/mcp
```

`c2v_film` 会覆盖已有的片子，Codex 调用它之前要你同意。想一直允许，或者要用 `codex exec`，就在 `~/.codex/config.toml` 里加上：

```toml
[mcp_servers.code2video.tools.c2v_film]
approval_mode = "approve"
```

**其他客户端**在自己的设置里填这个地址，一般写成：

```json
{"mcpServers": {"code2video": {"type": "http", "url": "http://127.0.0.1:8188/api/code2video/mcp"}}}
```

使用时 ComfyUI 要开着。连好以后新开一个会话，就能看到这些工具。ComfyUI 启动时会在日志里打印地址
（`[Code2Video] agent endpoint: ...`），换了端口就用日志里的那个。

- **3D 模型**：同一台电脑上装了 Blender，Agent 就能写脚本搭出 3D 场景的几何、材质和动画。节点包在后台运行这些脚本，`.blend` 文件和每一版脚本都跟片子存在一起。
  角色、布景、道具可以发布成带编号的版本，给别的场景、别的片子和别的应用用。
  开关在 ComfyUI 设置的 **Code2Video > 3D 软件** 里，默认打开。
- **你的素材**：视频、图片、声音放进 ComfyUI 的 `input` 文件夹，把文件名告诉 Agent。
- **成片在哪**：视频在 ComfyUI 输出文件夹的 `code2video/<film>/` 下，叫 `<片名>_v1.mp4`。工作流会在你打开的 ComfyUI 页面里
  新开一个同名的标签页，按部件搭好：一张卡片、一个图表或一个场景各是一个带名字的子图节点，点节点底部的“进入子图”就能看到里面的节点。
  文字和颜色在合成参数节点的表单里；工作流列表的 `Code2Video` 下也有一份。你自己点运行渲染出来的视频也用这个片名。
- **你和 Agent 一起改**：让 ComfyUI 页面开着。你在画布上改完，再叫 Agent 改下一处，它会先读画布，保留你改过的内容，子图里的改动也算。它的改动出现在
  同一个标签页里，按 Ctrl+Z 可以撤销。
- **从你自己的画布接着做**：打开任意一个 Code2Video 工作流，模板或者自己搭的都行，对 Agent 说“接着做我画布上这个”。
  开了好几个 ComfyUI 页面时，Agent 用你最后点过的那个。
- **修改**：在同一个会话里提，或者过几天再提，都可以。每次交付都是一个新版本（`_v2`、`_v3`），长片只重渲改过的段。
  你在编辑器里改过并保存的工作流不会动，新的一份写在旁边，叫 `<片名> (2)`。Agent 用脚本搭的片子，脚本跟片子一起保存，
  每次交付时也放在视频旁边，叫 `<片名>_v1.py`。
- **清理**：Agent 在这次会话里建的测试片可以由它自己删掉；别的会话建的片子，等那个会话结束、一小时内也没有人再改动或查看，Agent 也可以删。已经交付的视频会留下。

会读 skill 的 Agent 在 `skills/code2video/` 里能找到同一份指南。

## 怎么向 Agent 提要求

在你自己的 Agent、ComfyTV、ComfyArt 和 ComfyReel 里，要求符合下面任意一条，Agent 就会用 Code2Video 来做：

- 提到“代码”“Code2Video”或“c2v”，哪种语言都行，比如“用代码做一个 10 秒的片头”。
- 要的东西视频生成模型给不了：准确的文字、数字和版式，用你的数据画的图表，跟着音乐节拍或念白走的动画，叠在你自己素材上的动态图形和动画标题，或者做完以后还要改文字、颜色和数字再重新渲染的片子。
- 要一个用模型和代码搭出来的 3D 镜头（一件产品、一套机械结构、一个多机位的场景），实时绘制或者用 Blender Cycles 做路径追踪都行。
- 想要 Code2Video 自带的特效，比如逐字动起来的文字、互相融合的形状。

其他要求，比如“一只猫在沙滩上的视频”，可能会交给视频生成模型。想指定用 Code2Video，在要求里写上它的名字就行。

## 在 ComfyTV 里使用

装了 [ComfyTV](https://github.com/jtydhr88/ComfyTV) 之后，它的机器人就能用这个节点包的工具。选中一个镜头，对它说“加个人名条：顾远山，城市建筑师”，做好的片子会变成一张阶段卡，接在镜头后面。
之后可以在卡片上改，也可以让机器人改。点卡片上的**展开成节点**，可以打开完整的工作流。

## 在 ComfyArt 里使用

装了 [ComfyArt](https://github.com/jtydhr88/ComfyArt) 之后，它底栏的生成菜单里会有**动效**：向 Agent 描述想要的片子就行。
做好的片子是画布上的一张视频卡片。点**改内容**可以改文字和颜色，卡片上会实时预览，结果放在旁边的新卡片里；其他改动交给 Agent。

## 在 ComfyReel 里使用

装了 [ComfyReel](https://github.com/jtydhr88/ComfyReel) 之后，它的添加菜单里会有**动效**：向 Agent 描述想要的片子，做好后直接放进节点。
文字和颜色在节点的表单里改，人名可以从连着的剧本里取。人名条、字幕、画面标注这类透明底的片子，在智能剪辑里放在镜头上方的动效轨上。

## 小贴士

- **平滑渐变**：渲染合成的 `quality` 从低到高是 `draft`、`final`、`high`。选 `high` 时，颜色转换会加一层细微的抖动，大面积渐变和柔光不再出现色带；
  文件大约是 `final` 的五倍。
- **给影展、调色和声音制作的母版**：把 **渲染合成（Render Composition）** 的 `master` 设为 `prores`，得到 10 位的 ProRes 422 HQ `.mov`，声音 24 位
  （透明片是带透明通道的 ProRes 4444）；设为 `png`，得到编号的 16 位图片和一个 24 位 WAV。母版和视频存在一起，字幕另存成 `.vtt` 文件。
- **小改动重渲更快**：改个标题再运行，没动过的代码图层会直接取上次渲染好的画面，重启 ComfyUI 之后也一样。这些画面存在
  `ComfyUI/user/__code2video/layers/`，最多占磁盘剩余空间的二十分之一（至少 4 GB），超过时按图层清理，最久没用的图层先删，它的画面会一起删掉。
- **速度**：原生渲染器画一帧 1080p 的常见标题约 8 毫秒（Chrome 要 30 到 90 毫秒）。一个 3D 图层在 1080p 下多花
  5 到 10 毫秒。
- **Lottie**：原生渲染器用 ThorVG 画 Lottie 文件，遮罩、蒙版、预合成、渐变、用系统字体或内嵌字形的文字、图片和
  3D 图层（转动时不带透视）都能画。Lottie 文件里的路径文字、文字基线偏移、从右到左或需要复杂排版的文字交给 Chrome：
  检查合成会指出是哪一项，渲染节点会把这样的合成交给 Chrome。两个后端都不运行 Lottie 里的表达式，
  所以同一个文件在哪边看起来都一样。
- **带透明通道的视频**：视频图层会保留 ProRes 4444 `.mov`、带 alpha 的 VP8 / VP9 `.webm`、PNG 或 Animation
  编码的 `.mov` 里的透明通道，在 After Effects 或 Blender 里渲好的元素可以直接叠在其他图层上。
  带编号的 RGBA PNG 序列也能直接播放：`src` 填 `folder/frame_%04d.png`，再设好 `fps`。
- **代码图层**：用 JavaScript 写 `function renderAt(t, params)`，在 2D 画布上画一个图层，适合自由形状和程序生成的
  画面。颜色、文字、数量放进 `params`，它们就是节点上的普通数值；写成 `keys:` 可以做动画，也可以由合成参数
  控制。自带字体直接写名字就能用；接到节点上的图片在代码里是 `assets[0]`、`assets[1]`……，交给 `drawImage` 画。
  用到 three.js、WebGL 或整份 HTML 文档的代码由 Chrome 渲染。
- **别人给的工作流**：代码图层的代码在沙箱里跑，时间和内存都有上限，碰不到你的文件和网络。写在着色器图层
  和自定义效果里的 GLSL 只能读到传给它的贴图和数值；它在显卡上跑，没有时间上限。
- **字体**：插件自带 Inter、Bebas Neue、JetBrains Mono、EB Garamond（衬线）、Nunito（圆体）、Montserrat（宽体）、Kaushan Script（手写刷体）、Noto Sans SC（中文黑体）、Noto Serif SC（中文宋体）和 Long Cang（中文手写体），在每台机器上都一样。
  自己的字体文件（.ttf、.otf、.woff、.woff2）用 `font` 输入上的按钮上传，或者放进 ComfyUI 的 `input` 或 `input/fonts` 文件夹，
  列表里就会出现 `input:...` 的选项，两个后端画出来一样；装在系统里的字体把名字写进 `font_css` 就能用。
- **3D 阴影**：蒙皮、变形和镂空的物体投下的是精确的光线追踪阴影；双面物体两面都投影，和 three.js 一样。蒙皮和变形模型的阴影由 PyTorch
  计算，需要 CUDA 版 PyTorch；用其他版本时一帧要几秒。把 3D 场景（3D Scene）节点的 `ray_traced_shadows`
  设为 off，阴影就按绑定姿势画，速度恢复正常。
  3D 场景节点的 `engine: raycast` 用
  ComfyUI 自己的光线投射器画整个场景，结果和加载3D（Load 3D）的渲染网格（Render Mesh）一致。
- **内存**：渲染时最多保留 512 MB 解码后的素材和 256 MB 画好的图层。

## 许可

GPL-3.0。第三方代码、字体和着色器见 `THIRD_PARTY.md` 和 `licenses/`。示例素材（包括由 AI 模型生成的图片、视频和声音）见 `licenses/sample-media.md`。
