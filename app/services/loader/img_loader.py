import fitz  # PyMuPDF
import os
import tempfile
import asyncio
from app.services.gcs.gcs_func import GCS
import logging
class IMGLoader(GCS):

    def __init__(self):
        super().__init__()
        self.bucket_name ="pdf-parser-dataset"
        self.gcs_prefix = "pdfimage"
        
    async def extract_and_upload_images(self, pdf_path, file_name):
        """
        從 PDF 抽取所有圖片，並非同步上傳到 GCS。
        """
        uploaded_files = []
        tasks = []
        logging.log(logging.INFO, "IMGLoader : uploading images to gcs")

        with tempfile.TemporaryDirectory() as tmp_dir:
            doc = fitz.open(pdf_path)

            for page_index in range(len(doc)):
                page = doc[page_index]
                images = page.get_images(full=True)

                for img_index, img in enumerate(images):
                    xref = img[0]
                    pix = fitz.Pixmap(doc, xref)
                    tmp_filename = f"page{page_index+1}_img{img_index+1}.png"
                    tmp_filepath = os.path.join(tmp_dir, tmp_filename)

                    if pix.n < 5:
                        pix.save(tmp_filepath)
                    else:
                        pix1 = fitz.Pixmap(fitz.csRGB, pix)
                        pix1.save(tmp_filepath)
                        pix1 = None
                    pix = None

                    blob_path = os.path.join(self.gcs_prefix, file_name, tmp_filename)
                    
                    tasks.append(
                        asyncio.to_thread(self.upload, self.bucket_name, tmp_filepath, blob_path)
                    )

            doc.close()

            uploaded_files = await asyncio.gather(*tasks)
            logging.log(logging.INFO,"IMGLoader : All images have been uploaded to gcs")


        return uploaded_files