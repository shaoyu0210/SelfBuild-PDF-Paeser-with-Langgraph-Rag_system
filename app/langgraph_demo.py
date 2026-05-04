from typing import Literal, Annotated, Sequence
from typing_extensions import TypedDict
from langgraph.graph import START, END, StateGraph
from langgraph.types import Command
from langgraph.prebuilt import ToolNode
from langgraph.graph.message import add_messages
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage,SystemMessage
import json
import streamlit as st
import tempfile
from io import BytesIO
from google.cloud import storage

from app.services.rag_system.component import Model
from app.services.rag_system.rag_steps import load_vector, vector_search
from app.services.table_pdf_parser import TablePDFParser
import asyncio
import os
import datetime

OUTPUT_DIR = os.getenv("PARSER_OUTPUT_DIR", "./output")
os.makedirs(OUTPUT_DIR, exist_ok=True)


def parse_pdf_to_json(pdf_file: str, pdf_name: str) -> str:
    """Run TablePDFParser on a PDF and dump the result JSON to disk.

    Returns the JSON file path (used as input by load_vector)."""
    result = asyncio.run(TablePDFParser().parser(pdf_file, pdf_name))
    json_file_path = os.path.join(OUTPUT_DIR, f"json{pdf_name}.json")
    with open(json_file_path, "w", encoding="utf-8") as f:
        f.write(result.model_dump_json(indent=4))
    return json_file_path

SERVICE_ACCOUNT_KEY_PATH=os.getenv("SERVICE_ACCOUNT_KEY_PATH")
PROJECT_ID=os.environ["PROJECT_ID"] 

# ========== 初始化模型/向量資料庫 ==========
model = Model()
embeddings = model.embeddings()
vector_store = model.pincone_vector_store()
llm = model.llm()

# ========== Supervisor 設定 ==========
members = ["pdf_parser","rag"]
options = members + ["FINISH"]

system_prompt = (
    "You are a **supervisor agent** responsible for orchestrating tasks among the following workers: "
    f"{', '.join(options)}.\n\n"
    "Worker definitions:\n"
    "- **pdf_parser**: Reads and parses PDF files into structured JSON.\n"
    "- **rag**: When user try to ask somethings about the pdf content"
    "- **FINISH**: End of workflow when all tasks are complete.\n\n"
    "Your job:\n"
    "1. Read the user's request carefully.\n"
    "2. Decide which worker should act next based on the request and current progress.\n"
    "3. When a worker finishes its task and provides a result, evaluate the next step.\n"
    "4. If all tasks are complete, respond with **FINISH**.\n\n"
    "Always respond with **only** one of the following worker names: "
    f"{', '.join(options)} (no extra words).\n\n"
    "Examples:\n"
    "User: 'Parse this PDF file' → Respond: pdf_parser\n"
    "User: '請問圖表三的意義' → Respond: rag\n"
    "User: '解析完成，檔案已儲存為 example.json' → Respond: FINISH"
)
summary_system_prompt=(
    "你是一個專業的摘要助理，專門將 JSON 資料整理為簡短摘要。  "
    "以下是你的任務要求："

    "1. 輸入會是一串 JSON 資料，內容包含一份 PDF 文件解析後的結構化資訊。  "
    "2. 請根據這份 JSON 的所有資訊，整理出一段 **100 字以內**的中文摘要，描述這份 PDF 的內容。"  
    "3. 輸出的開頭必須為：  "
    "「你的檔案：<pdf_name> 已解析完成，這份pdf為<>」  "
    "其中 `<pdf_name>` 由我提供；`<>` 中請直接填入這份 PDF 的摘要內容。  "

    "JSON 資料："

)
rag_system_prompt=(
    "你是一個專業的問答助手。你的任務是根據用戶的問題，拆分為向量搜尋關鍵字後使用tool進行向量搜尋"
    "並以搜尋到的資料，準確回答問題。請遵循以下規則："

    "    1. **只根據資料回答**：你只能使用用戶提供的資料作為依據回答問題，不能憑空生成答案，也不能使用外部知識。"
    "    2. **明確指出資料不足**：如果資料中沒有足夠資訊回答問題，請回覆："
    "    「根據目前提供的資料，無法回答此問題。」"
    "    3. **簡明扼要**：回答應該直接、清楚，避免冗長描述。"
    "    4. **不加入推測或假設**：不要進行任何推論或個人判斷，只能引用資料中已有的資訊。"
    "    5. **保持專業**：語氣保持正式和專業，不使用幽默或非正式語言。"
    "    6. 明確給出引用之資訊是來自retrieved data 中的第幾頁(Page:)(example :在第二頁中顯示，.....)"
    "    7. 回覆請不要顯示gcs_link"

    "    當用戶提問時，先檢查資料是否能提供答案，再回覆對應內容，否則按第2點回答。"
    "    retrieved data : "
)
# ========== 定義 Router ==========
class Router(TypedDict):
    """Worker to route to next. If no workers needed, route to FINISH."""
    next: Literal["pdf_parser", "rag","FINISH"]

