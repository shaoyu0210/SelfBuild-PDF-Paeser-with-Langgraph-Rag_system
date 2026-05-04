import pandas as pd
from langchain_core.messages import HumanMessage, SystemMessage
from dotenv import load_dotenv
from langchain_pinecone import PineconeVectorStore
from langchain_core.documents import Document
import json
from app.services.rag_system.component import Model
from langchain.agents import tool
import time

# init models/vector store from component.py
model=Model()
embeddings= model.embeddings()
vector_store = model.pincone_vector_store()

load_dotenv()

# you need to create your index in pinecone first
index_name="invidia-annual-report-pdf-embedding"

def load_vector(data_path: str, batch_size: int = 5):
    """
    Arg: 
        data_path : the json file which is going to embed 
    return:
        'finish'
    """
    index = vector_store.Index(index_name)
    try:
        index.delete(deleteAll='true')
    except Exception as e:
        print("Delete error:", e)

    db = PineconeVectorStore(index=index, embedding=embeddings)
    json_data = json.load(open(data_path))
    df = pd.DataFrame(json_data)
    doc_list = []

    for _, row in df.iterrows():
        summary_text = "\n\n".join([s.get('summary', '') for s in row.get("ai_summary", [])])
        record = f""" 
                  Page :{row.get("page")}
                  
                  text_data :{row.get("text_data")}

                  summary : {summary_text}"""
        doc_to_append = Document(
            page_content=record,
            metadata={
                "page": row.get("page"),
                "gcs_link": row.get("img_data", ''),
            }
        )
        doc_list.append(doc_to_append)

    # 分批加入 documents
    for i in range(0, len(doc_list), batch_size):
        batch_docs = doc_list[i:i + batch_size]
        try:
            db.add_documents(documents=batch_docs)
        except Exception as e:
            print(f"Error adding batch {i} to {i + batch_size}: {e}")
            time.sleep(60)  # 遇到 rate limit 可暫停 60 秒再試

    return "finish"


def vector_search(query:str):
    """
    Arg : query
    return: List[ Dict{ similar_value, page, gcs_link:List[], text_data }]
    """
    index = vector_store.Index(index_name)
    r=[]
    db = PineconeVectorStore(index=index, embedding=embeddings)
    results = db.similarity_search_with_score(
        query, k=5
    )
    for i, (res, score) in enumerate(results, 1):
        res_str={
            "similar_value":f"{score}",
            "page":f"{res.metadata.get('page')}",
            "gcs_link":f"{res.metadata.get('gcs_link')}",
            "text_data":f"{res.page_content}"
        }

        r.append(res_str)

    return r

def run_chain(query:str,temperature: float = 0.2):
  r=vector_search(query)
  prompt=f"""你是一個專業的問答助手。你的任務是根據用戶提供的資料，準確回答問題。請遵循以下規則：

        1. **只根據資料回答**：你只能使用用戶提供的資料作為依據回答問題，不能憑空生成答案，也不能使用外部知識。
        2. **明確指出資料不足**：如果資料中沒有足夠資訊回答問題，請回覆：
        「根據目前提供的資料，無法回答此問題。」
        3. **簡明扼要**：回答應該直接、清楚，避免冗長描述。
        4. **不加入推測或假設**：不要進行任何推論或個人判斷，只能引用資料中已有的資訊。
        5. **保持專業**：語氣保持正式和專業，不使用幽默或非正式語言。
        6. 明確給出引用之資訊是來自retrieved data 中的第幾頁(Page:)(example :在第二頁中顯示，.....)
        7. 回覆請不要顯示gcs_link

        當用戶提問時，先檢查資料是否能提供答案，再回覆對應內容，否則按第2點回答。
        retrieved data : {r}
        """
  messages = [
    SystemMessage(prompt),
    HumanMessage(query),
  ]
  llm = model.llm(temperature)
  llm_res=llm.invoke(messages)
  gcs_link_with_score=[]
  for res in r:
      
      gcs_link_with_score_to_append={
          "score":f"{res.get('similar_value')}",
          "gcs_link":f"{res.get('gcs_link')}",
      }
      gcs_link_with_score.append(gcs_link_with_score_to_append)
    
  
  result_dict={
      "result":llm_res.content,
      "gcs_link_with_score":gcs_link_with_score
  }
  return result_dict




"""================Workshop content : agent & tool==============="""


@tool("document_qa_tool", return_direct=True)
def document_qa_tool(query: str, temperature: float = 0.2) -> dict:
    """
    根據提供的 retrieved data 回答問題，並附上 GCS 連結及分數。
    """
    r = vector_search(query)

    # 建立 Prompt
    prompt = f"""你是一個專業的問答助手。你的任務是根據用戶提供的資料，準確回答問題。請遵循以下規則：

    1. **只根據資料回答**：你只能使用用戶提供的資料作為依據回答問題，不能憑空生成答案，也不能使用外部知識。
    2. **明確指出資料不足**：如果資料中沒有足夠資訊回答問題，請回覆：
    「根據目前提供的資料，無法回答此問題。」
    3. **簡明扼要**：回答應該直接、清楚，避免冗長描述。
    4. **不加入推測或假設**：不要進行任何推論或個人判斷，只能引用資料中已有的資訊。
    5. **保持專業**：語氣保持正式和專業，不使用幽默或非正式語言。
    6. 明確給出引用之資訊是來自retrieved data 中的第幾頁 (Page: ) (example: 在第二頁中顯示，.....)
    7. 若有 gcs_link，請附在下面

    當用戶提問時，先檢查資料是否能提供答案，再回覆對應內容，否則按第2點回答。

    retrieved data: {r}
    """

    # LLM 呼叫
    messages = [
        SystemMessage(content=prompt),
        HumanMessage(content=query),
    ]
    llm = model.llm(temperature)
    llm_res = llm.invoke(messages)

    # 整理 gcs_link 與 score
    gcs_link_with_score = [
        {
            "score": res.get("similar_value"),
            "gcs_link": res.get("gcs_link", [])
        }
        for res in r
    ]

    result_dict = {
        "result": llm_res.content,
        "gcs_link_with_score": gcs_link_with_score
    }

    return result_dict

def run_tool(query):
    print(document_qa_tool.invoke(query))

