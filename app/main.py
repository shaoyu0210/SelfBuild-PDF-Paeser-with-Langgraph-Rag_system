from app.services.table_pdf_parser import TablePDFParser
from app.services.vertical_pdf_parser import VerticalPDFParser
import asyncio
import json
import argparse
import os
from dotenv import load_dotenv

load_dotenv()
"""
# 使用 TablePDFParser 處理一般 PDF
python main.py --type table --pdf "/path/to/file.pdf" --name "my_pdf"

# 使用 VerticalPDFParser 處理垂直排版 PDF
python main.py --type vertical --pdf "/path/to/file.pdf" --name "my_pdf"

# 帶查詢參數（用於 LLM 圖片處理）
python main.py --type table --pdf "/path/to/file.pdf" --name "my_pdf" --query "去除無意義的icon"

# 指定输出文件名
python main.py --type vertical --pdf "/path/to/file.pdf" --name "my_pdf" --output "result.json"
"""

def main():
    parser = argparse.ArgumentParser(
        description="PDF 解析工具 - 支援表格和垂直排版 PDF 解析",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用範例:
  # 使用 TablePDFParser 處理一般 PDF
  python main.py --type table --pdf "path/to/file.pdf" --name "my_pdf"
  
  # 使用 VerticalPDFParser 處理垂直排版 PDF
  python main.py --type vertical --pdf "path/to/file.pdf" --name "my_pdf"
  
  # 帶查詢參數（用於 LLM 圖片處理）
  python main.py --type table --pdf "path/to/file.pdf" --name "my_pdf" --query "去除無意義的icon"
        """
    )
    
    parser.add_argument(
        "--type",
        type=str,
        choices=["table", "vertical"],
        required=True,
        help="選擇 parser 類型: 'table' 用於一般表格和橫排 PDF, 'vertical' 用於垂直排版 PDF"
    )
    
    parser.add_argument(
        "--pdf",
        type=str,
        required=True,
        help="PDF 檔案路徑"
    )
    
    parser.add_argument(
        "--name",
        type=str,
        required=True,
        help="PDF 檔名（用於 GCS 上傳）"
    )
    
    parser.add_argument(
        "--query",
        type=str,
        default=None,
        help="可選的查詢字串（用於 LLM 圖片處理，例如：'去除無意義的icon'）"
    )
    
    parser.add_argument(
        "--output",
        type=str,
        default="text.json",
        help="輸出 JSON 檔案名稱（預設: text.json）"
    )
    
    args = parser.parse_args()
    
    # 檢查 PDF 檔案是否存在
    if not os.path.exists(args.pdf):
        print(f"錯誤：找不到檔案 {args.pdf}")
        return
    
    # 根據類型選擇 parser
    if args.type == "table":
        print("使用 TablePDFParser 處理 PDF...")
        parser_instance = TablePDFParser()
    elif args.type == "vertical":
        print("使用 VerticalPDFParser 處理 PDF...")
        parser_instance = VerticalPDFParser()
    else:
        print(f"錯誤：不支援的 parser 類型 '{args.type}'")
        return
    
    # 執行解析
    print(f"開始解析: {args.pdf}")
    if args.query:
        print(f"查詢參數: {args.query}")
    
    result = asyncio.run(parser_instance.parser(
        args.pdf,
        args.name,
        args.query
    ))
    
    # 儲存結果
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(result.model_dump_json(indent=4, ensure_ascii=False))
    
    print(f"✅ 解析完成，結果已儲存至: {args.output}")


if __name__ == "__main__":
    main()