# ========== 擴充 State ==========
class AgentState(TypedDict, total=False):
    """The state of the agent."""
    messages: Annotated[Sequence[BaseMessage], add_messages]
    pdf_file_path: str           # 使用者提供的 PDF 路徑
    pdf_name: str           # PDF 檔名
    rag_data_json_path : str
    embed : any
    parse : any


# ========== Streamlit session ==========
if "user_input_state" not in st.session_state:
    st.session_state.user_input_state = {}  # 存聊天紀錄

# ========== Supervisor Node ==========

def supervisor_node(state: AgentState) -> Command:
    messages = [{"role": "system", "content": system_prompt}]

    
    for msg in state["messages"]:
        print(msg)
        messages.append({"role": "user", "content": f"role: {msg.type} content:{msg.content}"})
    
    print("=== Messages sent to LLM ===")
    print(state["messages"])
    

    response = llm.with_structured_output(Router).invoke(messages)
    goto = response["next"]
 
    print(f"Next Worker: {goto}")
    
    if goto == "FINISH":
        goto = END
        
    return Command(goto=goto)

# ========== Route Tools ==========
def route_tools(state: AgentState) -> Literal["tools", "__end__"]:
    """判斷最後一個訊息是否有 tool_calls，如果有就去 tools"""
    if isinstance(state, list):
        ai_message = state[-1]
    elif messages := state.get("messages", []):
        ai_message = messages[-1]
    else:
        raise ValueError(f"No messages found in input state to tool_edge: {state}")
    if hasattr(ai_message, "tool_calls") and len(ai_message.tool_calls) > 0:
        return "tools"
    return END

# ========== 建立 Agent ==========
def create_agent(llm, tools, system_prompt: str = None):
  
    llm_with_tools = llm.bind_tools(tools)

    def chatbot(state: AgentState):
        # 把 system prompt 加到最前面
        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))

        # 加入歷史對話
        messages.extend(state["messages"])

        return {"messages": [llm_with_tools.invoke(messages)]}

    graph_builder = StateGraph(AgentState)
    graph_builder.add_node("agent", chatbot)

    tool_node = ToolNode(tools=tools)
    graph_builder.add_node("tools", tool_node)

    graph_builder.add_conditional_edges(
        "agent",
        route_tools,
        {"tools": "tools", END: END},
    )
    graph_builder.add_edge("tools", "agent")
    graph_builder.set_entry_point("agent")
    return graph_builder.compile()

# ========== Debug agent ==============
def summary_agent_node(state: AgentState) -> Command:
     with st.spinner("正在產生 snippet ..."):
        json_path=state.get("rag_data_json_path")
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)  # 讀取 JSON 檔案並轉成 Python 物件
        messages = [{"role": "system", "content": summary_system_prompt}]

        for msg in state["messages"]:
            messages.append({"role": "user", "content": f"role: {msg.type} content:{msg.content}\n\ndata{data} "})
        response = llm.invoke(messages)
        print(response)
        return Command(
            update={
                "messages": [
                    response
                ],
            },
            goto=END,
        )
# ========== PDF Parser Node ==========


