from app.parsing import markdown, structure, tables
from app.parsing.types import Block


def test_rectangular_table_is_pipe():
    t = tables.from_html(
        "<table><tr><th>Tham số</th><th>Giá trị</th></tr>"
        "<tr><td>Port</td><td>10|443</td></tr></table>"
    )
    assert t is not None and not t.merged
    md = t.to_markdown()
    assert md.splitlines()[0] == "| Tham số | Giá trị |"
    assert "10\\|443" in md


def test_merged_table_stays_html_with_spans():
    t = tables.from_html(
        "<table><tr><td rowspan='2'>A</td><td>B</td></tr><tr><td>C</td></tr>"
        "<tr><td colspan='2'>D</td></tr></table>"
    )
    assert t is not None and t.merged
    assert (t.n_rows, t.n_cols) == (3, 2)
    assert t.grid() == [["A", "B"], ["A", "C"], ["D", "D"]]
    assert 'rowspan="2"' in t.to_html() and 'colspan="2"' in t.to_html()


def test_numbering_levels():
    assert structure.numbering("2.6.1 Lãnh đạo").depth == 3
    assert structure.numbering("II. CÁC CHỨC NĂNG").kind == "roman"
    assert structure.numbering("D. Ủy quyền").kind == "alpha"
    assert structure.numbering("Bước 1: Mở") is None
    assert (
        structure.numbering("2026 là năm") is None or structure.numbering("2026 là năm").depth == 1
    )


def _doc_with_text_toc() -> list[Block]:
    return [
        Block("heading", "HƯỚNG DẪN SỬ DỤNG", level=1),
        Block("heading", "MỤC LỤC", level=1),
        Block("text", "I. GIỚI THIỆU\t3"),
        Block("text", "1. Mục đích tài liệu\t3"),
        Block("text", "II. CÁC CHỨC NĂNG\t4"),
        Block("text", "1. Đăng nhập hệ thống\t4"),
        Block("text", "2. Đổi mật khẩu người dùng\t5"),
        # body: Word list items, numbers kept outside the text, bold
        Block("list", "GIỚI THIỆU", marker="I.", bold=True),
        Block("text", "Tài liệu này mô tả ứng dụng."),
        Block("list", "Mục đích tài liệu", marker="1.", bold=True),
        Block("list", "CÁC CHỨC NĂNG", marker="II.", bold=True),
        Block("list", "Đăng nhập hệ thống", marker="1.", bold=True),
        Block("list", "Mở trình duyệt.", marker="1."),
        Block("list", "Đổi mật khẩu người dùng", marker="2.", bold=True),
    ]


def test_text_toc_drives_headings_and_is_dropped():
    blocks = _doc_with_text_toc()
    entries = structure.apply(blocks)
    assert len(entries) == 5 and all(e.used for e in entries)
    md, _ = markdown.render(blocks)
    lines = [ln for ln in md.splitlines() if ln.startswith("#")]
    assert lines == [
        "# HƯỚNG DẪN SỬ DỤNG",
        "# I. GIỚI THIỆU",
        "## 1. Mục đích tài liệu",
        "# II. CÁC CHỨC NĂNG",
        "## 1. Đăng nhập hệ thống",
        "## 2. Đổi mật khẩu người dùng",
    ]
    assert "MỤC LỤC" not in md and "\t" not in md
    assert "1. Mở trình duyệt." in md  # a step stays a list item


def test_without_toc_bold_lines_become_flagged_headings():
    blocks = [
        Block("text", "Cấu hình máy chủ", bold=True),
        Block("text", "Nội dung bình thường của đoạn văn.", bold=False),
        Block("text", "Lưu ý:", bold=True),
        Block("heading", "2.1 Kiểm tra dịch vụ", level=1),
    ]
    structure.apply(blocks)
    assert blocks[0].kind == "heading" and blocks[0].inferred
    assert blocks[2].kind == "text"  # notes are not headings
    assert blocks[3].level == 2 and not blocks[3].inferred


def test_inline_icon_joins_previous_text():
    from PIL import Image

    from app.parsing.types import Picture

    icon = Picture("p1", Image.new("RGB", (16, 16)), inline=True)
    blocks = [Block("list", "Bấm nút", marker="1."), Block("picture", picture=icon)]
    md, _ = markdown.render(blocks)
    assert md.strip() == "1. Bấm nút ![icon](picture:p1)"


def test_bullet_text_from_a_vlm_becomes_a_list_item():
    from docling_core.types.doc import DoclingDocument

    from app.parsing.from_docling import to_blocks

    doc = DoclingDocument(name="scan")
    doc.add_text(label="text", text="- Vào mục Tạo văn bản > Văn bản đi")
    doc.add_text(label="text", text="1. Yêu cầu chuẩn bị")
    blocks = to_blocks(doc)
    assert [(b.kind, b.text, b.marker) for b in blocks] == [
        ("list", "Vào mục Tạo văn bản > Văn bản đi", "-"),
        ("text", "1. Yêu cầu chuẩn bị", ""),
    ]
    assert markdown.render(blocks)[0].count("\\-") == 0
