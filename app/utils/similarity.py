import math
import re
from typing import List, Dict, Optional, Tuple
from collections import Counter


STOPWORDS = set("""
的 了 和 是 就 都 而 及 与 或 一个 没有 我们 你们 他们 这个 那个 这些 那些
可以 可能 应该 已经 进行 因为 所以 但是 如果 对于 关于 以及 不是 是否
the a an and or is are was were be been being of to in on at for with by from
this that these those it he she they we you i me my our your his her its
will would could should may might can has have had do does did not no yes
""".split())


def _tokenize(text: str) -> List[str]:
    if not text:
        return []
    text = text.lower()
    tokens = re.findall(r"[\w\u4e00-\u9fff]+", text)
    tokens = [t.strip() for t in tokens if t.strip() and t not in STOPWORDS and len(t) > 1]
    return tokens


def compute_tf(tokens: List[str]) -> Dict[str, float]:
    if not tokens:
        return {}
    counter = Counter(tokens)
    total = len(tokens)
    return {token: count / total for token, count in counter.items()}


def compute_idf(documents: List[List[str]]) -> Dict[str, float]:
    n_docs = len(documents)
    if n_docs == 0:
        return {}
    idf = {}
    for tokens in documents:
        unique = set(tokens)
        for token in unique:
            idf[token] = idf.get(token, 0) + 1
    return {token: math.log(n_docs / (1 + freq)) for token, freq in idf.items()}


def compute_tfidf_vector(tokens: List[str], idf: Dict[str, float]) -> Dict[str, float]:
    tf = compute_tf(tokens)
    return {token: tf_val * idf.get(token, 0) for token, tf_val in tf.items()}


