# -*- coding: utf-8 -*-
"""render.py — 把 compute() 的数据画成单文件 HTML（内联 JSON + 原生 SVG）。

约束（主Bot 经验）：
  · 零外部资源：内联 JSON + 原生 SVG，不引 CDN/图表库/字体
  · 主色 ≤5：蓝#2563EB 精确 / 琥珀#D97706 容差 / 灰蓝#64748B 单边 / 绿#059669 正 / 红#DC2626 负
  · 色盲友好：状态永远带文字标签，不单靠颜色；负数带 − 前缀和「差异」文字
  · 空数据：显示「暂无数据」，不画假线、页面无 NaN
  · 可打印：@media print 隐藏筛选控件，A4 单页放下 KPI + 两图
  · 大数缩写（万/亿）：title 属性保留原值
"""
import html
import json
from decimal import Decimal


def esc(s):
    return html.escape(str(s), quote=True)


def _fmt_money(v):
    """千分位两位小数；负数 − 前缀。Decimal 字符串 → str。"""
    d = Decimal(str(v))
    s = "{:,.2f}".format(d)
    return ("−" if d < 0 else "") + s


def _abbr(v):
    """大数缩写：≥1万显示「12.34万」，title 保留原值。负数加 − 前缀与「差异」。"""
    d = Decimal(str(v))
    neg = d < 0
    v2 = abs(d)
    if v2 >= Decimal("100000000"):
        shown = "%.2f亿" % (v2 / Decimal("100000000"))
    elif v2 >= Decimal("10000"):
        shown = "%.2f万" % (v2 / Decimal("10000"))
    else:
        shown = "%.2f" % v2
    if neg:
        shown = "−" + shown
    return shown


def _sci_num(v):
    """KPI 金额：大数缩写 + title 原值；负数 − 前缀。"""
    return _abbr(v)


