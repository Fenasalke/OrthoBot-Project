from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from pathlib import Path
import os

from .rag_engine import RAGEngine
from .schemas import AskRequest, AskResponse

# .env dosyasını yükle (kök dizin veya backend klasöründe olabilir)
# Bu dosya backend/app/ altında olduğu için 2 seviye yukarı çıkarak kök dizine ulaşıyoruz
current_file_dir = Path(__file__).parent  # backend/app
backend_dir = current_file_dir.parent     # backend
root_dir = backend_dir.parent             # kök dizin

# Önce backend klasöründeki .env'yi dene, sonra kök dizindekini dene
env_backend = backend_dir / ".env"
env_root = root_dir / ".env"

if env_backend.exists():
    load_dotenv(env_backend)
    print(f".env dosyası yüklendi: {env_backend.absolute()}")
elif env_root.exists():
    load_dotenv(env_root)
    print(f".env dosyası yüklendi: {env_root.absolute()}")
else:
    # Hiçbiri bulunamazsa backend/.env yolunu dene (göreceli)
    load_dotenv("backend/.env")
    print("UYARI: .env dosyası bulunamadı, sistem ortam değişkenleri kullanılacak")

# Not: Artık OpenAI API key'e ihtiyaç yok - tamamen yerel sistem kullanılıyor

# FastAPI uygulaması
app = FastAPI(
    title="OrthoBot Medical Assistant API",
    description="RAG tabanlı medikal asistan API",
    version="1.0.0"
)

# CORS ayarları
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# RAG Engine'i başlat
rag_engine = None

@app.on_event("startup")
async def startup_event():
    """Uygulama başlatıldığında RAG engine'i yükle"""
    global rag_engine
    try:
        print("RAG Engine başlatılıyor...")
        rag_engine = RAGEngine()
        print("RAG Engine hazır!")
    except FileNotFoundError as e:
        error_msg = f"❌ PDF Dosyası Bulunamadı:\n{str(e)}\n"
        print(error_msg)
        raise
    except Exception as e:
        error_type = type(e).__name__
        error_msg = (
            f"❌ RAG Engine başlatılırken hata oluştu:\n"
            f"   Hata Tipi: {error_type}\n"
            f"   Hata Mesajı: {str(e)}\n"
            f"   Detay: {repr(e)}"
        )
        print(error_msg)
        import traceback
        print("\n📋 Hata Detayı (Traceback):")
        traceback.print_exc()
        raise


@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "OrthoBot Medical Assistant API",
        "status": "running",
        "version": "1.0.0"
    }


@app.get("/health")
async def health_check():
    """Sağlık kontrolü endpoint'i"""
    return {
        "status": "healthy",
        "rag_engine_ready": rag_engine is not None
    }


@app.post("/ask", response_model=AskResponse)
async def ask_question(request: AskRequest):
    """Answer user question"""
    if rag_engine is None:
        raise HTTPException(
            status_code=503,
            detail="RAG Engine is not ready yet"
        )
    
    try:
        result = rag_engine.ask(request.question)
        return AskResponse(
            answer=result["answer"],
            sources=result["sources"]
        )
    except Exception as e:
        # Detailed error logging to terminal
        error_type = type(e).__name__
        error_msg = str(e)
        import traceback
        error_traceback = traceback.format_exc()
        
        print(f"\n❌ ERROR in /ask endpoint:")
        print(f"   Question: {request.question[:100]}...")  # First 100 chars
        print(f"   Error Type: {error_type}")
        print(f"   Error Message: {error_msg}")
        print(f"\n📋 Full Traceback:")
        print(error_traceback)
        print("-" * 80)
        
        raise HTTPException(
            status_code=500,
            detail=f"Error processing question: {str(e)}"
        )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

