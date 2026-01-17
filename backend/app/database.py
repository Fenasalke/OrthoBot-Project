import os
from pathlib import Path
from typing import Optional
import faiss
from langchain_community.vectorstores import FAISS


class VectorDatabase:
    """FAISS vektör veritabanı yönetimi"""
    
    def __init__(self, index_dir: str = "backend/faiss_index", embeddings=None):
        self.index_dir = Path(index_dir)
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.embeddings = embeddings  # Embeddings dışardan alınacak
        self.vectorstore: Optional[FAISS] = None
    
    def save_index(self, vectorstore: FAISS):
        """Vektör veritabanını kaydet"""
        self.index_dir.mkdir(parents=True, exist_ok=True)
        vectorstore.save_local(str(self.index_dir))
        self.vectorstore = vectorstore
        absolute_path = self.index_dir.absolute()
        print(f"Index kaydedildi: {absolute_path}")
    
    def load_index(self) -> Optional[FAISS]:
        """Vektör veritabanını yükle (varsa)"""
        index_path = self.index_dir / "index.faiss"
        pkl_path = self.index_dir / "index.pkl"
        
        if index_path.exists() and pkl_path.exists():
            try:
                self.vectorstore = FAISS.load_local(
                    str(self.index_dir),
                    self.embeddings,
                    allow_dangerous_deserialization=True
                )
                print(f"Index yüklendi: {self.index_dir}")
                return self.vectorstore
            except Exception as e:
                print(f"Index yüklenirken hata: {e}")
                return None
        return None
    
    def index_exists(self) -> bool:
        """Index'in mevcut olup olmadığını kontrol et"""
        index_path = self.index_dir / "index.faiss"
        pkl_path = self.index_dir / "index.pkl"
        return index_path.exists() and pkl_path.exists()

