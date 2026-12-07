# -*- coding: utf-8 -*-
"""
本地文档问答 Demo（RAG 最小可用版，零第三方依赖）
=====================================================
能力：
  1. 文档解析：读取 corpus/ 下的 Markdown，按标题 + 段落切块
  2. 检索：TF-IDF（中文字符二元组 + 英文/数字词）余弦相似度
  3. 回答：抽取式——从命中的段落里挑最相关的句子，逐句附出处
  4. 报告：--demo 跑一组固定问题，生成可直接演示/截图的 report.html

设计取舍（面试/客户常问）：
  - 为什么不用向量库？演示环境要零依赖、可离线复现；TF-IDF 在 20~50 个块的小语料上
    召回足够，且能解释「为什么命中这一段」。生产可平滑换成 bge + FAISS，接口不变。
  - 为什么是抽取式？没有大模型 key 时也能给出有出处的答案，不编造。
    接上任意 OpenAI 兼容接口即可把抽取结果作为上下文交给模型生成。

用法：
  python rag.py "工单超时怎么处理"
  python rag.py --demo            # 生成 report.html
  python rag.py --rebuild         # 强制重建索引
"""
import argparse
import html
import json
import math
import os
import re
import time
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS = os.path.join(HERE, "corpus")
INDEX = os.path.join(HERE, "index.json")
REPORT = os.path.join(HERE, "report.html")

CJK = re.compile(r"[一-鿿]+")
ASCII_WORD = re.compile(r"[a-z0-9_]+")


def tokenize(text):
    """中文按字符二元组，英文/数字按词。"""
    t = text.lower()
    toks = ASCII_WORD.findall(t)
    for seg in CJK.findall(t):
        if len(seg) == 1:
            toks.append(seg)
        else:
            toks.extend(seg[i:i + 2] for i in range(len(seg) - 1))
    return toks


def split_sentences(text):
    parts = re.split(r"(?<=[。！？；!?;])|\n+", text)
    return [p.strip() for p in parts if p.strip()]


def chunk_document(name, text, max_len=320, overlap=50):
    """按标题分段，再切成不超过 max_len 的块。"""
    chunks = []
    heading = ""
    buf = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if buf:
                chunks.extend(_pack(buf, name, heading, max_len, overlap))
                buf = []
            heading = line.lstrip("#").strip()
            continue
        buf.append(line)
    if buf:
        chunks.extend(_pack(buf, name, heading, max_len, overlap))
    return chunks


def _pack(lines, name, heading, max_len, overlap):
    text = "\n".join(lines)
    out = []
    if len(text) <= max_len:
        return [{"doc": name, "heading": heading, "text": text}]
    start = 0
    while start < len(text):
        piece = text[start:start + max_len]
        # 尽量在句号处断开
        cut = max(piece.rfind("。"), piece.rfind("；"), piece.rfind("\n"))
        if 0 < cut < max_len - 30:
            block = piece[:cut + 1]
        else:
            block = piece
        out.append({"doc": name, "heading": heading, "text": block.strip()})
        if start + len(block) >= len(text):
            break
        start += max(1, len(block) - overlap)
    return out


