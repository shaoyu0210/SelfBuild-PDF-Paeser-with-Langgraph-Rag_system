from pdf2image import convert_from_path
import pytesseract

class OCRLoader():
    
    def extract_text_with_ocr(file_path, page_num):
        """
        This function can use OCR to extract text from a specific page in a PDF
        
        Arg:
            file_path: PDF file path
            page_num: the number of the page which is going to do the task 
        
        return:
            text result
        """
        print(f"使用 OCR 擷取第 {page_num} 頁文字中...")

        # 只轉換指定頁碼
        images = convert_from_path(
            file_path, 
            first_page=page_num, 
            last_page=page_num
        )

        if not images:
            raise ValueError(f"無法擷取第 {page_num} 頁，請確認頁碼是否正確。")

        # 處理第一張（也是唯一一張）
        img = images[0]
        text = pytesseract.image_to_string(img, lang="eng+chi_tra")

        return text