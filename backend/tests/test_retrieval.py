from app.parsing.from_docling import is_decorative_rule
from app.rag.retrieval import idf_weights, query_terms


def test_query_terms_pairs_syllables_and_drops_stopwords():
    terms = query_terms("Làm thế nào để đăng nhập vào hệ thống?")
    assert "đăng <-> nhập" in terms
    assert "hệ <-> thống" in terms
    assert "đăng" in terms and "nhập" in terms
    assert not {"làm", "thế", "nào", "để", "vào"} & set(terms)
    # No pair across a stopword: "nhập vào hệ" must not give "nhập <-> hệ".
    assert "nhập <-> hệ" not in terms


def test_idf_prefers_rare_terms_and_drops_missing():
    w = idf_weights({"quản <-> lý": 90, "đăng <-> nhập": 3, "kubernetes": 0}, total=100)
    assert w["đăng <-> nhập"] > 3 * w["quản <-> lý"]
    assert "kubernetes" not in w


def test_decorative_rule_detection():
    assert is_decorative_rule((289, 3))
    assert is_decorative_rule((4, 600))
    assert not is_decorative_rule((40, 40))  # icon
    assert not is_decorative_rule((916, 132))  # banner figure
    assert not is_decorative_rule((100, 10))  # short thin strip: not clearly a rule
