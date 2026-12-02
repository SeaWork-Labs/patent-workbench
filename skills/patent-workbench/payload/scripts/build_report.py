#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
专利检索与申请文件撰写 · HTML 交付看板生成器
=============================================

输入：project.json（把 brief / 检索记录 / 权利要求 / 支撑矩阵合并后的总文件，
      结构见 assets/project_template.json，所有 section 均可缺省）

    {
      "meta": {
        "title": "一种基于亮度反馈的车牌识别补光控制装置",
        "applicant": "", "inventor": "", "search_date": "2026-09-28",
        "type": "发明", "risk": "中",
        "conclusion": "建议申请；独权需补入特征 C 以提高创造性"
      },
      "brief": {"field": "...", "problem": "...", "solution": "...", "effects": []},
      "search": {
        "databases": ["CNIPA", "Google Patents"],
        "ipc": [{"code": "G06V20/54", "note": "车辆识别"}],
        "keywords": {"core": [], "synonym": [], "upper": [], "lower": [], "functional": []},
        "logs": [{"no": "S1", "db": "CNIPA", "query": "...", "hits": 128, "read": 40, "picked": "CN1xxx"}],
        "refs": [{"id": "D1", "pub": "CN1xxxxx", "title": "...", "applicant": "...",
                  "date": "2023-05-10", "ipc": "G06V20/54", "rel": "X", "impact": "权1新颖性",
                  "url": ""}],
        "limitations": "未检索 IEEE；商业库无权限"
      },
      "patentability": {
        "subject": {"result": "构成技术方案", "reason": "..."},
        "novelty": [{"claim": "权1", "ref": "D1", "result": "具备", "reason": "..."}],
        "inventive": {"closest": "D1", "diff": "...", "problem": "...", "obvious": "...",
                      "result": "可能具备", "aux": ""},
        "utility": "具备", "unity": "满足"
      },
      "claims": [{"no": 1, "type": "independent", "category": "产品",
                  "dependent_on": [], "text": "...", "features": []}],
      "support": {"chain": {...}, "features": [{"claim":1,"feature":"","source":"","strength":"明确","note":""}]},
      "risks": [{"level": "高", "item": "...", "action": "..."}],
      "todo": ["..."],
      "anchors": [{"article": "法第22条第2款", "point": "新颖性"}]
    }

输出：单文件 HTML（可打印为 PDF）

用法：
    python build_report.py --project analysis/project.json --out 专利检索与布局报告.html