def parser_node(state: AgentState) -> Command:
    if state.get("pdf_file_path"):
        pdf_file = state.get("pdf_file_path")
        pdf_name = state.get("pdf_name")
        # 直接解析
        with st.spinner(f"正在解析{state.get('pdf_name')} ..."):
            json_file_path = parse_pdf_to_json(pdf_file, pdf_name)

        st.session_state.user_input_state["rag_data_json_path"] = json_file_path
        st.session_state.user_input_state["parse"] = True

        return Command(
            update={
                "messages": [
                    AIMessage(content=f"{pdf_name} 解析完成，檔案已儲存為 {pdf_name}.json", name="pdf_parser")
                ],
                "rag_data_json_path": json_file_path,
            },
            goto="summary_agent_node",
        )
    else:
        return Command(
            update={
                "messages": [
                    AIMessage(content="錯誤：使用者沒上傳pdf 文件或是上傳檔案遺失", name="pdf_parser")
                ]
            },
            goto="summary_agent_node",
        )
    
# ========== RAG Node ==========
def vector_search_tool(query):
    """vector search tool , you can summarize the query to make the result more accurate"""
   
    res=vector_search(query)
    return res

rag_agent = create_agent(llm, [vector_search_tool],rag_system_prompt)

def rag_node(state: AgentState) -> Command[Literal["supervisor"]]:
    if state.get("parse") is True and state.get("embed") is not True:
        #有生成json 沒生成embedding

        with st.spinner(f"正在將{state.get('pdf_name')} JSON 轉成向量..."):
            json_file = st.session_state.user_input_state["rag_data_json_path"]
            print(json_file)
            load_vector(json_file)
        st.session_state.user_input_state["embed"]=True

        with st.spinner("正在進行文義檢索生成..."):
            last_message = state["messages"][-1]
            rag_input_state = {"messages": [last_message]}
            print(f"Invoking RAG agent with: {rag_input_state}")
            result = rag_agent.invoke(rag_input_state)
        return Command(
            update={
                "messages": [
                    AIMessage(content=result["messages"][-1].content, name="rag agent")
                ],
                "embed":True
            },
            goto=END,
        )
    elif state.get("parse") is not True and state.get("embed") is not True:
        #沒生成json 沒生成embedding
        with st.spinner(f"正在將{state.get('pdf_name')} 轉成JSON..."):
            pdf_file = state.get("pdf_file_path")
            pdf_name = state.get("pdf_name")
            json_file_path = parse_pdf_to_json(pdf_file, pdf_name)

        st.session_state.user_input_state["rag_data_json_path"] = json_file_path
        st.session_state.user_input_state["parse"] = True

        with st.spinner(f"正在將{state.get('pdf_name')} JSON 轉成向量..."):
            load_vector(json_file_path)

        st.session_state.user_input_state["embed"]=True

        with st.spinner("正在進行文義檢索生成..."):
            last_message = state["messages"][-1]
            rag_input_state = {"messages": [last_message]}
            print(f"Invoking RAG agent with: {rag_input_state}")
            result = rag_agent.invoke(rag_input_state)
        return Command(
            update={
                "messages": [
                    AIMessage(content=result["messages"][-1].content, name="rag agent")
                ],
                "rag_data_json_path":json_file_path,
                "parse":True,
                "embed":True
            },
            goto=END,
        )

    else:
        #已經生成過embedding
        with st.spinner(f"正在對{state.get('pdf_name')}進行文義檢索生成..."):
            last_message = state["messages"][-1]
            rag_input_state = {"messages": [last_message]}
            print(f"Invoking RAG agent with: {rag_input_state}")
            result = rag_agent.invoke(rag_input_state)
        return Command(
            update={
                "messages": [
                    AIMessage(content=result["messages"][-1].content, name="rag agent")
                ]
            },
            goto=END,
        )




# ========== 建立主 Graph ==========
builder = StateGraph(AgentState)  # 用 AgentState 而不是 MessagesState
builder.add_node("supervisor", supervisor_node)
builder.add_node("pdf_parser", parser_node)
builder.add_node("summary_agent_node",summary_agent_node)
builder.add_node("rag",rag_node)
builder.add_edge(START, "supervisor")

