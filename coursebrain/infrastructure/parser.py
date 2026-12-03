"""文件解析：真实 PDF / PPTX / TXT / MD 逐页提取纯文本 + 脱敏。

依赖可选：没装 pypdf/python-pptx 时明确报错，不假装成功。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..core.models import Page
from .text import desensitize, is_ddl_sentence

SUPPORTED = {".pdf", ".pptx", ".ppt", ".txt", ".md", ".docx"}
MIN_CHARS = 10


@dataclass
class ParseResult:
    pages: list[Page]
    masked_count: int
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error and len(self.pages) > 0


def _pdf_pages(path: Path) -> list[str]:
    from pypdf import PdfReader  # 缺库时抛 ImportError，由 parse 转成明确错误

    reader = PdfReader(str(path))
    return [(p.extract_text() or "") for p in reader.pages]


def _pptx_pages(path: Path) -> list[str]:
    """逐页提取 PPTX 文本：文本框 + 表格 + 组合形状内的文字，按版面顺序拼接。"""
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    prs = Presentation(str(path))
    out = []
    for slide in prs.slides:
        # (top, left, text)：按在页面上的位置排序，保持从上到下、从左到右的阅读顺序
        chunks: list[tuple[int, int, str]] = []

        def _collect(shapes) -> None:
            for shape in shapes:
                # 组合形状：递归处理里面嵌套的文本框和表格
                if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                    _collect(shape.shapes)
                    continue
                # 表格：逐行逐单元格提取，用 " | " 拼接，保留表头与数据的对应关系
                if getattr(shape, "has_table", False):
                    lines = [
                        " | ".join(cell.text.strip().replace("\n", " ") for cell in row.cells)
                        for row in shape.table.rows
                    ]
                    lines = [ln for ln in lines if ln.strip(" |")]
                    if lines:
                        chunks.append((shape.top or 0, shape.left or 0, "【表格】\n" + "\n".join(lines)))
                    continue
                # 普通文本框 / 占位符
                if getattr(shape, "has_text_frame", False):
                    txt = shape.text.strip()
                    if txt:
                        chunks.append((shape.top or 0, shape.left or 0, txt))

        _collect(slide.shapes)
        chunks.sort(key=lambda item: (item[0], item[1]))
        out.append("\n".join(item[2] for item in chunks))
    return out


def _text_pages(path: Path) -> list[str]:
    content = path.read_text(encoding="utf-8", errors="replace")
    # 用 --- 第 N 页 --- 或空行分段，兼容内置示例课件
    parts = [p.strip() for p in content.split("\n\n") if p.strip()]
    return parts or [content]


def _docx_pages(path: Path) -> list[str]:
    """docx 本质是 zip 包，用标准库读 word/document.xml，按 ~500 字切成若干页。

    Word 没有固定分页，这里把相邻段落拼成一页，保证页码引用有合理粒度。
    """
    import zipfile
    import xml.etree.ElementTree as ET

    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    paras = []
    for p in root.iter(W + "p"):
        text = "".join(t.text or "" for t in p.iter(W + "t")).strip()
        if text:
            paras.append(text)

    pages, buf = [], ""
    for para in paras:
        if buf and len(buf) + len(para) > 500:
            pages.append(buf)
            buf = para
        else:
            buf = buf + "\n" + para if buf else para
    if buf:
        pages.append(buf)
    return pages


def parse_file(path: str | Path) -> ParseResult:
    """把文件解析成逐页文本并脱敏。失败时返回带 error 的结果，不抛异常给上层。"""
    p = Path(path)
    if not p.exists():
        return ParseResult([], 0, f"文件不存在：{p.name}")
    if p.suffix.lower() not in SUPPORTED:
        return ParseResult([], 0, f"不支持的格式：{p.suffix}，仅支持 PDF/PPTX/DOCX/TXT/MD")
    if p.stat().st_size > 10 * 1024 * 1024:
        return ParseResult([], 0, "文件超过 10MB 限制")

    try:
        if p.suffix.lower() == ".pdf":
            raw = _pdf_pages(p)
        elif p.suffix.lower() in (".pptx", ".ppt"):
            raw = _pptx_pages(p)
        elif p.suffix.lower() == ".docx":
            raw = _docx_pages(p)
        else:
            raw = _text_pages(p)
    except ImportError as e:
        return ParseResult([], 0, f"缺少解析依赖，请 pip install pypdf python-pptx（{e}）")
    except Exception as e:  # 损坏文件等
        return ParseResult([], 0, f"解析失败：{e}")

    total_chars = sum(len(t.strip()) for t in raw)
    if total_chars < MIN_CHARS:
        return ParseResult([], 0, "该文件无法提取有效文字，请上传电子版文档（扫描件暂不支持）")

    pages, masked = [], 0
    for i, text in enumerate(raw, start=1):
        clean, n = desensitize(text.strip())
        masked += n
        pages.append(Page(page_num=i, text=clean, is_ddl=is_ddl_sentence(clean)))
    return ParseResult(pages, masked)
