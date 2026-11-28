"""Categorização automática que aprende com o seu histórico.

Ordem de decisão:
1. Regras que você criou (prioridade >= 0)
2. Transferência entre contas suas (apelidos cadastrados em cada conta)
3. Mesma descrição já categorizada antes (memória exata)
4. Classificador Naive Bayes treinado nas palavras das suas descrições
5. Palavras-chave iniciais (regras de fábrica, prioridade < 0)
Tudo roda localmente, sem internet.
"""
from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter, defaultdict

from .util import normalize, tokens


class Categorizer:
    def __init__(self, c: sqlite3.Connection):
        self.c = c
        self.exact: dict[tuple[str, str], Counter] = defaultdict(Counter)
        self.tok: dict[str, dict[str, Counter]] = {"expense": defaultdict(Counter), "income": defaultdict(Counter)}
        self.cat_docs: dict[str, Counter] = {"expense": Counter(), "income": Counter()}
        self.vocab: dict[str, set] = {"expense": set(), "income": set()}
        self.cat_names = {r[0]: r[1] for r in c.execute("SELECT id,name FROM categories")}
        self.cat_kind = {r[0]: r[1] for r in c.execute("SELECT id,kind FROM categories")}
        self.rules = [dict(r) for r in c.execute("SELECT * FROM rules ORDER BY priority DESC, LENGTH(pattern) DESC")]
        self.accounts = [dict(r) for r in c.execute("SELECT id,name,type,aliases FROM accounts WHERE archived=0")]
        self._train()

    def _train(self) -> None:
        for r in self.c.execute(
                "SELECT description, category_id, kind FROM transactions WHERE category_id IS NOT NULL AND kind IN ('expense','income')"):
            desc, cat, kind = r[0], r[1], r[2]
            norm = normalize(desc)
            if norm:
                self.exact[(kind, norm)][cat] += 1
            toks = set(tokens(desc))
            self.cat_docs[kind][cat] += 1
            for t in toks:
                self.tok[kind][cat][t] += 1
                self.vocab[kind].add(t)

    @staticmethod
    def _match(pattern: str, norm: str) -> bool:
        p = normalize(pattern)
        return bool(p) and re.search(r"(^|\s)" + re.escape(p), norm) is not None

    def own_account_transfer(self, norm: str, source_account_id=None) -> int | None:
        for a in self.accounts:
            if source_account_id and int(source_account_id) == a["id"]:
                continue
            for alias in (a["aliases"] or "").split(","):
                if alias.strip() and self._match(alias.strip(), norm):
                    return a["id"]
        return None

    def suggest(self, description: str, kind: str | None = "expense", account_id=None) -> dict:
        norm = normalize(description)
        kind = kind or "expense"
        empty = {"category_id": None, "category_name": None, "confidence": 0.0, "reason": None}
        if not norm:
            return empty

        for r in self.rules:
            if r["priority"] >= 0 and self._match(r["pattern"], norm):
                if r.get("kind") == "transfer":
                    return {**empty, "kind": "transfer", "confidence": 0.95, "reason": f"regra “{r['pattern']}”"}
                if self.cat_kind.get(r["category_id"]) == kind:
                    return self._out(r["category_id"], 0.97, f"regra “{r['pattern']}”")

        to_acc = self.own_account_transfer(norm, account_id)
        if to_acc:
            name = next(a["name"] for a in self.accounts if a["id"] == to_acc)
            return {**empty, "kind": "transfer", "to_account_id": to_acc, "confidence": 0.8,
                    "reason": f"parece transferência para {name}"}

        ex = self.exact.get((kind, norm))
        if ex:
            cat, n = ex.most_common(1)[0]
            total = sum(ex.values())
            return self._out(cat, min(0.99, 0.6 + 0.4 * n / total), f"igual a {total} lançamento(s) anterior(es)")

        nb = self._naive_bayes(norm, kind)
        if nb and nb[1] >= 0.45:
            return self._out(nb[0], nb[1], "aprendido com o seu histórico")

        for r in self.rules:
            if r["priority"] < 0 and self._match(r["pattern"], norm) and self.cat_kind.get(r["category_id"]) == kind:
                return self._out(r["category_id"], 0.6, f"palavra-chave “{r['pattern']}”")

        if nb:
            return self._out(nb[0], nb[1], "palpite pelo histórico")
        return empty

    def _naive_bayes(self, norm: str, kind: str):
        toks = [t for t in norm.split() if len(t) >= 3 and t in self.vocab[kind]]
        docs = self.cat_docs[kind]
        if not toks or not docs:
            return None
        total_docs = sum(docs.values())
        v = len(self.vocab[kind]) or 1
        scores = {}
        for cat, ndocs in docs.items():
            counts = self.tok[kind][cat]
            denom = sum(counts.values()) + v
            s = math.log(ndocs / total_docs)
            for t in toks:
                s += math.log((counts.get(t, 0) + 1) / denom)
            scores[cat] = s
        best = max(scores, key=scores.get)
        mx = scores[best]
        probs = {k: math.exp(s - mx) for k, s in scores.items()}
        conf = probs[best] / sum(probs.values())
        return best, round(conf, 3)

    def _out(self, cat_id, conf, reason):
        return {"category_id": cat_id, "category_name": self.cat_names.get(cat_id), "confidence": round(conf, 3),
                "reason": reason}
