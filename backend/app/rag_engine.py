import os
import gc
import re
from pathlib import Path
from typing import List, Dict, Any, Iterator, Tuple
from langchain_community.document_loaders import PyPDFLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain.schema import Document, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from dotenv import load_dotenv

from .database import VectorDatabase
from .schemas import SourceChunk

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
    # Hiçbiri bulunamazsa default davranış (mevcut dizinde arama)
    load_dotenv()
    print("UYARI: .env dosyası bulunamadı, sistem ortam değişkenleri kullanılacak")


class RAGEngine:
    """RAG (Retrieval-Augmented Generation) Motoru"""
    
    def __init__(self):
        # PDF yolunu dinamik olarak ara
        self.pdf_path = self._find_pdf_path()
        
        self.chunk_size = 1000
        self.chunk_overlap = 200
        
        # Device seçimi: CUDA varsa kullan, yoksa CPU
        try:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            device = "cpu"
        
        print(f"🔧 Embeddings device: {device}")
        
        # HuggingFace embeddings kullan (sentence-transformers/all-MiniLM-L6-v2)
        self.embeddings = HuggingFaceEmbeddings(
            model_name="sentence-transformers/all-MiniLM-L6-v2",
            model_kwargs={"device": device}
        )
        
        self.vector_db = VectorDatabase(embeddings=self.embeddings)
        self.vectorstore: FAISS = None
        self.retriever = None
        
        # Initialize LLM (try Groq first, fallback to OpenAI)
        self.llm = self._initialize_llm()
        
        self._initialize()
    
    def _initialize_llm(self):
        """Initialize LLM - try Groq first, fallback to OpenAI"""
        # Try Groq first (faster and cheaper)
        groq_api_key = os.getenv("GROQ_API_KEY")
        openai_api_key = os.getenv("OPENAI_API_KEY")
        
        if groq_api_key:
            try:
                from langchain_groq import ChatGroq
                llm = ChatGroq(
                    model_name="llama-3.1-70b-versatile",
                    groq_api_key=groq_api_key,
                    temperature=0.3
                )
                print("✅ Groq LLM initialized")
                return llm
            except ImportError:
                print("⚠️  langchain-groq not installed, trying OpenAI...")
            except Exception as e:
                print(f"⚠️  Groq initialization failed: {e}, trying OpenAI...")
        
        # Fallback to OpenAI
        if openai_api_key and openai_api_key != "YOUR_KEY_HERE":
            try:
                llm = ChatOpenAI(
                    model="gpt-4o-mini",
                    temperature=0.3,
                    openai_api_key=openai_api_key
                )
                print("✅ OpenAI LLM initialized")
                return llm
            except Exception as e:
                print(f"⚠️  OpenAI initialization failed: {e}")
        
        # No LLM available
        print("⚠️  No LLM API key found (GROQ_API_KEY or OPENAI_API_KEY). Using template-based responses.")
        return None
    
    def _find_pdf_path(self) -> str:
        """PDF dosyasını dinamik olarak ara"""
        # os.path.abspath(__file__) kullanarak projenin kök dizinini bul
        current_file = os.path.abspath(__file__)  # backend/app/rag_engine.py
        current_dir = os.path.dirname(current_file)  # backend/app
        backend_dir = os.path.dirname(current_dir)  # backend
        root_dir = os.path.dirname(backend_dir)  # kök dizin (OrthoBot-Project)
        
        pdf_filename = "campbell_orthopaedics.pdf"
        searched_paths = []
        
        # 1. Önce kök dizindeki data/ klasörüne bak
        root_data_path = os.path.join(root_dir, "data", pdf_filename)
        searched_paths.append(root_data_path)
        if os.path.exists(root_data_path):
            absolute_path = os.path.abspath(root_data_path)
            print(f'✅ PDF bulundu: {absolute_path}')
            return root_data_path
        
        # 2. Bulunamazsa backend/data/ klasörüne bak
        backend_data_path = os.path.join(backend_dir, "data", pdf_filename)
        searched_paths.append(backend_data_path)
        if os.path.exists(backend_data_path):
            absolute_path = os.path.abspath(backend_data_path)
            print(f'✅ PDF bulundu: {absolute_path}')
            return backend_data_path
        
        # 3. Hiçbir yerde bulunamazsa uyarı ver ve None döndür
        searched_absolute_paths = [os.path.abspath(p) for p in searched_paths]
        warning_message = (
            f"⚠️  PDF dosyası bulunamadı: {pdf_filename}\n"
            f"Aranan konumlar:\n"
        )
        for i, path in enumerate(searched_absolute_paths, 1):
            warning_message += f"  {i}. {path}\n"
        warning_message += f"Mevcut FAISS indeksi kullanılacak (varsa)."
        print(warning_message)
        
        return None
    
    def _initialize(self):
        """RAG motorunu başlat - RAM optimizasyonu ile"""
        # ÖNEMLİ: Vektör veritabanı varsa PDF'i hiç okuma (RAM tasarrufu)
        if self.vector_db.index_exists():
            print("Mevcut vektör veritabanı bulundu, yükleniyor...")
            self.vectorstore = self.vector_db.load_index()
            if self.vectorstore is not None:
                print("✅ Mevcut vektör veritabanı yüklendi (PDF okunmadı - RAM tasarrufu)")
            else:
                print("Index yüklenemedi, yeni oluşturuluyor...")
                self._create_vectorstore()
        else:
            print("Vektör veritabanı bulunamadı, yeni oluşturuluyor...")
            self._create_vectorstore()
        
        # Retriever'ı oluştur
        if self.vectorstore is not None:
            self.retriever = self.vectorstore.as_retriever(search_kwargs={'k': 3})
    
    def _load_pdf_lazy(self) -> Iterator[List[Document]]:
        """PDF dosyasını sayfa sayfa lazy loading ile yükle (RAM optimizasyonu) - Sadece ilk 500 sayfa"""
        if self.pdf_path is None:
            raise RuntimeError("PDF path is None. Cannot load PDF.")
        
        pdf_path = Path(self.pdf_path)
        absolute_path = pdf_path.absolute()
        MAX_PAGES = 500  # Sadece ilk 500 sayfa
        
        if not pdf_path.exists():
            raise FileNotFoundError(
                f"PDF dosyası bulunamadı!\n"
                f"Beklenen tam dosya yolu (absolute path): {absolute_path}\n"
                f"Lütfen PDF dosyasını bu konuma yerleştirin."
            )
        
        print(f"📄 PDF sayfa sayfa yükleniyor (RAM optimizasyonu, ilk {MAX_PAGES} sayfa): {absolute_path}")
        loader = PyPDFLoader(str(pdf_path))
        
        # Lazy loading: Sayfa sayfa oku (tüm PDF'i belleğe yükleme)
        try:
            # PyPDFLoader lazy_load() metodunu kullan
            page_documents = loader.lazy_load()
            page_count = 0
            
            # Her sayfayı batch'ler halinde işle (her batch = 1 sayfa)
            for doc in page_documents:
                page_count += 1
                
                # 500 sayfa limiti kontrolü
                if page_count > MAX_PAGES:
                    print(f"⚠️  {MAX_PAGES} sayfa limitine ulaşıldı, işleme durduruldu")
                    break
                
                # Her sayfayı yield et (bellekten hemen temizlenmesi için)
                yield [doc]
                
                # Her 10 sayfada bir progress göster
                if page_count % 10 == 0:
                    print(f"  İşlenen sayfa: {page_count}/{MAX_PAGES}")
            
            print(f"✅ Toplam {page_count} sayfa yüklendi (limit: {MAX_PAGES})")
        except AttributeError:
            # lazy_load() yoksa, load() kullan ama sadece ilk 500 sayfayı al
            print("⚠️  lazy_load() mevcut değil, load()[0:500] kullanılıyor...")
            all_documents = loader.load()[0:MAX_PAGES]  # Sadece ilk 500 sayfayı al
            total_pages = len(all_documents)
            print(f"📄 Toplam {total_pages} sayfa tespit edildi, sayfa sayfa işleniyor (limit: {MAX_PAGES})...")
            
            # Sayfa sayfa yield et
            for i, doc in enumerate(all_documents):
                yield [doc]  # Her sayfayı ayrı batch olarak yield et
                if (i + 1) % 10 == 0:
                    print(f"  İşlenen sayfa: {i + 1}/{total_pages}")
            
            print(f"✅ {total_pages} sayfa işlendi")
    
    def _split_documents(self, documents: List[Document]) -> List[Document]:
        """Belgeleri parçalara ayır (RAM optimizasyonu için sayfa bazlı)"""
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            length_function=len,
        )
        chunks = text_splitter.split_documents(documents)
        return chunks
    
    def _create_vectorstore(self):
        """Vektör veritabanını RAM optimizasyonu ile oluştur ve kaydet"""
        # PDF path kontrolü: eğer PDF yoksa ve index de yoksa, hata ver
        if self.pdf_path is None:
            print("⚠️  PDF dosyası bulunamadı ve mevcut FAISS indeksi de yok.")
            print("⚠️  Vektör veritabanı oluşturulamıyor - PDF dosyası gerekli.")
            raise RuntimeError(
                "Cannot create vectorstore: PDF file is missing and no existing index found.\n"
                "Please provide the PDF file or ensure a FAISS index exists."
            )
        
        print("🔄 Vektör veritabanı oluşturuluyor (RAM optimizasyonu aktif)...")
        
        # Sayfa sayfa işleme için boş bir FAISS vectorstore başlat
        # İlk batch'ten sample embedding alarak dimension'ı öğren
        vectorstore = None
        total_chunks = 0
        processed_pages = 0
        
        # Lazy loading ile sayfa sayfa oku
        for page_batch in self._load_pdf_lazy():
            processed_pages += 1
            
            # Her sayfayı chunkla
            page_chunks = self._split_documents(page_batch)
            total_chunks += len(page_chunks)
            
            if len(page_chunks) > 0:
                # İlk batch ise FAISS'i başlat
                if vectorstore is None:
                    print(f"📦 İlk batch işleniyor, FAISS başlatılıyor...")
                    vectorstore = FAISS.from_documents(page_chunks, self.embeddings)
                else:
                    # Sonraki batch'leri incremental olarak ekle
                    vectorstore.add_documents(page_chunks)
                
                # Bellekten temizle (RAM tasarrufu)
                del page_chunks
                del page_batch
                gc.collect()  # Garbage collector'ı çağır
            
            # Progress göster
            if processed_pages % 20 == 0:
                print(f"  📊 İşlenen: {processed_pages} sayfa, {total_chunks} chunk")
        
        if vectorstore is None:
            raise RuntimeError("PDF'den hiç veri çıkarılamadı!")
        
        self.vectorstore = vectorstore
        
        # Kaydet
        self.vector_db.save_index(self.vectorstore)
        print(f"✅ Yerel vektör veritabanı hazır ({total_chunks} chunk, {processed_pages} sayfa)")
        
        # Final cleanup
        gc.collect()
    
    
    def ask(self, question: str) -> Dict[str, Any]:
        """Answer user question with synthesized medical response"""
        if self.vectorstore is None:
            raise RuntimeError("RAG engine not initialized")
        
        question_stripped = question.strip()
        question_lower = question_stripped.lower()
        
        # BASIC GREETING: Simple check - if message contains greeting words, respond directly
        greeting_words = ['hello', 'hi', 'selam', 'merhaba', 'hey']
        is_greeting = any(word in question_lower for word in greeting_words) and len(question_stripped.split()) <= 3
        
        if is_greeting:
            return {
                "answer": "Hello! I am OrthoBot, your surgical assistant for Campbell's. How can I help you?",
                "sources": []  # No sources for greetings
            }
        
        # NORMAL RAG LOGIC: Retrieve documents from vector store
        relevant_docs = self.vectorstore.similarity_search(question_stripped, k=3)
        
        if not relevant_docs:
            return {
                "answer": "I am sorry, but this information is not available in Campbell's Orthopedic Surgery.",
                "sources": []
            }
        
        # Extract context and page numbers
        context_parts = []
        page_numbers = set()
        for doc in relevant_docs:
            page_num = doc.metadata.get("page", None)
            if page_num is not None:
                page_numbers.add(page_num)
            context_parts.append(doc.page_content)
        
        # Combine context (clean text without page markers for synthesis)
        context = "\n\n".join(context_parts)
        
        # Synthesize response using LLM if available, otherwise template-based
        if self.llm:
            answer, information_available = self._synthesize_with_llm(question, context, page_numbers)
        else:
            answer = self._synthesize_medical_response(question, context, page_numbers)
            information_available = True  # Fallback assumes information is available
        
        # Process source chunks - ONLY if information is available
        # REFERENCE MANAGEMENT: If answer is negative ("not available"), clear sources
        source_chunks = []
        if information_available:
            for i, doc in enumerate(relevant_docs):
                page_number = doc.metadata.get("page", None)
                source_chunk = SourceChunk(
                    content=doc.page_content,
                    page_number=page_number,
                    chunk_index=i
                )
                source_chunks.append(source_chunk)
        # If information_available is False, source_chunks remains empty (no sources shown)
        
        return {
            "answer": answer,
            "sources": source_chunks
        }
    
    def _is_meaningless_query(self, text: str) -> bool:
        """Check if query contains meaningless characters (e.g., 'ssss', 'asdf')"""
        text_clean = text.strip().lower()
        
        # Check for repeated characters (e.g., 'ssss', 'aaaa')
        if len(text_clean) >= 3:
            # Check if 70% or more of characters are the same
            char_counts = {}
            for char in text_clean:
                if char.isalnum():
                    char_counts[char] = char_counts.get(char, 0) + 1
            if char_counts:
                max_char_count = max(char_counts.values())
                total_chars = sum(char_counts.values())
                if total_chars > 0 and max_char_count / total_chars >= 0.7:
                    return True
        
        # Check for keyboard row patterns (e.g., 'asdf', 'qwerty', 'zxcv')
        keyboard_patterns = [
            r'^[asdf]+$', r'^[qwerty]+$', r'^[zxcv]+$',
            r'^[hjkl]+$', r'^[uiop]+$', r'^[nm]+$'
        ]
        for pattern in keyboard_patterns:
            if re.match(pattern, text_clean):
                return True
        
        return False
    
    def _is_greeting(self, text: str) -> Tuple[bool, str]:
        """Check if query is a greeting. Returns (is_greeting, language)"""
        text_clean = text.strip().lower()
        
        # Turkish greetings
        turkish_greetings = [
            'merhaba', 'selam', 'selamun aleyküm', 'selamlar',
            'naber', 'nasılsın', 'nasılsınız', 'nasılsın kanka',
            'iyi günler', 'günaydın', 'iyi akşamlar', 'iyi geceler',
            'hey', 'hey kanka', 'hey dostum'
        ]
        
        # English greetings
        english_greetings = [
            'hello', 'hi', 'hey', 'greetings',
            'how are you', 'how\'s it going', 'what\'s up',
            'good morning', 'good afternoon', 'good evening',
            'good day', 'nice to meet you', 'pleased to meet you'
        ]
        
        # Check for exact match or greeting at the start
        for greeting in turkish_greetings:
            if text_clean == greeting or text_clean.startswith(greeting + ' ') or text_clean.startswith(greeting + ','):
                return True, 'tr'
        
        for greeting in english_greetings:
            if text_clean == greeting or text_clean.startswith(greeting + ' ') or text_clean.startswith(greeting + ','):
                return True, 'en'
        
        return False, 'en'
    
    def _extract_medical_query(self, text: str) -> Tuple[str, bool]:
        """Extract medical query from greeting + medical term combination.
        Returns (extracted_query, has_greeting)"""
        text_clean = text.strip()
        
        # Check if starts with greeting
        is_greeting, lang = self._is_greeting(text_clean)
        
        if not is_greeting:
            return text_clean, False
        
        # Common medical/anatomical terms to detect
        medical_terms = [
            'sinir', 'eklem', 'kemik', 'kas', 'ligament', 'tendon',
            'cerrahi', 'ameliyat', 'artroskopi', 'artroplasti',
            'fracture', 'surgery', 'joint', 'bone', 'muscle', 'nerve',
            'ligament', 'tendon', 'arthroscopy', 'arthroplasty',
            'anatomi', 'anatomy', 'fizyoloji', 'physiology',
            'ortopedi', 'orthopedic', 'orthopaedic'
        ]
        
        # Check if medical term exists after greeting
        text_lower = text_clean.lower()
        for term in medical_terms:
            if term in text_lower:
                # Extract text after the greeting
                # Simple heuristic: take everything after first comma or space after greeting
                words = text_clean.split()
                # Try to find where medical content starts
                # For simplicity, if medical term exists, extract from there
                term_idx = text_lower.find(term)
                if term_idx > 0:
                    # Extract from the start of the medical term
                    extracted = text_clean[term_idx:]
                    # But include the word before if it's part of the query
                    # Simple approach: split by comma and take parts with medical terms
                    parts = text_clean.split(',')
                    for part in parts:
                        if any(mt in part.lower() for mt in medical_terms):
                            return part.strip(), True
                    return extracted.strip(), True
        
        return text_clean, True  # Has greeting but no medical term
    
    def _generate_greeting_response(self, language: str) -> str:
        """Generate a friendly greeting response as an Orthopedic Surgical Assistant"""
        if language == 'tr':
            return "Merhaba! Ben OrthoBot. Campbell's Operative Orthopaedics üzerine uzmanlaşmış asistanınızım. Size hangi cerrahi prosedür hakkında bilgi verebilirim?"
        else:
            return "Hello! I'm OrthoBot. I'm your assistant specialized in Campbell's Operative Orthopaedics. What surgical procedure can I provide information about?"
    
    def _detect_language(self, text: str) -> str:
        """Simple language detection - returns 'tr' for Turkish, 'en' for English"""
        # Simple heuristic: count Turkish-specific characters
        turkish_chars = set('çğıöşüÇĞIİÖŞÜ')
        text_lower = text.lower()
        turkish_char_count = sum(1 for char in text if char in turkish_chars)
        total_letters = sum(1 for char in text if char.isalpha())
        
        # If Turkish characters are present and make up a significant portion, assume Turkish
        if total_letters > 0 and turkish_char_count / total_letters > 0.05:
            return 'tr'
        return 'en'
    
    def _synthesize_with_llm(self, question: str, context: str, page_numbers: set) -> Tuple[str, bool]:
        """Synthesize medical response using LLM with prompt engineering
        Returns: (answer, information_available)
        """
        # Detect user's language
        user_language = self._detect_language(question)
        response_language = "Turkish (Türkçe)" if user_language == 'tr' else "English"
        
        system_prompt = f"""You are a senior orthopedic surgeon teaching a surgical assistant. Your role is to explain medical information from Campbell's Orthopedic Surgery textbook in a natural, conversational, yet professional manner - as if you're explaining it in the operating room or during a teaching session.

IMPORTANT: Respond in {response_language}. If the user asked in Turkish, respond in Turkish. If the user asked in English, respond in English.

CRITICAL INSTRUCTIONS:

1. CONTEXT-BASED INTELLIGENCE:
   - If the question is related to orthopedics, anatomy, or surgery, synthesize the provided context (context) to create a fluent, natural answer
   - You do NOT need word-for-word matches - you can make surgical logic inferences from the context
   - Use the provided pages comprehensively - extract maximum value from the available information
   - Synthesize information naturally, as if explaining to a colleague in the operating room

2. HONESTY POLICY:
   - If the question is completely unrelated to orthopedic surgery (e.g., cooking recipes, ophthalmology, software programming, general trivia), respond with: "I am sorry, but this information is not available in Campbell's Orthopedic Surgery."
   - If the context provided is completely irrelevant and you cannot make any reasonable inference, respond with the same message
   - Be honest - if information is not available, say so clearly

3. NO HALLUCINATION:
   - DO NOT fabricate information from your general knowledge if it's not in the provided context
   - If information is not available, be honest about it
   - However, if the topic is related to orthopedics/anatomy/surgery, use ALL available pages to their fullest extent
   - Synthesize and infer from the context, but do not invent facts that are not present

4. TONE & STYLE:
   - Speak like a senior surgeon explaining to an assistant - natural, fluent, and conversational
   - Use academic but flowing language - avoid robotic phrases
   - Use professional introductions like "According to Campbell's surgical principles" or "Based on Campbell's approach"
   - Do NOT copy text verbatim from the source - explain it in your own words as if teaching

5. STRUCTURE (when information IS available):
   Use clear sections with bullet points:
   - **Purpose of the Procedure** (if applicable)
   - **Critical Steps** (main procedural points)
   - **Key Considerations** (important points to remember)
   - Use bullet points (• or -) for clarity
   - Keep paragraphs concise and focused

6. LANGUAGE QUALITY:
   - Academic but natural and flowing
   - Professional medical terminology
   - Avoid mechanical repetition
   - Write as if you're speaking to a colleague"""
        
        unavailable_msg_en = "I am sorry, but this information is not available in Campbell's Orthopedic Surgery."
        unavailable_msg_tr = "Üzgünüm, ancak bu bilgi Campbell's Orthopedic Surgery kitabında bulunmamaktadır."
        unavailable_msg = unavailable_msg_tr if user_language == 'tr' else unavailable_msg_en
        
        user_prompt = f"""Here is relevant context from Campbell's Orthopedic Surgery textbook:

{context}

---

User's Question: {question}

Answer the user's question naturally, as a senior surgeon would explain it to an assistant.

CONTEXT-BASED INTELLIGENCE: If the question is related to orthopedics, anatomy, or surgery, synthesize the provided context to create a fluent answer. You don't need exact word matches - make surgical logic inferences. Use all available pages comprehensively.

HONESTY POLICY: Only say "{unavailable_msg}" if the topic is completely unrelated to orthopedic surgery (e.g., cooking, ophthalmology, software) or if the context is completely irrelevant and you cannot make any reasonable inference.

NO HALLUCINATION: Do not fabricate information. Use only what's in the context, but synthesize it fully. If information is not available, be honest. If the topic is orthopedic-related, use all available pages to their fullest extent.

If information is available, structure your response with clear sections and bullet points."""
        
        try:
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt)
            ]
            
            response = self.llm.invoke(messages)
            answer = response.content.strip()
            
            # Check if information is available (not the "not available" message)
            # Check in both English and Turkish - look for negative responses
            unavailable_phrases_en = [
                "i am sorry",
                "i'm sorry",
                "sorry, but",
                "not available",
                "not found",
                "information is not available",
                "this information is not available",
                "cannot find",
                "does not contain",
                "is not in",
                "is not available in campbell"
            ]
            unavailable_phrases_tr = [
                "üzgünüm",
                "bulunmamaktadır",
                "bulunmuyor",
                "bilgi yok",
                "bu bilgi",
                "bulamıyorum",
                "mevcut değil",
                "içermiyor"
            ]
            answer_lower = answer.lower()
            information_available = not (
                any(phrase in answer_lower for phrase in unavailable_phrases_en) or
                any(phrase in answer_lower for phrase in unavailable_phrases_tr)
            )
            
            # Only add references if information is available
            if information_available and page_numbers:
                sorted_pages = sorted(page_numbers)
                page_list = ", ".join(map(str, sorted_pages))
                if "References:" not in answer and "Pages" not in answer:
                    answer += f"\n\nReferences:\nPages {page_list}"
            
            return answer, information_available
            
        except Exception as e:
            print(f"⚠️  LLM synthesis failed: {e}, falling back to template-based response")
            fallback_answer = self._synthesize_medical_response(question, context, page_numbers)
            return fallback_answer, True
    
    def _synthesize_medical_response(self, question: str, context: str, page_numbers: set) -> str:
        """Synthesize medical response from context with structured format
        
        NOTE: This is a template-based synthesis approach. For true LLM synthesis
        with prompt engineering as requested, consider integrating:
        - Ollama (local LLM: llama2, mistral, etc.)
        - HuggingFace transformers (local models)
        - OpenAI API (if API key available)
        """
        # Clean and normalize context
        sentences = context.split('. ')
        clean_sentences = [s.strip() for s in sentences if s.strip()]
        
        # Structured response components
        response_parts = []
        
        # Introduction: First part of context as overview
        intro_sentences = clean_sentences[:3] if len(clean_sentences) >= 3 else clean_sentences
        if intro_sentences:
            intro_text = '. '.join(intro_sentences)
            if not intro_text.endswith('.'):
                intro_text += '.'
            response_parts.append(intro_text)
        
        # Body: Main content (development section)
        if len(clean_sentences) > 3:
            body_sentences = clean_sentences[3:]
            body_text = '. '.join(body_sentences)
            if not body_text.endswith('.'):
                body_text += '.'
            response_parts.append("\n\n" + body_text)
        
        # References section
        if page_numbers:
            sorted_pages = sorted(page_numbers)
            page_list = ", ".join(map(str, sorted_pages))
            response_parts.append(f"\n\nReferences:\nPages {page_list}")
        
        return "".join(response_parts)