def cosine_similarity(vec_a: Dict[str, float], vec_b: Dict[str, float]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    all_keys = set(vec_a.keys()) & set(vec_b.keys())
    dot = sum(vec_a[k] * vec_b[k] for k in all_keys)
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def build_term_document_matrix(
    documents: List[str],
    vocab: Optional[List[str]] = None,
) -> Tuple[List[List[float]], List[str]]:
    doc_tokens = [_tokenize(d) for d in documents]
    if vocab is None:
        vocab = sorted(set(t for tokens in doc_tokens for t in tokens))
    if not doc_tokens or not vocab:
        return [], vocab
    idf = compute_idf(doc_tokens)
    matrix = []
    for tokens in doc_tokens:
        tfidf = compute_tfidf_vector(tokens, idf)
        row = [tfidf.get(term, 0.0) for term in vocab]
        matrix.append(row)
    return matrix, vocab


def transpose_matrix(matrix: List[List[float]]) -> List[List[float]]:
    if not matrix:
        return []
    n_rows = len(matrix)
    n_cols = len(matrix[0])
    return [[matrix[i][j] for i in range(n_rows)] for j in range(n_cols)]


def multiply_matrices(
    a: List[List[float]],
    b: List[List[float]]
) -> List[List[float]]:
    n_rows_a = len(a)
    n_cols_a = len(a[0]) if a else 0
    n_cols_b = len(b[0]) if b else 0
    result = [[0.0] * n_cols_b for _ in range(n_rows_a)]
    for i in range(n_rows_a):
        for j in range(n_cols_b):
            for k in range(n_cols_a):
                result[i][j] += a[i][k] * b[k][j]
    return result


def compute_covariance_matrix(matrix: List[List[float]]) -> List[List[float]]:
    n = len(matrix)
    if n == 0:
        return []
    n_cols = len(matrix[0])
    means = [sum(matrix[i][j] for i in range(n)) / n for j in range(n_cols)]
    centered = [[matrix[i][j] - means[j] for j in range(n_cols)] for i in range(n)]
    cov = [[0.0] * n_cols for _ in range(n_cols)]
    for i in range(n_cols):
        for j in range(n_cols):
            total = sum(centered[k][i] * centered[k][j] for k in range(n))
            cov[i][j] = total / (n - 1) if n > 1 else 0.0
    return cov


def power_iteration(
    matrix: List[List[float]],
    num_iterations: int = 100,
    tolerance: float = 1e-10
) -> Tuple[List[float], float]:
    n = len(matrix)
    if n == 0:
        return [], 0.0
    vec = [1.0 / math.sqrt(n)] * n
    eigenvalue = 0.0
    for _ in range(num_iterations):
        new_vec = [0.0] * n
        for i in range(n):
            for j in range(n):
                new_vec[i] += matrix[i][j] * vec[j]
        norm = math.sqrt(sum(v * v for v in new_vec))
        if norm < 1e-20:
            break
        new_vec = [v / norm for v in new_vec]
        new_eigenvalue = sum(new_vec[i] * sum(matrix[i][j] * vec[j] for j in range(n)) for i in range(n))
        if abs(new_eigenvalue - eigenvalue) < tolerance:
            eigenvalue = new_eigenvalue
            vec = new_vec
            break
        eigenvalue = new_eigenvalue
        vec = new_vec
    return vec, eigenvalue


def deflate_matrix(matrix: List[List[float]], eigenvec: List[float], eigenvalue: float) -> List[List[float]]:
    n = len(matrix)
    result = [[matrix[i][j] - eigenvalue * eigenvec[i] * eigenvec[j] for j in range(n)] for i in range(n)]
    return result


def lsa_reduce(
    documents: List[str],
    n_components: int = 50,
    vocab: Optional[List[str]] = None,
) -> Tuple[List[List[float]], List[List[float]], List[str]]:
    matrix, vocab = build_term_document_matrix(documents, vocab)
    if not matrix or not vocab:
        return [], [], vocab
    n_docs = len(matrix)
    n_terms = len(vocab)
    n_components = min(n_components, n_docs, n_terms)
    if n_components <= 0:
        return matrix, [], vocab

    cov = compute_covariance_matrix(matrix)
    eigenvectors = []
    eigenvalues = []
    current_matrix = [row[:] for row in cov]
    for _ in range(n_components):
        vec, val = power_iteration(current_matrix)
        if val < 1e-10 or not vec:
            break
        eigenvectors.append(vec)
        eigenvalues.append(val)
        current_matrix = deflate_matrix(current_matrix, vec, val)

    if not eigenvectors:
        return matrix, [], vocab

    projected = []
    for doc_vec in matrix:
        proj = [sum(doc_vec[j] * eigenvectors[k][j] for j in range(len(doc_vec))) for k in range(len(eigenvectors))]
        projected.append(proj)

    return projected, eigenvectors, vocab


def semantic_similarity(text_a: str, text_b: str, corpus_texts: Optional[List[str]] = None) -> float:
    tokens_a = _tokenize(text_a)
    tokens_b = _tokenize(text_b)
    if not tokens_a or not tokens_b:
        return 0.0

    if corpus_texts is None:
        corpus_texts = [text_a, text_b]
    corpus_tokens = [_tokenize(t) for t in corpus_texts]
    idf = compute_idf(corpus_tokens)

    vec_a = compute_tfidf_vector(tokens_a, idf)
    vec_b = compute_tfidf_vector(tokens_b, idf)
    return cosine_similarity(vec_a, vec_b)


def semantic_similarity_lsa(
    text_a: str,
    text_b: str,
    corpus_texts: List[str],
    n_components: int = 50,
) -> float:
    if not corpus_texts:
        return semantic_similarity(text_a, text_b)

    idx_a = len(corpus_texts)
    idx_b = len(corpus_texts) + 1
    all_texts = corpus_texts + [text_a, text_b]

    reduced, _, _ = lsa_reduce(all_texts, n_components)
    if not reduced or len(reduced) < idx_b + 1:
        return semantic_similarity(text_a, text_b, corpus_texts)

    vec_a = {f"dim_{i}": reduced[idx_a][i] for i in range(len(reduced[idx_a]))}
    vec_b = {f"dim_{i}": reduced[idx_b][i] for i in range(len(reduced[idx_b]))}
    return cosine_similarity(vec_a, vec_b)


def combine_similarity(tag_score: float, team_score: float, sev_score: float,
                       root_cause_semantic: float, weights: Optional[Dict[str, float]] = None) -> float:
    w = weights or {"tags": 0.3, "team": 0.15, "severity": 0.05, "semantic": 0.5}
    total = (
        tag_score * w.get("tags", 0.3)
        + team_score * w.get("team", 0.15)
        + sev_score * w.get("severity", 0.05)
        + root_cause_semantic * w.get("semantic", 0.5)
    )
    return min(1.0, max(0.0, total))
