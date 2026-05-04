from langchain_core.prompts import ChatPromptTemplate
from langchain_core.messages import HumanMessage


def vertical_text_refactor_prompt_template(blocks_list):
    """
    生成垂直排版 PDF 區塊重構的 prompt
    
    Args:
        blocks_list: 包含區塊資訊的列表，每個區塊包含 block、label（直書/橫書）、content
    
    Returns:
        str: 格式化後的 prompt 字串
    """
    prompt = f"""
下列是一頁報章雜誌pdf的內容但是被零散分成多個區塊，其中區塊有分成直書跟橫書(label)，請依據這些區塊還原原本的這一頁的內容。
output 只能是輸出的內容，請不要輸出跟內文無關的文字。

======區塊資料======
{blocks_list}
"""
    return prompt


def img_summary_prompt_template(image_byte,page_number, idx, user_query, text_content):
        
    img_summary_prompt=f"""
                這是 PDF 第 {page_number} 頁的圖片
                使用者篩選圖片的需求：{user_query}

                請專注分析這張圖片的內容，並參考以下文字輔助判斷：
                文字內容（可選）：
                {text_content}

                ##guideline：
                - **文字內容有可能會有描述圖片的資訊 請抓出這些可能出現的描述，並做出一個簡潔的圖片摘要，並附上標籤**
                - 若沒有文字內容，請直接給出描述
                - 請依據使用者篩選圖片之需求（{user_query}），需要保留的圖片請給出描述，不需要保留的圖片請只輸出 meaning_less_icon

                ##規則：不能生成簡體中文

                範例 1 :
                文字內容：

                「附件影像顯示患者肺部 X 光片，右上葉可見小型結節陰影。」

                example output：

                患者肺部 X 光影像，右上葉有小型結節陰影 
                #醫療影像 #X光 #肺部 #結節
                
                範例 2 :

                原始內容：
                圖

                「圖表 5 顯示了 2024 年第一季各地區的營收分佈，其中亞洲市場佔比最高。」

                example output：

                2024 Q1 營收分佈圖，亞洲市場佔比最高。
                #營收 #財報 #Q1 #市場分佈
                
                        
                """
    img_base64=f"""{image_byte}"""
    content=[
        {"type": "text", "text": img_summary_prompt},
        {
            "type": "image_url",
            "image_url": {"url": f"data:image/jpeg;base64,{img_base64}"},
        },
    ]
    return [HumanMessage(content)]
