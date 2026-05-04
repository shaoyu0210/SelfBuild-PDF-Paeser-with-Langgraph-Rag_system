"""
PDF RAG System - FastAPI 服務
提供 RESTful API 接口供客戶端調用
"""
from fastapi import FastAPI, File, UploadFile, Form, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from app.services.table_pdf_parser import TablePDFParser
from app.services.vertical_pdf_parser import VerticalPDFParser
from app.services.vertical_pdf_gemini_ocr_parser import VerticalPDFGeminiOCRParser
import asyncio
import tempfile
import os
import json
import logging
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

# 配置日誌
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 建立 FastAPI 應用
app = FastAPI(
    title="PDF RAG System API",
    description="PDF 解析和 RAG 系統 API 服務",
    version="0.1.0"
)

# 配置 CORS（允許跨域請求）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 生產環境應該限制具體網域
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    """健康檢查端點"""
    return {
        "status": "ok",
        "message": "PDF RAG System API is running",
        "version": "0.1.0"
    }


@app.get("/health")
async def health_check():
    """健康檢查"""
    return {"status": "healthy"}


@app.post("/api/v1/parse")
async def parse_pdf(
    file: UploadFile = File(..., description="PDF 檔案"),
    parser_type: str = Form(..., description="解析器類型: 'table'、'vertical' 或 'vertical-gemini-ocr'"),
    pdf_name: str = Form(..., description="PDF 檔案名稱（用於 GCS 上傳）"),
    query: Optional[str] = Form(None, description="可選的查詢字串，用於讓 LLM 解釋圖片或篩選圖片的功能"),
    output_path: Optional[str] = Form(None, description="可選的輸出檔案路徑（JSON 格式），如果提供則會將結果保存到伺服器端的該路徑（注意：這是伺服器端路徑，不是客戶端路徑）")
):
    """
    解析 PDF 檔案
    
    - **file**: 上傳的 PDF 檔案
    - **parser_type**: 解析器類型 ('table'、'vertical' 或 'vertical-gemini-ocr')
    - **pdf_name**: PDF 檔案名稱
    - **query**: 可選的查詢字串，用於讓 LLM 解釋圖片或篩選圖片的功能
    - **output_path**: 可選的輸出檔案路徑（伺服器端路徑），如果提供則會將結果保存為 JSON 檔案到伺服器端
    
    **注意**: `output_path` 是伺服器端路徑，文件會保存在 Cloud Run 容器內。如果需要在客戶端保存，請從 API 回應中的 `data` 欄位獲取結果並手動保存。
    
    回傳解析後的 JSON 結果
    """
    # 驗證檔案類型
    if not file.filename.endswith('.pdf'):
        raise HTTPException(status_code=400, detail="只支援 PDF 檔案")
    
    # 驗證解析器類型
    if parser_type not in ['table', 'vertical', 'vertical-gemini-ocr']:
        raise HTTPException(
            status_code=400, 
            detail="parser_type 必須是 'table'、'vertical' 或 'vertical-gemini-ocr'"
        )
    
    # 建立臨時檔案儲存上傳的 PDF
    temp_file = None
    try:
        # 讀取上傳的檔案內容
        file_content = await file.read()
        
        # 建立臨時檔案
        with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as tmp_file:
            tmp_file.write(file_content)
            temp_file_path = tmp_file.name
        
        logger.info(f"收到檔案: {file.filename}, 類型: {parser_type}, 大小: {len(file_content)} bytes")
        
        # 根據類型選擇解析器
        if parser_type == "table":
            parser_instance = TablePDFParser()
        elif parser_type == "vertical":
            parser_instance = VerticalPDFParser()
        elif parser_type == "vertical-gemini-ocr":
            parser_instance = VerticalPDFGeminiOCRParser()
        else:
            raise HTTPException(
                status_code=400,
                detail=f"不支援的解析器類型: {parser_type}"
            )
        
        # 執行解析
        logger.info(f"開始解析 PDF: {temp_file_path}")
        result = await parser_instance.parser(
            temp_file_path,
            pdf_name,
            query
        )
        
        # 轉換為字典格式回傳
        result_dict = result.model_dump()
        
        # 如果提供了 output_path，保存結果到檔案
        saved_path = None
        if output_path:
            try:
                # 確保目錄存在
                output_file = Path(output_path)
                output_file.parent.mkdir(parents=True, exist_ok=True)
                
                # 保存 JSON 檔案
                with open(output_path, 'w', encoding='utf-8') as f:
                    json.dump(result_dict, f, ensure_ascii=False, indent=2)
                
                saved_path = str(output_file.absolute())
                logger.info(f"結果已保存到: {saved_path}")
            except Exception as e:
                logger.warning(f"保存檔案失敗: {str(e)}")
                # 不影響 API 回應，只記錄警告
        
        logger.info(f"解析完成: {file.filename}")
        
        response_content = {
            "status": "success",
            "filename": file.filename,
            "parser_type": parser_type,
            "data": result_dict
        }
        
        # 如果保存成功，在回應中包含保存路徑
        if saved_path:
            response_content["saved_path"] = saved_path
        
        return JSONResponse(
            content=response_content,
            status_code=200
        )
        
    except Exception as e:
        logger.error(f"處理檔案時發生錯誤: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"處理檔案時發生錯誤: {str(e)}"
        )
    
    finally:
        # 清理臨時檔案
        if temp_file_path and os.path.exists(temp_file_path):
            try:
                os.remove(temp_file_path)
                logger.info(f"已刪除臨時檔案: {temp_file_path}")
            except Exception as e:
                logger.warning(f"刪除臨時檔案失敗: {str(e)}")


@app.post("/api/v1/parse/table")
async def parse_table_pdf(
    file: UploadFile = File(..., description="PDF 檔案"),
    pdf_name: str = Form(..., description="PDF 檔案名稱"),
    query: Optional[str] = Form(None, description="可選的查詢字串，用於讓 LLM 解釋圖片或篩選圖片的功能"),
    output_path: Optional[str] = Form(None, description="可選的輸出檔案路徑（JSON 格式）")
):
    """
    使用 TablePDFParser 解析 PDF（快捷端點）
    """
    return await parse_pdf(file, "table", pdf_name, query, output_path)


@app.post("/api/v1/parse/vertical")
async def parse_vertical_pdf(
    file: UploadFile = File(..., description="PDF 檔案"),
    pdf_name: str = Form(..., description="PDF 檔案名稱"),
    query: Optional[str] = Form(None, description="可選的查詢字串，用於讓 LLM 解釋圖片或篩選圖片的功能"),
    output_path: Optional[str] = Form(None, description="可選的輸出檔案路徑（JSON 格式）")
):
    """
    使用 VerticalPDFParser 解析 PDF（快捷端點）
    """
    return await parse_pdf(file, "vertical", pdf_name, query, output_path)


@app.post("/api/v1/parse/vertical-gemini-ocr")
async def parse_vertical_gemini_ocr_pdf(
    file: UploadFile = File(..., description="PDF 檔案"),
    pdf_name: str = Form(..., description="PDF 檔案名稱"),
    query: Optional[str] = Form(None, description="可選的查詢字串，用於讓 LLM 解釋圖片或篩選圖片的功能"),
    output_path: Optional[str] = Form(None, description="可選的輸出檔案路徑（JSON 格式）")
):
    """
    使用 VerticalPDFGeminiOCRParser 解析 PDF（快捷端點）
    使用 Gemini 3 Pro 進行 OCR，適合處理垂直排版或圖片型 PDF
    """
    return await parse_pdf(file, "vertical-gemini-ocr", pdf_name, query, output_path)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

