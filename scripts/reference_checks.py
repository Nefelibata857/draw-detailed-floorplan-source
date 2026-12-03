"""Compare rendered walls and openings with independently measured reference points."""
from math import hypot, isfinite

from shapely.geometry import LineString, Point
from shapely.ops import unary_union

from public_geometry import item_shape


def coord(p):
    if len(p) != 2 or any(not isinstance(v,(int,float)) or not isfinite(v) for v in p):
        raise ValueError("Reference coordinates must be finite [x,y] points.")
    return tuple(p)


def positive(value):
    if not isinstance(value,(int,float)) or not isfinite(value) or value <= 0:
        raise ValueError("Reference clearance and tolerance must be positive.")
    return value


def opening_issue(check, doors, windows):
    a,b=coord(check["a"]),coord(check["b"])
    tol=positive(check["tolerance"])
    if hypot(b[0]-a[0],b[1]-a[1])<=2*tol:
        raise ValueError("Reference opening is too short for this tolerance.")
    window=check["kind"]=="window"
    labels=("a","b") if window else ("hinge","closed")
    def within(p,q):
        return hypot(p[0]-q[0],p[1]-q[1])<=tol
    matches=[]
    for obj in windows if window else doors:
        x,y=(obj[k] for k in labels)
        if (within(a,x) and within(b,y)) or (not check.get("hinge_at_a") and within(a,y) and within(b,x)):
            matches.append(obj)
    if not matches:
        return "原图洞口两端或铰链与出图不匹配。"
    if not any(("door_kind" not in check or obj.get("kind","hinged")==check["door_kind"])
               and ("swing" not in check or obj.get("swing")==check["swing"]) for obj in matches):
        return "洞口位置匹配，但门型或开启方向与原图不一致。"
    return None


def wall_issue(check, wall):
    solid=wall.buffer(-positive(check.get("clearance",.35)))
    if check["kind"]=="wall-run":
        start=coord(check["a"])
        ends=[coord(check["b"])]
    else:
        start=coord(check["at"])
        ends=[coord(p) for p in check["arms"]]
        if len(ends)<2:
            raise ValueError("A junction needs at least two wall arms.")
    if any(p==start for p in ends):
        raise ValueError("Reference wall points must be distinct.")
    if any(not solid.covers(LineString([start,p])) for p in ends):
        return "原图应连续的墙段在出图中断开、错位或未接到拐角。"
    if any(not solid.covers(Point(coord(p))) for p in check.get("inside",[])):
        return "墙肢已相接，但原图要求填满的墙角仍有局部缺块。"
    if any(wall.covers(Point(coord(p))) for p in check.get("outside",[])):
        return "原图墙角外应留空的位置被墙体占用。"
    return None


def open_span_issue(check, data, wall, doors):
    axis=LineString([coord(check["a"]),coord(check["b"])])
    tol=positive(check["tolerance"])
    if axis.length<=2*tol:
        raise ValueError("Open span is too short for this tolerance.")
    if axis.intersection(wall.buffer(-.25)).length>axis.length*.10:
        return "原图敞口被实体墙占据。"
    openings=[LineString([door["hinge"],door["closed"]]) for door in doors]
    openings.extend(LineString([window["a"],window["b"]]) for window in data.get("windows",[]))
    if any(axis.intersection(opening.buffer(tol)).length>axis.length*.30 for opening in openings):
        return "原图敞口被误画为门或窗。"
    paths=[LineString(detail["points"]) for detail in data.get("details",[])
           if detail.get("layer")=="surface" and detail.get("kind","path")=="path"
           and len(detail.get("points",[]))>=2]
    band=unary_union(paths).buffer(tol)
    for endpoints in check["edges"]:
        edge=LineString([coord(p) for p in endpoints])
        if edge.length<=2*tol:
            raise ValueError("Open span edge is too short for this tolerance.")
        if edge.intersection(band).length<edge.length*.85:
            return "原图敞口的细边缺失或位置偏离。"
    return None


def glass_issue(check, data, wall):
    axis=LineString([coord(check["a"]),coord(check["b"])])
    tol=positive(check["tolerance"])
    if axis.length<=2*tol:
        raise ValueError("Reference glass span is too short for this tolerance.")
    if axis.intersection(wall.buffer(-.25)).length>axis.length*.20:
        return "原图是玻璃隔断，出图却有实体墙占据这段位置。"
    paths=[LineString(d["points"]) for d in data.get("details",[])
           if d.get("layer")=="glass" and d.get("kind","path")=="path" and len(d.get("points",[]))>=2]
    band=unary_union(paths).buffer(tol)
    if axis.intersection(band).length<axis.length*.8:
        return "原图玻璃隔断缺失、位置偏离，或被画成了另一类对象。"
    return None


