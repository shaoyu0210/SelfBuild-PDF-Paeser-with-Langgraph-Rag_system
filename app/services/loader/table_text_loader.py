import pdfplumber
from pdfplumber.utils import extract_text, get_bbox_overlap, obj_to_bbox
import pandas as pd


class TablePDFLoader():

    def extract_text_and_tables(self,pdf_path, page_number=None):
        """
        Overview
        ---------
        解析 PDF 中的文字與表格（支援指定單頁或整本），並將每個偵測到的表格轉成 Markdown 字串插回頁面文字流，
        避免表格內容與正文重複或混淆，最終回傳每頁合併後的純文字（表格以 Markdown 形式出現）。

        Arg
        -----
        pdf_path : str
            PDF 檔案路徑。
        page_number : int or None, optional
            要處理的頁碼（0-based）。預設 None 表示處理整本 PDF。

        Return
        -------
        str
            將每頁的文字（表格以 Markdown 形式插入）用換行符號串接成一個長字串並回傳。

        Work Flow
        -------------------
        1. 開啟 PDF
        - 使用 `pdfplumber.open(pdf_path)` 開啟 PDF，取得 `pdf.pages` 列表。

        3. 頁面初始資料
        - `filtered_page = page`：持有會被逐步過濾（移除表格文字）的頁面物件。
        - `chars = filtered_page.chars`：目前頁面的文字物件列表（每個物件含文字與座標等）。

        4. 偵測表格 (`page.find_tables()`)
        - pdfplumber 根據文字座標與線段等資訊推斷表格區域，回傳 table 物件（包含 `table.bbox`）。

        5. 對每個 table 的處理
        - `cropped = page.crop(table.bbox)`：裁切出表格區域，方便檢查該區域是否真的有文字。
        - 若 `cropped.chars` 為空，代表該 bbox 內沒有文字（可能是圖片表格或誤偵測），則跳過。
        - `first_table_char = cropped.chars[0]`：取表格內第一個字元物件，作為「插回文字流時的定位 / 標記用 anchor」。

        6. 過濾頁面文字中的表格文字
        - 使用 `filtered_page.filter(...)` 與 `get_bbox_overlap(obj_to_bbox(obj), table.bbox)` 判斷物件是否落在表格內，
            若落在表格區塊則移除。目的：避免同一表格文字在正文與表格兩處重複出現。

        7. 解析表格內容並轉成 Markdown
        - `df = pd.DataFrame(table.extract())`：把偵測到的表格抽成二維列表再轉 DataFrame。
        - 若 DataFrame 為空則跳過。
        - 以第一列作為欄位名稱（`df.columns = df.iloc[0]`），剩下的資料轉成 Markdown（`to_markdown`）。

        8. 將表格 Markdown 插回文字物件列表
        - 以 `first_table_char`（轉成 `dict`）為基底，新增或覆寫 `text` 欄位為整段 Markdown，
            再 `chars.append(merged)` 把它放回文字物件列表中。這樣 `extract_text(chars, layout=True)` 恢復頁面文字時，
            會在原本表格位置輸出 Markdown，而不是原始散落的表格字元。

        9. 產出頁面文字並收集
        - `page_text = extract_text(chars, layout=True)`：根據處理後的字元（與插入的 Markdown）還原頁面文字版面。
        - 將每頁文字加入 `all_text`，最後關閉 PDF 並回傳 `"\n".join(all_text)`。

        """

        pdf = pdfplumber.open(pdf_path)
        page_number=page_number-1
        all_text = []

        pages = [pdf.pages[page_number]] 

        for page in pages:
            filtered_page = page
            chars = filtered_page.chars

            for table in page.find_tables():
                # 若這頁有table, 用crop 裁切
                cropped = page.crop(table.bbox)

                if not cropped.chars:  # 避免空區域錯誤，沒有直接continue
                    continue

                first_table_char = cropped.chars[0]

                # 過濾表格內的文字 留下圖表
                filtered_page = filtered_page.filter(
                    lambda obj: get_bbox_overlap(obj_to_bbox(obj), table.bbox) is None
                )
                chars = filtered_page.chars

                df = pd.DataFrame(table.extract())
                if df.empty:
                    continue

                df.columns = df.iloc[0]
                markdown = df.drop(0).to_markdown(index=False)

                merged = dict(first_table_char)
                merged["text"] = markdown
                chars.append(merged)

            page_text = extract_text(chars, layout=True)
            all_text.append(page_text)

        pdf.close()
        return "\n".join(all_text)