def build_index():
    docs = []
    for fn in sorted(os.listdir(CORPUS)):
        if not fn.endswith(".md"):
            continue
        with open(os.path.join(CORPUS, fn), "r", encoding="utf-8") as f:
            docs.extend(chunk_document(fn, f.read()))

    df = Counter()
    for c in docs:
        c["tokens"] = tokenize(c["text"] + " " + c["heading"])
        c["tf"] = Counter(c["tokens"])
        df.update(set(c["tokens"]))

    n = len(docs)
    idf = {t: math.log((n + 1) / (d + 1)) + 1.0 for t, d in df.items()}
    for c in docs:
        vec = {t: (1 + math.log(f)) * idf.get(t, 1.0) for t, f in c["tf"].items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        c["vec"] = vec
        c["norm"] = norm

    payload = {"built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "n_chunks": n, "idf": idf, "chunks": docs}
    with open(INDEX, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    return payload


def load_index(rebuild=False):
    if rebuild or not os.path.exists(INDEX):
        return build_index()
    with open(INDEX, "r", encoding="utf-8") as f:
        return json.load(f)


def search(index, query, top_k=4):
    q_tf = Counter(tokenize(query))
    idf = index["idf"]
    qv = {t: (1 + math.log(f)) * idf.get(t, 1.0) for t, f in q_tf.items()}
    qnorm = math.sqrt(sum(v * v for v in qv.values())) or 1.0

    scored = []
    for c in index["chunks"]:
        dot = 0.0
        for t, w in qv.items():
            v = c["vec"].get(t)
            if v:
                dot += w * v
        if dot:
            scored.append((dot / (qnorm * c["norm"]), c))
    scored.sort(key=lambda x: -x[0])
    return scored[:top_k]


def extract_answer(query, hits):
    """从命中块里抽最相关的 1-3 句，带出处。"""
    q_tokens = set(tokenize(query))
    sentences = []
    for rank, (score, c) in enumerate(hits):
        head_tokens = set(tokenize(c["heading"]))
        for s in split_sentences(c["text"]):
            if len(s) < 8:
                continue
            st = set(tokenize(s))
            overlap = len(q_tokens & st)
            if overlap == 0:
                continue
            head_overlap = len(q_tokens & head_tokens)
            # 有数字/百分比/时限的句子更像答案
            bonus = 0.6 if re.search(r"\d", s) else 0.0
            # 块本身的检索分越高，句子的可信度越高
            total = overlap + 0.8 * head_overlap + bonus + 2.0 * score
            # FAQ 的「Q：」行只是提问，不是答案，直接跳过
            if s.startswith(("Q：", "Q:")):
                continue
            sentences.append((total, -rank, s, c))
    sentences.sort(key=lambda x: (-x[0], x[1]))
    if not sentences:
        return []
    floor = sentences[0][0] * 0.45
    picked, seen = [], set()
    for score_val, _, s, c in sentences:
        if score_val < floor:
            break
        key = s[:30]
        if key in seen:
            continue
        seen.add(key)
        picked.append((s, c))
        if len(picked) >= 3:
            break
    return picked


def answer(query, index):
    t0 = time.time()
    hits = search(index, query)
    picked = extract_answer(query, hits)
    elapsed = (time.time() - t0) * 1000

    lines = [f"问题：{query}", ""]
    if not picked:
        lines.append("没在文档里找到直接答案。")
    else:
        lines.append("答案：")
        for i, (s, c) in enumerate(picked, 1):
            lines.append(f"  {i}. {s}")
            lines.append(f"     出处：{c['doc']} · {c['heading']}")
    lines.append("")
    lines.append("检索结果（相关度）：")
    for score, c in hits:
        lines.append(f"  {score:.3f}  {c['doc']} · {c['heading']}")
    lines.append(f"耗时 {elapsed:.1f} ms")
    return "\n".join(lines), hits, picked, elapsed


DEMO_QUESTIONS = [
    "工单超过24小时没人处理会怎样？",
    "开放API每分钟能调用多少次？",
    "采集结果可以导出成什么格式？",
    "私有化部署最低服务器配置要求是什么？",
    "SLA 的可用性承诺是多少，达不到怎么赔？",
    "忘记密码了怎么办？",
]


def write_report(all_results):
    rows = []
    for q, hits, picked, elapsed in all_results:
        ans = "".join(
            f"<li>{html.escape(s)}<span class='src'>—— {html.escape(c['doc'])} · {html.escape(c['heading'])}</span></li>"
            for s, c in picked) or "<li class='miss'>文档中没有找到直接答案</li>"
        srcs = "".join(
            f"<tr><td class='score'>{sc:.3f}</td><td>{html.escape(c['doc'])}</td>"
            f"<td>{html.escape(c['heading'])}</td><td class='txt'>{html.escape(c['text'][:90])}…</td></tr>"
            for sc, c in hits)
        rows.append(f"""
        <section class="qa">
          <h2>{html.escape(q)}</h2>
          <ul class="answer">{ans}</ul>
          <table><thead><tr><th>相关度</th><th>文档</th><th>章节</th><th>命中片段</th></tr></thead>
          <tbody>{srcs}</tbody></table>
          <div class="meta">检索耗时 {elapsed:.1f} ms</div>
        </section>""")

    doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>RAG 文档问答 · 演示报告</title>
<style>
 body{{font-family:"Microsoft YaHei","PingFang SC",sans-serif;background:#f5f7fa;color:#222;margin:0;padding:32px}}
 .wrap{{max-width:960px;margin:0 auto}}
 h1{{font-size:24px;margin:0 0 6px}}
 .sub{{color:#667;margin-bottom:24px;font-size:13px}}
 .qa{{background:#fff;border-radius:10px;padding:20px 24px;margin-bottom:18px;box-shadow:0 1px 4px rgba(0,0,0,.06)}}
 h2{{font-size:16px;margin:0 0 12px;color:#1a4f8b}}
 ul.answer{{margin:0 0 14px;padding-left:20px;line-height:1.9}}
 ul.answer li{{margin-bottom:6px}}
 .src{{display:block;color:#7a8;font-size:12px;margin-top:2px}}
 .miss{{color:#c33}}
 table{{width:100%;border-collapse:collapse;font-size:12px}}
 th{{text-align:left;color:#667;font-weight:normal;border-bottom:1px solid #e3e8ef;padding:6px 8px}}
 td{{border-bottom:1px solid #f0f3f7;padding:6px 8px;vertical-align:top}}
 td.score{{color:#1a73e8;font-weight:bold;width:64px}}
 td.txt{{color:#889}}
 .meta{{text-align:right;color:#99a;font-size:11px;margin-top:8px}}
</style></head><body><div class="wrap">
<h1>RAG 文档问答 · 演示报告</h1>
<div class="sub">语料：8 份虚构企业文档（云枢科技）· 检索：TF-IDF 字符二元组 · 回答：抽取式带出处</div>
{''.join(rows)}
</div></body></html>"""
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write(doc)
    return REPORT


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="?", help="要问的问题")
    ap.add_argument("--demo", action="store_true", help="跑固定问题集并生成 HTML 报告")
    ap.add_argument("--rebuild", action="store_true", help="重建索引")
    ap.add_argument("--topk", type=int, default=4)
    args = ap.parse_args()

    index = load_index(args.rebuild)
    print(f"索引：{index['n_chunks']} 个块，构建于 {index['built_at']}\n")

    if args.demo:
        results = []
        for q in DEMO_QUESTIONS:
            text, hits, picked, elapsed = answer(q, index)
            print(text)
            print("-" * 60)
            results.append((q, hits, picked, elapsed))
        p = write_report(results)
        print("报告已生成：", p)
        return

    if not args.query:
        ap.error("请给一个问题，或加 --demo")

    text, _, _, _ = answer(args.query, index)
    print(text)


if __name__ == "__main__":
    main()
