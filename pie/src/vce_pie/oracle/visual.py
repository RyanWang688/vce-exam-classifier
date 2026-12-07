"""Deterministic mathematics diagrams transferred from Dev evidence, with readback."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from xml.etree import ElementTree as ET

SVG = "{http://www.w3.org/2000/svg}"


@dataclass(frozen=True)
class VisualQuestionIR:
    points: tuple[tuple[int,int], ...]
    x_axis: str
    y_axis: str
    x_range: tuple[int,int] = (0,11)
    y_range: tuple[int,int] = (-5,7)


@dataclass(frozen=True)
class ContextualModellingIR:
    setting: str
    prompt: str
    observable: str
    quantity: str
    unit: str
    assumption: str
    initial: int | None = None


SCENE = VisualQuestionIR(((0,2),(2,6),(5,-2),(8,-4),(11,2)),"Time (min)","Net inflow (L/min)")
FLOW = ContextualModellingIR(
    "A recirculating tank has one inlet and one outlet.",
    "The graph shows the net inflow to a recirculating tank. The tank initially holds 22 L. "
    "Assume the net inflow varies linearly between consecutive marked points. "
    "(a) Identify when the tank is gaining or losing water. "
    "(b) Determine its greatest volume during the display interval and when it occurs. "
    "(c) Determine the final volume and decide whether a 10 L safety minimum is breached.",
    "Sign and scaled coordinates of the net-rate graph",
    "Volume", "L", "Net rate equals inflow minus outflow; no other transfers.",
    22,
)
TABLE = (
    ("Shift", "On time", "Delayed"),
    ("Day", "36", "4"),
    ("Night", "14", "6"),
)
SHIFT = ContextualModellingIR(
    "A dispatch team is deciding whether to add a backup courier to the night shift.",
    "The table records all dispatches in a reference period. Use the observed frequencies as probabilities "
    "for a future dispatch with the same shift mix. A delay costs $90, and a backup courier eliminates all "
    "night-shift delays for a flat fee per night dispatch. "
    "(a) Find the probability a delayed dispatch came from the night shift. "
    "(b) Find the highest backup fee per night dispatch for which the expected cost does not increase. "
    "(c) Explain why the fraction in (a) is not the probability needed in (b).",
    "Cross-tabulated counts by shift and dispatch outcome", "Cost per night dispatch", "AUD",
    "Same shift mix; empirical probabilities are a model; backup eliminates night delays only."
)


def graph_svg(scene: VisualQuestionIR):
    xmin,xmax=scene.x_range
    ymin,ymax=scene.y_range
    pix_x=lambda i:72+(i-xmin)*48
    pix_y=lambda i:28+(ymax-i)*22
    strokes=[]
    for v in range(xmin,xmax+1):
        x=pix_x(v)
        strokes.extend((f'<line x1="{x}" x2="{x}" y1="28" y2="{pix_y(ymin)}"/>',
                        f'<text class="x-tick" x="{x}" y="{pix_y(ymin)+23}" text-anchor="middle">{v}</text>'))
    for v in range(ymin,ymax+1):
        y=pix_y(v)
        strokes.extend((f'<line x1="72" x2="{pix_x(xmax)}" y1="{y}" y2="{y}"/>',
                        f'<text class="y-tick" x="61" y="{y}" dominant-baseline="middle" text-anchor="end">{v}</text>'))
    points=" ".join(f"{pix_x(a)},{pix_y(b)}" for a,b in scene.points)
    dots="".join(f'<circle cx="{pix_x(a)}" cy="{pix_y(b)}" r="4.2"/>' for a,b in scene.points)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="644" height="369" viewBox="0 0 644 369">'
        '<title>Tank net inflow over time</title><rect width="644" height="369" fill="#fff"/>'
        '<style>text{font:14px sans-serif;fill:#1d2b3b} line{stroke:#dde5eb;stroke-width:1} '
        'line.axis{stroke:#66798b;stroke-width:1.8}</style>'
        + "".join(strokes)
        + f'<line class="axis" x1="72" x2="{pix_x(xmax)}" y1="{pix_y(0)}" y2="{pix_y(0)}"/>'
        + f'<text x="336" y="355" text-anchor="middle">{scene.x_axis}</text>'
        + f'<text x="15" y="164" transform="rotate(-90 15 164)" text-anchor="middle">{scene.y_axis}</text>'
        + f'<polyline points="{points}" fill="none" stroke="#086e78" stroke-width="3"/>'
        + '<g fill="#086e78">' + dots + '</g></svg>'
    )


def recover_graph(rendered):
    """Reconstruct coordinates from visible tick labels and plotted pixel positions."""
    if not rendered:
        raise ValueError("The student graph supplies required observations.")
    root=ET.fromstring(rendered)
    texts=root.findall(".//"+SVG+"text")
    labels={node.text for node in texts}
    if not {"Time (min)","Net inflow (L/min)"}<=labels:
        raise ValueError("Missing visible axis units.")

    def scale(kind,axis):
        ticks=sorted((int(node.text),Fraction(node.get(axis))) for node in texts if node.get("class")==kind)
        if len(ticks)<2 or any(b!=a+1 or q==p for (a,p),(b,q) in pairwise(ticks)):
            raise ValueError("Missing or ambiguous visible ticks.")
        (a,p),(b,q)=ticks[:2]
        increment=(q-p)/(b-a)
        if any(y!=p+(x-a)*increment for x,y in ticks):
            raise ValueError("Inconsistent visible axis scale.")
        return lambda pixel:a+(Fraction(pixel)-p)/increment

    x=scale("x-tick","x")
    y=scale("y-tick","y")
    traces=root.findall(".//"+SVG+"polyline")
    if len(traces)!=1:
        raise ValueError("One visible measured series is required.")
    vertices=tuple(tuple(Fraction(axis) for axis in pair.split(","))
                   for pair in traces[0].attrib["points"].split())
    markers=tuple((Fraction(dot.attrib["cx"]),Fraction(dot.attrib["cy"]))
                  for dot in root.findall(".//"+SVG+"circle"))
    if vertices!=markers or len(vertices)<2:
        raise ValueError("Visible vertex markers do not match the plotted series.")
    samples=tuple((x(px),y(py)) for px,py in vertices)
    if any(b<=a for (a,_),(b,_) in pairwise(samples)):
        raise ValueError("Time must increase across the measured series.")
    return samples


def solve_flow(rendered, initial):
    samples=recover_graph(rendered)
    running=Fraction(initial)
    volumes=[(samples[0][0],running)]
    signs=[]
    for (a,p),(b,q) in pairwise(samples):
        points=[(a,p),(b,q)]
        if p*q<0:
            points.insert(1,(a-p*(b-a)/(q-p),Fraction(0)))
        for (left,u),(right,v) in pairwise(points):
            net=(right-left)*(u+v)/2
            signs.append((left,right,1 if net>0 else -1 if net<0 else 0))
            running+=net
            volumes.append((right,running))
    high=max(v for _,v in volumes)
    return {"signs":tuple(signs),"peak":high,"peak_times":tuple(t for t,v in volumes if v==high),
            "minimum":min(v for _,v in volumes),"final":running}


def certify_flow(scene, rendered, initial):
    import sympy as s

    if recover_graph(rendered)!=scene.points:
        raise ValueError("The rendered chart differs from the intended mathematical object.")
    readback=solve_flow(rendered,initial)
    t=s.Symbol("t",real=True)
    total=s.Integer(initial)
    volumes={s.Integer(scene.points[0][0]):total}
    for (a,p),(b,q) in pairwise(scene.points):
        rule=p+s.Rational(q-p,b-a)*(t-a)
        for root in s.solveset(rule,t,domain=s.Interval.open(a,b)) if rule!=0 else ():
            volumes[root]=total+s.integrate(rule,(t,a,root))
        total+=s.integrate(rule,(t,a,b))
        volumes[s.Integer(b)]=total
    high=max(volumes.values())
    if (total!=readback["final"] or high!=readback["peak"]
            or tuple(sorted(k for k,v in volumes.items() if v==high))!=readback["peak_times"]
            or min(volumes.values())!=readback["minimum"]):
        raise ValueError("Independent integral check disagrees with graph readback.")
    return readback


def displayed_table():
    header, *rows=TABLE
    return "\n".join([
        "| "+" | ".join(header)+" |",
        "| --- | ---: | ---: |",
        *["| "+" | ".join(row)+" |" for row in rows],
    ])


def solve_shift(rendered, cost):
    if not rendered:
        raise ValueError("The student table supplies required counts.")
    rows=[tuple(cell.strip() for cell in row.strip("|").split("|")) for row in rendered.splitlines()]
    if len(rows)!=4 or rows[0]!=("Shift","On time","Delayed") or any(len(row)!=3 for row in rows):
        raise ValueError("Expected the visible cross-tabulation.")
    data={key:(int(x),int(y)) for key,x,y in rows[2:]}
    if set(data)!={"Day","Night"} or any(n<0 for row in data.values() for n in row):
        raise ValueError("Malformed dispatch counts.")
    on,late=data["Night"]
    if not (sum(data["Night"]) and data["Day"][1]+late):
        raise ValueError("Undefined conditional frequency.")
    return {"night_given_delayed":Fraction(late,data["Day"][1]+late),
            "delayed_given_night":Fraction(late,on+late),"break_even_fee":Fraction(cost*late,on+late)}
