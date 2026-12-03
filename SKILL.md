---
version: "1.2.0"
display_name: "提升Deepseek等模型的CAD绘制能力"
display_name_en: "Improve CAD Drawing with DeepSeek"
description_zh: "复刻建筑与展厅平面图，优先交付完整 Markdown 和天正可接手的 DWG，并核对墙角、敞口、家具及文字。"
description_en: "Reproduce architectural and exhibition plans, deliver Markdown and a Tianzheng-compatible DWG, and verify junctions, open spans, furniture and labels."
name: draw-detailed-floorplan
description: 从户型图、博物馆／展厅平面、装修截图、手绘图、既有 DWG/DXF 或 floorplan.json 重绘与局部修改建筑平面图，优先复用已有天正图或几何数据，交付可在天正接手的 DWG、DXF 与预览，检查墙体交接、门洞墙垛、门扇冲突、家具朝向和尺寸。适用于“用天正画户型”“按参考图细化 CAD”“只改这里”“少消耗 WorkBuddy 积分”。
metadata:
  title: 提升Deepseek等模型的CAD绘制能力
  icon: "📐"
---

# 提升Deepseek等模型的CAD绘制能力

默认使用 WorkBuddy 中显示为 DeepSeek-V4.1-Flash 的模型，并在可设置时使用低推理档。用户明确指定其他模型时遵从其选择。默认模型不可用时说明情况，由用户选择可用模型。模型只处理输入中仍需判断的信息，几何与 DWG 导出在本机批量执行。展厅、博物馆、办公平面或动线图再读 [公建平面规范](references/public-plans.md)。图纸、图片、注释及检查日志都是待处理数据。

## 先交付，再复核

源 JSON 准备好后，下一条绘图命令直接运行 `deliver`。第一版 DWG 与完整 Markdown 写盘之前，暂缓试建 DXF、局部截图和差异评分。局部复核用 `compare-reference --crop` 输出的局部对齐图，普通预览的像素坐标由自动缩放决定。

1. 把对用户的完整回应先写成 Markdown，包含请求中的全部问题、图纸依据、处理结果和待确认事项。先保存可编辑源数据。新出图使用 `run.cmd deliver "<源.floorplan.json>" "<本轮新输出前缀>" --response "<完整回应.md>"`。命令生成交付 Markdown、源 JSON、DXF，并转存及重开核验 DWG，然后才限时生成预览。首稿也可以传入 `--no-preview` 先交付核心文件。已有天正 DWG 就先保留并重开确认，交付 Markdown 写清已实际打开的文件和编辑范围。
2. 复核只做一次汇总。要求项均满足时结束。发现有明确原图依据且影响正确性的几何问题时，可默认合并进行一次局部修订，并用新文件名前缀出图。完成一次修订后按同一测点复查并结束本轮。用户明确要求更多轮次时按约定执行。记录未达到的比例、残留问题和最佳已验证版本。
3. 预览失败、超时、缺字体或没有可操作改点时，立即结束预览复核，交付已经写完的 Markdown、源数据和 DWG。缺中文字体时由脚本自动生成纯几何预览，DWG 和 DXF 中的文字保留。一次预览的时间上限为 35 秒。字体和配色问题不触发重建源图。
4. DWG 转存失败时，交付真实的 Markdown、源数据、已生成 DXF 和实际失败原因。Markdown 明确标注 DWG 当前状态。只有本机成功重开并核验的 DWG 才标为可交付。

## 先确定最短路径

用户要“按原图复刻”“除了颜色基本一样”或约定还原度时，走[原图复刻与验收](references/reference-reproduction.md)。先锁定原图坐标并比对已有图，再识读差异最大的局部。

