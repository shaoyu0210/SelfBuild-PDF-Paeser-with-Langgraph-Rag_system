# app.py
import os
import time
from typing import List, Dict, Generator
import ast
import streamlit as st
from google.cloud import storage
from app.services.rag_system import rag_steps
import datetime
import getpass
from dotenv import load_dotenv


load_dotenv()
if not os.getenv("SERVICE_ACCOUNT_KEY_PATH"):
    os.environ["SERVICE_ACCOUNT_KEY_PATH"] = getpass.getpass("you need to set your SERVICE_ACCOUNT_KEY_PATH")
SERVICE_ACCOUNT_KEY_PATH=os.getenv("SERVICE_ACCOUNT_KEY_PATH")
# ----------------------------
# Page config
# ----------------------------
st.set_page_config(page_title="Chat UI", page_icon="💬", layout="wide")

# ----------------------------
# Sidebar: settings
# ----------------------------
with st.sidebar:
    st.header("⚙️ Settings")
    provider = st.selectbox("Model Provider", ["Local (demo)", "Google Gemini"], index=0)
    temperature = st.slider("Temperature", 0.0, 1.0, 0.2, 0.1)
    if provider == "Google Gemini":
        google_api_key = st.text_input("GOOGLE_API_KEY", type="password", value=os.getenv("GOOGLE_API_KEY", ""))
        if google_api_key:
            os.environ["GOOGLE_API_KEY"] = google_api_key

    st.divider()
    if st.button("🧹 Clear chat", key="clear_chat"):
        st.session_state.messages = []
        st.rerun()

# ----------------------------
# Session state
# ----------------------------
if "messages" not in st.session_state:
    st.session_state.messages: List[Dict[str, str]] = [
        {"role": "assistant", "content": "嗨！我是你的助理。請輸入訊息開始聊天～"}
    ]

# ----------------------------
# Helper: model call
# ----------------------------
def stream_text(text: str, delay: float = 0.02) -> Generator[str, None, None]:
    """Yield text chunk-by-chunk for a streaming feel."""
    for ch in text:
        yield ch
        time.sleep(delay)

def call_model(prompt: str) -> str:
    """
    可切換的模型呼叫：
    - Local (demo): 回聲+簡單轉述
    - Google Gemini: 使用 langchain_google_genai（若提供 API Key）
    """

    try:
        # 將歷史整理為 system-style context（簡化示例）
        # context = "\n".join([f"{m['role']}: {m['content']}" for m in history[-10:]])
    
        resp = rag_steps.run_chain(f"Conversation context:\n\n\nUser: {prompt}\nAssistant:")
        # resp_content=resp.get("result")
        # gcs_link_with_score=resp.get("gcs_link_with_score")

        
        return resp
    except Exception as e:
        return f"（Gemini 呼叫失敗，改用本地回覆）\n錯誤：{e}\n\n你的訊息是：{prompt}"

def preview_gcs_with_public_link(gcs_path: str):
    """從 GCS 下載圖片到本地，回傳本地路徑"""
    if not gcs_path.startswith("gs://"):
        return gcs_path
 

    client = storage.Client.from_service_account_json(
    SERVICE_ACCOUNT_KEY_PATH
    )
    bucket_name, blob_path = gcs_path.replace("gs://", "").split("/", 1)
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(blob_path)

    url = blob.generate_signed_url(
        version="v4",
        expiration=datetime.timedelta(minutes=15),
        method="GET"
    )

    return url
# ----------------------------
# Main: title & uploader (optional)
# ----------------------------
st.title("💬 Streamlit Chat UI")

with st.expander("📎 上傳檔案（選用）"):
    files = st.file_uploader("可以上傳圖片或文字檔，僅做展示", accept_multiple_files=True)
    if files:
        for f in files:
            st.write(f"已上傳：**{f.name}**")
            if f.type.startswith("image/"):
                st.image(f, caption=f.name, use_container_width=True)

st.divider()

# ----------------------------
# Chat history display
# ----------------------------
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# ----------------------------
# Chat input
# ----------------------------

# 聊天輸入框
# 聊天輸入框
user_input = st.chat_input("請輸入你的問題...")
if user_input:
    print(user_input)
    # 呼叫模型 (換成你的 API)
    reply_text = call_model(user_input)

    result_text = reply_text.get("result", "沒有回覆")
    raw_links = reply_text.get("gcs_link_with_score", [])

    # 正確解析 gcs_link
    gcs_links = []
    for item in raw_links:
        link = item.get("gcs_link")
        if not link or link == "[]":
            continue
        # 如果是字串型 list → 轉成真 list
        if isinstance(link, str) and link.startswith("["):
            parsed = ast.literal_eval(link)
            gcs_links.extend(parsed if isinstance(parsed, list) else [parsed])
        elif isinstance(link, str):
            gcs_links.append(link)

    # 存到歷史訊息
    st.session_state.messages.append({
        "role": "user",
        "content": user_input
    })
    st.session_state.messages.append({
        "role": "assistant",
        "content": result_text,
        "images": gcs_links
    })

# 顯示聊天歷史
# 顯示聊天歷史
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

        # 顯示 score 最高的圖片
        if msg.get("gcs_link_with_score"):
            # 先找最高 score 的項目
            best_item = max(msg["gcs_link_with_score"], key=lambda x: float(x["score"]))
            
            # 取出 gcs_link 並轉成 list
            import ast
            gcs_links = ast.literal_eval(best_item["gcs_link"])
            
            # 每 3 張為一組換行
            for i in range(0, len(gcs_links), 3):
                cols = st.columns(3, gap="medium")  # 一行 3 張圖片
                for j, img_path in enumerate(gcs_links[i:i+3]):
                    if "無意義圖片" not in img_path:
                        image_preview_url = preview_gcs_with_public_link(img_path)
                        if image_preview_url:
                            with cols[j]:
                                page_img = img_path.split("/")[-1].replace(".png", "")
                                st.image(image_preview_url, caption=f"圖片 {page_img}", use_container_width=True)

    
