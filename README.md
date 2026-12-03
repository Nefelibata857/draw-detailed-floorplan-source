# 提升Deepseek等模型的CAD绘制能力

这是 WorkBuddy 技能 `draw-detailed-floorplan`。它能复用已有 DWG、DXF 或几何 JSON，也能从新参考图生成可编辑的 CAD 平面图。墙体、门窗、展柜和参观动线由本地脚本生成与检查。

## 安装

将仓库文件放入 `%USERPROFILE%\.workbuddy\skills\draw-detailed-floorplan`，在 WorkBuddy 的已安装技能列表中启用它。首次使用时，从该目录运行 `scripts\run.cmd install` 安装 Python 依赖。

## 本地验证

```powershell
.\scripts\run.cmd build .\assets\example.floorplan.json "$env:TEMP\workbuddy-floorplan-demo.dxf"
```

DWG 检查和转换需要本机 AutoCAD Core Console。转换结果是可在天正接手的 DWG 底图。天正原生墙和门窗的编辑流程见 [天正交付说明](references/tianzheng.md)。

正式出图使用 `scripts\run.cmd deliver`，先保存完整 Markdown、可编辑源数据和 DWG，再按需生成预览。按原图复刻时，可用 `compare-reference` 对齐指定范围并检查墙角、敞口、家具和文字。详细说明见 [原图复刻与验收](references/reference-reproduction.md)。

[技能入口](SKILL.md) · [几何输入规范](references/geometry.md) · [博物馆与展厅平面](references/public-plans.md)
