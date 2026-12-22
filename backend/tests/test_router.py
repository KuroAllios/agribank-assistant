from app.rag import router

HIST = [{"role": "user", "content": "Tôi cần tạo account elearning mới"}]


def test_parse_route():
    r = router.parse(
        '{"forms": true, "docs": false, "query": "thu hồi tài khoản E-Learning"}', "q", []
    )
    assert (r.forms, r.docs, r.query) == (True, False, "thu hồi tài khoản E-Learning")


def test_parse_tolerates_wrapping_and_missing_query():
    r = router.parse('```json\n{"forms": false, "docs": false}\n```', "Xin chào", [])
    assert (r.forms, r.docs, r.query) == (False, False, "Xin chào")


def test_bad_output_searches_everything_with_context():
    r = router.parse("không biết", "còn thu hồi?", HIST)
    assert r.forms and r.docs
    assert r.query == "Tôi cần tạo account elearning mới\ncòn thu hồi?"
