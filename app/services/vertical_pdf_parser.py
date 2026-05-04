from app.services.loader.vertical_text_loader import VerticalTextPDFLoader
from app.services.loader.img_loader import IMGLoader
from app.services.llm.gemini import LLMWorkers

from app.schema import output_schema as parser_schema

import os
import re
import tempfile
import asyncio
import logging
from typing import List


class VerticalPDFParser(VerticalTextPDFLoader):
    """垂直排版 PDF 解析器，使用 Gemini LLM 重構內容"""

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
        解析垂直排版 PDF
        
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

        # 使用臨時檔案儲存 JSON 和 Markdown
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8') as tmp_json:
            json_path = tmp_json.name
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False, encoding='utf-8') as tmp_md:
            md_path = tmp_md.name

        try:
            # task 1: 提取文字並生成 JSON（包含區塊資訊）
            logging.log(logging.INFO, "vertical text parsing start")
            self.extract_text_with_coordinates(pdf_path, json_path)

            # task 2: 使用 Gemini LLM 重構內容
            logging.log(logging.INFO, "LLM refactoring blocks to original content...")
            await self.refactor_blocks_to_origin_content_with_gemini(json_path, md_path)

            # task 3: 讀取重構後的 Markdown 內容並按頁分割
            parse_data: List[parser_schema.PageData] = []
            with open(md_path, "r", encoding="utf-8") as f:
                content = f.read()

            # 按頁分割內容（格式： # 📄 Page {page_num}\n# Content\n\n{content}\n）
            pages_content = self._split_markdown_by_pages(content)

            # task 4: 提取並上傳圖片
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

            # 組合所有資料
            for page_num, text_content in pages_content.items():
                parse_data.append(parser_schema.PageData(
                    page=page_num,
                    text_data=text_content,
                    img_data=img_dict.get(page_num, []),
                    ai_summary=[]
                ))

            # task 5: LLM 處理圖片（如果有查詢）
            if query is not None:
                logging.log(logging.INFO, "query detected, LLM is cleaning/defining image...")
                parse_data = await self._llm_workers.llm_summary_worker(query, parse_data)

            logging.log(logging.INFO, "DONE")
            return parser_schema.PDFParseResult(pages=parse_data)

        finally:
            # 清理臨時檔案
            if os.path.exists(json_path):
                os.remove(json_path)
            if os.path.exists(md_path):
                os.remove(md_path)

    def _split_markdown_by_pages(self, content: str) -> dict:
        """
        將 Markdown 內容按頁分割
        
        Args:
            content: 完整的 Markdown 內容
        
        Returns:
            dict: {page_num: text_content} 的字典
        """
        pages_content = {}
        
        # 使用正則表達式匹配頁面標題和內容
        # 格式： # 📄 Page {page_num}\n# Content\n\n{content}\n
        pattern = r'# 📄 Page (\d+)\n# Content\n\n(.*?)(?=\n# 📄 Page \d+\n|$)'
        matches = re.finditer(pattern, content, re.DOTALL)
        
        for match in matches:
            page_num = int(match.group(1))
            text_content = match.group(2).strip()
            pages_content[page_num] = text_content
        
        return pages_content

