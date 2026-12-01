"""Shared geometry for angled furnishings, door hosts and curved plan features."""
from math import atan2, cos, hypot, isfinite, pi, radians, sin, tan

from ezdxf.math import ConstructionArc
from shapely.geometry import LineString, Polygon


def oriented_item(item):
    """Return the block's top-left corner, its unrotated size, and image angle."""
    if "center" not in item:
        x0,y0,x1,y1 = item["box"]
        center = ((x0+x1)/2,(y0+y1)/2)
        w,h = x1-x0,y1-y0
        angle = item.get("rotation",90 if item["type"]=="cabinet" and h > 1.55*w else 0)
        if angle not in (0,90,180,270):
            raise ValueError("Angled symbols require center and size, not an axis-aligned box.")
        if angle in (90,270):
            w,h = h,w
    else:
        if "box" in item:
            raise ValueError("Use either center and size or box for a symbol.")
        center = item["center"]
        w,h = item["size"]
        angle = item.get("rotation",0)
    if any(not isfinite(v) for v in (*center,w,h,angle)) or min(w,h) <= 0:
        raise ValueError(f"Invalid item dimensions: {item}")
    dx,dy = rotate_vector(-w/2,-h/2,angle)
    return (center[0]+dx,center[1]+dy),w,h,angle


def rotate_vector(x,y,angle):
    c,s = cos(radians(angle)),sin(radians(angle))
    return x*c-y*s,x*s+y*c


def item_shape(item):
    origin,w,h,angle = oriented_item(item)
    if item["type"] in {"dining-round","plant","tub","pedestal"}:
        perimeter = [(w*(1+cos(i*pi/16))/2,h*(1+sin(i*pi/16))/2) for i in range(32)]
    else:
        perimeter = [(0,0),(w,0),(w,h),(0,h)]
    coords = [rotate_vector(x,y,angle) for x,y in perimeter]
    return Polygon([(origin[0]+x,origin[1]+y) for x,y in coords])


def three_point_arc(points):
    """Build an arc that passes through the middle point in drawing order."""
    start,through,end = points
    clockwise = ((through[0]-start[0])*(end[1]-start[1]) -
                 (through[1]-start[1])*(end[0]-start[0])) < 0
    try:
        return ConstructionArc.from_3p(start,end,through,ccw=not clockwise)
    except (ValueError,ZeroDivisionError) as error:
        raise ValueError("Three distinct, non-collinear points are required for an arc.") from error


def curved_wall(spec):
    theta = spec["thickness"]
    if not isfinite(theta) or theta <= 0:
        raise ValueError("Curved wall thickness must be positive.")
    if "center" in spec:
        center = spec["center"]
        radius = spec["radius"]
        if not isfinite(radius) or radius <= theta/2:
            raise ValueError("A circular wall requires a radius larger than half its thickness.")
        return LineString([(center[0]+radius*cos(i*pi/64),
                            center[1]+radius*sin(i*pi/64)) for i in range(129)]).buffer(theta/2)
    arc = three_point_arc(spec["points"])
    tolerance = min(.1, theta/20)
    return LineString(list(arc.flattening(tolerance))).buffer(theta/2,cap_style=2)


def route_point_and_tangent(a,b,bulge,fraction):
    vx,vy = b[0]-a[0],b[1]-a[1]
    chord = hypot(vx,vy)
    if chord == 0:
        raise ValueError("A route segment needs distinct endpoints.")
    if not bulge:
        return (a[0]+fraction*vx,a[1]+fraction*vy),(vx/chord,vy/chord)
    sweep = 4*atan2(bulge,1)
    shift = chord/(2*tan(sweep/2))
    center = ((a[0]+b[0])/2-vy/chord*shift,(a[1]+b[1])/2+vx/chord*shift)
    alpha = atan2(a[1]-center[1],a[0]-center[0])+fraction*sweep
    direction = 1 if sweep>0 else -1
    radius = hypot(a[0]-center[0],a[1]-center[1])
    return (center[0]+radius*cos(alpha),center[1]+radius*sin(alpha)),(-sin(alpha)*direction,cos(alpha)*direction)
