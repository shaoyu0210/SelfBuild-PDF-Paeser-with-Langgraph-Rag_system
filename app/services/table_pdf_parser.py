from app.services.loader.img_loader import IMGLoader
from app.services.loader.table_text_loader import TablePDFLoader
from app.services.loader.ocr_loader import OCRLoader
from app.services.llm.gemini import LLMWorkers
from app.services.router.route import is_image_pdf

from app.schema import output_schema as parser_schema

import os 
import re
import fitz
import asyncio
import logging
from typing import List

class TablePDFParser:

    def __init__(self):

        self._img_loader = IMGLoader()
        self._table_loader = TablePDFLoader()
        self._ocr_loader = OCRLoader()
        self._llm_workers = LLMWorkers()
    
    async def parser(
            self,
            pdf_path: str,
            pdf_name: str,
            query: str = None
            ) -> parser_schema.PDFParseResult:

        if not os.path.exists(pdf_path):
            logging.error(f"錯誤：找不到檔案 {pdf_path}")
            return parser_schema.PDFParseResult(pages=[])

        parse_data: List[parser_schema.PageData] = []
        doc = fitz.open(pdf_path)
        total_pages = len(doc)

        # task 1 : text parsing
        logging.log(logging.INFO,"text parsing start")
        tasks = []

        for page_num in range(1, total_pages + 1):
            need_ocr = is_image_pdf(pdf_path, page_num)
            if need_ocr:
                # OCRLoader.extract_text_with_ocr 
                task = asyncio.to_thread(OCRLoader.extract_text_with_ocr, pdf_path, page_num)
            else:
                task = asyncio.to_thread(self._table_loader.extract_text_and_tables, pdf_path, page_num)
            tasks.append(task)

        text_results = await asyncio.gather(*tasks)

        for page_num, text_output in enumerate(text_results, start=1):
            parse_data.append(parser_schema.PageData(
                page=page_num,
                text_data=text_output,
                img_data=[],
                ai_summary=[]
            ))

        # task 2 :img parsing
        logging.log(logging.INFO,"image parsing start")
        img_data_list = await self._img_loader.extract_and_upload_images(pdf_path, pdf_name)
        for f in img_data_list:
            match = re.search(r"page(\d+)", f)
            if match:
                for item in parse_data:
                    if item.page == int(match.group(1)):
                        item.img_data.append(f)
        
        
        # task 3 :LLM cleaning/defining image
        if query != None:
            logging.log(logging.INFO,"query detected ,LLM is cleaning/defining image ...")
            parse_data= await self._llm_workers.llm_summary_worker(query,parse_data)

        logging.log(logging.INFO,"DONE")
        return parser_schema.PDFParseResult(pages=parse_data)

