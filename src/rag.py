"""상품 문서 RAG 준비: 로드 -> 분할 -> ChromaDB 저장 -> retriever.

설계 포인트
- 문서가 이미 '## 섹션' 단위로 정리돼 있어서 섹션 하나 = 조각(chunk) 하나로 자른다.
- 세 문서 모두 '중도상환수수료' 같은 같은 이름의 섹션이 있으므로,
  조각 맨 앞에 상품명을 붙여 검색 시 상품을 구분할 수 있게 한다.
- metadata["source"]에 파일명을 넣어 두고, 답변의 [출처: 파일명]에 그대로 쓴다.
"""
import logging
import os
import re
from pathlib import Path

# ChromaDB 사용 통계 전송 끄기 (켜져 있으면 'Failed to send telemetry event' 경고가 출력됨)
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
logging.getLogger("chromadb.telemetry.product.posthog").setLevel(logging.CRITICAL)

from langchain_chroma import Chroma  # noqa: E402
from langchain_core.documents import Document  # noqa: E402
from langchain_openai import OpenAIEmbeddings  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent.parent      # 프로젝트 루트
DOCS_DIR = BASE_DIR / "data" / "docs"
PERSIST_DIR = BASE_DIR / "chroma_db"
COLLECTION_NAME = "loan_products"
EMBEDDING_MODEL = "text-embedding-3-small"


# ① + ② 로드 & 분할 -----------------------------------------------------------
def split_markdown(text: str, source: str) -> list[Document]:
    """마크다운 문서 하나를 '## 섹션' 단위 Document 리스트로 나눈다."""
    title = text.strip().splitlines()[0].lstrip("# ").strip()
    product = title.replace(" 상품설명서", "")         # 예: "(가상) 스마트 직장인 신용대출"

    docs = []
    # '## '로 시작하는 줄을 기준으로 자른다. [0]은 제목·안내문이라 버린다.
    for section in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        heading, _, body = section.partition("\n")
        docs.append(Document(
            page_content=f"[{product}] {heading.strip()}\n{body.strip()}",
            metadata={"source": source, "product": product, "section": heading.strip()},
        ))
    return docs


def load_documents(docs_dir: Path = DOCS_DIR) -> list[Document]:
    """data/docs/*.md 를 모두 읽어 섹션 단위 조각으로 반환한다."""
    docs = []
    for path in sorted(docs_dir.glob("*.md")):
        docs.extend(split_markdown(path.read_text(encoding="utf-8"), path.name))
    return docs


# ③ ChromaDB 저장 / 불러오기 ---------------------------------------------------
_vectorstore = None   # 한 번 만든 뒤에는 재사용 (노드가 호출될 때마다 다시 만들지 않도록)


def get_vectorstore(rebuild: bool = False) -> Chroma:
    """chroma_db/ 에 저장된 벡터DB를 불러온다. 비어 있거나 rebuild=True면 새로 만든다."""
    global _vectorstore
    if _vectorstore is not None and not rebuild:
        return _vectorstore

    embeddings = OpenAIEmbeddings(model=EMBEDDING_MODEL)
    vs = Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embeddings,
        persist_directory=str(PERSIST_DIR),
    )
    if rebuild:                       # 문서를 고쳤을 때: 기존 컬렉션을 지우고 다시 만든다
        vs.delete_collection()
        vs = Chroma(
            collection_name=COLLECTION_NAME,
            embedding_function=embeddings,
            persist_directory=str(PERSIST_DIR),
        )
    if not vs.get()["ids"]:           # 비어 있으면 문서를 임베딩해서 저장 (이때만 API 비용 발생)
        vs.add_documents(load_documents())

    _vectorstore = vs
    return vs


# ④ retriever -----------------------------------------------------------------
def get_retriever(k: int = 4):
    """질문과 가장 비슷한 조각 k개를 찾아주는 검색기. retrieve 노드에서 사용."""
    return get_vectorstore().as_retriever(search_kwargs={"k": k})


if __name__ == "__main__":
    # 실행: python -m src.rag   (API 키 필요)
    from dotenv import load_dotenv
    load_dotenv()

    chunks = load_documents()
    print(f"조각 수: {len(chunks)}")
    vs = get_vectorstore(rebuild=True)
    print("저장된 조각 수:", len(vs.get()["ids"]))

    for q in ["전세대출 중도상환수수료 있어요?", "직장인 신용대출 한도는?"]:
        print("\n질문:", q)
        for d in get_retriever().invoke(q):
            print(f"  - {d.metadata['source']} / {d.metadata['section']}")
