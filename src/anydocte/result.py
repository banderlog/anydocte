"""One extraction result; page positions include empty pages."""

from dataclasses import dataclass
from typing import Optional


class PageLimitExceeded(Exception):
    pass


@dataclass(frozen=True)
class Result:
    mime: str
    method: str
    text: str
    page_count: Optional[int] = None
    pages: Optional[list[str]] = None

    @property
    def ocr(self) -> bool:
        return self.method in ("image_ocr", "pdf_ocr")

    @property
    def outcome(self) -> str:
        if self.method == "unsupported":
            return "unsupported"
        return "extracted" if self.text.strip() else "empty"
