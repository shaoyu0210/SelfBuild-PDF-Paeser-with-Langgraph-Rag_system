import os
from google.cloud import storage
import getpass
import datetime
from PIL import Image
from io import BytesIO
import logging
import base64
class GCS():

    def __init__(self):
        if not os.getenv("SERVICE_ACCOUNT_KEY_PATH"):
            os.environ["SERVICE_ACCOUNT_KEY_PATH"] = getpass.getpass("you need to set your SERVICE_ACCOUNT_KEY_PATH")
        else:
            SERVICE_ACCOUNT_KEY_PATH = os.getenv("SERVICE_ACCOUNT_KEY_PATH")
        
        self.client = storage.Client.from_service_account_json(
            SERVICE_ACCOUNT_KEY_PATH
        )
    def extract(
            self,
            gcs_uri):

        return gcs_uri.replace("gs://", "").split("/", 1)

    def upload(
            self,
            bucket_name:str,
            source_file_path:str,
            destination_blob_name:str):
        """upload file from local path"""
        try:
            storage_client = self.client
            bucket = storage_client.bucket(bucket_name)
            blob = bucket.blob(destination_blob_name)
            blob.upload_from_filename(source_file_path, timeout=300)
        except Exception as e:
            logging.error(f"blob upload exception: {e} ")
        return f"gs://{bucket_name}/{destination_blob_name}"
    
    def download_as_base64(
            self,
            gcs_path:str = "gs://..."):
        """
        download image with gcs url,return Image byte
        """
        
        if not gcs_path.startswith("gs://"):
            raise ValueError("Invalid GCS path")

        _, path = gcs_path.split("gs://", 1)
        bucket_name, blob_name = path.split("/", 1)
        try:
            storage_client = self.client
            bucket = storage_client.bucket(bucket_name)
            blob = bucket.blob(blob_name)
            image_bytes = blob.download_as_bytes()
            image_base64 = base64.b64encode(image_bytes).decode("utf-8")
        except Exception as e:
            logging.error(f"blob download exception: {e}")
        return image_base64
    
    def delete_meaningless_image_from_gcs_path(
            self,
            gcs_path:str = "gs://..."):
        """
        delete image with gcs url
        """
        
        if not gcs_path.startswith("gs://"):
            raise ValueError("Invalid GCS path")

        _, path = gcs_path.split("gs://", 1)
        bucket_name, blob_name = path.split("/", 1)
        try:
            storage_client = self.client
            bucket = storage_client.bucket(bucket_name)
            blob = bucket.blob(blob_name)
            blob.delete()
        except Exception as e:
            logging.error(f"blob delete exception: {e}")

        return 
    def generate_preview_link(
            self,
            gcs_path: str):
        """generate gcs preview link"""

        if not gcs_path.startswith("gs://"):
            return "gcs_path need to start with gs:// "

        client = self.client
        bucket_name, blob_path = self.extract(gcs_path)
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(blob_path)

        return blob.generate_signed_url(
            version="v4",
            expiration=datetime.timedelta(minutes=15),
            method="GET"
        )
