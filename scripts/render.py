"""Render measured image geometry to native 2D DXF and a matching preview."""
import argparse
from collections import Counter
import json
from math import atan2, degrees, hypot, isfinite
from pathlib import Path

import ezdxf

from ezdxf.enums import TextEntityAlignment
from shapely.geometry import GeometryCollection, Polygon, box
from shapely.ops import unary_union
from quality import check_geometry, door_leaves
from public_geometry import curved_wall, oriented_item, route_point_and_tangent, three_point_arc

LAYERS = {
    "void": ("A-VOID", (105, 117, 125), 18),
    "route": ("A-CIRCULATION", (171, 53, 37), 25),
    "exhibit": ("A-EXHIBIT", (96, 77, 130), 18),
    "ceiling": ("A-CEILING", (85, 108, 127), 18),
    "wall": ("A-WALL", (35, 40, 44), 35),
    "poche": ("A-WALL-FILL", (83, 89, 93), 18),
    "glass_review": ("A-GLAZING-REVIEW", (162, 88, 31), 25),
    "glass": ("A-GLAZING", (52, 102, 115), 25),
    "door": ("A-DOOR", (122, 83, 46), 25),
    "review": ("A-DOOR-REVIEW", (169, 79, 38), 25),
    "furniture": ("A-FURN", (75, 74, 67), 18),
    "cabinet": ("A-CABINET", (128, 103, 65), 18),
    "fixture": ("A-FIXTURE", (65, 105, 100), 18),
    "surface": ("A-SURFACE", (152, 149, 138), 13),
    "outline": ("A-DETAIL", (68, 75, 78), 18),
    "label": ("A-TEXT", (35, 40, 44), 18),
    "dim": ("A-DIM-REFERENCE", (60, 68, 74), 13),
    "estimated": ("A-DIM-APPROX", (158, 99, 51), 13),
}
EXHIBIT = {"display-case", "pedestal", "bench"}
CABINET = {"cabinet", "laundry"}
FIXTURE = {"sink", "sink-single", "toilet", "shower", "shower-open", "tub", "stove"}
SYMBOLS = CABINET | FIXTURE | EXHIBIT | {
    "bed", "sofa", "armchair", "dining-round", "table", "chair", "plant"
}
DIRECTIONS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}


def point(value):
    if len(value) != 2 or not all(isinstance(v, (int, float)) and isfinite(v) for v in value):
        raise ValueError(f"Invalid point: {value}")
    return tuple(value)


def rectangle(value):
    x0, y0, x1, y1 = value
    point((x0, y0))
    point((x1, y1))
    if x0 >= x1 or y0 >= y1:
        raise ValueError(f"Expected a non-empty [left, top, right, bottom]: {value}")
    return x0, y0, x1, y1


def distance(a, b):
    return hypot(b[0]-a[0], b[1]-a[1])


def offset(a, v, distance):
    return a[0]+v[0]*distance, a[1]+v[1]*distance


def attrib(layer):
    return {"layer": LAYERS[layer][0]}


def centered(layout, text, xy, height, layer="label"):
    entity = layout.add_text(str(text), height=height, dxfattribs={**attrib(layer), "style": "PLAN-CJK"})
    entity.set_placement(xy, align=TextEntityAlignment.MIDDLE_CENTER)


