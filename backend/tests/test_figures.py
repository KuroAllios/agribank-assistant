import asyncio

from app.rag import figures

A1 = "11111111-1111-1111-1111-111111111111"
A2 = "22222222-2222-2222-2222-222222222222"
A3 = "33333333-3333-3333-3333-333333333333"

PASSAGE = f"""## 1.1 Cài đặt VNPT-CA plugin

- Tải qua mạng internet: Click vào Bộ cài plugin > Windows > thực hiện tải bộ cài như hình

<!--page:3-->

![Hình](asset:{A1})

- Tiến hành cài đặt: chạy bộ cài VNPT-CA Plugin_Office_Setup vừa tải về.

![Hình](asset:{A2})

![Hình](asset:{A3})

Bấm ![icon](asset:44444444-4444-4444-4444-444444444444) để lưu.
"""


def test_extract_anchors_and_strip():
    figs = figures.extract(PASSAGE, 1)
    assert [f.asset_id for f in figs] == [A1, A2, A3]
    assert figs[0].anchors[0].startswith("- Tải qua mạng internet")
    assert figs[0].anchors[1] == "1.1 Cài đặt VNPT-CA plugin"  # heading kept as a fallback anchor
    assert figs[1].anchors == figs[2].anchors  # consecutive screenshots share the step
    stripped = figures.strip(PASSAGE)
    assert A1 not in stripped and A2 not in stripped
    assert "![icon](asset:44444444" in stripped  # inline icons stay in the text


def _run(answer: str, figs, chunk: int = 5) -> str:
    async def stream():
        for i in range(0, len(answer), chunk):
            yield answer[i : i + chunk]

    async def collect():
        return "".join([t async for t in figures.with_figures(stream(), figures.Placer(figs))])

    return asyncio.run(collect())


def test_placed_after_matching_step_only_once():
    figs = figures.extract(PASSAGE, 1)
    answer = (
        "Bước 1: Tải qua mạng internet: click Bộ cài plugin → Windows → tải bộ cài [S1].\n"
        "Bước 2: Chạy bộ cài VNPT-CA Plugin_Office_Setup vừa tải về để cài đặt [S1].\n"
        "Xong."
    )
    out = _run(answer, figs)
    first, second = out.index(A1), out.index(A2)
    assert out.index("Bước 1") < first < out.index("Bước 2") < second < out.index(A3)
    assert out.count(A1) == 1 and out.count(A2) == 1
    assert f"\n\n![Hình](asset:{A1})\n\n" in out


def test_needs_citation_and_skips_code_blocks():
    figs = figures.extract(PASSAGE, 2)  # the passage is [S2]
    answer = "Tải qua mạng internet: Bộ cài plugin → Windows → tải bộ cài [S1].\n"
    assert A1 not in _run(answer, figs)  # cites another source
    code = "```\nTải qua mạng internet: Click vào Bộ cài plugin > Windows > thực hiện tải\n```\n"
    assert A1 not in _run(code, figures.extract(PASSAGE, 1))


def test_unrelated_answer_gets_no_screenshots():
    out = _run(
        "Liên hệ phòng CNTT để được hỗ trợ cấp lại mật khẩu [S1].\n", figures.extract(PASSAGE, 1)
    )
    assert "asset:" not in out
