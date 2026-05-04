from pdf2image import convert_from_path
import asyncio
import os
from io import BytesIO
from PIL import Image

from google import genai
from google.genai.types import Part, Content
from dotenv import load_dotenv

load_dotenv()

class OcrVerticalTextPDFLoader:
    """
    使用 Gemini 3 Pro 進行 OCR 的垂直排版 PDF 載入器
    參照 test.py 的方式使用 gemini-3-pro-preview
    """

    def __init__(self):
        project_id = os.getenv("PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT")
        location = os.getenv("LOCATION", "global")
        
        if not project_id:
            raise ValueError("請設定 PROJECT_ID 或 GOOGLE_CLOUD_PROJECT 環境變數")
        
        self.client = genai.Client(
            vertexai=True,
            project=project_id,
            location=location,
        )
        self.ocr_prompt = """
你現在是一個 OCR 專家。

請將圖片中的文字進行 OCR，規則如下：

1. 自動偵測排版方向：
   - 如果為直式排版（上到下、右到左），請轉換成正常橫排中文。
   - 如果為橫式排版，維持原樣。

2. 重新組織文字的閱讀順序，保持段落架構。

3. 修正因掃描造成的模糊字、破損字。

4. 移除雜訊，例如：頁碼、裁切黑邊、裝訂陰影造成的假字。

5. 完全不要加入圖片中沒有的內容。

請輸出乾淨、可閱讀的純文字。
"""

    def _pil_image_to_bytes(self, pil_image: Image.Image) -> bytes:
        """將 PIL Image 轉換為 bytes"""
        img_bytes = BytesIO()
        pil_image.save(img_bytes, format='JPEG')
        return img_bytes.getvalue()

    async def ocr_page_with_gemini(self, pil_image: Image.Image) -> str:
        """
        使用 Gemini 3 Pro 對單頁圖片進行 OCR
        
        Args:
            pil_image: PIL Image 物件
            
        Returns:
            str: OCR 識別的文字內容
        """
        img_bytes = self._pil_image_to_bytes(pil_image)
        
        content = Content(
            role="user",
            parts=[
                Part.from_bytes(
                    mime_type="image/jpeg",
                    data=img_bytes
                )
            ]
        )
        
        # 使用 asyncio.to_thread 將同步調用轉為異步
        response = await asyncio.to_thread(
            self.client.models.generate_content,
            model="gemini-3-pro-preview",
            contents=[content, self.ocr_prompt]
        )
        
        return response.text
