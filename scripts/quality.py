"""Check hosted openings and furniture against the actual wall solids."""
from itertools import combinations
from reference_checks import check_reference
from math import atan2, cos, degrees, hypot, pi, sin
from shapely.affinity import rotate
from public_geometry import item_shape, rotate_vector, route_point_and_tangent

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union


def line_parts(geometry):
    if geometry.geom_type == "LineString" and not geometry.is_empty:
        yield geometry
    for part in getattr(geometry, "geoms", ()):
        yield from line_parts(part)


def fit_door(door, walls, tolerance):
    h,c = door["hinge"],door["closed"]
    dx,dy = c[0]-h[0],c[1]-h[1]
    if min(abs(dx),abs(dy)) <= tolerance:
        return fit_axis_door(door,walls,tolerance)
    angle = degrees(atan2(dy,dx))
    fitted,problem = fit_axis_door({**door,"closed":(h[0]+hypot(dx,dy),h[1])},
                                   rotate(walls,-angle,origin=h),tolerance)
    if problem:
        return None,problem
    for key in ("hinge","closed"):
        x,y = fitted[key]
        x,y = rotate_vector(x-h[0],y-h[1],angle)
        fitted[key] = (x+h[0],y+h[1])
    return fitted,None


def fit_axis_door(door, walls, tolerance):
    """Accept a door only when both jambs are on a common wall axis."""
    h, c = door["hinge"], door["closed"]
    horizontal = abs(h[0]-c[0]) >= abs(h[1]-c[1])
    u, v = (0, 1) if horizontal else (1, 0)
    axis = (h[v]+c[v])/2
    start, end = sorted((h[u],c[u]))
    if end-start < 8 or abs(h[v]-c[v]) > tolerance:
        return None, "门洞宽度或方向无效"
    def xy(along, across):
        return (along, across) if horizontal else (across, along)

    def wall_axes(at, direction):
        choices = []
        for distance in (.7, 2, 4, 7):
            along = at + direction*distance
            probe = LineString([xy(along,axis-32), xy(along,axis+32)])
            for p in line_parts(walls.intersection(probe)):
                low, high = sorted((p.coords[0][v],p.coords[-1][v]))
                center = (low+high)/2
                if low <= axis+tolerance and high >= axis-tolerance and high-low >= 2:
                    if high-low > 25:
                        # Adjacent perpendicular walls or columns support a jamb too.
                        center = min(max(axis,low+1),high-1)
                    if abs(center-axis) <= tolerance:
                        choices.append((center, distance))
        return choices

    pairs = [(a,b,da,db) for a,da in wall_axes(start,-1) for b,db in wall_axes(end,1)
        if abs(a-b) <= tolerance]
    if not pairs:
        return None, "两侧找不到同轴墙垛，门弧未绘制"
    a,b,_,_ = min(pairs, key=lambda p: (abs(p[0]-p[1])+abs((p[0]+p[1])/2-axis)+.35*(p[2]+p[3])))
    fitted_axis = round((a+b)/2,3)
    ray = LineString([xy(start-8,fitted_axis),xy(end+8,fitted_axis)])
    spans = [sorted((part.coords[0][u],part.coords[-1][u])) for part in line_parts(walls.intersection(ray))]
    lefts = [hi for lo,hi in spans if abs(hi-start) <= 7]
    rights = [lo for lo,hi in spans if abs(lo-end) <= 7]
    if not lefts or not rights:
        return None, "门洞两端未接到墙边，门弧未绘制"
    left = min(lefts,key=lambda p:abs(p-start))
    right = min(rights,key=lambda p:abs(p-end))
    if right-left < 8 or walls.intersection(LineString([xy(left+.35,fitted_axis),xy(right-.35,fitted_axis)])).length > .75:
        return None, "洞口被墙体堵住，门弧未绘制"
    first, second = xy(left,fitted_axis), xy(right,fitted_axis)
    if h[u] > c[u]:
        first,second = second,first
    return {**door,"hinge":first,"closed":second}, None


