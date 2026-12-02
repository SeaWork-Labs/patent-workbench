#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""零依赖文档文本提取：.docx / .doc / .txt / .md / .pdf(需文字层)。

用于核稿与 OA 答复前的"文本入湖"环节，把申请文件抽成纯文本供逐条审查。

用法：
    python docx_text.py <文件> [-o 输出.txt] [--paras]

- .docx：zipfile 解压读 word/document.xml，按 <w:p> 归并段落；
  <w:tab/> -> [TAB]，<w:br/> -> [BR]，保留段落边界（核稿按段定位需要）。
- .doc ：调用同目录 doc_extract.py（olefile 解析 OLE2）。
- .pdf ：优先 pypdf；未安装则明确报错（扫描件无文字层，不 OCR）。
- .txt/.md：直接读取。

退出码：0 成功；2 文件不存在/格式不支持；3 依赖缺失（PDF 无 pypdf）。
"""
import re
import subprocess
import sys
import zipfile
from pathlib import Path


def extract_docx(path: Path) -> str:
    raw = path.read_bytes()
    # 兼容两种形态：① 标准 OOXML（zip 签名 PK）；② Word 2003 扁平 WordprocessingML（<?xml 开头，如 build_disclosure_docx.py 产物）
    if raw[:2] == b"PK":
        if not zipfile.is_zipfile(path):
            raise ValueError("docx zip 签名不符但以 PK 开头，文件可能损坏")
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if re.match(r"word/document\d*\.xml$", n)]
            if not names:
                raise ValueError("docx 内未找到 word/document.xml")
            xml = z.read(sorted(names)[0]).decode("utf-8", errors="replace")
    elif raw.lstrip()[:5] == b"<?xml" or b"<w:wordDocument" in raw[:4096]:
        xml = raw.decode("utf-8", errors="replace")  # Word 2003 XML 扁平格式
    else:
        raise ValueError("无法识别的文件格式（既非 OOXML zip 也非 WordprocessingML XML），可能是旧版 .doc 或损坏文件")
    # 按段落切分
    paras = re.findall(r"<w:p[ >].*?</w:p>|<w:p/>", xml, re.S)
    out = []
    for p in paras:
        # 段内 run 文本
        texts = re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", p, re.S)
        seg = "".join(texts)
        seg = seg.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&")
        # 段落内制表/换行标记
        n_tab = p.count("<w:tab/>") + p.count("<w:tab ")
        n_br = p.count("<w:br/>") + p.count("<w:br ")
        seg = seg + "[TAB]" * n_tab + "[BR]" * n_br
        out.append(seg)
    text = "\n".join(out)
    # 防静默丢失：XML 中还有 <w: 残留说明解析异常
    if "<w:" in text:
        raise ValueError("解析残留 <w: 标签，提取失败（XML 结构异常）")
    return text


def extract_doc(path: Path) -> str:
    here = Path(__file__).parent
    script = here / "doc_extract.py"
    if not script.is_file():
        raise ValueError("缺少 doc_extract.py，无法解析旧版 .doc；请先转存为 .docx")
    r = subprocess.run([sys.executable, str(script), str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise ValueError(f".doc 提取失败：{(r.stderr or r.stdout).strip()[:200]}")
    return r.stdout


def extract_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        print("缺少 pypdf，无法提取 PDF 文本。请执行：pip install pypdf", file=sys.stderr)
        print("注意：扫描件 PDF 无文字层，本技能不做 OCR，请用户提供带文字层版本或自行转文本。", file=sys.stderr)
        sys.exit(3)
    reader = PdfReader(str(path))
    parts = []
    for i, page in enumerate(reader.pages):
        t = page.extract_text() or ""
        parts.append(f"--- 第 {i+1} 页 ---\n{t}")
    text = "\n".join(parts)
    n_pages = len(reader.pages)
    flat = re.sub(r"\s", "", text)
    if n_pages and len(flat) / n_pages < 20:
        print(f"警告：平均每页仅 {len(flat) // max(n_pages, 1)} 字符，疑似扫描件（无文字层），提取结果可能不可用。", file=sys.stderr)
    return text


def main():
    if len(sys.argv) < 2:
        print("用法：python docx_text.py <文件> [-o 输出.txt]")
        sys.exit(2)
    src = Path(sys.argv[1])
    out = None
    if "-o" in sys.argv:
        out = Path(sys.argv[sys.argv.index("-o") + 1])
    if not src.is_file():
        print(f"文件不存在：{src}", file=sys.stderr)
        sys.exit(2)
    suffix = src.suffix.lower()
    try:
        if suffix == ".docx":
            text = extract_docx(src)
        elif suffix == ".doc":
            text = extract_doc(src)
        elif suffix == ".pdf":
            text = extract_pdf(src)
        elif suffix in (".txt", ".md"):
            text = src.read_text(encoding="utf-8", errors="replace")
        else:
            print(f"不支持的格式：{suffix}（支持 .docx/.doc/.pdf/.txt/.md）", file=sys.stderr)
            sys.exit(2)
    except ValueError as e:
        print(f"提取失败：{e}", file=sys.stderr)
        sys.exit(2)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"已写入：{out}（{len(text)} 字符）")
    else:
        print(text)
    sys.exit(0)


if __name__ == "__main__":
    main()
