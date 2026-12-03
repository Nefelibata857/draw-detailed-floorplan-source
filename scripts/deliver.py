"""Write the response and verified drawings before attempting an optional preview."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def run(script, *args, timeout):
    command = [sys.executable, str(Path(__file__).with_name(script)), *map(str, args)]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(command, capture_output=True, timeout=timeout, env=env)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip()[-1000:]
                           or f"{script} exited with code {result.returncode}")
    return json.loads(result.stdout.splitlines()[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["deliver"])
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, help="New output prefix without the DWG extension")
    parser.add_argument("--response", required=True, type=Path)
    parser.add_argument("--no-preview", action="store_true")
    args = parser.parse_args()
    response = args.response.read_text(encoding="utf-8-sig").strip()
    if not response:
        parser.error("--response must contain the complete task response.")
    prefix = str(args.output.resolve())
    source, dxf, dwg, preview, report, markdown = [Path(prefix + ending) for ending in
        (".floorplan.json", ".dxf", ".dwg", "_预览.png", "_检查.json", "_交付.md")]
    if any(path.exists() for path in (dxf, dwg, preview, report, markdown)):
        parser.error("Use a new output prefix for each revision.")
    same_source = args.source.resolve(strict=True) == source
    if source.exists() and not same_source:
        parser.error("Output source JSON already exists.")
    markdown.parent.mkdir(parents=True, exist_ok=True)

    def publish(status, preview_status, files):
        links = "\n".join(f"- [{path.name}](<{path.name}>)" for path in files if path.is_file())
        temporary = markdown.with_suffix(".pending.md")
        temporary.write_text(f"{response}\n\n## 交付状态\n\n{status}\n\n{links}\n\n{preview_status}\n", encoding="utf-8")
        temporary.replace(markdown)

    files = (source, dxf, dwg, report, preview)
    publish("正在生成 CAD 文件。", "预览待处理。", files)
    try:
        if not same_source:
            shutil.copyfile(args.source, source)
        run("render.py", "build", source, dxf, "--no-preview", timeout=90)
        verified = run("cad_delivery.py", "tarch", dxf, dwg, timeout=105)
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as error:
        publish(f"DWG 交付失败。{error}", "已跳过预览。", files)
        raise SystemExit(str(error))

    inspection = json.loads(report.read_text(encoding="utf-8"))
    checks = inspection["reference_checks"]
    status = (f"DWG 已在 AutoCAD 重开，审计错误 {verified['cad_audit_errors']} 项。"
              f"参照检查通过 {checks['passed']}/{checks['total']}，几何发现 {len(inspection['geometry_findings'])} 项。")
    publish(status, "已跳过预览。" if args.no_preview else "核心交付已生成，预览待处理。", files)
    preview_state = "skipped"
    if not args.no_preview:
        try:
            preview_state = run("render.py", "preview", dxf, preview, timeout=35)["preview_status"]
            preview_message = ("字形覆盖不足，PNG 仅显示几何，DWG 与 DXF 保留文字。"
                               if preview_state == "geometry-only" else "PNG 预览已生成。")
        except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError):
            preview_state = "failed"
            preview.with_suffix(".pending.png").unlink(missing_ok=True)
            preview_message = "预览渲染失败或超时。请直接打开 DWG 或 DXF。"
        inspection["preview_status"] = preview_state
        if preview.is_file():
            inspection["preview"] = preview.name
        report.write_text(json.dumps(inspection, ensure_ascii=False, indent=2), encoding="utf-8")
        publish(status, preview_message, files)
    print(json.dumps({"markdown": str(markdown), "dwg": str(dwg), "preview_status": preview_state},
                     ensure_ascii=True))


if __name__ == "__main__":
    main()
