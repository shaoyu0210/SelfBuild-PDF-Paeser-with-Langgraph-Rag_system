from typing import Any, Dict, List, Optional, Iterator
from langchain_core.callbacks.manager import CallbackManagerForLLMRun
from langchain_core.language_models.llms import LLM
from langchain_core.outputs import GenerationChunk
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage
from pydantic import PrivateAttr
import os
from dotenv import load_dotenv

class GeminiLLM(LLM):
    """LangChain 封裝 Gemini 的自訂 LLM"""
    
    model: str = "gemini-2.5-pro"
    temperature: float = 0.7
    api_key: str = None
    _client: ChatGoogleGenerativeAI = PrivateAttr()

    def __init__(self, **kwargs):
        load_dotenv()
        super().__init__(**kwargs)
        self.api_key = self.api_key or os.getenv("GOOGLE_API_KEY")
        if not self.api_key:
            raise ValueError("請先設定 GOOGLE_API_KEY 環境變數或傳入 api_key。")
        
        self._client = ChatGoogleGenerativeAI(
            model=self.model,
            temperature=self.temperature,
            api_key=self.api_key
            )

    def _call(
        self,
        prompt: str,
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> str:
        if stop is not None:
            raise ValueError("不允許使用停用詞參數。")

        response = self._client.invoke([HumanMessage(content=prompt)])
        text = response.content

        if run_manager:
            run_manager.on_llm_new_token(text, chunk=None)

        return text

    def _stream(
        self,
        prompt: str,
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> Iterator[GenerationChunk]:
        text = self._call(prompt, **kwargs)
        for char in text:
            chunk = GenerationChunk(text=char)
            if run_manager:
                run_manager.on_llm_new_token(char, chunk=chunk)
            yield chunk

    @property
    def _identifying_params(self) -> Dict[str, Any]:
        return {"model_name": self.model}

    @property
    def _llm_type(self) -> str:
        return "gemini"

# if __name__ == "__main__":
#     llm = GeminiLLM()
#     class GeminiLLM(LLM):
