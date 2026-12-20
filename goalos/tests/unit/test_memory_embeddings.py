from goalos.memory.embeddings import cosine, embed_text


def test_embed_deterministic():
    a = embed_text("GoalOS sandbox memory")
    b = embed_text("GoalOS sandbox memory")
    assert a == b
    assert abs(sum(x * x for x in a) - 1.0) < 1e-6


def test_similar_queries_rank_higher():
    q = embed_text("docker sandbox isolation")
    near = embed_text("sandbox docker network isolation")
    far = embed_text("salary negotiation scripts")
    assert cosine(q, near) > cosine(q, far)
