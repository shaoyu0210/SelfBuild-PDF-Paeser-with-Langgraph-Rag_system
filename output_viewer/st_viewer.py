"""
Streamlit 預覽介面
讀取 text.json 並以 Markdown 形式呈現 text_data
"""
import streamlit as st
import json
from pathlib import Path
from typing import Dict, List, Any

# 設定頁面配置
st.set_page_config(
    page_title="PDF 解析結果預覽",
    page_icon="📄",
    layout="wide"
)

# 標題
st.title("📄 PDF 解析結果預覽")

# 讀取 JSON 檔案
@st.cache_data
def load_json_data(file_path: str) -> Dict[str, Any]:
    """載入並解析 JSON 檔案"""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data
    except FileNotFoundError:
        st.error(f"找不到檔案: {file_path}")
        return None
    except json.JSONDecodeError as e:
        st.error(f"JSON 解析錯誤: {e}")
        return None
    except Exception as e:
        st.error(f"讀取檔案時發生錯誤: {e}")
        return None

# 檔案路徑（相對於當前檔案）
current_dir = Path(__file__).parent
json_file = current_dir.parent / "text.json"

# 檢查檔案是否存在
if not json_file.exists():
    st.error(f"找不到檔案: {json_file}")
    st.stop()

# 載入資料
data = load_json_data(str(json_file))

if data is None:
    st.stop()

# 顯示基本資訊
st.sidebar.header("📊 檔案資訊")
if "filename" in data:
    st.sidebar.write(f"**檔案名稱:** {data['filename']}")
if "parser_type" in data:
    st.sidebar.write(f"**解析器類型:** {data['parser_type']}")
if "status" in data:
    status_emoji = "✅" if data['status'] == "success" else "❌"
    st.sidebar.write(f"**狀態:** {status_emoji} {data['status']}")

# 取得頁面資料
pages = []
if "data" in data and "pages" in data["data"]:
    pages = data["data"]["pages"]
elif "pages" in data:
    pages = data["pages"]

if not pages:
    st.warning("⚠️ 沒有找到頁面資料")
    st.stop()

# 顯示頁面統計
st.sidebar.header("📈 統計資訊")
st.sidebar.write(f"**總頁數:** {len(pages)}")

# 計算總圖片數
total_images = sum(len(page.get("img_data", [])) for page in pages)
st.sidebar.write(f"**總圖片數:** {total_images}")

# 頁面選擇器
st.sidebar.header("🔍 頁面導航")
page_options = [f"第 {page['page']} 頁" for page in pages]
selected_page_idx = st.sidebar.selectbox(
    "選擇頁面",
    range(len(page_options)),
    format_func=lambda x: page_options[x]
)

# 顯示選中的頁面
selected_page = pages[selected_page_idx]

# 頁面標題
st.header(f"📄 第 {selected_page['page']} 頁")

# 建立兩個欄位：左側顯示文字，右側顯示圖片（比例：文字1，圖片2）
col1, col2 = st.columns([1, 2])

with col1:
    st.subheader("📝 文字內容")
    
    # 顯示 text_data 為 Markdown
    text_data = selected_page.get("text_data", "")
    if text_data:
        st.markdown(text_data)
    else:
        st.info("此頁面沒有文字內容")

with col2:
    st.subheader("🖼️ 圖片")
    
    # 顯示圖片
    img_data = selected_page.get("img_data", [])
    if img_data:
        for idx, img_url in enumerate(img_data, 1):
            st.write(f"**圖片 {idx}**")
            try:
                st.image(img_url, use_container_width=True)
            except Exception as e:
                st.error(f"無法載入圖片: {e}")
                st.write(f"圖片 URL: {img_url}")
    else:
        st.info("此頁面沒有圖片")

# 顯示 AI 摘要（如果有）
ai_summary = selected_page.get("ai_summary", [])
if ai_summary:
    st.subheader("🤖 AI 摘要")
    for summary in ai_summary:
        with st.expander(f"摘要 {summary.get('image_index', 'N/A')}"):
            st.write(summary.get("summary", ""))
            if summary.get("gcs_link"):
                st.write(f"GCS 連結: {summary['gcs_link']}")

# 頁面切換按鈕
st.divider()
col_prev, col_next = st.columns(2)

with col_prev:
    if selected_page_idx > 0:
        if st.button("⬅️ 上一頁"):
            st.session_state.page_idx = selected_page_idx - 1
            st.rerun()

with col_next:
    if selected_page_idx < len(pages) - 1:
        if st.button("下一頁 ➡️"):
            st.session_state.page_idx = selected_page_idx + 1
            st.rerun()

# 初始化 session state
if "page_idx" not in st.session_state:
    st.session_state.page_idx = selected_page_idx

# 如果 session state 中的頁面索引改變，更新選擇
if st.session_state.page_idx != selected_page_idx:
    st.session_state.page_idx = selected_page_idx

