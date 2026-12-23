#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RAG 評測腳本

用固定題庫（eval/questions.yaml）量測：
  檢索品質：Hit@1 / Hit@3 / Hit@k、MRR@k（正確檔案是否出現在前 k 個片段）
  回答品質：關鍵字命中率、是否引用正確檔案、無答案題目的拒答率

知識庫 = 本工具自己的程式碼與文件 + eval/corpus/ 下的 Java 範例專案，
clone 下來就能重現，不需要另外準備專案。

用法：
  python eval/run_eval.py --check                    # 只檢查題庫（不需模型）
  python eval/run_eval.py --retrieval-only           # 只評檢索（只需 Ollama Embedding）
  python eval/run_eval.py                            # 檢索 + 回答（另需 LLM API）
  python eval/run_eval.py --retrieval-only --chunks 800:160,1500:300,2500:500
                                                     # 比較不同切塊大小
"""

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import yaml

REPO = Path(__file__).resolve().parent.parent
EVAL_DIR = REPO / "eval"
CORPUS_DIR = EVAL_DIR / "corpus"
CS_PREFIX = "cs:"
CS_PATH = "eval/corpus/customer-service/"
COLLECTION = "knowledge_base"

sys.path.insert(0, str(REPO))

# 判斷「拒答」的用語：無答案題目的回答包含其中之一，就算正確拒答
REFUSAL_PATTERNS = [
    "無法", "找不到", "沒有找到", "未找到", "查無", "沒有提到", "未提及", "沒有提及",
    "並未", "沒有相關", "未包含", "沒有包含", "不包含", "無相關", "不清楚", "無從",
    "沒有資訊", "沒有足夠", "不足以", "未提供", "沒有提供", "沒有使用", "未使用",
    "not found", "no information", "not mentioned", "cannot",
]


# ── 題庫 ──────────────────────────────────────────────────────
def expand_source(src: str) -> str:
    return CS_PATH + src[len(CS_PREFIX):] if src.startswith(CS_PREFIX) else src


def load_questions(path: Path) -> List[Dict]:
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    questions = data["questions"]
    ids = [q["id"] for q in questions]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        raise ValueError(f"題號重複: {sorted(dup)}")
    for q in questions:
        q["sources"] = [expand_source(s) for s in (q.get("sources") or [])]
        q["keywords"] = q.get("keywords") or []
        q["answerable"] = q["category"] != "unanswerable"
        if q["answerable"] and not q["sources"]:
            raise ValueError(f"{q['id']}: 有答案的題目必須填 sources")
    return questions


def check_questions(questions: List[Dict]) -> int:
    """確認每題的 sources 存在，且每組關鍵字至少出現在一個 sources 檔案中。"""
    problems = 0
    for q in questions:
        if not q["answerable"]:
            continue
        texts = []
        for s in q["sources"]:
            p = REPO / s
            if not p.exists():
                print(f"  ✗ {q['id']}: 找不到檔案 {s}")
                problems += 1
                continue
            texts.append(p.read_text(encoding="utf-8", errors="ignore").lower())
        for group in q["keywords"]:
            if not any(kw.lower() in t for kw in group for t in texts):
                print(f"  ✗ {q['id']}: 關鍵字 {group} 不在任何 sources 檔案中")
                problems += 1
    return problems


# ── 知識庫 ────────────────────────────────────────────────────
def load_config() -> dict:
    with open(REPO / "config.yaml", "r", encoding="utf-8-sig") as f:
        return yaml.safe_load(f)


def collect_files(cfg: dict) -> List[Path]:
    """本工具根目錄的檔案（不遞迴）+ eval/corpus 下的所有檔案，依 config 的副檔名過濾。"""
    exts = set(cfg["project"]["file_extensions"])
    files = [p for p in REPO.iterdir() if p.is_file() and p.suffix in exts]
    files += [p for p in CORPUS_DIR.rglob("*") if p.is_file() and p.suffix in exts]
    return sorted(files)


def rel(path_str: str) -> str:
    try:
        return Path(path_str).resolve().relative_to(REPO).as_posix()
    except ValueError:
        return Path(path_str).as_posix()


def fingerprint(files: List[Path]) -> str:
    h = hashlib.sha1()
    for p in files:
        h.update(rel(str(p)).encode())
        h.update(hashlib.sha1(p.read_bytes()).digest())
    return h.hexdigest()


def make_embeddings(cfg: dict):
    from langchain_ollama import OllamaEmbeddings
    return OllamaEmbeddings(model=cfg["embedding"]["model"], base_url=cfg["embedding"]["base_url"])


def make_llm(cfg: dict):
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        base_url=cfg["llm"]["base_url"],
        api_key=cfg["llm"].get("api_key", "not-needed"),
        model=cfg["llm"]["model"],
        temperature=cfg["llm"]["temperature"],
        max_tokens=cfg["llm"]["max_tokens"],
    )


def build_or_load_index(cfg: dict, files: List[Path], chunk_size: int, overlap: int, rebuild: bool):
    """依切塊設定建立（或沿用快取的）評測用向量資料庫，切塊方式與 rag_builder.py 相同。"""
    from rag_builder import RAGBuilder, Chroma

    key = hashlib.sha1(
        f"{fingerprint(files)}|{cfg['embedding']['model']}|{chunk_size}|{overlap}".encode()
    ).hexdigest()[:10]
    persist = EVAL_DIR / ".chroma" / f"cs{chunk_size}_ov{overlap}_{key}"
    info_file = persist / "eval_index.json"
    embeddings = make_embeddings(cfg)

    if persist.exists() and info_file.exists() and not rebuild:
        info = json.loads(info_file.read_text(encoding="utf-8"))
        print(f"  沿用快取的知識庫 {persist.name}（{info['chunks']} 個片段）")
        vs = Chroma(persist_directory=str(persist), embedding_function=embeddings, collection_name=COLLECTION)
        return vs, info["chunks"]

    if persist.exists():
        import shutil
        shutil.rmtree(persist)

    builder = RAGBuilder(str(REPO / "config.yaml"))
    builder.config["chunking"] = {"chunk_size": chunk_size, "chunk_overlap": overlap}
    docs = builder.load_documents([str(p) for p in files], ["customer-service"])
    chunks = builder.split_documents(docs)

    print(f"  向量化 {len(chunks)} 個片段...")
    vs = None
    for i in range(0, len(chunks), 100):
        batch = chunks[i:i + 100]
        if vs is None:
            vs = Chroma.from_documents(documents=batch, embedding=embeddings,
                                       persist_directory=str(persist), collection_name=COLLECTION)
        else:
            vs.add_documents(batch)
    info_file.write_text(json.dumps({"chunks": len(chunks), "files": len(files)}), encoding="utf-8")
    return vs, len(chunks)


# ── 計分 ──────────────────────────────────────────────────────
def strip_think(text: str) -> str:
    """移除推理模型輸出的 <think>...</think> 區塊。"""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def keyword_hits(answer: str, groups: List[List[str]]) -> int:
    a = answer.lower()
    return sum(1 for g in groups if any(kw.lower() in a for kw in g))


def cites_source(answer: str, sources: List[str]) -> bool:
    a = answer.lower()
    for s in sources:
        name = Path(s).name.lower()
        stem = Path(s).stem.lower()
        if name in a or (len(stem) >= 6 and stem not in ("readme",) and stem in a):
            return True
    return False


def is_refusal(answer: str) -> bool:
    a = answer.lower()
    return any(p.lower() in a for p in REFUSAL_PATTERNS)


def first_hit_rank(retrieved: List[str], expected: List[str]) -> Optional[int]:
    for i, r in enumerate(retrieved, 1):
        if r in expected:
            return i
    return None


def short(path: str) -> str:
    """報告用的短路徑：cs: = eval/corpus/customer-service/，並省略 Java 套件路徑。"""
    if path.startswith(CS_PATH):
        path = CS_PREFIX + path[len(CS_PATH):]
    return path.replace("src/main/java/com/example/customerservice/", "…/")


def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


# ── 主流程 ────────────────────────────────────────────────────
def evaluate(cfg, questions, vs, top_k, llm, prompt_template) -> List[Dict]:
    k_retrieve = max(top_k, 3)
    rows = []
    for q in questions:
        t0 = time.time()
        docs = vs.similarity_search(q["question"], k=k_retrieve)
        retrieved = [rel(d.metadata.get("source", "")) for d in docs]
        row = {
            "id": q["id"], "category": q["category"], "question": q["question"],
            "expected": q["sources"], "retrieved": retrieved[:top_k],
        }
        if q["answerable"]:
            rank = first_hit_rank(retrieved[:top_k], q["sources"])
            row["rank"] = rank
            row["mrr"] = 1 / rank if rank else 0.0
            row["hit@1"] = rank is not None and rank <= 1
            row["hit@3"] = first_hit_rank(retrieved[:3], q["sources"]) is not None
            row[f"hit@{top_k}"] = rank is not None
        if llm is not None:
            context = "\n\n".join(d.page_content for d in docs[:top_k])
            prompt = prompt_template.format(context=context, question=q["question"])
            answer = strip_think(llm.invoke(prompt).content)
            row["answer"] = answer
            if q["answerable"]:
                hits = keyword_hits(answer, q["keywords"])
                row["keyword_hits"] = f"{hits}/{len(q['keywords'])}"
                row["answer_ok"] = hits == len(q["keywords"])
                row["cites_source"] = cites_source(answer, q["sources"])
            else:
                row["answer_ok"] = is_refusal(answer)
        row["seconds"] = round(time.time() - t0, 2)
        rows.append(row)
        status = ""
        if "rank" in row:
            status += f"rank={row['rank'] or '-'} "
        if "answer_ok" in row:
            status += "答對" if row["answer_ok"] else "答錯"
        print(f"  [{q['id']}] {status}")
    return rows


def summarize(rows: List[Dict], top_k: int) -> Dict:
    ans = [r for r in rows if r["category"] != "unanswerable"]
    una = [r for r in rows if r["category"] == "unanswerable"]
    mean = lambda xs: sum(xs) / len(xs) if xs else 0.0
    s = {
        "n_answerable": len(ans), "n_unanswerable": len(una),
        "hit@1": mean([r["hit@1"] for r in ans]),
        "hit@3": mean([r["hit@3"] for r in ans]),
        f"hit@{top_k}": mean([r[f"hit@{top_k}"] for r in ans]),
        "mrr": mean([r["mrr"] for r in ans]),
        "by_category": {},
        "avg_seconds": mean([r["seconds"] for r in rows]),
    }
    for cat in sorted({r["category"] for r in ans}):
        rs = [r for r in ans if r["category"] == cat]
        s["by_category"][cat] = {"n": len(rs), f"hit@{top_k}": mean([r[f"hit@{top_k}"] for r in rs]),
                                 "mrr": mean([r["mrr"] for r in rs])}
    if rows and "answer_ok" in rows[0]:
        s["answer_accuracy"] = mean([r["answer_ok"] for r in ans])
        s["citation_rate"] = mean([r["cites_source"] for r in ans])
        s["refusal_rate"] = mean([r["answer_ok"] for r in una])
    return s


def write_report(out_dir: Path, cfg, runs, top_k, n_files, with_answers):
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# RAG 評測報告", "",
        f"- 執行時間：{datetime.now().isoformat(timespec='seconds')}",
        f"- Embedding：`{cfg['embedding']['model']}`",
        f"- LLM：`{cfg['llm']['model']}`" if with_answers else "- LLM：未評測（--retrieval-only）",
        f"- 知識庫：{n_files} 個檔案；題庫：{runs[0]['summary']['n_answerable']} 題有答案 + "
        f"{runs[0]['summary']['n_unanswerable']} 題無答案",
        f"- 每次檢索片段數 k = {top_k}", "",
        "## 總覽", "",
    ]
    head = f"| 切塊（大小 / 重疊） | 片段數 | Hit@1 | Hit@3 | Hit@{top_k} | MRR@{top_k} |"
    sep = "|---|---|---|---|---|---|"
    if with_answers:
        head += " 回答正確率 | 引用正確檔案 | 無答案題拒答率 |"
        sep += "---|---|---|"
    lines += [head, sep]
    for run in runs:
        s = run["summary"]
        line = (f"| {run['chunk_size']} / {run['overlap']} | {run['chunks']} | {pct(s['hit@1'])} | "
                f"{pct(s['hit@3'])} | {pct(s[f'hit@{top_k}'])} | {s['mrr']:.3f} |")
        if with_answers:
            line += f" {pct(s['answer_accuracy'])} | {pct(s['citation_rate'])} | {pct(s['refusal_rate'])} |"
        lines.append(line)

    for run in runs:
        s = run["summary"]
        lines += ["", f"## 切塊 {run['chunk_size']} / {run['overlap']}：各類別", "",
                  f"| 類別 | 題數 | Hit@{top_k} | MRR@{top_k} |", "|---|---|---|---|"]
        for cat, c in s["by_category"].items():
            lines.append(f"| {cat} | {c['n']} | {pct(c[f'hit@{top_k}'])} | {c['mrr']:.3f} |")
        lines += ["", "### 逐題結果", "",
                  "| 題號 | 問題 | 正確檔案排名 | " + ("回答 | " if with_answers else "") + "前 3 名來源 |",
                  "|---|---|---|" + ("---|" if with_answers else "") + "---|"]
        for r in run["rows"]:
            rank = "—" if r["category"] == "unanswerable" else (str(r["rank"]) if r["rank"] else "✗ 未命中")
            top3 = "<br>".join(f"`{short(p)}`" for p in r["retrieved"][:3])
            ans = ""
            if with_answers:
                if r["category"] == "unanswerable":
                    ans = ("✓ 拒答" if r["answer_ok"] else "✗ 未拒答") + " | "
                else:
                    ans = ("✓ " if r["answer_ok"] else "✗ ") + r["keyword_hits"] + " | "
            lines.append(f"| {r['id']} | {r['question']} | {rank} | {ans}{top3} |")

    lines += ["", "## 指標說明", "",
              "- **Hit@n**：正確檔案的片段出現在前 n 個檢索結果中的題目比例（只算有答案的題目）。",
              "- **MRR@k**：正確檔案第一次出現排名的倒數平均（第 1 名 = 1，第 2 名 = 0.5，未命中 = 0）。",
              "- **回答正確率**：回答包含題庫指定的全部關鍵字。",
              "- **引用正確檔案**：回答中提到正確來源的檔名。",
              "- **無答案題拒答率**：知識庫沒有答案的題目，回答明確表示找不到或無法回答。",
              "- 回答評分為規則式（關鍵字比對），可能誤判同義改寫，建議搭配逐題結果人工檢查。"]
    (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out_dir / "details.json").write_text(json.dumps(runs, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_chunks(spec: str, cfg: dict):
    if not spec:
        return [(cfg["chunking"]["chunk_size"], cfg["chunking"]["chunk_overlap"])]
    pairs = []
    for item in spec.split(","):
        size, ov = item.split(":")
        pairs.append((int(size), int(ov)))
    return pairs


def main(argv=None):
    ap = argparse.ArgumentParser(description="RAG 評測：檢索命中率與回答品質")
    ap.add_argument("--questions", default=str(EVAL_DIR / "questions.yaml"))
    ap.add_argument("--check", action="store_true", help="只檢查題庫，不需要任何模型")
    ap.add_argument("--retrieval-only", action="store_true", help="只評檢索，不呼叫 LLM")
    ap.add_argument("--chunks", default="", help="切塊設定，例如 1500:300 或 800:160,1500:300（預設讀 config.yaml）")
    ap.add_argument("--top-k", type=int, default=None, help="檢索片段數（預設讀 config.yaml 的 search_top_k）")
    ap.add_argument("--ids", default="", help="只跑指定題號，例如 J01,T03")
    ap.add_argument("--rebuild", action="store_true", help="忽略快取，重建評測用知識庫")
    ap.add_argument("--out", default=str(EVAL_DIR / "results"))
    args = ap.parse_args(argv)

    questions = load_questions(Path(args.questions))
    if args.ids:
        wanted = set(args.ids.split(","))
        questions = [q for q in questions if q["id"] in wanted]

    print(f"題庫：{len(questions)} 題")
    problems = check_questions(questions)
    if args.check:
        print("✓ 題庫檢查通過" if not problems else f"✗ 題庫有 {problems} 個問題")
        return 1 if problems else 0
    if problems:
        print(f"✗ 題庫有 {problems} 個問題，請先修正（可用 --check 檢查）")
        return 1

    cfg = load_config()
    top_k = args.top_k or cfg["vectorstore"]["search_top_k"]
    files = collect_files(cfg)
    print(f"知識庫：{len(files)} 個檔案")

    llm, prompt_template = None, None
    if not args.retrieval_only:
        from rag_query import PROMPT_TEMPLATE
        llm, prompt_template = make_llm(cfg), PROMPT_TEMPLATE

    runs = []
    for size, ov in parse_chunks(args.chunks, cfg):
        print(f"\n=== 切塊 {size} / 重疊 {ov}，k = {top_k} ===")
        try:
            vs, n_chunks = build_or_load_index(cfg, files, size, ov, args.rebuild)
            rows = evaluate(cfg, questions, vs, top_k, llm, prompt_template)
        except Exception as e:
            print(f"\n❌ 評測失敗：{e}")
            print("   請確認 Ollama 已啟動並下載 Embedding 模型："
                  f"ollama pull {cfg['embedding']['model']}")
            if llm is not None:
                print(f"   以及 LLM API 可以連線：{cfg['llm']['base_url']}（或改用 --retrieval-only）")
            return 1
        runs.append({"chunk_size": size, "overlap": ov, "chunks": n_chunks, "top_k": top_k,
                     "summary": summarize(rows, top_k), "rows": rows})

    write_report(Path(args.out), cfg, runs, top_k, len(files), llm is not None)
    print("\n" + "=" * 60)
    for run in runs:
        s = run["summary"]
        msg = (f"切塊 {run['chunk_size']}/{run['overlap']}：Hit@1 {pct(s['hit@1'])}、"
               f"Hit@3 {pct(s['hit@3'])}、Hit@{top_k} {pct(s[f'hit@{top_k}'])}、MRR {s['mrr']:.3f}")
        if "answer_accuracy" in s:
            msg += (f"；回答正確率 {pct(s['answer_accuracy'])}、引用 {pct(s['citation_rate'])}、"
                    f"拒答 {pct(s['refusal_rate'])}")
        print(msg)
    print(f"報告：{Path(args.out) / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
