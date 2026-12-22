from app.forms import extract, search
from app.models import Form

BODY = ["PHIẾU YÊU CẦU", "Về việc cấp mới người dùng", "Họ và tên: ......" + "." * 150]


def test_split_by_code_lines():
    lines = ["PHỤ LỤC I", "MẪU BIỂU", "Mẫu CSUS/01", *BODY, "Mẫu AD- 0 2", *BODY]
    forms = extract.split(lines)
    assert [f.code for f in forms] == ["CSUS/01", "AD-02"]  # cover page dropped
    assert forms[0].title == "PHIẾU YÊU CẦU Về việc cấp mới người dùng"


def test_split_by_table_of_contents():
    lines = [
        "STT | Mẫu biểu | Nội dung",
        "1 | Mẫu số 1A | Giấy đề nghị về chứng thư chữ ký điện tử | 16",
        "2 | Mẫu số 3 | Giấy đề nghị về mở khóa thiết bị bảo mật | 20",
        "GIẤY ĐỀ NGHỊ VỀ CHỨNG THƯ CHỮ KÝ ĐIỆN TỬ",
        "x" * 200,
        "GIẤY ĐỀ NGHỊ",
        "Về mở khóa thiết bị bảo mật",  # title split over two lines
        "y" * 200,
    ]
    assert [f.code for f in extract.split(lines)] == ["1A", "3"]


def test_single_form_without_code():
    forms = extract.split(["DANH SÁCH ĐĂNG KÝ NGƯỜI SỬ DỤNG ITSM", "z" * 200])
    assert len(forms) == 1 and forms[0].code == ""


def _cands():
    a = Form(code="QLNB/08", title="Đổi mật khẩu QLNB", description="d", topic="QLNB")
    b = Form(code="QLNB/06", title="Xác nhận mật khẩu QLNB", description="d", topic="QLNB")
    return [search.Candidate(a, "F1"), search.Candidate(b, "F2")]


def test_recommended_by_tag_or_code():
    cands = _cands()
    assert search.recommended("Dùng mẫu này [F1].", cands) == [cands[0].form]
    assert search.recommended("Bạn điền Mẫu QLNB/06 rồi gửi.", cands) == [cands[1].form]
    assert search.recommended("Liên hệ phòng CNTT.", cands) == []
    assert search.mentioned_codes("theo mẫu số 1A và Mẫu CSUS/03") == {"1A", "CSUS/03"}
    assert "[F2] Mẫu QLNB/06" in search.prompt_block(cands)
