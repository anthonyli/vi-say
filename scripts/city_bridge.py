# SPDX-License-Identifier: Apache-2.0
"""Basket-handle arch bridge. X follows the road and Y is measured from pier bases."""
from dataclasses import dataclass

from city_geometry import Mesh, _number


@dataclass(frozen=True)
class ArchBridge:
    span: float = 96
    spans: int = 2
    width: float = 18
    deck_height: float = 8
    rise: float = 19
    hangers: int = 15

    def __post_init__(self):
        if (not all(map(_number, (self.span, self.width, self.deck_height, self.rise)))
                or not 12 <= self.span <= 550 or not 3 <= self.width <= min(80, self.span * .65)
                or not 1 <= self.deck_height <= 250 or not .08*self.span <= self.rise <= .45*self.span):
            raise ValueError('单跨长 12 至 550 米，桥面宽 3 至 80 米且不超过跨长的 65%，桥面高 1 至 250 米，矢高为跨长的 8% 至 45%')
        if (type(self.spans) is not int or not 1 <= self.spans <= 8
                or type(self.hangers) is not int or not 3 <= self.hangers <= 48):
            raise ValueError('桥跨数用 1 至 8 的整数，每跨每侧吊杆数用 3 至 48 的整数')


COLORS = {'Deck': '#454c56', 'Piers': '#aca699', 'Ribs': '#ac3e28', 'Braces': '#de7043',
          'Hangers': '#b3bdc2', 'Rails': '#e0ded7', 'Lines': '#e0b452'}


def bridge_meshes(spec, *, detail=False):
    span, width, road = spec.span, spec.width, spec.deck_height
    length = span * spec.spans
    slab = min(.075*width, .23*road)
    depth = min(.017*span, .093*width)
    radius = depth * .037
    parts = {k: Mesh() for k in COLORS}
    parts['Deck'].box((0, road-slab/2, 0), (length, slab, width))
    piers = parts['Piers']
    cap = road-slab
    for i in range(spec.spans+1):
        x = i*span-length/2
        if i in (0, spec.spans):
            x += (.08 if i == 0 else -.08)*width
        piers.box((x, .94*cap, 0), (.15*width, .12*cap, .92*width))
        for side in (-1, 1):
            piers.box((x, .44*cap, side*.27*width), (.13*width, .88*cap, .21*width))

    # Sample the crown, every cable seat and each transverse brace exactly.
    stride = 4 if detail else 2
    steps = stride*(spec.hangers+1)
    ribs = parts['Ribs']
    for side in (-1, 1):
        foot = side*.4*width
        last = None
        for i in range(spec.spans):
            for j in range(1 if i else 0, steps+1):
                t = (2*j-steps)/steps
                f = 1-t*t
                x = (i-spec.spans/2)*span + j*span/steps
                y = road + (spec.rise-depth)*f
                z = foot*(1-.62*f)
                ring = [(x, y+dy*depth, z+dz*depth) for dy,dz in
                        ((0,-.4), (1,-.4), (1,.4), (0,.4))]
                if last is None:
                    ribs.face(*reversed(ring))
                else:
                    for k in range(4):
                        ribs.face(last[k-1], last[k], ring[k], ring[k-1])
                last = ring
                if side == 1 and j in (steps//4, steps//2, steps-steps//4):
                    parts['Braces'].box((x, y+.5*depth, 0), (.52*depth, .52*depth, 2*z))
                if 0 < j < steps and j % stride == 0:
                    # Bury the caps in the deck and in the rib, even at its steep ends.
                    parts['Hangers'].tube((x, road-.12*slab, foot), (x, y+.5*depth, z),
                                          radius, 8 if detail else 4)
                    if detail:
                        parts['Braces'].box((x, road+.055*depth, foot), (.19*depth, .11*depth, .24*depth))
        ribs.face(*last)
        rail = parts['Rails']
        edge = side*.48*width
        height = min(1.1, spec.rise*.45)
        rail.box((0, road+height*.95, edge), (length, height*.1, .018*width))
        posts = spec.spans * ((spec.hangers+1)*2 if detail else 5)
        for i in range(posts+1):
            x = (length-.16)*(i/posts-.5)
            rail.box((x, road+height*.45, edge), (.12, height*.9, .012*width))
    stripes = max(1, int(length/7)) if detail else 1
    for i in range(stripes):
        parts['Lines'].box((length*((i+.5)/stripes-.5), road+.003, 0),
                           (length/stripes*(.54 if detail else 1), .006, min(.18, .02*width)))
    return parts