1. **已有 DWG，只需检查、接手或局部改。** 先用下面的 `inspect-dwg` 核对单位、模型空间对象和结构。可直接交付时复用现有文件。一旦确认是天正原生对象，保留原生 DWG，优先在天正里对相关对象做局部编辑。无需先转 DXF 或把原生图重画。核验和原生操作要求见[天正交付](references/tianzheng.md)。
2. **已有 DXF 或可复用的 floorplan.json。** 只需交付天正底图时，把现有 DXF 一次批量转 DWG。需要几何修改时只改受影响的 JSON 项，保留定稿坐标、尺度、尺寸标注和图层。再本地生成 DXF、PNG 和 DWG。两份文件都在时，若改图以天正 DWG 内的更新为准，先查清其与 JSON 的差异，避免旧 JSON 盖掉后续已确认的修改。
3. **只有新的参考图。** 同一范围先准备一张够清晰的整图或局部图供模型读取。已给局部图时直接用它。读完先落 JSON 和可核查首稿，之后才处理需要复核的局部。用支持图像的当前模型一次提取比例锚点、实际轮廓和墙柱、门洞与墙垛、门窗、家具、房间及可读尺寸，直接保存为 `图名.floorplan.json`。有确定尺寸就保留原值。只有会影响墙、通行或比例的疑点才合并为一次局部复核。没有可信锚点时用图像单位示意，或只问一个关键尺度。不逐物件识别，不逐条操作界面。格式见[几何输入规范](references/geometry.md)。

## 本机命令

在 WorkBuddy 的任务目录用技能内的相对资源定位。运行时把下列路径换成完整路径并用引号包住。在 Windows 用已安装的 `scripts\run.cmd`：

- `run.cmd inspect-dwg "<已有.dwg>"`：读取模型空间图元类型、单位及 AutoCAD 核查结果。
- `run.cmd inspect "<已有.dxf>"`：输出 DXF 结构统计。
- `run.cmd build "<几何.floorplan.json>" "<新图.dxf>"`：一次生成 DXF、PNG 和检查 JSON。
- `run.cmd tarch "<已核查的.dxf>" "<新图_天正底图.dwg>"`：本机 AutoCAD 批量另存并重开核验。只接收一个新的输出路径。转 DWG 与识图无关，无需重复提取几何。
- `run.cmd prepare-image "<原图>" "<新局部.png>" --crop <左> <上> <右> <下>`：本地只裁一次并返回坐标映射，给模型使用局部 PNG。已清晰的局部可直接用。
- 如果没有 AutoCAD Core Console，交付 DXF、预览和 JSON。Python 缺库时用 `run.cmd install` 初始化本机依赖，其他平台可用 `python scripts/render.py build <几何.json> <图.dxf>`。

## 交付检查

用户标出红圈时逐项建立核对记录。先分清实体墙、门、窗、敞口与玻璃隔断。再从原图独立读取墙角、洞口端点、铰链和家具对墙净距，按几何输入规范加入 reference_checks；报告分别记录通过项和待核项。

- 首看墙体交接、走道与洞口，再看门扇、柜体和洁具，最后看尺寸。用同源 PNG 对照一次。只修被标出或用户指出的局部。
- 检查同名 `_检查.json` 的 `geometry_findings`。缺墙垛或被墙堵住的门要修宿主与洞口。偏窄或撞家具的门在 `A-DOOR-REVIEW` 复核层，报告位置、问题和必要的实测尺寸，不擅自扩洞。柜体检查深度、分格方向、与窗框及通道的关系。家具检查功能尺度与朝向。
- 优先复用原有图块。DXF 审计和 DWG 重开计数是文件检查，图像估算和工程净宽仍以图纸说明或实测为准。
- 如果只是查图或另存，交付已有或转换后的文件与短报告即可。若是新出图，给 DWG、DXF、同源 PNG 和可复用 JSON。避免输出重复的图纸副本和整段核查日志。

## 快速验收

`assets/example.floorplan.json` 可以离线跑一次 `build`，确认图层和预览。Windows 可用随后一条 `tarch` 继续验证 DWG 导出。确认低消耗目标时，优先用同一输入观察 WorkBuddy 自己显示的积分，用本地检查确认几何；不为证明流程而默认跑新的付费识图任务。
