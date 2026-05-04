from app.llm.gemini import GeminiLLM

from app.services.prompt.system_prompt import img_summary_prompt_template
from app.services.gcs.gcs_func import GCS

from app.schema import output_schema as parser_schema

import logging
import asyncio
from typing import List
class LLMWorkers(GCS):

    def __init__(self, model_name="gemini-2.5-flash"):
        
        super().__init__()
        self.llm = GeminiLLM(model=model_name)

    def _img_summary_prompt(
            self, image_bytes,page_number, idx, user_query, text_content
            ):
        """image summary prompt"""
        return img_summary_prompt_template(image_bytes,page_number, idx, user_query, text_content)
    
    def _chunk_text(
            self, text, max_chunk_length=1000
            ):
        """chunking"""
        chunks = []
        current = ""
        for line in text.split("\n"):
            if len(current) + len(line) + 1 > max_chunk_length:
                chunks.append(current)
                current = line
            else:
                current += "\n" + line if current else line
        if current:
            chunks.append(current)
        return chunks
    

    async def _get_encoding_img(
            self,file:parser_schema.PageData
            ):
        
        img_base64_list_task = []
        img_data_list = file.img_data
        for gcs_path in img_data_list:  
            try:
                task=asyncio.to_thread(self.download_as_base64,gcs_path)
                img_base64_list_task.append(task)
            except Exception as e:
                logging.warning(f"下載 {gcs_path} 失敗: {e}")
        return await asyncio.gather(*img_base64_list_task)


        
    async def _llm_img_summarize(
        self, user_query, file: parser_schema.PageData, encoded_imgs_list
    ) -> List[parser_schema.AISummary]:
        """return List[AISummary]"""

        if not encoded_imgs_list:
            return [
                parser_schema.AISummary(
                    image_index=None,
                    summary="",
                    gcs_link=""
                )
            ]
        
        text_chunks = self._chunk_text(file.text_data)
        text_content = "\n".join(text_chunks) if text_chunks else "無可用文字"
        page_number = file.page
        gcs_links = file.img_data

        def sync_summary_task(
                idx, image_bytes, page_number, user_query, text_content, gcs_links
                ) -> parser_schema.AISummary :
            """return AISummary"""
            prompt = self._img_summary_prompt(image_bytes, page_number, idx, user_query, text_content)
            response_text = self.llm.invoke(prompt)
            return parser_schema.AISummary(
                image_index=idx + 1,
                summary=response_text.strip(),
                gcs_link=gcs_links[idx] if idx < len(gcs_links) else None
            )

        tasks = [
            asyncio.to_thread(
                sync_summary_task,
                idx, img, page_number, user_query, text_content, gcs_links
            )
            for idx, img in enumerate(encoded_imgs_list)
        ]

        return list(await asyncio.gather(*tasks))
    
    async def _add_summary_and_remove_meaningless_img(
            self,
            file: parser_schema.PageData ,
            ai_summary: List[parser_schema.AISummary]
            ):
        file.ai_summary = ai_summary

        for ai_sum in ai_summary:
            summary=ai_sum.summary
            if "meaning_less_icon" in summary:
                # If defined as meaning_less_icon ,delete image from gcs
                self.delete_meaningless_image_from_gcs_path(ai_sum.gcs_link)
                for i in range(len(file.img_data)):
                    if file.img_data[i] == ai_sum.gcs_link:
                        file.img_data[i] = f"已偵測到{ai_sum.gcs_link}為無意義圖片，已刪除"
        return "200 ok"       

    async def llm_summary_worker(
            self,
            query,
            parse_data: List[parser_schema.PDFParseResult]
            ):

        base64_image_list=None
        ai_summary=None

        try:
            base64_image_list = await asyncio.gather(*[
                self._get_encoding_img(file) for file in parse_data
            ])
        except Exception as e:
            logging.error(f"Encoding Image error : {e}")

        if base64_image_list is not None:
            try:
                ai_summary = await asyncio.gather(*[
                    self._llm_img_summarize(query, file, encoded_imgs)
                    for file, encoded_imgs in zip(parse_data, base64_image_list)
                ])
            except Exception as e:
                logging.error(f"AI Summary error : {e}")
        else:
            logging.error("llm_summary_worker Error : Missing base64_image_list")

        if ai_summary is not None:
            try:
                await asyncio.gather(*[
                    self._add_summary_and_remove_meaningless_img(file,summary)
                    for file, summary in zip(parse_data, ai_summary)
                ])
                return parse_data
            
            except Exception as e :
                logging.error(f"Remove Icon error : {e}")
        else:
            logging.error("llm_summary_worker Error : Missing ai_summary")
        return parse_data
        



    
