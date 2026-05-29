import glob
import os
import ssl
from typing import List

from app.common.config import OPENAI_API_KEY
from dashscope import TextEmbedding
from langchain_classic.retrievers import ContextualCompressionRetriever
from langchain_community.document_compressors import DashScopeRerank
from langchain_community.document_loaders import TextLoader
from langchain_community.vectorstores import Chroma
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

ssl._create_default_https_context = ssl._create_unverified_context

"""知识库检索的「旋钮」：向量库放哪、用哪个向量模型、文档切多大块、先捞多少条再精筛留几条、以及一次向量化多少条文本。"""
PERSIST_DIR = "./chroma_db"
EMBEDDING_MODEL = "text-embedding-v3"
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 100
RETRIEVE_K = 20
FINAL_TOP_N = 3
EMBED_BATCH = 25

# 全局复用，避免每文件 new 一个切分器
_splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)


class DashScopeEmbeddings(Embeddings):
    """把文本交给 DashScope 做向量，供 Chroma 建库/检索。"""

    def __init__(self, api_key: str, model: str = EMBEDDING_MODEL):
        self.api_key = api_key
        self.model = model

    def _run(self, texts: List[str]) -> List[List[float]]:
        """把很多句话分成小堆，一批一批发给网上那个「把话变成一串数字」的服务，失败就报错，成功就把每句话对应的数字串按顺序摞起来交回去"""
        out: List[List[float]] = []
        for i in range(0, len(texts), EMBED_BATCH):
            batch = texts[i : i + EMBED_BATCH]
            r = TextEmbedding.call(model=self.model, input=batch, api_key=self.api_key)
            if r.status_code != 200:
                raise RuntimeError(f"Embedding 失败: {r.message}")
            out.extend(e["embedding"] for e in r.output["embeddings"])
        return out

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """建知识库时用的：把好多段说明文字一次性变成对应的「数字指纹」，好存进向量库里以后能搜"""
        return self._run(texts)

    def embed_query(self, text: str) -> List[float]:
        """用户提问时用的：把这一句话也变成一串数字，好去库里跟那些段落比「谁更像」。"""
        return self._run([text])[0]


def build_retriever():
    """要么直接打开本地已经建好的「知识库文件夹」，要么先把 data 里的 Markdown 切成小块、做成向量存进去，最后给你一个「先粗搜 20 条再挑出最相关的 3 条」的搜索器；没资料可建就返回空。"""
    emb = DashScopeEmbeddings(api_key=OPENAI_API_KEY, model=EMBEDDING_MODEL)

    if os.path.exists(PERSIST_DIR):
        vs = Chroma(persist_directory=PERSIST_DIR, embedding_function=emb)
        print(f"知识库加载完成，已存在 {PERSIST_DIR}")
    else:
        paths = glob.glob("data/*.md")
        if not paths:
            print("警告：data 目录下没有 .md 文件，无法构建知识库。检索器返回 None。")
            return None
        docs = []
        for p in paths:
            print(f"正在加载: {p}")
            docs.extend(_splitter.split_documents(TextLoader(p, encoding="utf-8").load()))
        if not docs:
            print("警告：所有 .md 文件内容为空，无法构建知识库。检索器返回 None。")
            return None
        vs = Chroma.from_documents(
            documents=docs,
            collection_name="rag_markdown",
            embedding=emb,
            persist_directory=PERSIST_DIR,
        )
        vs.persist()
        print(f"知识库构建完成并保存到 {PERSIST_DIR}")

    return ContextualCompressionRetriever(
        base_retriever=vs.as_retriever(search_kwargs={"k": RETRIEVE_K}),
        base_compressor=DashScopeRerank(top_n=FINAL_TOP_N, dashscope_api_key=OPENAI_API_KEY),
    )
