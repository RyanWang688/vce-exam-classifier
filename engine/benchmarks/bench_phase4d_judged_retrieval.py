"""Evaluate a locally judged, closed dev pool without exporting question text."""

import argparse
import json
import sqlite3
import statistics
import tempfile
from pathlib import Path

from mie.data import CanonicalQuestion, DatasetSplit, SQLiteQuestionRepository
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery


def evaluate(database: Path, judgments: Path):
    labels = json.loads(judgments.read_text(encoding="utf-8"))
    ids = set(labels["pool"])
    if len(ids) != len(labels["pool"]) or not ids or not labels["queries"]:
        raise ValueError("Expected a nonempty unique pool and at least one query")
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as source:
        questions = []
        for sid in labels["pool"]:
            row = source.execute("SELECT payload_json FROM questions WHERE source_id=? AND split_set='dev'",
                                 (sid,)).fetchone()
            if row is None:
                raise ValueError("Judgment refers to an item outside the dev snapshot")
            questions.append(CanonicalQuestion.model_validate_json(row[0]))

    scores = {}
    with tempfile.TemporaryDirectory() as tmp:
        repo = SQLiteQuestionRepository(str(Path(tmp) / "pool.db"), persistent_connection=True)
        try:
            repo.upsert_questions(questions)
            engine = HybridMathRetrievalEngine(repo)
            count = engine.rebuild_index(allowed_splits=[DatasetSplit.DEV])
            if count != len(ids):
                raise ValueError("Indexed pool differs from the judged population")
            for mode in ("BM25", "Dense", "Hybrid", "Reranked"):
                hybrid = mode in ("Hybrid", "Reranked")
                recalls = []
                for query, relevant in labels["queries"]:
                    gold = set(relevant)
                    if not gold or not gold <= ids:
                        raise ValueError("Every query needs relevant judgments in the pool")
                    hits = engine.search(RetrievalQuery(
                        query_text=query, top_k=3, splits=[DatasetSplit.DEV], include_dev_diagnostic=True,
                        enable_dense=mode != "BM25", enable_bm25=mode != "Dense",
                        enable_ast=hybrid, enable_core_coverage=hybrid, enable_adaptive_routing=hybrid,
                        enable_kg_expansion=hybrid, enable_math_reranker=mode == "Reranked", enable_mmr=False,
                    ))
                    recalls.append(len(gold & {hit.question.source_id for hit in hits}) / len(gold))
                scores[mode] = {"recall_at_3": statistics.mean(recalls), "per_query": recalls}
        finally:
            repo.close()
    return {"dev_pool": len(ids), "queries": len(labels["queries"]), "modes": scores}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("judgments", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.database, args.judgments), indent=2))
