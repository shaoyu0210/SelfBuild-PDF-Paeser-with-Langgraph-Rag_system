"""
PDF RAG System API 客戶端範例
示範如何呼叫 API 服務
"""
import requests
import json
import sys
from pathlib import Path


def parse_pdf_via_api(
    api_url: str,
    pdf_path: str,
    parser_type: str = "table",
    pdf_name: str = None,
    query: str = None,
    output_path: str = None,
    local_output_path: str = None
):
    """
    透過 API 解析 PDF
    
    Args:
        api_url: API 服務位址
        pdf_path: PDF 檔案路徑
        parser_type: 解析器類型 ('table' 或 'vertical')
        pdf_name: PDF 檔案名稱（如果不提供，使用檔案名稱）
        query: 可選的查詢字串
        output_path: 可選的伺服器端輸出檔案路徑（JSON 格式），如果提供則會讓伺服器保存結果到伺服器端
        local_output_path: 可選的客戶端輸出檔案路徑（JSON 格式），如果提供則會將結果保存到本地
    
    Returns:
        dict: 解析結果
    """
    # 檢查檔案是否存在
    if not Path(pdf_path).exists():
        raise FileNotFoundError(f"檔案不存在: {pdf_path}")
    
    # 如果沒有提供 pdf_name，使用檔案名稱
    if pdf_name is None:
        pdf_name = Path(pdf_path).stem
    
    # 準備檔案
    with open(pdf_path, 'rb') as f:
        files = {
            'file': (Path(pdf_path).name, f, 'application/pdf')
        }
        
        # 準備表單資料
        data = {
            'parser_type': parser_type,
            'pdf_name': pdf_name
        }
        
        if query:
            data['query'] = query
        
        if output_path:
            data['output_path'] = output_path
        
        # 發送請求
        print(f"正在發送請求到 {api_url}...")
        print(f"檔案: {pdf_path}")
        print(f"解析器類型: {parser_type}")
        
        try:
            response = requests.post(api_url, files=files, data=data, timeout=300)
            response.raise_for_status()
            
            result = response.json()
            
            if result.get('status') == 'success':
                print("✅ 解析成功！")
                
                # 如果指定了本地輸出路徑，保存到本地
                if local_output_path:
                    try:
                        output_file = Path(local_output_path)
                        output_file.parent.mkdir(parents=True, exist_ok=True)
                        
                        # 保存完整的結果（包含 data）
                        with open(local_output_path, 'w', encoding='utf-8') as f:
                            json.dump(result.get('data', result), f, ensure_ascii=False, indent=2)
                        print(f"✅ 結果已保存到本地: {local_output_path}")
                    except Exception as e:
                        print(f"⚠️  保存到本地失敗: {e}")
                
                return result
            else:
                print(f"❌ 解析失敗: {result}")
                return result
                
        except requests.exceptions.RequestException as e:
            print(f"❌ 請求失敗: {e}")
            if hasattr(e, 'response') and e.response is not None:
                print(f"回應內容: {e.response.text}")
            raise


def main():
    """命令列使用範例"""
    import argparse
    
    parser = argparse.ArgumentParser(description="PDF RAG System API 客戶端")
    parser.add_argument("--api-url", default="http://localhost:8000/api/v1/parse",
                       help="API 服務位址")
    parser.add_argument("--pdf", required=True, help="PDF 檔案路徑")
    parser.add_argument("--type", choices=["table", "vertical"], default="table",
                       help="解析器類型")
    parser.add_argument("--name", help="PDF 檔案名稱（預設使用檔案名稱）")
    parser.add_argument("--query", help="可選的查詢字串")
    parser.add_argument("--output", help="伺服器端輸出 JSON 檔案路徑（可選，會在伺服器端保存）")
    parser.add_argument("--local-output", help="客戶端輸出 JSON 檔案路徑（可選，會保存到本地）")
    
    args = parser.parse_args()
    
    try:
        result = parse_pdf_via_api(
            api_url=args.api_url,
            pdf_path=args.pdf,
            parser_type=args.type,
            pdf_name=args.name,
            query=args.query,
            output_path=args.output,  # 伺服器端路徑
            local_output_path=args.local_output  # 客戶端路徑
        )
        
        # 檢查是否在伺服器端已保存
        if args.output and result.get('saved_path'):
            print(f"✅ 結果已由伺服器保存到: {result['saved_path']}")
            print("   注意：這是伺服器端路徑，文件保存在 Cloud Run 容器內")
        
        # 顯示結果摘要
        if result.get('status') == 'success':
            print(f"\n📊 解析結果摘要:")
            print(f"   - 檔案: {result.get('filename')}")
            print(f"   - 解析器類型: {result.get('parser_type')}")
            if 'data' in result and 'pages' in result['data']:
                print(f"   - 頁數: {len(result['data']['pages'])}")
        
        # 如果沒有指定輸出檔案，顯示完整結果
        if not args.output:
            print("\n解析結果:")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            
    except Exception as e:
        print(f"錯誤: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()