def _svg_line(trend, w=820, h=300):
    """按日订单金额折线；空数据画「暂无数据」。"""
    pts = [(r["日期"][5:], Decimal(r["金额"])) for r in trend]
    if not pts:
        return ("<div class=\"chart-empty\">暂无数据</div>")
    maxv = max(v for _, v in pts)
    minv = min(v for _, v in pts)
    pad_v = Decimal("0.08")
    top = maxv + (maxv - minv) * pad_v if maxv > minv else maxv * (1 + pad_v)
    inner, pad = w - 90, 40
    step = inner / max(1, len(pts) - 1) if len(pts) > 1 else 0
    coords = []
    for i, (d, v) in enumerate(pts):
        x = pad + step * i
        y = 30 + (top - v) / (top - minv if top > minv else 1) * (h - 70)
        coords.append((x, y, d))
    path = " ".join("L %s %s" % (x, y) if i else "M %s %s" % (x, y)
                    for i, (x, y, d) in enumerate(coords))
    # 网格线（4 条）+ x 轴标签（首/中/末防重叠）
    grid = []
    for k in range(5):
        gy = 30 + (h - 70) * k / 4
        grid.append("<line x1=\"%s\" y1=\"%s\" x2=\"%s\" y2=\"%s\" "
                    "stroke=\"#e2e8f0\" stroke-width=\"1\"/>"
                    % (pad, gy, pad + inner, gy))
        gv = top - (top - minv if top > minv else 1) * k / 4
        grid.append("<text x=\"%s\" y=\"%s\" font-size=\"11\" fill=\"#94a3b8\">"
                    "%s</text>" % (4, gy + 4, "%.0f" % gv))
    xlab = ""
    if len(coords) <= 3:
        xlab = "".join("<text x=\"%s\" y=\"%s\" font-size=\"11\" "
                       "text-anchor=\"middle\" fill=\"#64748b\">%s</text>"
                       % (x, h - 8, d) for x, y, d in coords)
    else:
        x0, _, d0 = coords[0]
        xm, _, dm = coords[len(coords) // 2]
        x1, _, d1 = coords[-1]
        xlab = "".join(
            "<text x=\"%s\" y=\"%s\" font-size=\"11\" text-anchor=\"middle\" "
            "fill=\"#64748b\">%s</text>" % (x, h - 8, d)
            for x, d in ((x0, d0), (xm, dm), (x1, d1)))
    # 峰值标点
    peak_i = max(range(len(pts)), key=lambda i: pts[i][1])
    px, py, pd = coords[peak_i]
    dot = ("<circle cx=\"%s\" cy=\"%s\" r=\"4\" fill=\"#2563EB\"/>"
           "<title>%s：%s</title>" % (px, py, pd, _fmt_money(pts[peak_i][1])))
    return ("<svg viewBox=\"0 0 %d %d\" role=\"img\" aria-label=\"按日订单金额\">%s"
            "<path d=\"%s\" fill=\"none\" stroke=\"#2563EB\" stroke-width=\"2.5\"/>"
            "%s%s</svg>" % (w, h, "".join(grid), path, dot, xlab))


def _svg_bars(suppliers, w=820, h=380):
    """供应商 Top10 横向条形图；空数据显示「暂无数据」。"""
    rows = suppliers[:10]
    if not rows:
        return "<div class=\"chart-empty\">暂无数据</div>"
    maxv = max(Decimal(r["金额"]) for r in rows) or Decimal("1")
    row_h, top = 34, 30
    h = top + row_h * len(rows) + 20
    out = ["<svg viewBox=\"0 0 %d %d\" role=\"img\" aria-label=\"供应商 Top10\">"
           % (w, h)]
    for i, r in enumerate(rows):
        v = Decimal(r["金额"])
        bw = (w - 260) * float(v / maxv) if maxv else 0
        y = top + row_h * i
        out.append(
            "<text x=\"%s\" y=\"%s\" font-size=\"12\" fill=\"#334155\">%s</text>"
            % (w - 250, y + 21, esc(r["供应商"])))
        out.append(
            "<rect x=\"120\" y=\"%s\" width=\"%s\" height=\"22\" rx=\"3\" "
            "fill=\"#2563EB\" opacity=\"0.85\"><title>%s：%s</title></rect>"
            % (y + 3, max(0, bw), esc(r["供应商"]), _fmt_money(v)))
        out.append(
            "<text x=\"%s\" y=\"%s\" font-size=\"12\" font-weight=\"600\" "
            "fill=\"#1e293b\">%s</text>" % (128 + max(2, bw), y + 18,
                                          _abbr(v)))
    out.append("</svg>")
    return "".join(out)


def _svg_donut(struct, w=260, h=260):
    """对账结构环形图：精确/容差/单边-仅订单/单边-仅流水（文字标签常在）。"""
    total = sum(struct.values())
    if not total:
        return "<div class=\"chart-empty\">暂无数据</div>"
    colors = {"精确": "#2563EB", "容差": "#D97706",
              "单边-仅订单": "#64748B", "单边-仅流水": "#94a3b8"}
    cx, cy, r, sw = w / 2, h / 2, 92, 30
    out = ["<svg viewBox=\"0 0 %d %d\" role=\"img\" aria-label=\"对账结构\">"
           % (w, h)]
    a = 0.0
    for k, n in struct.items():
        frac = n / total
        a2 = a + frac * 6.2831853
        large = 1 if frac > 0.5 else 0
        import math
        x1 = cx + r * math.cos(a - 1.5708)
        y1 = cy + r * math.sin(a - 1.5708)
        x2 = cx + r * math.cos(a2 - 1.5708)
        y2 = cy + r * math.sin(a2 - 1.5708)
        out.append(
            "<path d=\"M %s %s A %s %s 0 %d 1 %s %s\" fill=\"none\" "
            "stroke=\"%s\" stroke-width=\"%d\" stroke-linecap=\"butt\">"
            "<title>%s %d 笔（%.1f%%）</title></path>"
            % (x1, y1, r, r, large, x2, y2, colors.get(k, "#2563EB"),
               sw, k, n, frac * 100))
        a = a2
    out.append("<text x=\"%s\" y=\"%s\" font-size=\"26\" font-weight=\"700\" "
               "text-anchor=\"middle\" fill=\"#0f172a\">%d</text>"
               % (cx, cy + 8, total))
    out.append("<text x=\"%s\" y=\"%s\" font-size=\"11\" text-anchor=\"middle\" "
               "fill=\"#64748b\">总笔数</text>" % (cx, cy + 26))
    out.append("</svg>")
    return "".join(out)


def render_html(data, now):
    """data = compute() 的 dict；now = 生成时间。返回完整 HTML 字符串。"""
    kpi = data["kpi"]
    detail = data["detail"]
    gen_time = now.strftime("%Y-%m-%d %H:%M:%S")

    def kpi_card(label, value, sub=None, tone="blue"):
        return (
            '<div class="kpi tone-%s"><div class="kpi-label">%s</div>'
            '<div class="kpi-value" title="%s">%s</div>'
            '%s</div>'
            % (tone, esc(label), esc(sub or value), esc(value),
               ('<div class="kpi-sub">%s</div>' % esc(sub))
               if sub else ""))

    kpi_cards = "".join([
        kpi_card("订单总额", _sci_num(kpi["订单总额"]),
                 "共 %d 笔订单（订单_clean.xlsx）" % kpi["订单笔数"], "blue"),
        kpi_card("已对账金额", _sci_num(kpi["已对账金额"]),
                 "精确 %d 笔 + 容差 %d 笔" % (kpi["精确笔数"], kpi["容差笔数"]),
                 "green"),
        kpi_card("对账率", kpi["对账率"],
                 "笔数口径：(精确%d+容差%d)/订单%d"
                 % (kpi["精确笔数"], kpi["容差笔数"], kpi["订单笔数"]), "green"),
        kpi_card("异常笔数", str(kpi["异常笔数"]),
                 "非法日期 + 重复行（异常清单.xlsx）", "amber"),
        kpi_card("单边账金额", _sci_num(kpi["单边账金额"]),
                 "仅订单 %d 笔 + 仅流水 %d 笔（单边=%d）"
                 % (data["structure"]["单边-仅订单"],
                    data["structure"]["单边-仅流水"], kpi["单边笔数"]), "slate"),
    ])

    # 明细表行（状态 chip 带文字，不单靠颜色）
    rows_html = []
    for i, r in enumerate(detail):
        st = r["对账状态"]
        diff_txt = ""
        if st == "容差匹配":
            dv = Decimal(r["流水金额"]) - Decimal(r["订单金额"])
            diff_txt = (" −%s 差异" % _fmt_money(abs(dv)) if dv < 0
                        else " +%s 差异" % _fmt_money(dv))
        o_txt = _fmt_money(r["订单金额"]) if r["订单金额"] else ""
        b_txt = _fmt_money(r["流水金额"]) if r["流水金额"] else ""
        rows_html.append(
            '<tr data-status="%s" data-no="%s">'
            '<td class="st st-%s">%s%s</td>'
            '<td>%s</td><td>%s</td><td>%s</td>'
            '<td class="num">%s</td><td class="num">%s</td>'
            '<td>%s</td></tr>'
            % (esc(st), esc(r["订单号"]), esc(st), esc(st),
               esc(r["方向"] or ""), esc(r["订单号"]), esc(r["日期"]),
               esc(r["供应商"]), esc(o_txt), esc(b_txt),
               esc(r["摘要"]) + diff_txt))
    table_rows = "".join(rows_html)

    legend = "".join(
        '<span class="lg"><i style="background:%s"></i>%s %d 笔</span>'
        % (c, esc(k), v)
        for k, v, c in [("精确", data["structure"]["精确"], "#2563EB"),
                        ("容差", data["structure"]["容差"], "#D97706"),
                        ("单边-仅订单", data["structure"]["单边-仅订单"],
                         "#64748B"),
                        ("单边-仅流水", data["structure"]["单边-仅流水"],
                         "#94a3b8")])

    data_json = json.dumps({k: v for k, v in data.items()
                            if k in ("kpi", "detail", "trend", "suppliers",
                                     "structure")},
                           ensure_ascii=False, sort_keys=True)

    doc = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Excel 对账数据看板 · 生成于 %s</title>
<style>
:root { --blue:#2563EB; --amber:#D97706; --slate:#64748B; --green:#059669;
        --red:#DC2626; }
* { box-sizing: border-box; margin:0; padding:0; }
body { font-family:"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",
       "Source Han Sans SC",system-ui,sans-serif; background:#f1f5f9;
       color:#0f172a; }
.page { width:min(1440px,100%%); margin:0 auto; padding:28px 24px 40px; }
h1 { font-size:22px; margin-bottom:4px; }
.subtitle { font-size:13px; color:#64748b; margin-bottom:20px; }
.kpis { display:grid; grid-template-columns:repeat(5,1fr); gap:14px;
        margin-bottom:22px; }
.kpi { background:#fff; border-radius:10px; padding:14px 16px;
       box-shadow:0 1px 3px rgba(15,23,42,.08); }
.kpi-label { font-size:12px; color:#64748b; margin-bottom:6px; }
.kpi-value { font-size:24px; font-weight:700; white-space:nowrap; }
.kpi-sub { font-size:11px; color:#94a3b8; margin-top:5px; }
.tone-blue .kpi-value { color:var(--blue); }
.tone-green .kpi-value { color:var(--green); }
.tone-amber .kpi-value { color:var(--amber); }
.tone-slate .kpi-value { color:var(--slate); }
.grid { display:grid; grid-template-columns:1.6fr 1fr; gap:16px;
        margin-bottom:22px; }
.card { background:#fff; border-radius:10px; padding:16px;
       box-shadow:0 1px 3px rgba(15,23,42,.08); }
.card h2 { font-size:15px; margin-bottom:10px; }
.card svg { width:100%%; height:auto; display:block; }
.chart-empty { padding:60px 0; text-align:center; color:#94a3b8;
               font-size:14px; }
.legend { display:flex; gap:14px; flex-wrap:wrap; margin-top:8px;
          font-size:12px; color:#475569; }
.legend .lg i { display:inline-block; width:10px; height:10px;
               border-radius:2px; margin-right:5px; vertical-align:-1px; }
.controls { display:flex; gap:10px; align-items:center; margin:12px 0;
            flex-wrap:wrap; }
.controls button { border:1px solid #cbd5e1; background:#fff; color:#334155;
                  padding:6px 14px; border-radius:6px; font-size:13px;
                  cursor:pointer; }
.controls button.active { background:var(--blue); border-color:var(--blue);
                         color:#fff; font-weight:600; }
.controls input { padding:6px 10px; border:1px solid #cbd5e1;
                 border-radius:6px; font-size:13px; width:220px; }
table { width:100%%; border-collapse:collapse; font-size:12.5px; }
th, td { padding:7px 9px; border-bottom:1px solid #e2e8f0; text-align:left;
         white-space:nowrap; }
th { background:#f8fafc; color:#475569; font-weight:600; font-size:12px; }
td.num { text-align:right; font-variant-numeric:tabular-nums; }
.st { font-weight:600; border-radius:5px; padding:2px 8px; font-size:12px; }
.st-精确匹配 { background:#dbeafe; color:#1d4ed8; }
.st-容差匹配 { background:#fef3c7; color:#b45309; }
.st-单边 { background:#e2e8f0; color:#475569; }
.table-wrap { max-height:420px; overflow:auto; }
.footer { margin-top:22px; font-size:12px; color:#64748b; line-height:1.8;
          background:#fff; border-radius:10px; padding:14px 16px;
          box-shadow:0 1px 3px rgba(15,23,42,.08); }
.footer b { color:#334155; }
@media print {
  .controls { display:none; }
  .table-wrap { max-height:none; overflow:visible; }
  body { background:#fff; }
  .page { width:auto; padding:0; }
  @page { size:A4; margin:12mm; }
}
@media (max-width:900px){ .kpis{grid-template-columns:repeat(2,1fr);}
  .grid{grid-template-columns:1fr;} }
</style>
</head>
<body>
<div class="page">
<h1>Excel 对账数据看板</h1>
<div class="subtitle">订单 vs 银行流水 · 数据由 06-Excel清洗对账 产出，本看板只读不改</div>

<div class="kpis">%s</div>

<div class="grid">
  <div class="card"><h2>按日订单金额趋势</h2>%s</div>
  <div class="card"><h2>对账结构（笔数）</h2>%s<div class="legend">%s</div></div>
</div>

<div class="card"><h2>供应商 Top10 金额</h2>%s</div>

<div class="card">
  <h2>对账明细（可按状态筛选 / 搜索订单号）</h2>
  <div class="controls">
    <button class="active" data-filter="全部">全部</button>
    <button data-filter="精确匹配">精确匹配</button>
    <button data-filter="容差匹配">容差匹配</button>
    <button data-filter="单边">单边</button>
    <input id="search" type="search" placeholder="搜索订单号…">
    <span id="count" style="font-size:12px;color:#64748b"></span>
  </div>
  <div class="table-wrap">
  <table><thead><tr><th>对账状态</th><th>方向</th><th>订单号</th><th>日期</th>
  <th>供应商</th><th>订单金额</th><th>流水金额</th><th>备注</th></tr></thead>
  <tbody id="tbody">%s</tbody></table>
  </div>
</div>

<div class="footer">
<b>数据来源（只读）</b>：订单_clean.xlsx / 流水_clean.xlsx / 对账结果.xlsx（精确匹配、容差匹配、单边账三个 sheet）/ 异常清单.xlsx ——
均出自 <b>06-Excel清洗对账\\\\out\\\\</b>，本看板不修改源数据。<br>
<b>生成时间</b>：%s ｜ <b>口径</b>：金额 Decimal 到分；容差上限 0.7%%（相对差基准=较大值）；
对账率按笔数计；大额显示缩写、悬停（title）看原值；负数以 − 标注并附「差异」文字，不单靠颜色区分。<br>
<b>状态图例</b>：蓝=精确匹配 · 琥珀=容差匹配 · 灰蓝=单边（仅订单 / 仅流水）——每行均带状态文字标签。
</div>
</div>
<script>
var DATA = %s;
var tbody = document.getElementById("tbody");
function applyFilter(){
  var f = document.querySelector(".controls button.active").dataset.filter;
  var q = document.getElementById("search").value.trim().toUpperCase();
  var shown = 0;
  var trs = tbody.querySelectorAll("tr");
  for(var i=0;i<trs.length;i++){
    var r = DATA.detail[i];
    var ok = (f==="全部") || (f==="单边" && r["对账状态"]==="单边")
             || (r["对账状态"]===f);
    var okq = !q || (r["订单号"]||"").toUpperCase().indexOf(q)>=0;
    trs[i].style.display = (ok&&okq) ? "" : "none";
    if(ok&&okq) shown++;
  }
  document.getElementById("count").textContent = "显示 " + shown + " / "
    + DATA.detail.length + " 行";
}
document.querySelectorAll(".controls button").forEach(function(b){
  b.addEventListener("click", function(){
    document.querySelectorAll(".controls button")
      .forEach(function(x){x.classList.remove("active")});
    b.classList.add("active"); applyFilter(); });
});
document.getElementById("search").addEventListener("input", applyFilter);
applyFilter();
</script>
</body></html>""" % (
        esc(gen_time), kpi_cards,
        _svg_line(data["trend"]), _svg_donut(data["structure"]), legend,
        _svg_bars(data["suppliers"]), table_rows, esc(gen_time), data_json)
    return doc