"""

import argparse
import datetime
import html
import json
import os
import sys

REL_LABEL = {
    "X": "X · 单独影响新颖性/创造性",
    "Y": "Y · 组合影响创造性",
    "A": "A · 一般现有技术",
    "P": "P · 中间文件",
    "E": "E · 抵触申请",
    "R": "R · 优先权相关",
    "L": "L · 其他原因引用",
    "D": "D · 本申请已引用",
    "O": "O · 口头/使用公开",
    "T": "T · 更晚公开",
}

STRENGTH_CLASS = {"明确": "ok", "弱": "warn", "不足": "bad", "缺失": "dead"}
RISK_CLASS = {"高": "bad", "中": "warn", "低": "ok"}


def esc(v):
    return html.escape("" if v is None else str(v), quote=True)


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def kv_rows(pairs):
    out = []
    for k, v in pairs:
        if v in (None, "", [], {}):
            continue
        out.append("<tr><th>%s</th><td>%s</td></tr>" % (esc(k), esc(v)))
    return "\n".join(out) if out else "<tr><td class='empty'>（未提供）</td></tr>"


def table(headers, rows, empty="（未提供）"):
    if not rows:
        return "<p class='empty'>%s</p>" % esc(empty)
    th = "".join("<th>%s</th>" % esc(h) for h in headers)
    body = []
    for r in rows:
        body.append("<tr>" + "".join("<td>%s</td>" % c for c in r) + "</tr>")
    return "<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (th, "\n".join(body))


def build_html(data):
    meta = data.get("meta") or {}
    brief = data.get("brief") or {}
    search = data.get("search") or {}
    pat = data.get("patentability") or {}
    claims = data.get("claims") or []
    support = data.get("support") or {}
    risks = data.get("risks") or []
    todo = data.get("todo") or []
    anchors = data.get("anchors") or []

    title = meta.get("title") or "专利检索与申请文件撰写报告"
    risk = meta.get("risk") or "—"
    generated = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    # --- 概览 ---
    overview = kv_rows([
        ("项目名称", meta.get("title")),
        ("申请人", meta.get("applicant")),
        ("发明人", meta.get("inventor")),
        ("拟申请类型", meta.get("type")),
        ("检索日", meta.get("search_date")),
        ("技术方案", brief.get("solution")),
        ("技术问题", brief.get("problem")),
        ("技术效果", "；".join(brief.get("effects") or [])),
        ("总体结论", meta.get("conclusion")),
    ])

    # --- 检索 ---
    ipc_rows = [[esc(i.get("code")), esc(i.get("note"))] for i in (search.get("ipc") or [])]
    ipc_tbl = table(["分类号", "含义"], ipc_rows, "（未提供分类号）")

    kw = search.get("keywords") or {}
    kw_rows = []
    for key, label in (("core", "核心词"), ("synonym", "同义近义"), ("upper", "上位概念"),
                       ("lower", "下位具名"), ("functional", "功能性表述")):
        vals = kw.get(key) or []
        if vals:
            kw_rows.append(["<b>%s</b>" % esc(label), esc("、".join(vals))])
    kw_tbl = table(["方向", "关键词"], kw_rows, "（未提供关键词）")

    log_rows = []
    for l in (search.get("logs") or []):
        log_rows.append([esc(l.get("no")), esc(l.get("db")),
                         "<code>%s</code>" % esc(l.get("query")),
                         esc(l.get("hits")), esc(l.get("read")), esc(l.get("picked"))])
    log_tbl = table(["编号", "数据库", "检索式", "命中数", "浏览数", "选用对比文件"], log_rows,
                    "（未提供检索日志 —— 检索结论缺乏可复现证据链）")

    ref_rows = []
    for r in (search.get("refs") or []):
        rel = (r.get("rel") or "").strip().upper()
        pub = r.get("pub") or ""
        url = r.get("url") or ""
        pub_html = ("<a href='%s' target='_blank' rel='noopener'>%s</a>" % (esc(url), esc(pub))
                    if url else esc(pub))
        ref_rows.append([esc(r.get("id")), pub_html, esc(r.get("title")), esc(r.get("applicant")),
                         esc(r.get("date")), esc(r.get("ipc")),
                         "<span class='tag rel-%s'>%s</span>" % (esc(rel.lower()),
                                                                 esc(REL_LABEL.get(rel, rel))),
                         esc(r.get("impact"))])
    ref_tbl = table(["编号", "公开号", "名称", "申请人", "公开日", "IPC", "相关性", "影响项"], ref_rows,
                    "（未提供对比文件）")

    # --- 可专利性 ---
    subj = pat.get("subject") or {}
    pat_top = kv_rows([
        ("客体判断（法 2、5、25）", "%s｜%s" % (subj.get("result", "—"), subj.get("reason", ""))),
        ("实用性（法 22.4）", pat.get("utility")),
        ("单一性（法 31）", pat.get("unity")),
    ])

    nov_rows = [[esc(n.get("claim")), esc(n.get("ref")), esc(n.get("result")), esc(n.get("reason"))]
                for n in (pat.get("novelty") or [])]
    nov_tbl = table(["权利要求", "对比文件", "结论", "理由"], nov_rows, "（未提供新颖性判断）")

    inv = pat.get("inventive") or {}
    inv_tbl = kv_rows([
        ("① 最接近现有技术", inv.get("closest")),
        ("② 区别技术特征", inv.get("diff")),
        ("② 实际解决的技术问题", inv.get("problem")),
        ("③ 显而易见性分析", inv.get("obvious")),
        ("辅助性判断因素", inv.get("aux")),
        ("结论", inv.get("result")),
    ])

    # --- 权利要求 ---
    parents = {}
    for c in claims:
        try:
            no = int(c.get("no"))
        except (TypeError, ValueError):
            continue
        parents[no] = [int(x) for x in (c.get("dependent_on") or []) if str(x).strip()]

    def depth(n, seen=None):
        seen = seen or set()
        if n in seen:
            return 0
        seen.add(n)
        ps = parents.get(n) or []
        return 0 if not ps else 1 + max(depth(p, seen) for p in ps)

    cl_rows = []
    for c in claims:
        try:
            no = int(c.get("no"))
        except (TypeError, ValueError):
            no = 0
        dep = parents.get(no) or []
        d = depth(no)
        indent = "&nbsp;" * (4 * d)
        tag = "<span class='tag indep'>独立</span>" if not dep else "<span class='tag dep'>从属</span>"
        cat = c.get("category") or ""
        feats = c.get("features") or []
        feat_html = "、".join(esc(f) for f in feats) if feats else "<span class='empty'>—</span>"
        cl_rows.append(["%s权%d %s %s" % (indent, no, tag, esc(cat)),
                        ("→ " + "、".join(str(x) for x in dep)) if dep else "—",
                        "<div class='claimtext'>%s</div>" % esc(c.get("text")),
                        feat_html])
    cl_tbl = table(["权项", "引用", "权利要求文本", "技术特征"], cl_rows, "（未提供权利要求）")

    # --- 支撑 ---
    chain = support.get("chain") or {}
    chain_tbl = kv_rows([
        ("技术问题", "%s｜%s" % (chain.get("problem", ""), chain.get("problem_source", ""))),
        ("技术手段", "%s｜%s" % (chain.get("means", ""), chain.get("means_source", ""))),
        ("技术效果", "%s｜%s" % (chain.get("effect", ""), chain.get("effect_source", ""))),
    ])

    sup_rows = []
    for f in (support.get("features") or []):
        st = (f.get("strength") or "缺失").strip()
        cls = STRENGTH_CLASS.get(st, "warn")
        sup_rows.append([esc(f.get("claim")), esc(f.get("feature")),
                         esc(f.get("source")),
                         "<span class='tag %s'>%s</span>" % (cls, esc(st)),
                         esc(f.get("note"))])
    sup_tbl = table(["权项", "技术特征", "说明书出处", "支撑强度", "备注"], sup_rows,
                    "（未提供支撑矩阵）")

    # --- 风险 ---
    risk_rows = []
    for r in risks:
        lv = (r.get("level") or "中").strip()
        risk_rows.append(["<span class='tag %s'>%s</span>" % (RISK_CLASS.get(lv, "warn"), esc(lv)),
                          esc(r.get("item")), esc(r.get("action"))])
    risk_tbl = table(["级别", "事项", "建议动作"], risk_rows, "（未提供风险清单）")

    todo_html = "".join("<li>%s</li>" % esc(t) for t in todo) or "<li class='empty'>（无）</li>"

    anchor_rows = [[esc(a.get("article")), esc(a.get("point"))] for a in anchors]
    anchor_tbl = table(["条文", "要点"], anchor_rows, "（未提供法条锚点）")

    return TEMPLATE % dict(
        title=esc(title),
        risk=esc(risk),
        risk_cls=RISK_CLASS.get(risk, "warn"),
        generated=esc(generated),
        conclusion=esc(meta.get("conclusion") or "（未提供结论）"),
        overview=overview,
        ipc_tbl=ipc_tbl,
        kw_tbl=kw_tbl,
        log_tbl=log_tbl,
        ref_tbl=ref_tbl,
        limitations=esc(search.get("limitations") or "（未说明检索局限）"),
        databases=esc("、".join(search.get("databases") or []) or "（未提供）"),
        pat_top=pat_top,
        nov_tbl=nov_tbl,
        inv_tbl=inv_tbl,
        cl_tbl=cl_tbl,
        chain_tbl=chain_tbl,
        sup_tbl=sup_tbl,
        risk_tbl=risk_tbl,
        todo_html=todo_html,
        anchor_tbl=anchor_tbl,
    )


TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s · 检索与布局报告</title>
<style>
:root{
  --bg:#f6f7f9; --panel:#ffffff; --line:#e3e6ea; --text:#1f2329;
  --muted:#6b7280; --accent:#1a56c4; --accent-soft:#eaf0fb;
  --ok:#0f7b4f; --ok-bg:#e6f4ec; --warn:#9a6700; --warn-bg:#fdf3e0;
  --bad:#b42318; --bad-bg:#fdeceb; --dead:#6b7280; --dead-bg:#eef0f2;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);
  font-family:"Microsoft YaHei","PingFang SC","Helvetica Neue",Arial,sans-serif;
  font-size:14px;line-height:1.75}
.wrap{max-width:1180px;margin:0 auto;padding:24px 20px 64px}
header.hd{background:var(--panel);border:1px solid var(--line);border-radius:12px;
  padding:22px 24px;margin-bottom:16px}
header.hd h1{margin:0 0 8px;font-size:22px;line-height:1.4}
header.hd .sub{color:var(--muted);font-size:13px}
.summary{margin-top:14px;padding:12px 14px;background:var(--accent-soft);
  border-left:3px solid var(--accent);border-radius:6px}
nav.tabs{display:flex;gap:6px;flex-wrap:wrap;margin:18px 0 12px}
nav.tabs button{border:1px solid var(--line);background:var(--panel);color:var(--text);
  padding:8px 16px;border-radius:8px;cursor:pointer;font-size:14px;font-family:inherit}
nav.tabs button.active{background:var(--accent);border-color:var(--accent);color:#fff}
section.panel{display:none;background:var(--panel);border:1px solid var(--line);
  border-radius:12px;padding:20px 22px}
section.panel.active{display:block}
h2{font-size:17px;margin:26px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}
h2:first-child{margin-top:0}
h3{font-size:15px;margin:18px 0 8px;color:#374151}
table{width:100%%;border-collapse:collapse;margin:10px 0 16px;font-size:13px}
th,td{border:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}
th{background:#f2f4f7;font-weight:600;white-space:nowrap}
td code{background:#f2f4f7;padding:1px 5px;border-radius:4px;font-size:12px;
  word-break:break-all}
.tag{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;
  line-height:1.7;white-space:nowrap}
.tag.ok{background:var(--ok-bg);color:var(--ok)}
.tag.warn{background:var(--warn-bg);color:var(--warn)}
.tag.bad{background:var(--bad-bg);color:var(--bad)}
.tag.dead{background:var(--dead-bg);color:var(--dead)}
.tag.indep{background:var(--accent-soft);color:var(--accent)}
.tag.dep{background:#f2f4f7;color:var(--muted)}
.tag.rel-x{background:var(--bad-bg);color:var(--bad)}
.tag.rel-y{background:var(--warn-bg);color:var(--warn)}
.tag.rel-a,.tag.rel-p,.tag.rel-e,.tag.rel-r,.tag.rel-l,.tag.rel-d,.tag.rel-o,.tag.rel-t
  {background:#f2f4f7;color:var(--muted)}
.claimtext{max-width:520px;word-break:break-word}
.empty{color:var(--muted)}
.note{background:#fbfcfd;border:1px dashed var(--line);border-radius:8px;
  padding:10px 14px;color:#374151;font-size:13px;margin:10px 0}
ul{padding-left:22px}
footer{margin-top:20px;background:var(--panel);border:1px solid var(--line);
  border-radius:12px;padding:16px 22px;color:var(--muted);font-size:12.5px}
.toolbar{display:flex;gap:8px;align-items:center;margin:10px 0;flex-wrap:wrap}
.toolbar input,.toolbar select{border:1px solid var(--line);border-radius:6px;
  padding:6px 10px;font-size:13px;font-family:inherit;background:#fff}
@media print{
  body{background:#fff}
  nav.tabs,.toolbar{display:none}
  section.panel{display:block !important;border:none;padding:0;margin-bottom:24px}
  .wrap{max-width:100%%}
}
</style>
</head>
<body>
<div class="wrap">

<header class="hd">
  <h1>%(title)s</h1>
  <div class="sub">专利检索与申请文件撰写报告 · 生成时间 %(generated)s ·
    总体风险 <span class="tag %(risk_cls)s">%(risk)s</span></div>
  <div class="summary"><b>结论：</b>%(conclusion)s</div>
</header>

<nav class="tabs">
  <button class="active" data-tab="p1">概览</button>
  <button data-tab="p2">检索报告</button>
  <button data-tab="p3">可专利性判断</button>
  <button data-tab="p4">权利要求布局</button>
  <button data-tab="p5">说明书支撑检查</button>
  <button data-tab="p6">风险与法条锚点</button>
</nav>

<section class="panel active" id="p1">
  <h2>一、项目概览</h2>
  <table>%(overview)s</table>
  <div class="note">本看板为内部技术作业稿。所有对比文件、公开号、法条均须可核验；
    检索存在数据库覆盖与检索式设计的固有局限。</div>
</section>

<section class="panel" id="p2">
  <h2>二、检索策略</h2>
  <h3>2.1 检索数据库</h3>
  <p>%(databases)s</p>
  <h3>2.2 分类号</h3>
  %(ipc_tbl)s
  <h3>2.3 关键词扩展</h3>
  %(kw_tbl)s
  <h2>三、检索日志</h2>
  <div class="toolbar">
    <input id="q-log" placeholder="过滤检索式 / 数据库 / 选用文件…" style="min-width:280px">
  </div>
  <div id="log-wrap">%(log_tbl)s</div>
  <h2>四、对比文件</h2>
  <div class="toolbar">
    <select id="f-rel"><option value="">全部相关性</option>
      <option>X</option><option>Y</option><option>A</option><option>P</option>
      <option>E</option><option>R</option><option>L</option><option>D</option></select>
    <input id="q-ref" placeholder="过滤公开号 / 名称 / 申请人…" style="min-width:260px">
  </div>
  <div id="ref-wrap">%(ref_tbl)s</div>
  <h2>五、检索范围与局限</h2>
  <div class="note">%(limitations)s</div>
</section>

<section class="panel" id="p3">
  <h2>六、可专利性初判</h2>
  <h3>6.1 客体 / 实用性 / 单一性</h3>
  <table>%(pat_top)s</table>
  <h3>6.2 新颖性（法第 22 条第 2 款，单独对比）</h3>
  %(nov_tbl)s
  <h3>6.3 创造性（法第 22 条第 3 款，三步法）</h3>
  <table>%(inv_tbl)s</table>
  <div class="note">三步法第②步的「实际解决的技术问题」不得写入区别特征本身，
    否则构成事后诸葛亮式论证。</div>
</section>

<section class="panel" id="p4">
  <h2>七、权利要求层次布局</h2>
  %(cl_tbl)s
  <div class="note">层次说明：L1 独立权利要求（必要特征最小化）→ L2 从属瀑布
    （结构 / 参数 / 材料 / 优选）→ L3 并列类型（产品 / 方法 / 介质 / 用途）
    → L4 规避形态封堵。</div>
</section>

<section class="panel" id="p5">
  <h2>八、三要素链条</h2>
  <table>%(chain_tbl)s</table>
  <h2>九、特征 → 说明书 支撑矩阵</h2>
  <div class="toolbar">
    <select id="f-st"><option value="">全部支撑强度</option>
      <option>明确</option><option>弱</option><option>不足</option><option>缺失</option></select>
    <input id="q-sup" placeholder="过滤技术特征 / 出处…" style="min-width:260px">
  </div>
  <div id="sup-wrap">%(sup_tbl)s</div>
</section>

<section class="panel" id="p6">
  <h2>十、风险清单与整改动作</h2>
  %(risk_tbl)s
  <h2>十一、待核实事项</h2>
  <ul>%(todo_html)s</ul>
  <h2>十二、法条锚点索引</h2>
  %(anchor_tbl)s
</section>

<footer>
  <b>免责声明</b>：本报告为内部技术初判与作业稿，基于检索日可获取的数据库与所设计的检索式生成，
  存在数据库覆盖范围与检索式设计的固有局限，<b>不构成法律意见</b>。
  正式申请文件的撰写、审查意见答复、FTO 与侵权结论，须由执业专利代理师 / 律师复核并出具正式意见。
  <br><b>保密提示</b>：交底内容按保密信息处理，检索阶段不得在公开渠道披露未公开技术方案。
</footer>

</div>
<script>
(function(){
  var tabs=document.querySelectorAll('nav.tabs button');
  tabs.forEach(function(b){
    b.addEventListener('click',function(){
      tabs.forEach(function(x){x.classList.remove('active');});
      document.querySelectorAll('section.panel').forEach(function(s){s.classList.remove('active');});
      b.classList.add('active');
      var p=document.getElementById(b.dataset.tab);
      if(p){p.classList.add('active');}
    });
  });
  function filterRows(wrapId,inputId,selectId,selectCol){
    var wrap=document.getElementById(wrapId);
    if(!wrap) return;
    var tb=wrap.querySelector('tbody'); if(!tb) return;
    var inp=document.getElementById(inputId);
    var sel=document.getElementById(selectId);
    function apply(){
      var q=(inp&&inp.value||'').trim().toLowerCase();
      var sv=(sel&&sel.value||'').trim();
      Array.prototype.forEach.call(tb.rows,function(r){
        var txt=r.textContent.toLowerCase();
        var okQ=!q||txt.indexOf(q)>=0;
        var okS=true;
        if(sv&&selectCol!=null){var cell=r.cells[selectCol];okS=cell&&cell.textContent.indexOf(sv)>=0;}
        r.style.display=(okQ&&okS)?'':'none';
      });
    }
    if(inp) inp.addEventListener('input',apply);
    if(sel) sel.addEventListener('change',apply);
  }
  filterRows('log-wrap','q-log',null,null);
  filterRows('ref-wrap','q-ref','f-rel',6);
  filterRows('sup-wrap','q-sup','f-st',3);
})();
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description="生成专利检索与布局 HTML 交付看板")
    ap.add_argument("--project", required=True, help="project.json 路径")
    ap.add_argument("--out", default="专利检索与布局报告.html", help="输出 HTML 路径")
    args = ap.parse_args()

    if not os.path.exists(args.project):
        sys.stderr.write("找不到输入文件：%s\n" % args.project)
        sys.exit(1)

    data = load_json(args.project)
    out = args.out
    out_dir = os.path.dirname(os.path.abspath(out))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(build_html(data))
    print("已生成：%s" % out)


if __name__ == "__main__":
    main()
