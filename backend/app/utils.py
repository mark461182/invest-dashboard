import re

_KR_CODE = re.compile(r"^\d{6}$")


def is_kr_code(code: str) -> bool:
    """한국 종목코드(6자리 숫자) 여부. 미국 티커는 알파벳."""
    return bool(_KR_CODE.match(code))


def to_float(value, default=None):
    """KIS/외부 API의 문자열 숫자를 안전하게 float으로."""
    if value is None or value == "":
        return default
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return default