def find_item(check, data, anchor):
    radius=positive(check.get("search_radius",24))
    candidates=[]
    for item in data.get("items",[]):
        if item["type"]!=check["item_type"]:
            continue
        shape=item_shape(item)
        distance=shape.distance(anchor)
        if distance<=radius:
            candidates.append((distance,item,shape))
    candidates.sort(key=lambda candidate:candidate[0])
    if not candidates:
        return None,None,"验收点附近没有找到原图指定类型。"
    if len(candidates)>1 and candidates[1][0]-candidates[0][0]<.75:
        return None,None,"有多件同类图元接近验收点，需补精确位置。"
    return candidates[0][1],candidates[0][2],None


def footprint_issue(check, data):
    x0,y0,x1,y1=check["box"]
    a,b=coord((x0,y0)),coord((x1,y1))
    if a[0]>=b[0] or a[1]>=b[1]:
        raise ValueError("Reference footprint must have positive width and height.")
    anchor=Point(coord(check["at"]))
    tol=positive(check["tolerance"])
    item,shape,problem=find_item(check,data,anchor)
    if problem:
        return problem
    if any(abs(actual-expected)>tol for actual,expected in zip(shape.bounds,(*a,*b))):
        return f"图元外包范围 {tuple(round(v,2) for v in shape.bounds)} 与原图不符。"
    if "rotation" in check and item.get("rotation",0)!=check["rotation"]:
        return "外包范围匹配，朝向与原图不符。"
    return None


def clearance_issue(check, data):
    anchor=Point(coord(check["at"]))
    face=LineString([coord(p) for p in check["boundary"]])
    if len(face.coords)!=2 or face.length==0:
        raise ValueError("Furniture clearance needs two distinct face points.")
    low,high=check["range"]
    if any(not isinstance(n,(int,float)) or not isfinite(n) for n in (low,high)) or not 0<=low<=high:
        raise ValueError("Furniture clearance range must be ordered and nonnegative.")
    _,shape,problem=find_item(check,data,anchor)
    if problem:
        return problem,None
    actual=shape.distance(face)
    if not low<=actual<=high:
        return f"家具轮廓到指定面的净距为 {actual:.2f}，原图验收范围为 {low}–{high}（图像单位）。",round(actual,2)
    return None,None


def label_issue(check, data):
    anchor=Point(coord(check["at"]))
    tolerance=positive(check["tolerance"])
    for label in data.get("labels",[]):
        x,y=coord(label["at"])
        if label["text"]!=check["text"] or anchor.distance(Point(x,y))>tolerance:
            continue
        if "subtitle" in check and label.get("subtitle")!=check["subtitle"]:
            continue
        if "subtitle_at" in check:
            expected=Point(coord(check["subtitle_at"]))
            actual=Point(coord(label.get("subtitle_at",(x,y+10))))
            if actual.distance(expected)>tolerance:
                continue
        return None
    return "原图文字缺失，或主标题／副标题的内容、落点不匹配。"


def check_reference(data, wall, doors, findings):
    for i,check in enumerate(data.get("reference_checks",[]),1):
        kind=check["kind"]
        measured=None
        if kind in {"junction","wall-run"}:
            problem=wall_issue(check,wall)
        elif kind in {"door","window"}:
            problem=opening_issue(check,doors,data.get("windows",[]))
        elif kind=="glass":
            problem=glass_issue(check,data,wall)
        elif kind=="open-span":
            problem=open_span_issue(check,data,wall,doors)
        elif kind=="furniture-clearance":
            problem,measured=clearance_issue(check,data)
        elif kind=="item-footprint":
            problem=footprint_issue(check,data)
        elif kind=="label":
            problem=label_issue(check,data)
        else:
            raise ValueError(f"Unsupported reference check: {kind}")
        if problem:
            item={"kind":"reference-"+kind,"index":i,"region":str(check.get("label",i)),
                  "at":coord(check["at"] if "at" in check else check["a"]),"message":problem}
            if measured is not None:
                item["clearance"]=measured
            findings.append(item)