graph = builder.compile()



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
if __name__ == "__main__":
    print(graph.get_graph().draw_ascii())

    st.set_page_config(page_title="PDF Chat Demo", layout="wide")

    st.title("Langgraph demo")
    col1, col2 = st.columns([3, 1])
    # 左側聊天區
    # 如果 rag_data_json_path 不存在或為空，初始化為空字串
    if not st.session_state.user_input_state.get("rag_data_json_path"):
        st.session_state.user_input_state["rag_data_json_path"] = ""
    with col1:
        st.subheader("NLP parser / Embed / Rag ")
        uploaded_file = st.file_uploader("上傳 PDF", type=["pdf"])
        # 初始化 session_state
        if "messages" not in st.session_state:
            st.session_state.messages = []  # 存聊天紀錄
      

        if uploaded_file:
            # 使用者輸入區
            pdf_bytes = uploaded_file.read()
            pdf_stream = BytesIO(pdf_bytes)
            # 顯示歷史聊天紀錄
            for msg in st.session_state.messages:
                with st.chat_message(msg["role"]):  # role: "user" or "assistant"
                    st.markdown(msg["content"])
            # prompt = st.chat_input("輸入你的問題...")
            
            if prompt := st.chat_input("輸入你的問題...") :
                
            
                with tempfile.NamedTemporaryFile(suffix=".pdf") as tmp_file:
                    tmp_file.write(pdf_bytes)
                    tmp_file.flush()  # 確保寫入
                    file_path = tmp_file.name
                    file_name = uploaded_file.name
                    # 把使用者訊息加入紀錄
                    st.session_state.messages.append({"role": "user", "content": prompt})

                    # 呼叫 graph
                    st.session_state.user_input_state["messages"]=[HumanMessage(content=prompt)]
                    st.session_state.user_input_state["pdf_file_path"]=file_path
                    st.session_state.user_input_state["pdf_name"]=file_name

                    user_input_state=st.session_state.user_input_state

                    with st.spinner("Thinking"):
                        try:
                            result_state = graph.invoke(user_input_state)
                            reply = result_state.get("messages")[-1].content  # 取最後一則 AI 回覆
                        except Exception as e:
                            reply = f"⚠️ 執行時發生錯誤：{e}"

                    # 把模型回覆加入紀錄
                    st.session_state.messages.append({"role": "assistant", "content": reply})
                    st.rerun()

                    # 即時顯示模型回覆
        
        # 顯示歷史聊天紀錄
        # for msg in st.session_state.messages:
        #     with st.chat_message(msg["role"]):  # role: "user" or "assistant"
        #         st.markdown(msg["content"])
    with col2:

        st.subheader("Parsed data")
        if st.session_state.user_input_state["rag_data_json_path"]:
            json_data = json.load(open(st.session_state.user_input_state["rag_data_json_path"]))
            json_str = json.dumps(json_data, ensure_ascii=False, indent=2)
            st.download_button(
                    label="💾 Download as JSON",
                    data=json_str,
                    file_name="text_data_list.json",
                    mime="application/json"
                )
            st.json(json_str,expanded=False)  # Streamlit 內建 JSON viewer，美觀且可摺疊
            st.subheader("Preview with UI")

            for i,page in enumerate(json_data):
                with st.expander(f"Page {page['page']}", expanded=False):
                    st.subheader("Text Content")
                    st.text(page["text_data"])  # 或 st.markdown(page["text_data"]) 看你要格式

                    st.subheader("Detected Images")
                    if page["img_data"]:
                        # 每 3 張為一組換行
                        for i in range(0, len(page["img_data"]), 3):
                            cols = st.columns(3, gap="medium")  # 一行 3 張圖片，間距中等
                            for j, img_name in enumerate(page["img_data"][i:i+3]):
                                if "為無意義圖片" not in img_name:
                                    image_preview_url=preview_gcs_with_public_link(img_name)
                                    if image_preview_url :
                                        with cols[j]:
                                            page_img = img_name.split("/")[-1].replace(".png", "")
                                            st.image(image_preview_url, caption=f"圖片 {page_img}", use_container_width=True)
                    
                        
                        
                    else:
                        st.write("No images on this page.")

                    st.subheader("AI Summary")
                    if page["ai_summary"]:
                        for ai_summary in page["ai_summary"]:
                            if ai_summary.get("gcs_link"):
                                # 顯示 GCS 檔名，或者用 st.image() 顯示圖片
                                img_name=ai_summary.get("gcs_link")
                                if "為無意義圖片" not in img_name:
                                    page_img = img_name.split("/")[-1].replace(".png", "")
                                    st.write(f"\n***圖片{page_img}***\n- {ai_summary.get('summary')}")
                    else:
                        st.write("no ai_summary.")
        else :
            st.text(" Data hasn't parsed")
        
            
    # st.markdown(st.session_state.user_input_state)