def door_leaves(door):
    if door.get("kind") != "double":
        return (door,)
    h,c = door["hinge"],door["closed"]
    center = ((h[0]+c[0])/2,(h[1]+c[1])/2)
    return ({**door,"kind":"hinged","closed":center},
            {**door,"kind":"hinged","hinge":c,"closed":center})


def swing_area(door):
    if door.get("kind") == "double":
        return unary_union([swing_area(leaf) for leaf in door_leaves(door)])
    if door.get("kind") == "sliding":
        return None
    h,c = door["hinge"],door["closed"]
    radius = hypot(c[0]-h[0],c[1]-h[1])
    x,y = (c[0]-h[0])/radius,(c[1]-h[1])/radius
    dx,dy = {"up":(0,-1),"down":(0,1),"left":(-1,0),"right":(1,0)}[door["swing"]]
    turn = 1 if (-y*dx+x*dy)>0 else -1
    angle = atan2(y,x)
    return Polygon([h]+[(h[0]+radius*cos(angle+turn*pi*i/40),
                         h[1]+radius*sin(angle+turn*pi*i/40)) for i in range(21)])


def fixture_overlap(a,b):
    built_in = {"sink","sink-single","stove"}
    return ((a["type"] in built_in and b["type"] in {"cabinet","table"}) or
            (b["type"] in built_in and a["type"] in {"cabinet","table"}))


def review_close_diagonal_leaves(doors, findings):
    for (i,a),(j,b) in combinations(doors,2):
        if any(d.get("kind","hinged") != "hinged" for d in (a,b)):
            continue
        if {a["swing"],b["swing"]} not in ({"up","down"},{"left","right"}):
            continue
        h,c = a["hinge"],a["closed"]
        dx,dy = c[0]-h[0],c[1]-h[1]
        length = hypot(dx,dy)
        if min(abs(dx),abs(dy)) < length*.12:
            continue
        ux,uy = dx/length,dy/length
        relative = [(p[0]-h[0],p[1]-h[1]) for p in (b["hinge"],b["closed"])]
        if any(abs(-uy*x+ux*y)>2.25 for x,y in relative):
            continue
        start,end = sorted(x*ux+y*uy for x,y in relative)
        gap = max(start-length,-end)
        if 0 < gap <= min(end-start,length)*1.06:
            findings.append({"kind":"door-pair-review","index":i,"other":j,"at":h,
                             "message":"同轴相邻斜门向相反侧开，核对中间是否真实有墙垛，或同属一樘双扇门。"})
            a["_review"]=b["_review"]=True


def review_routes(data, walls, findings):
    interior = walls.buffer(-.6)
    if interior.is_empty:
        return
    for index,route in enumerate(data.get("routes",[]),1):
        points = route["points"]
        for segment,(a,b) in enumerate(zip(points,points[1:]),1):
            bulges = route.get("bulges",[])
            bulge = bulges[segment-1] if segment<=len(bulges) else 0
            if a==b:
                continue
            coords = [route_point_and_tangent(a,b,bulge,i/24)[0] for i in range(25)] if bulge else [a,b]
            if LineString(coords).intersection(interior).length > 2:
                findings.append({"kind":"route-wall","index":index,"segment":segment,"at":a,
                                 "message":"这段动线穿过墙体，核对原图路线与实际洞口。"})


