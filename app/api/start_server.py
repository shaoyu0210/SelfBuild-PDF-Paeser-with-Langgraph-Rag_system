"""
啟動 PDF RAG System API 伺服器
"""
import uvicorn
import sys
import os

# 新增專案根目錄到路徑
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))


def main():
    """啟動 API 伺服器的主函數"""
    # 從環境變數讀取配置
    # Cloud Run 會自動設定 PORT 環境變數
    host = os.getenv("API_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", os.getenv("API_PORT", "8000")))
    reload = os.getenv("API_RELOAD", "false").lower() == "true"
    
    uvicorn.run(
        "app.api.server:app",
        host=host,
        port=port,
        reload=reload
    )


if __name__ == "__main__":
    main()

