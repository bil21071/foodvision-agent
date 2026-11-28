"""Recipe store for retrieval-augmented generation (ChromaDB vector index).

Build once from RecipeNLG (or any CSV with title, ingredients, directions):
  python -m memory.recipes --csv full_dataset.csv --limit 5000
"""
import argparse, ast
import config


def _client():
    import chromadb
    return chromadb.PersistentClient(path=str(config.CHROMA_DIR))


def build_index(csv_path: str, limit: int = 5000):
    import pandas as pd
    df = pd.read_csv(csv_path, nrows=limit)
    col = _client().get_or_create_collection("recipes")
    ids, docs, metas = [], [], []
    for i, r in df.iterrows():
        ner = r.get("NER", r.get("ingredients", "[]"))
        try:
            ings = ast.literal_eval(ner) if isinstance(ner, str) else list(ner)
        except (ValueError, SyntaxError):
            ings = [s.strip() for s in str(ner).split(",")]
        ids.append(f"r{i}")
        docs.append(f"{r['title']}. Ingredients: {', '.join(ings)}")
        metas.append({"title": str(r["title"]), "ingredients": ", ".join(ings),
                      "directions": str(r.get("directions", ""))[:1500]})
        if len(ids) == 500:
            col.add(ids=ids, documents=docs, metadatas=metas); ids, docs, metas = [], [], []
    if ids:
        col.add(ids=ids, documents=docs, metadatas=metas)
    print(f"Indexed {col.count()} recipes into {config.CHROMA_DIR}")


def search(ingredients: list[str], k: int = 5) -> list[dict]:
    """Return up to k recipes most similar to the urgent ingredients ([] if no index yet)."""
    try:
        col = _client().get_collection("recipes")
    except Exception:
        return []
    r = col.query(query_texts=["Ingredients: " + ", ".join(ingredients)], n_results=k)
    return r["metadatas"][0] if r.get("metadatas") else []


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("--csv", required=True); p.add_argument("--limit", type=int, default=5000)
    a = p.parse_args(); build_index(a.csv, a.limit)