def review_opening_conflicts(data, fitted, dropped, findings, tolerance):
    for index,door in enumerate(data.get("doors",[]),1):
        span = fitted.get(index,door)
        start,end = span["hinge"],span["closed"]
        dx,dy = end[0]-start[0],end[1]-start[1]
        length = hypot(dx,dy)
        if not length:
            continue
        ux,uy = dx/length,dy/length
        for j,window in enumerate(data.get("windows",[]),1):
            a,b = [(p[0]-start[0],p[1]-start[1]) for p in (window["a"],window["b"])]
            width = hypot(b[0]-a[0],b[1]-a[1])
            if not width or abs(ux*(b[1]-a[1])-uy*(b[0]-a[0])) > .17*width:
                continue
            centerline_tolerance = min(8,max(1.25,min(tolerance,window["width"]/2)))
            if max(abs(ux*y-uy*x) for x,y in (a,b)) > centerline_tolerance:
                continue
            lo,hi = sorted(ux*x+uy*y for x,y in (a,b))
            overlap = min(length,hi)-max(0,lo)
            if overlap < min(length,width)*.5 or overlap<2:
                continue
            findings.append({"kind":"opening-type-conflict","index":index,"window":j,"at":start,
                "door_drawn":index not in dropped,
                "overlap_ratio":round(overlap/min(length,width),3),
                "message":"同一墙轴上门与窗共占洞口，核对原图并保留一种经确认的对象。"})
            if index in fitted:
                fitted[index]["_review"]=True


def check_geometry(data, wall):
    tolerance = min(7.0, max(1.5, float(data.get("jamb_tolerance", 4))))
    findings = []
    doors = []
    numbered = []
    items = data.get("items",[])
    shapes = [item_shape(item) for item in items]
    for i,door in enumerate(data.get("doors",[]),1):
        fitted, problem = fit_door(door,wall,tolerance)
        if problem:
            findings.append({"kind":"door-host","index":i,"at":door["hinge"],"message":problem})
            continue
        scale = data.get("scale")
        if scale and door.get("role") not in {"cabinet", "panel", "fixture"}:
            factor = scale["mm"]/hypot(scale["b"][0]-scale["a"][0],scale["b"][1]-scale["a"][1])
            width = round(hypot(fitted["closed"][0]-fitted["hinge"][0],
                                fitted["closed"][1]-fitted["hinge"][1])*factor)
            if width < 650:
                findings.append({"kind":"door-width","index":i,"at":door["hinge"],"width_mm":width,
                                 "message":"洞口偏窄，保留原位置并标复核，确认是否为通行门"})
                fitted["_review"] = True
        swing = swing_area(fitted)
        if swing is not None:
            if swing.intersection(wall.buffer(-1)).area > swing.area*.07:
                findings.append({"kind":"door-wall","index":i,"at":door["hinge"],"message":"门扇扫进墙体，门弧未绘制"})
                continue
            collisions = [j for j,shape in enumerate(shapes,1) if swing.intersection(shape).area > min(swing.area,shape.area)*.13]
            if collisions:
                findings.append({"kind":"door-furniture","index":i,"at":door["hinge"],"items":collisions,"message":"门扇与设施冲突，门弧加画在待复核层"})
                fitted["_review"] = True
        doors.append(fitted)
        numbered.append((i,fitted))
    fitted_by_index = dict(numbered)
    dropped = set(range(1,len(data.get("doors",[]))+1))-fitted_by_index.keys()
    review_opening_conflicts(data,fitted_by_index,dropped,findings,tolerance)
    review_close_diagonal_leaves(numbered,findings)
    review_routes(data,wall,findings)
    check_reference(data,wall,doors,findings)
    for i,(item,shape) in enumerate(zip(items,shapes)):
        overlap = wall.intersection(shape).area
        if overlap > shape.area*.08:
            findings.append({"kind":"item-wall","index":i+1,"type":item["type"],"at":(item["center"] if "center" in item else item["box"][:2]),"message":"家具与墙体重叠"})
        for j in range(i):
            if fixture_overlap(item,items[j]):
                continue
            common = shape.intersection(shapes[j]).area
            if common > min(shape.area,shapes[j].area)*.18:
                findings.append({"kind":"item-item","index":i+1,"type":item["type"],"other":j+1,"at":(item["center"] if "center" in item else item["box"][:2]),"message":"家具位置重叠"})
    return doors, findings
