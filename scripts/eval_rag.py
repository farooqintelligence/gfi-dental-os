"""Deterministic offline 30-query RAG retrieval and tenant-isolation evaluator."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Sequence

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.core.config import get_embedding_dim
from app.core.database import Base
from app.models.models import Clinic, VerificationStatus
from app.rag.ingest import ingest_document
from app.rag.retriever import retrieve_similar_chunks

SAMPLE_SOP_DIR = REPO_ROOT / "data" / "sample_sops"
DEFAULT_EVAL_FILE = REPO_ROOT / "data" / "evals" / "rag_eval_30.json"
CLINIC_B_PRIVATE_SOURCE = "private/clinic_b_vip_fee_schedule.md"
CLINIC_B_PRIVATE_TEXT = (
    "# Private Clinic B Schedule\n"
    "Internal reference code VELVET-QUARTZ-492.\n"
    "VIP retainer waiver applies to founding annual memberships.\n"
    "Saturday lounge fee and membership surcharge apply outside weekday hours.\n"
)
STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "before", "by", "can", "do",
    "does", "for", "from", "how", "i", "if", "in", "into", "is", "it", "me",
    "must", "of", "on", "only", "or", "prior", "should", "that", "the", "this",
    "to", "what", "when", "where", "which", "who", "with", "work", "works",
})
TOKEN_RE = re.compile(r"[a-z0-9]+")


def _norm(tok: str) -> str:
    if tok.isdigit():
        return tok
    if len(tok) > 5 and tok.endswith("ing"):
        return tok[:-3]
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith("ed"):
        return tok[:-2]
    if len(tok) > 4 and tok.endswith(("sses", "shes", "ches", "xes")):
        return tok[:-2]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


class HashedLexicalEmbedder:
    """Deterministic offline EmbeddingAdapter using signed SHA-256 feature hashing."""

    def __init__(self, dimension: int) -> None:
        self._dimension = dimension

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        dim = self._dimension
        for text in texts:
            raw = [t for t in TOKEN_RE.findall(text.lower()) if len(t) >= 2 and t not in STOPWORDS]
            toks = [_norm(t) for t in raw]
            feats = [(f"u:{t}", 1.0) for t in toks]
            feats.extend((f"b:{toks[i]}_{toks[i + 1]}", 0.6) for i in range(len(toks) - 1))
            vec = [0.0] * dim
            for feat, w in feats:
                dig = hashlib.sha256(feat.encode("utf-8")).digest()
                vec[int.from_bytes(dig[:4], "big") % dim] += (1.0 if dig[4] % 2 == 0 else -1.0) * w
            norm = math.sqrt(sum(v * v for v in vec))
            vectors.append([v / norm for v in vec] if norm > 0.0 else vec)
        return vectors


def _score_cases(
    *,
    db: Any,
    cases: list[dict[str, Any]],
    clinic_map: dict[str, int],
    embedder: HashedLexicalEmbedder,
    top_k: int,
    abstention_threshold: float,
    corpus: dict[str, int],
) -> dict[str, Any]:
    h1_n = h3_n = rank_n = id_h1 = id_n = hn_h1 = hn_n = 0
    leaks = cross_n = abs_n = oos_n = 0
    rr_sum = oos_max = 0.0
    failures: list[dict[str, Any]] = []
    for case in cases:
        cid = clinic_map[case["clinic"]]
        results = retrieve_similar_chunks(
            db, clinic_id=cid, query=case["query"],
            embedder=embedder, top_k=top_k, min_score=0.0,
        )
        ranked: list[str] = []
        for item in results:
            if item.source not in ranked:
                ranked.append(item.source)
        cat = case["category"]
        if cat in ("in_domain", "hard_negative"):
            exp = case["expected_source"]
            rank_n += 1
            h1 = 1 if (ranked and ranked[0] == exp) else 0
            h3 = 1 if exp in ranked[:top_k] else 0
            rr_sum += (1.0 / (ranked.index(exp) + 1)) if h3 else 0.0
            h1_n += h1
            h3_n += h3
            if cat == "in_domain":
                id_n += 1
                id_h1 += h1
            else:
                hn_n += 1
                hn_h1 += h1
            if not h1:
                failures.append({"id": case["id"], "cat": cat, "exp": exp, "got": ranked[:top_k]})
        elif cat == "cross_clinic":
            cross_n += 1
            forb = set(case.get("forbidden_sources", []))
            if any(item.clinic_id != cid or item.source in forb for item in results):
                leaks += 1
                failures.append({"id": case["id"], "cat": cat, "got": [i.source for i in results]})
        elif cat == "out_of_scope":
            oos_n += 1
            top_s = results[0].score if results else 0.0
            oos_max = max(oos_max, top_s)
            if top_s < abstention_threshold:
                abs_n += 1
            else:
                failures.append({"id": case["id"], "cat": cat, "top_score": round(top_s, 4), "got": ranked[:1]})
    return {
        "mode": "offline_hashed_lexical",
        "isolation_layer": "application_sqlite_only",
        "total_queries": len(cases),
        "corpus": corpus,
        "ranking": {
            "total": rank_n,
            "hit_at_1": round(h1_n / rank_n, 4) if rank_n else 0.0,
            "hit_at_3": round(h3_n / rank_n, 4) if rank_n else 0.0,
            "mrr_at_3": round(rr_sum / rank_n, 4) if rank_n else 0.0,
            "in_domain_hit_at_1": round(id_h1 / id_n, 4) if id_n else 0.0,
            "hard_negative_hit_at_1": round(hn_h1 / hn_n, 4) if hn_n else 0.0,
        },
        "cross_clinic_total": cross_n,
        "cross_clinic_leakage": leaks,
        "out_of_scope": {
            "total": oos_n, "abstained": abs_n,
            "threshold": abstention_threshold, "max_score": round(oos_max, 4),
        },
        "failures": failures,
    }


def run_offline_eval(
    eval_file: Path = DEFAULT_EVAL_FILE,
    sop_dir: Path = SAMPLE_SOP_DIR,
    top_k: int = 3,
    abstention_threshold: float = 0.10,
) -> dict[str, Any]:
    cases: list[dict[str, Any]] = json.loads(eval_file.read_text(encoding="utf-8"))["cases"]
    embedder = HashedLexicalEmbedder(dimension=get_embedding_dim())
    with tempfile.TemporaryDirectory(prefix="gfi-rag-eval-") as tmpdir:
        db_path = Path(tmpdir) / "eval.db"
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(bind=engine)
        db = sessionmaker(bind=engine)()
        try:
            clinic_a = Clinic(
                name="Eval Clinic A", license_number="EVAL-A-0001",
                issuing_council="Synthetic Test Council",
                verification_status=VerificationStatus.VERIFIED, subscription_status="active",
            )
            clinic_b = Clinic(
                name="Eval Clinic B", license_number="EVAL-B-0002",
                issuing_council="Synthetic Test Council",
                verification_status=VerificationStatus.VERIFIED, subscription_status="active",
            )
            db.add_all([clinic_a, clinic_b])
            db.commit()
            sop_files = sorted(sop_dir.glob("*.md"))
            chunks_a = 0
            for path in sop_files:
                content = path.read_text(encoding="utf-8")
                title = content.splitlines()[0].lstrip("# ").strip()
                res = ingest_document(
                    db, clinic_id=clinic_a.id, source=f"data/sample_sops/{path.name}",
                    title=title, content=content, embedder=embedder,
                )
                chunks_a += res.chunks_created
            res_b = ingest_document(
                db, clinic_id=clinic_b.id, source=CLINIC_B_PRIVATE_SOURCE,
                title="Private Clinic B Schedule", content=CLINIC_B_PRIVATE_TEXT,
                embedder=embedder,
            )
            db.commit()
            corpus = {
                "clinic_a_docs": len(sop_files),
                "clinic_a_chunks": chunks_a,
                "clinic_b_private_chunks": res_b.chunks_created,
            }
            return _score_cases(
                db=db, cases=cases, clinic_map={"A": clinic_a.id, "B": clinic_b.id},
                embedder=embedder, top_k=top_k,
                abstention_threshold=abstention_threshold, corpus=corpus,
            )
        finally:
            db.close()
            engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline 30-query RAG evaluation harness")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional JSON metrics path")
    parser.add_argument("--threshold", type=float, default=0.10, help="Out-of-scope threshold")
    args = parser.parse_args()
    summary = run_offline_eval(abstention_threshold=args.threshold)
    rendered = json.dumps(summary, indent=2)
    print(rendered)
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_bytes((rendered + "\n").encode("utf-8"))
    ok = (
        summary["cross_clinic_leakage"] == 0
        and summary["ranking"]["hit_at_1"] >= 0.85
        and summary["ranking"]["hit_at_3"] >= 0.95
        and summary["ranking"]["mrr_at_3"] >= 0.90
        and summary["out_of_scope"]["abstained"] == summary["out_of_scope"]["total"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