def add_symbol(block, kind, w, h, module_breaks=None):
    """Build symbols with internal outlines in block-local CAD coordinates."""
    def line(a, b):
        block.add_line((a[0]*w, -a[1]*h), (b[0]*w, -b[1]*h))

    def poly(vertices, close=False):
        block.add_lwpolyline([(x*w, -y*h) for x, y in vertices], close=close)

    def rect(x0, y0, x1, y1):
        poly([(x0,y0),(x1,y0),(x1,y1),(x0,y1)], True)

    def rounded(x0, y0, x1, y1, radius=.08):
        r = radius * min((x1-x0)*w,(y1-y0)*h)
        dx,dy = r/w,r/h
        corner = -.4142135624
        points = [(x0+dx,y0,0),(x1-dx,y0,corner),(x1,y0+dy,0),(x1,y1-dy,corner),
                  (x1-dx,y1,0),(x0+dx,y1,corner),(x0,y1-dy,0),(x0,y0+dy,corner)]
        block.add_lwpolyline([(x*w,-y*h,b) for x,y,b in points],format="xyb",close=True)

    def oval(cx, cy, rx, ry):
        rx, ry = rx*w, ry*h
        major = (rx, 0) if rx >= ry else (0, ry)
        block.add_ellipse((cx*w,-cy*h), major_axis=major, ratio=min(rx,ry)/max(rx,ry))

    if kind == "pedestal":
        oval(.5,.5,.50,.50)
        oval(.5,.5,.40,.40)
    elif kind == "display-case":
        rect(0,0,1,1)
        rect(.09,.13,.91,.87)
    elif kind == "bench":
        rounded(0,0,1,1,.12)
        line((.10,.50),(.90,.50))
    elif kind == "dining-round":
        oval(.5,.5,.40,.40)
        oval(.5,.5,.35,.35)
    elif kind == "plant":
        oval(.5,.5,.29,.29)
        oval(.5,.5,.40,.40)
        for dx, dy in [(-.3,-.3),(.3,-.3),(-.3,.3),(.3,.3),(0,.43),(.43,0),(0,-.43),(-.43,0)]:
            line((.5,.5),(.5+dx,.5+dy))
            oval(.5+dx,.5+dy,.10,.10)
    elif kind == "toilet":
        rect(.17,.02,.83,.28)
        oval(.5,.59,.34,.37)
        oval(.5,.59,.22,.25)
        oval(.5,.14,.04,.04)
    elif kind == "tub":
        oval(.5,.5,.48,.48)
        oval(.5,.5,.38,.40)
        oval(.5,.21,.045,.055)
    elif kind == "sink-single":
        rounded(0,0,1,1,.06)
        oval(.55,.51,.04,.06)
        line((.03,.5),(.24,.5))
        oval(.03,.5,.03,.06)
    elif kind == "shower-open":
        rect(.35,.11,.65,.27)
        line((.5,0),(.5,.19))
        oval(.5,.46,.03,.02)
    else:
        if kind in {"sofa", "armchair", "chair", "bed", "table"}:
            rounded(0,0,1,1,.10 if kind in {"sofa", "armchair", "chair"} else .04)
        else:
            rect(0,0,1,1)
        if kind == "bed":
            rect(.04,.06,.96,.97)
            rect(.10,.11,.47,.28)
            rect(.53,.11,.90,.28)
            line((.04,.34),(.96,.34))
            line((.04,.72),(.96,.72))
            line((.04,.78),(.96,.78))
        elif kind in {"sofa", "armchair", "chair"}:
            rounded(.13,.20,.87,.91,.13)
            line((0,.20),(1,.20))
            if kind == "sofa":
                for x in (1/3, 2/3):
                    line((x,.21),(x,.90))
        elif kind == "table":
            rect(.07,.08,.93,.92)
        elif kind == "cabinet":
            if module_breaks is None:
                count = max(1, min(18, round(w / max(h*0.8, 1))))
                module_breaks = [index/count for index in range(1,count)]
            stops = (0, *module_breaks, 1)
            for i, (xa, xb) in enumerate(zip(stops, stops[1:])):
                if i:
                    line((xa,0),(xa,1))
                line((xa,0),(xb,1))
                line((xa,1),(xb,0))
        elif kind == "sink":
            for x in (.09,.53):
                rect(x,.20,x+.36,.85)
                oval(x+.18,.54,.04,.07)
            oval(.49,.10,.06,.06)
        elif kind == "stove":
            for x in (.28,.72):
                for y in (.28,.72):
                    oval(x,y,.12,.12)
                    oval(x,y,.075,.075)
        elif kind == "shower":
            line((0,0),(1,1))
            line((1,0),(0,1))
            oval(.5,.5,.09,.09)
        elif kind == "laundry":
            oval(.5,.56,.32,.32)
            oval(.5,.56,.25,.25)
            line((.08,.20),(.92,.20))


