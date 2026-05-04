import fitz

def is_image_pdf(file_path, page_num, text_threshold=50):
    """
    This function can determine the specific number of PDF pages to be extracted through OCR or text extraction
    
    Arg:
        file_path: pdf file path
        page_num: the page number of the pdf 
        text_threshold: Minimum number of words per page. Any word count below this value will be treated as a picture page.
   
    return: 
        True -> OCR, False -> text extraction
    """
    doc = fitz.open(file_path)
    total_pages = len(doc)

    if page_num < 1 or page_num > total_pages:
        doc.close()
        raise ValueError(f"頁碼 {page_num} 超出 PDF 範圍 (1-{total_pages})")

    page = doc.load_page(page_num - 1)  # PyMuPDF 頁碼從 0 開始
    text = page.get_text()
    doc.close()

    is_image = len(text.strip()) <= text_threshold
    return is_image#True -> ocr
