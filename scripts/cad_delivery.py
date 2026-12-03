"""Inspect DWG entities and make a Tianzheng-compatible DWG with local AutoCAD."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import winreg

COMMON = set("""ARC ATTDEF CIRCLE DIMENSION ELLIPSE HATCH INSERT LEADER LINE
LWPOLYLINE MULTILEADER MTEXT POINT POLYLINE REGION SOLID SPLINE TEXT VIEWPORT
WIPEOUT XLINE RAY IMAGE 3DFACE ACAD_TABLE MLINE""".split())
SCAN = r"""(progn
(setq wb-s (ssget "_X" '((410 . "Model"))) wb-counts nil)
(if wb-s (repeat (setq wb-i (sslength wb-s))
(setq wb-t (cdr (assoc 0 (entget (ssname wb-s (setq wb-i (1- wb-i))))))
      wb-old (assoc wb-t wb-counts))
(if wb-old
(setq wb-counts (subst (cons wb-t (1+ (cdr wb-old))) wb-old wb-counts))
(setq wb-counts (cons (cons wb-t 1) wb-counts)))))
(foreach wb-p wb-counts (princ (strcat "\nWB_ENTITY=" (car wb-p) ":" (itoa (cdr wb-p)))))
(princ (strcat "\nWB_INSUNITS=" (itoa (getvar "INSUNITS")))) (princ "\nWB_SCAN_DONE") (princ))"""


def find_console():
    override = os.environ.get("WORKBUDDY_ACCORECONSOLE")
    if override:
        candidate = Path(override)
        if candidate.name.lower() == "accoreconsole.exe" and candidate.is_file():
            return candidate
        raise ValueError("WORKBUDDY_ACCORECONSOLE 必须指向现有的 accoreconsole.exe。")
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r"SOFTWARE\Autodesk\AutoCAD") as root:
            versions = [winreg.EnumKey(root,i) for i in range(winreg.QueryInfoKey(root)[0])]
            versions.sort(key=lambda name: tuple(map(int,re.findall(r"\d+",name))), reverse=True)
            for version in versions:
                with winreg.OpenKey(root,version) as branch:
                    for i in range(winreg.QueryInfoKey(branch)[0]):
                        with winreg.OpenKey(branch,winreg.EnumKey(branch,i)) as product:
                            try:
                                home = winreg.QueryValueEx(product,"AcadLocation")[0]
                            except FileNotFoundError:
                                continue
                        candidate = Path(home)/"accoreconsole.exe"
                        if candidate.is_file():
                            return candidate
    except FileNotFoundError:
        pass
    raise FileNotFoundError("未找到 AutoCAD Core Console。可交付 DXF，或设置 WORKBUDDY_ACCORECONSOLE。")


def scan(console,directory,source,convert=False):
    drawing = directory/("input"+source.suffix.lower())
    shutil.copyfile(source,drawing)
    script = directory/"process.scr"
    commands = [" ".join(line.strip() for line in SCAN.splitlines()), "_AUDIT", "_N"]
    if convert:
        commands += ["_SAVEAS", "2018", "output.dwg"]
    script.write_text("\n".join(commands)+"\n",encoding="ascii")
    env = dict(os.environ)
    if not env.get("TMP","").strip():
        env["TMP"] = tempfile.gettempdir()
    proc = subprocess.run([str(console),"/i",str(drawing),"/s",str(script),"/l","en-US"],
                          cwd=directory, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=45, creationflags=subprocess.CREATE_NO_WINDOW)
    raw = proc.stdout
    codec = "utf-16-le" if raw.startswith(b"\xff\xfe") or b"\x00" in raw[:128] else "mbcs"
    log = raw.decode(codec,errors="replace")
    units = re.search(r"(?m)^WB_INSUNITS=(\d+)\s*$",log)
    audit = re.search(r"(?:共发现\s*(\d+)\s*个错误|Total errors found\s*(?::|=)?\s*(\d+))",log,re.I)
    if proc.returncode or not units or not audit or not re.search(r"(?m)^WB_SCAN_DONE\s*$",log):
        raise RuntimeError("AutoCAD 未完成图元统计或核查。\n"+"\n".join(log.splitlines()[-16:]))
    counts = Counter({k:int(v) for k,v in re.findall(r"(?m)^WB_ENTITY=([^:\r\n]+):(\d+)\s*$",log)})
    other = sorted(set(counts)-COMMON)
    return {"units":int(units.group(1)), "model_entities":sum(counts.values()),
            "entity_types":dict(sorted(counts.items())), "other_entity_types":other,
            "has_proxy_entities":any("PROXY" in name.upper() for name in other),
            "cad_audit_errors":int(audit.group(1) or audit.group(2))}


def main():
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="action",required=True)
    delivery = subs.add_parser("tarch")
    delivery.add_argument("input",type=Path)
    delivery.add_argument("output",type=Path)
    subs.add_parser("inspect-dwg").add_argument("input",type=Path)
    args = parser.parse_args()
    src = args.input.resolve(strict=True)
    convert = args.action == "tarch"
    if src.suffix.lower() != (".dxf" if convert else ".dwg"):
        parser.error("tarch 接受 DXF，inspect-dwg 接受 DWG。")
    if convert:
        out = args.output.resolve()
        if out.suffix.lower() != ".dwg" or out.exists():
            parser.error("请指定一个新的 DWG 输出路径。")
    console = find_console()
    # The AutoCAD process can briefly retain a handle after its audit has completed.
    with tempfile.TemporaryDirectory(prefix="workbuddy-cad-",ignore_cleanup_errors=True) as temp:
        folder = Path(temp)
        result = scan(console,folder,src,convert)
        if convert:
            if result["cad_audit_errors"] or not result["model_entities"]:
                raise RuntimeError(f"源图须通过核查并包含模型空间图元：{result}")
            saved = folder/"output.dwg"
            if not saved.is_file() or saved.stat().st_size < 1024:
                raise RuntimeError("AutoCAD 2018 格式 DWG 保存失败。")
            reopened = scan(console,folder,saved)
            if reopened != result:
                raise RuntimeError(f"DWG 重开后的核查结果或图元统计不一致：{reopened}")
            out.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".workbuddy-cad-",dir=out.parent) as delivery:
                ready = Path(delivery)/"drawing.dwg"
                shutil.copyfile(saved,ready)
                os.rename(ready,out)
            result.update(dwg=str(out),delivery_kind="tianzheng-compatible-underlay")
    print(json.dumps(result,ensure_ascii=True,separators=(",",":")))


if __name__ == "__main__":
    main()