class Plan:
    def __init__(self, data):
        self.data = data
        self.origin = point(data.get("origin", [0, 0]))
        scale = data.get("scale")
        if scale:
            length = distance(point(scale["a"]), point(scale["b"]))
            mm = scale["mm"]
            if length <= 0 or not isfinite(mm) or mm <= 0:
                raise ValueError("Scale needs a positive measurement and distinct anchors.")
            self.factor = mm / length
        else:
            self.factor = 1
        self.doc = ezdxf.new("R2013", setup=True)
        self.doc.units = 4 if scale else 0
        if self.data.get("routes"):
            self.doc.linetypes.new("PLAN-FLOW", dxfattribs={
                "description":"Tour path", "pattern":[15*self.factor,10*self.factor,-5*self.factor]})
        self.doc.header["$MEASUREMENT"] = int(bool(scale))
        self.model = self.doc.modelspace()
        self.blocks = {}
        self.dimension_witnesses = set()
        for name, rgb, width in LAYERS.values():
            layer = self.doc.layers.new(name, dxfattribs={"lineweight": width})
            layer.rgb = rgb
        self.doc.styles.new("PLAN-CJK", dxfattribs={"font": "simhei.ttf"})
        self.doc.dimstyles.new("PLAN-DIM", dxfattribs={
            "dimtxt": self.factor*7, "dimasz": self.factor*3, "dimexe": self.factor*4,
            "dimexo": self.factor*2, "dimgap": self.factor*2, "dimdec": 0, "dimtad": 1,
            "dimtxsty": "PLAN-CJK", "dimlwd": 13, "dimlwe": 13,
        })

    def xy(self, pos):
        x, y = point(pos)
        return (x-self.origin[0])*self.factor, (self.origin[1]-y)*self.factor

    def path(self, points, layer, close=False):
        if len(points) < (3 if close else 2):
            raise ValueError(f"Not enough vertices in {layer}.")
        self.model.add_lwpolyline([self.xy(pos) for pos in points], close=close, dxfattribs=attrib(layer))

    def line(self, a, b, layer):
        self.model.add_line(self.xy(a), self.xy(b), dxfattribs=attrib(layer))

    def draw_walls(self):
        parts = []
        for vertices in self.data.get("walls", []):
            wall = box(*rectangle(vertices)) if len(vertices) == 4 and isinstance(vertices[0], (int,float)) else Polygon([point(v) for v in vertices])
            if not wall.is_valid or wall.area <= 0:
                raise ValueError(f"Invalid wall polygon: {vertices}")
            parts.append(wall)
        parts.extend(curved_wall(spec) for spec in self.data.get("curved_walls", []))
        if not parts:
            if self.data.get("sheet_type") in {"circulation", "ceiling", "furniture"} and not self.data.get("doors"):
                return GeometryCollection()
            raise ValueError("A floor plan needs wall geometry. Use sheet_type for a reference overlay.")
        union = unary_union(parts)
        tolerance = min(1.5, max(0.0, float(self.data.get("wall_join_tolerance", .7))))
        if tolerance:
            union = union.buffer(tolerance, join_style=2).buffer(-tolerance, join_style=2)
        polygons = [union] if union.geom_type == "Polygon" else union.geoms
        for polygon in polygons:
            hatch = self.model.add_hatch(dxfattribs=attrib("poche"))
            hatch.set_solid_fill(style=0, rgb=LAYERS["poche"][1])
            for i, ring in enumerate((polygon.exterior, *polygon.interiors)):
                vertices = list(ring.coords)[:-1]
                hatch.paths.add_polyline_path([self.xy(pos) for pos in vertices], is_closed=True, flags=1 if i == 0 else 0)
                self.path(vertices, "wall", True)
        return union

    def draw_window(self, window, review=False):
        layer = "glass_review" if review else "glass"
        a, b = point(window["a"]), point(window["b"])
        length = distance(a, b)
        width = window["width"]
        panels = window.get("panels", 1)
        if length <= 0 or width <= 0 or not isinstance(panels,int) or not 1 <= panels <= 30:
            raise ValueError(f"Invalid window: {window}")
        unit = ((b[0]-a[0])/length, (b[1]-a[1])/length)
        normal = (-unit[1], unit[0])
        depth = width/2
        self.path([offset(a,normal,-depth),offset(b,normal,-depth),offset(b,normal,depth),offset(a,normal,depth)],layer, True)
        for factor in (-.2,.2):
            self.line(offset(a,normal,width*factor),offset(b,normal,width*factor),layer)
        for i in range(1,panels):
            center = offset(a,unit,length*i/panels)
            self.line(offset(center,normal,-depth),offset(center,normal,depth),layer)

    def draw_door(self, door):
        for leaf in door_leaves(door):
            self.draw_door_leaf(leaf)

    def draw_door_leaf(self, door):
        layer = "review" if door.get("_review") else "door"
        hinge, closed = point(door["hinge"]), point(door["closed"])
        length = distance(hinge, closed)
        if length <= 0:
            raise ValueError(f"Invalid door: {door}")
        u = ((closed[0]-hinge[0])/length,(closed[1]-hinge[1])/length)
        normal = (-u[1],u[0])
        if door.get("kind", "hinged") == "sliding":
            for start, end, gap in [(0,.57,-1.4),(.43,1,1.4)]:
                a = offset(offset(hinge,u,start*length),normal,gap)
                b = offset(offset(hinge,u,end*length),normal,gap)
                self.line(a,b,layer)
            return
        desired = DIRECTIONS[door["swing"]]
        sign = normal[0]*desired[0]+normal[1]*desired[1]
        if abs(sign) < .4:
            raise ValueError(f"Door swing is parallel to its closed leaf: {door}")
        opened = offset(hinge,normal,length if sign > 0 else -length)
        self.line(hinge,opened,layer)
        c, a, b = self.xy(hinge), self.xy(closed), self.xy(opened)
        angles = [degrees(atan2(p[1]-c[1],p[0]-c[0]))%360 for p in (a,b)]
        if (angles[1]-angles[0])%360 > 180:
            angles.reverse()
        self.model.add_arc(c,length*self.factor,*angles,dxfattribs=attrib(layer))

    def draw_item(self, item):
        kind = item["type"]
        if kind not in SYMBOLS:
            raise ValueError(f"Unsupported symbol: {kind}")
        corner,width,height,rotation = oriented_item(item)
        w,h = width*self.factor,height*self.factor
        module_breaks = None
        if "module_breaks" in item:
            values = item["module_breaks"]
            if kind != "cabinet" or not isinstance(values,list) or any(
                not isinstance(value,(int,float)) or isinstance(value,bool) or not 0<value<1 for value in values
            ) or sorted(set(values)) != values:
                raise ValueError("Cabinet module_breaks must be distinct ascending fractions between 0 and 1.")
            module_breaks = tuple(values)
        key = (kind,round(w,4),round(h,4),module_breaks)
        if key not in self.blocks:
            name = f"{kind.upper()}-{len(self.blocks)+1:03}"
            self.blocks[key] = name
            add_symbol(self.doc.blocks.new(name),kind,w,h,module_breaks)
        layer = "exhibit" if kind in EXHIBIT else "cabinet" if kind in CABINET else "fixture" if kind in FIXTURE else "furniture"
        self.model.add_blockref(self.blocks[key], self.xy(corner), dxfattribs={**attrib(layer), "rotation": -rotation})

    def draw_detail(self, detail):
        layer = detail["layer"]
        if layer not in {"outline","furniture","cabinet","fixture","glass","surface","exhibit","ceiling"}:
            raise ValueError(f"Unsupported detail layer: {layer}")
        kind = detail.get("kind","path")
        if kind == "arc":
            arc = three_point_arc([self.xy(p) for p in detail["points"]])
            arc.add_to_layout(self.model,dxfattribs=attrib(layer))
        elif kind == "circle":
            radius = detail["radius"]
            if not isfinite(radius) or radius <= 0:
                raise ValueError("A circle's radius must be positive.")
            self.model.add_circle(self.xy(detail["center"]),radius*self.factor,dxfattribs=attrib(layer))
        elif kind == "ellipse":
            center = self.xy(detail["center"])
            tip = self.xy(detail["major_tip"])
            major = (tip[0]-center[0], tip[1]-center[1])
            ratio = detail["ratio"]
            if major == (0,0) or not isfinite(ratio) or not 0<ratio<=1:
                raise ValueError("Ellipse requires a nonzero major axis and a ratio in (0, 1].")
            self.model.add_ellipse(center,major_axis=major,ratio=ratio,dxfattribs=attrib(layer))
        elif kind == "spline":
            points = [self.xy(p) for p in detail["points"]]
            if len(points) < 4 or len(set(points)) != len(points):
                raise ValueError("A spline needs four or more distinct fit points.")
            self.model.add_spline(fit_points=points,dxfattribs=attrib(layer))
        elif kind == "path":
            self.path(detail["points"],layer,detail.get("closed",False))
        else:
            raise ValueError(f"Unsupported detail kind: {kind}")

    def draw_route(self, route):
        points = [point(p) for p in route["points"]]
        bulges = route.get("bulges",[0]*(len(points)-1))
        if len(points)<2 or len(bulges)!=len(points)-1 or any(not isfinite(b) or abs(b)>4 for b in bulges):
            raise ValueError("A route needs two points and one finite bulge per segment (max magnitude 4).")
        if any(a==b for a,b in zip(points,points[1:])):
            raise ValueError("Route points may not repeat consecutively.")
        self.model.add_lwpolyline([(*self.xy(p),-b) for p,b in zip(points,[*bulges,0])],
            format="xyb",dxfattribs={**attrib("route"),"linetype":"PLAN-FLOW"})
        for index in route.get("arrows",[]):
            if not isinstance(index,int) or not 0<=index<len(bulges):
                raise ValueError("Route arrow index must identify a segment.")
            tip,tangent = route_point_and_tangent(points[index],points[index+1],bulges[index],.65)
            head = min(9,distance(points[index],points[index+1])*.22)
            base = offset(tip,tangent,-head)
            normal = (-tangent[1],tangent[0])
            self.path([offset(base,normal,.5*head),tip,offset(base,normal,-.5*head)],"route")

    def draw_dimension(self, dimension):
        a,b,at = [self.xy(dimension[key]) for key in ("a","b","at")]
        axis = dimension["axis"]
        if axis not in ("x","y") or abs(a[axis=="y"]-b[axis=="y"]) < 1e-8:
            raise ValueError(f"Invalid dimension: {dimension}")
        text = dimension.get("text")
        if not text:
            text = "约" + str(round(abs(a[axis=="y"]-b[axis=="y"]))) if self.doc.units else "约 <> 图像单位"
        layer = "dim" if dimension.get("text") else "estimated"
        witnesses = dimension.get("witnesses")
        override = {}
        if witnesses is not None:
            if len(witnesses) != 2:
                raise ValueError("Dimension witnesses must have one entry at each end.")
            override = {"dimse1": 1, "dimse2": 1}
            for witness, measured in zip(witnesses, (a, b)):
                if witness is None:
                    continue
                p1, p2 = (self.xy(pos) for pos in witness)
                index = int(axis == "y")
                if p1 == p2 or any(abs(p[index] - measured[index]) > 1e-8 for p in (p1, p2)):
                    raise ValueError("Each witness must be perpendicular and meet its measured axis coordinate.")
                key = (layer, *sorted((p1, p2)))
                if key not in self.dimension_witnesses:
                    self.model.add_line(p1,p2,dxfattribs=attrib(layer))
                    self.dimension_witnesses.add(key)
        builder = self.model.add_linear_dim(base=at,p1=a,p2=b,angle=0 if axis=="x" else 90,
            dimstyle="PLAN-DIM",text=str(text),override=override,dxfattribs=attrib(layer))
        if "text_at" in dimension:
            builder.set_location(self.xy(dimension["text_at"]))
        builder.render()

    def build(self):
        for detail in self.data.get("details", []):
            self.draw_detail(detail)
        wall_shape = self.draw_walls()
        doors, self.findings = check_geometry(self.data, wall_shape)
        for rail in self.data.get("rails", []):
            self.path(rail,"glass")
        window_review = {f["window"] for f in self.findings if f["kind"]=="opening-type-conflict"}
        for i,window in enumerate(self.data.get("windows", []),1):
            self.draw_window(window,i in window_review)
        for door in doors:
            self.draw_door(door)
        for item in self.data.get("items", []):
            self.draw_item(item)
        for label in self.data.get("labels", []):
            x,y = point(label["at"])
            centered(self.model,label["text"],self.xy((x,y)),7.5*self.factor)
            if label.get("subtitle"):
                centered(self.model,label["subtitle"],self.xy(label.get("subtitle_at",(x,y+10))),4.5*self.factor)
        for opening in self.data.get("voids", []):
            polygon = Polygon([point(v) for v in opening["points"]])
            if not polygon.is_valid or polygon.area <= 0:
                raise ValueError("A void requires a valid closed outline.")
            self.path(opening["points"],"void",True)
            if "label" in opening:
                label_at = opening.get("at",tuple(polygon.representative_point().coords[0]))
                centered(self.model,opening["label"],self.xy(label_at),7.5*self.factor,"void")
        for route in self.data.get("routes", []):
            self.draw_route(route)
        for dimension in self.data.get("dimensions", []):
            self.draw_dimension(dimension)
        from ezdxf import zoom
        zoom.extents(self.model, factor=1.1)
        return self.doc


