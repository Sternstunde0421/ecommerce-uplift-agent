"""纯本地 SVG。曲线用完整精度积分，显示时按横轴像素保留极值。"""
import numpy as np
from targeting import NAMES


def simplify(x, y):
    bins = np.minimum((x*280).astype(int), 279)
    edges = np.r_[0, np.flatnonzero(np.diff(bins))+1, len(x)]
    keep = {0, len(x)-1}
    for a, b in zip(edges[:-1], edges[1:]):
        keep.update([a+int(np.argmin(y[a:b])), a+int(np.argmax(y[a:b]))])
    return sorted(keep)


def curve_figure(curves, coverage):
    colors = ("#748196", "#306abb", "#087766")
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 360" role="img" '
           'aria-label="按购买概率、预测增量与随机基准比较累计 Uplift 和 Qini">'
           '<rect width="880" height="360" rx="10" fill="white"/>'
           '<g font-family="Microsoft YaHei, PingFang SC, sans-serif" fill="#213747" font-size="13">']
    for i, label in enumerate(("随机期望", "购买概率排序", "预测增量排序")):
        x = 197+175*i
        dash = 'stroke-dasharray="5 3"' if i == 0 else ''
        svg.append(f'<path d="M{x} 28h28" stroke="{colors[i]}" stroke-width="3" {dash}/>'
                   f'<text x="{x+35}" y="33">{label}</text>')
    for col, (metric, title) in enumerate((("uplift","累计 Uplift · 名单新增买家"),
                                           ("qini","Qini · 实验发信侧新增买家"))):
        x0 = 53+col*435
        x1 = x0+365
        lines = [getattr(curves[name],metric) for name in NAMES]
        step = 2 if col == 0 else 1
        lo = int(np.floor(min(y.min() for y in lines)/step)*step)
        hi = int(np.ceil(max(y.max() for y in lines)/step)*step)
        if hi <= lo:
            hi = lo + step
        def py(v):
            return 291-(v-lo)*198/(hi-lo)
        def px(p):
            return x0 + 365*p
        svg.append(f'<text x="{x0}" y="68" font-size="16" font-weight="bold">{title}</text>')
        tick = max(1, int(np.ceil((hi-lo)/7)))
        for v in sorted(set(range(lo, hi+1, tick)) | {0}):
            if v != 0 and abs(v) < tick*.7:
                continue
            stroke = "#9ba9b6" if not v else "#e4ebef"
            svg.append(f'<path d="M{x0} {py(v):.1f}H{x1}" stroke="{stroke}"/>'
                       f'<text x="{x0-9}" y="{py(v)+4:.1f}" text-anchor="end">{v}</text>')
        for v in range(0,101,20):
            svg.append(f'<text x="{px(v/100)}" y="311" text-anchor="middle">{v}%</text>')
        svg.append(f'<text x="{x0+182}" y="339" text-anchor="middle">名单覆盖率</text>')
        focus = px(coverage/100)
        svg.append(f'<path d="M{focus} 92V291" stroke="#aa6127" stroke-dasharray="3 3"/>'
                   f'<text x="{focus}" y="87" text-anchor="middle" fill="#994516">{coverage}%</text>')
        for n, (name, y) in enumerate(zip(NAMES, lines)):
            x = curves[name].x
            path = " ".join(f"{px(x[k]):.2f},{py(y[k]):.2f}" for k in simplify(x,y))
            dash = 'stroke-dasharray="6 4"' if n == 0 else ''
            svg.append(f'<polyline points="{path}" stroke="{colors[n]}" fill="none" '
                       f'stroke-width="2" stroke-linejoin="round" {dash}/>')
    return ''.join(svg) + '</g></svg>'
