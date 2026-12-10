"""الصورة الفاضية تترفض بكود، مش ترمي استثناء OpenCV خام.

``cv2.imdecode`` بيرجّع None للبايتات اللي مايعرفش يقراها، بس **بيرمي**
``cv2.error`` لبايتات فاضية ("!buf.empty() in function 'imdecode_'"). الاستثناء
الخام ده كان بيوصل للـcaller بدل ما الصورة تترفض، وده اللي كشفه حالة الـfuzz
`ocr_image.png:empty` بعد ما اتثبتت بيانات العربي.
"""

from __future__ import annotations

import pytest

from omni.extract.ocr import OcrError, _decode


def test_empty_image_bytes_are_refused_with_a_code() -> None:
    """صفر بايت = رفض بكود OMNI-EXT-031، مش استثناء من OpenCV."""
    with pytest.raises(OcrError) as caught:
        _decode(b"")
    assert caught.value.code == "OMNI-EXT-031", caught.value.code


def test_bytes_that_are_not_an_image_are_refused_with_the_same_code() -> None:
    """بايتات مش صورة: نفس الرفض، لأن الإجابة للمستخدم واحدة."""
    with pytest.raises(OcrError) as caught:
        _decode(b"not an image at all")
    assert caught.value.code == "OMNI-EXT-031", caught.value.code