def render_preview(doc, path, geometry_only=False):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from ezdxf.addons.drawing.config import BackgroundPolicy, Configuration, TextPolicy
    from ezdxf.fonts import fonts

    codepoints = set()
    for layout in (doc.modelspace(), *doc.blocks):
        for entity in layout.query("TEXT MTEXT ATTRIB ATTDEF"):
            value = entity.plain_text() if entity.dxftype() == "MTEXT" else entity.dxf.get("text", "")
            codepoints.update(ord(ch) for ch in value if ord(ch) > 127)
    state = "geometry-only" if geometry_only else "full"
    if codepoints and state == "full":
        manager = fonts.font_manager
        candidates = ("simhei.ttf", "msyh.ttc", "simsun.ttc", "NotoSansCJK-Regular.ttc")
        if not any(manager.has_font(name) for name in candidates):
            manager.build()
        state = "geometry-only"
        for name in candidates:
            if not manager.has_font(name):
                continue
            cmap = manager.get_ttf_font(name).getBestCmap() or {}
            if codepoints <= cmap.keys():
                for style in doc.styles:
                    style.dxf.font = name
                state = "full"
                break

    fig = pyplot.figure(figsize=(9,10), dpi=180, facecolor="#faf9f5")
    try:
        ax = fig.add_axes([.02,.02,.96,.96])
        config = Configuration(background_policy=BackgroundPolicy.CUSTOM, custom_bg_color="#faf9f5",
                               text_policy=TextPolicy.IGNORE if state == "geometry-only" else TextPolicy.FILLING)
        Frontend(RenderContext(doc), MatplotlibBackend(ax), config=config).draw_layout(doc.modelspace(), finalize=True)
        ax.set_facecolor("#faf9f5")
        fig.savefig(path,facecolor="#faf9f5",bbox_inches="tight",pad_inches=.16)
    finally:
        pyplot.close(fig)
    return state


