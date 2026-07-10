"""
文件解析模块 - 支持Word、PDF、TXT文件的文本提取
"""
import os
from pathlib import Path


def parse_file(file_path):
    """
    解析文件并提取文本内容
    支持格式: .docx, .pdf, .txt, .md

    返回:
        dict: {
            'filename': 文件名,
            'type': 文件类型,
            'content': 文件内容,
            'preview': 内容预览
        }
    """
    file_path = Path(file_path)
    extension = file_path.suffix.lower()

    parsers = {
        '.docx': parse_docx,
        '.pdf': parse_pdf,
        '.txt': parse_txt,
        '.md': parse_txt,
    }

    parser = parsers.get(extension)
    if not parser:
        raise ValueError(f"不支持的文件格式: {extension}")

    content = parser(file_path)

    return {
        'filename': file_path.name,
        'type': get_file_type(file_path),
        'content': content,
        'preview': get_preview(content)
    }


def parse_docx(file_path):
    """解析Word文档"""
    try:
        from docx import Document
    except ImportError:
        raise ImportError("请安装 python-docx: pip install python-docx")

    doc = Document(file_path)
    paragraphs = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            paragraphs.append(text)

    # 提取表格内容
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_text:
                paragraphs.append(row_text)

    return "\n\n".join(paragraphs)


def parse_pdf(file_path):
    """解析PDF文档"""
    try:
        from PyPDF2 import PdfReader
    except ImportError:
        raise ImportError("请安装 PyPDF2: pip install PyPDF2")

    reader = PdfReader(file_path)
    pages = []

    for i, page in enumerate(reader.pages):
        text = page.extract_text()
        if text:
            text = text.strip()
            pages.append(f"--- 第 {i+1} 页 ---\n{text}")

    return "\n\n".join(pages)


def parse_txt(file_path):
    """解析纯文本文件"""
    with open(file_path, 'r', encoding='utf-8') as f:
        return f.read()


def get_file_type(file_path):
    """获取文件类型"""
    extension = Path(file_path).suffix.lower()
    type_map = {
        '.docx': 'Word文档',
        '.pdf': 'PDF文档',
        '.txt': '纯文本',
        '.md': 'Markdown',
    }
    return type_map.get(extension, '未知类型')


def get_preview(text, max_length=500):
    """获取文本预览"""
    if len(text) <= max_length:
        return text
    return text[:max_length] + "..."


def chunk_text(text, chunk_size=3000, overlap=500):
    """
    将文本分块，用于生成题目
    chunk_size: 每块的字符数
    overlap: 重叠的字符数
    """
    chunks = []
    start = 0
    text_length = len(text)

    while start < text_length:
        end = start + chunk_size

        # 尝试在句号、换行处断开
        if end < text_length:
            # 在chunk_size范围内找最后一个句号
            last_period = text.rfind('。', start, end)
            if last_period == -1:
                last_period = text.rfind('.', start, end)
            if last_period == -1:
                last_period = text.rfind('\n', start, end)
            if last_period > start:
                end = last_period + 1

        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)

        start = end - overlap

    return chunks
