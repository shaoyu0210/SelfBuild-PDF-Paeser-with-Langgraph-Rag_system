from app.services.loader.ocr_vertical_loader import OcrVerticalTextPDFLoader
from app.services.loader.img_loader import IMGLoader
from app.services.llm.gemini import LLMWorkers

from app.schema import output_schema as parser_schema

import os
import re
import asyncio
import logging
from typing import List
from pdf2image import convert_from_path


class VerticalPDFGeminiOCRParser(OcrVerticalTextPDFLoader):
    """使用 Gemini 3 Pro OCR 的垂直排版 PDF 解析器"""

    def __init__(self):
        super().__init__()
        
        self._img_loader = IMGLoader()
        self._llm_workers = LLMWorkers()

    async def parser(
        self,
        pdf_path: str,
        pdf_name: str,
        query: str = None
    ) -> parser_schema.PDFParseResult:
        """
        解析垂直排版 PDF（使用 Gemini OCR）
        
        Args:
            pdf_path: PDF 檔案路徑
            pdf_name: PDF 檔名（用於 GCS 上傳）
            query: 可選的查詢字串（用於 LLM 圖片處理）
        
        Returns:
            PDFParseResult: 解析結果
        """
        if not os.path.exists(pdf_path):
            logging.error(f"錯誤：找不到檔案 {pdf_path}")
            return parser_schema.PDFParseResult(pages=[])

        try:
            # task 1: 將 PDF 轉換為圖片並使用 Gemini OCR 處理每一頁
            logging.log(logging.INFO, "Gemini OCR parsing start")
            pages = convert_from_path(pdf_path, dpi=300)
            
            # 並行處理所有頁面的 OCR
            ocr_tasks = [self.ocr_page_with_gemini(image) for image in pages]
            ocr_results = await asyncio.gather(*ocr_tasks)
            
            # task 2: 提取並上傳圖片
            logging.log(logging.INFO, "image parsing start")
            img_data_list = await self._img_loader.extract_and_upload_images(pdf_path, pdf_name)
            
            # 建立頁碼到圖片列表的映射
            img_dict = {}
            for img_path in img_data_list:
                match = re.search(r"page(\d+)", img_path)
                if match:
                    page_num = int(match.group(1))
                    if page_num not in img_dict:
                        img_dict[page_num] = []
                    img_dict[page_num].append(img_path)

            # task 3: 組合所有資料，符合 schema 格式
            parse_data: List[parser_schema.PageData] = []
            for page_idx, ocr_text in enumerate(ocr_results, start=1):
                parse_data.append(parser_schema.PageData(
                    page=page_idx,
                    text_data=ocr_text.strip() if ocr_text else "",
                    img_data=img_dict.get(page_idx, []),
                    ai_summary=[]
                ))

            # task 4: LLM 處理圖片（如果有查詢）
            if query is not None:
                logging.log(logging.INFO, "query detected, LLM is cleaning/defining image...")
                parse_data = await self._llm_workers.llm_summary_worker(query, parse_data)

            logging.log(logging.INFO, "DONE")
            return parser_schema.PDFParseResult(pages=parse_data)

        except Exception as e:
            logging.error(f"處理 PDF 時發生錯誤: {str(e)}", exc_info=True)
            return parser_schema.PDFParseResult(pages=[])