def write_preview(dxf, preview, geometry_only=False):
    with_preview = preview.with_suffix(".pending.png")
    try:
        state = render_preview(ezdxf.readfile(dxf), with_preview, geometry_only)
        with_preview.replace(preview)
        return state
    finally:
        with_preview.unlink(missing_ok=True)


def inspect(path):
    doc = ezdxf.readfile(path)
    model = doc.modelspace()
    audit = doc.audit()
    return {"units": doc.units, "entity_types": dict(Counter(e.dxftype() for e in model)),
        "entities_by_layer": dict(Counter(e.dxf.layer for e in model)), "audit_errors": len(audit.errors)}


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command",required=True)
    build = commands.add_parser("build")
    build.add_argument("input",type=Path)
    build.add_argument("output",type=Path)
    build.add_argument("--no-preview", action="store_true")
    preview_cmd = commands.add_parser("preview")
    preview_cmd.add_argument("dxf",type=Path)
    preview_cmd.add_argument("output",type=Path)
    preview_cmd.add_argument("--geometry-only", action="store_true")
    read = commands.add_parser("inspect")
    read.add_argument("dxf",type=Path)
    args = parser.parse_args()
    if args.command == "inspect":
        print(json.dumps(inspect(args.dxf),ensure_ascii=True,indent=2))
        return
    if args.command == "preview":
        print(json.dumps({"preview_status": write_preview(args.dxf, args.output, args.geometry_only)}))
        return
    if args.output.suffix.lower() != ".dxf":
        parser.error("Output must use .dxf")
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    plan = Plan(data)
    doc = plan.build()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temp = args.output.with_suffix(".pending.dxf")
    preview = args.output.with_name(args.output.stem+"_预览.png")
    try:
        doc.saveas(temp)
        report = inspect(temp)
        if report["audit_errors"]:
            raise RuntimeError(f"DXF audit failed: {report}")
        temp.replace(args.output)
    finally:
        temp.unlink(missing_ok=True)
    report["geometry_findings"] = plan.findings
    total = len(data.get("reference_checks",[]))
    failed = sum(f["kind"].startswith("reference-") for f in plan.findings)
    report["reference_checks"] = {"total":total,"passed":total-failed,"failed":failed}
    report["notes"] = data.get("notes",[])
    report_path = args.output.with_name(args.output.stem+"_检查.json")
    report["preview_status"] = "skipped" if args.no_preview else "pending"
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    if not args.no_preview:
        try:
            report["preview_status"] = write_preview(args.output, preview)
            report["preview"] = preview.name
        except Exception as error:
            report["preview_status"] = "failed"
            report["preview_error"] = str(error)
        report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    summary = {"dxf": str(args.output), "preview": report.get("preview"), "preview_status": report["preview_status"],
               "audit_errors": report["audit_errors"], "geometry_findings": len(plan.findings)}
    print(json.dumps(summary,ensure_ascii=True))


if __name__ == "__main__":
    main()
