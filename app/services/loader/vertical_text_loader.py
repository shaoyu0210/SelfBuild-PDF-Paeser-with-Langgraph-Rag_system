from pdfminer.pdfinterp import PDFResourceManager, PDFPageInterpreter
from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import LAParams, LTTextBox, LTTextLine
from pdfminer.pdfpage import PDFPage
import os
import statistics

import math
import json
import asyncio

from app.llm.gemini import GeminiLLM
from app.services.prompt.system_prompt import vertical_text_refactor_prompt_template

class VerticalTextPDFLoader(GeminiLLM):

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def detect_orientation(
            self,block
            ):
        
        if len(block) < 2:
            return "horizontal"

        widths = [e["x1"] - e["x0"] for e in block]
        heights = [e["y1"] - e["y0"] for e in block]
        avg_w = statistics.mean(widths)
        avg_h = statistics.mean(heights)

        width_span = max(e["x1"] for e in block) - min(e["x0"] for e in block)
        height_span = max(e["y1"] for e in block) - min(e["y0"] for e in block)

        if avg_h > avg_w * 1.8 and height_span > width_span * 1.5:
            return "vertical"
        return "horizontal"
    
    def cluster_elements(
            self,text_elements, distance_threshold=40
            ):
        """
        根據距離將文字群組成「同一版塊」
        """
        clusters = []
        for elem in text_elements:
            ex, ey = (elem["x0"] + elem["x1"]) / 2, (elem["y0"] + elem["y1"]) / 2
            matched = False
            for c in clusters:
                cx, cy = c["center"]
                if math.dist((ex, ey), (cx, cy)) < distance_threshold:
                    c["elements"].append(elem)
                    c["center"] = (
                        statistics.mean([(e["x0"] + e["x1"]) / 2 for e in c["elements"]]),
                        statistics.mean([(e["y0"] + e["y1"]) / 2 for e in c["elements"]]),
                    )
                    matched = True
                    break
            if not matched:
                clusters.append({
                    "elements": [elem],
                    "center": (ex, ey),
                })
        return clusters
    
    def reconstruct_block(
            self,block, orientation, y_threshold=6, x_indent_threshold=20
            ):
        
        elements = block.copy()
        lines = []

        if orientation == "vertical":
            # 垂直排版（右→左，上→下）
            elements.sort(key=lambda e: (-e["x0"], -e["y0"]))
            current_line = []

            for elem in elements:
                if not current_line:
                    current_line.append(elem)
                    continue
                prev_x = current_line[-1]["x0"]
                if abs(elem["x0"] - prev_x) < y_threshold:
                    current_line.append(elem)
                else:
                    lines.append(current_line)
                    current_line = [elem]
            if current_line:
                lines.append(current_line)

            # 每欄內由上到下
            text_lines = []
            for line in lines:
                line.sort(key=lambda e: -e["y0"])
                text_lines.append("".join(e["text"] for e in line))
            return "\n".join(text_lines)

        else:
            # 橫排（左→右，上→下）
            elements.sort(key=lambda e: (-e["y0"], e["x0"]))
            current_line = []

            for elem in elements:
                if not current_line:
                    current_line.append(elem)
                    continue
                prev_y = current_line[-1]["y0"]
                if abs(elem["y0"] - prev_y) < y_threshold:
                    current_line.append(elem)
                else:
                    lines.append(current_line)
                    current_line = [elem]
            if current_line:
                lines.append(current_line)

            text_lines = []
            for line in lines:
                line.sort(key=lambda e: e["x0"])
                text_lines.append(" ".join(e["text"] for e in line))
            return "\n".join(text_lines)
        
    def extract_text_with_coordinates(
            self,pdf_path,output_json="output_with_coords.json"
            ):
        
        rsrcmgr = PDFResourceManager()
        laparams = LAParams(detect_vertical=True, all_texts=True)
        device = PDFPageAggregator(rsrcmgr, laparams=laparams)
        interpreter = PDFPageInterpreter(rsrcmgr, device)

        markdown_lines = []
        json_results=[]

        with open(pdf_path, "rb") as fp:
            for page_num, page in enumerate(PDFPage.get_pages(fp), start=1):
                markdown_lines.append(f"# 📄 Page {page_num}\n")

                # ✅ blocks 用 list 比較合理
                json_result_to_append = {
                    "page": page_num,
                    "blocks": []
                }

                interpreter.process_page(page)
                layout = device.get_result()

                text_elements = []
                for element in layout:
                    if isinstance(element, (LTTextBox, LTTextLine)):
                        text = element.get_text().strip()
                        if text:
                            text_elements.append({
                                "x0": round(element.bbox[0], 2),
                                "y0": round(element.bbox[1], 2),
                                "x1": round(element.bbox[2], 2),
                                "y1": round(element.bbox[3], 2),
                                "text": text
                            })

                if not text_elements:
                    continue

                # 🧩 群組成多個排版區塊
                clusters = self.cluster_elements(text_elements, distance_threshold=50)

                for i, cluster in enumerate(clusters, start=1):
                    orientation = self.detect_orientation(cluster["elements"])
                    label = "直書" if orientation == "vertical" else "橫書"

                    markdown_lines.append(f"### 區塊 {i} ({label})\n")
                    reconstructed = self.reconstruct_block(cluster["elements"], orientation)
                    markdown_lines.append(reconstructed)
                    markdown_lines.append("\n")

                    # ✅ 正確地 append 到 blocks list
                    json_result_to_append["blocks"].append({
                        "block": i,
                        "label": label,
                        "content": reconstructed
                    })

                markdown_lines.append("\n---\n")
                json_results.append(json_result_to_append)


            with open(output_json, "w", encoding="utf-8") as f:
                json.dump(json_results, f, ensure_ascii=False, indent=2)


    async def call_gemini_for_page(
            self, page_data
            ):
        
        blocks_list = page_data.get("blocks")
        page_num = page_data.get("page")

        # 使用 system_prompt 中的 prompt 模板
        prompt = vertical_text_refactor_prompt_template(blocks_list)

        # 使用 GeminiLLM 的 _call 方法呼叫 Gemini API
        response_text = await asyncio.to_thread(
            self._call,
            prompt
        )

        return f"# 📄 Page {page_num}\n# Content\n\n{response_text}\n"

    async def refactor_blocks_to_origin_content_with_gemini(self, output_json, output_md="ai_refactor_content.md"):
        # 載入 JSON
        with open(output_json, "r", encoding="utf-8") as f:
            all_blocks_data = json.load(f)

        # 建立平行任務並執行
        tasks = [self.call_gemini_for_page(page_data) for page_data in all_blocks_data]
        markdown_lines = await asyncio.gather(*tasks)

        # 寫入 Markdown
        with open(output_md, "w", encoding="utf-8") as f:
            f.write("\n".join(markdown_lines))

        print(f"✅ 已完成：{output_md}")



# ======================
# 🚀 執行主程式
# ======================
if __name__ == "__main__":
    pdf_path = "/Users/liaoshaoyu/Desktop/pdf-rag-system/1483-eBook.pdf"
    json_path="output_with_coords.json"
    # extract_text_with_coordinates(pdf_path, "output_with_coords.md")
    loader = VerticalTextPDFLoader()
    asyncio.run(loader.refactor_blocks_to_origin_content_with_gemini(json_path))


