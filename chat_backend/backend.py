# backend.py - Complete Fixed Version with All Original Code
import os
import time
import requests
from flask import Flask, request, jsonify, Blueprint
from flask_cors import CORS
from werkzeug.utils import secure_filename
# Guarded imports: new split packages (langchain 1.x venv) with fallback to
# the old langchain-community locations, so this file runs on BOTH the
# current server venv and a rebuilt one. Deploy code first, venv second.
try:
    from langchain_chroma import Chroma
except ImportError:  # old venv
    from langchain_community.vectorstores import Chroma
try:
    from langchain_text_splitters import RecursiveCharacterTextSplitter
except ImportError:  # old venv
    from langchain.text_splitter import RecursiveCharacterTextSplitter
try:
    from langchain_huggingface import HuggingFaceEmbeddings
except ImportError:  # old venv
    from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_core.documents import Document
from pypdf import PdfReader
import mysql.connector
import json
from datetime import datetime, timedelta
from jwt import encode, decode, ExpiredSignatureError, InvalidTokenError
from functools import wraps
import shutil
import psutil
import tempfile
import atexit
import gc
from contextlib import contextmanager
import warnings
import traceback
import logging
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse
from typing import Optional, List

# Configuration
warnings.filterwarnings('ignore')
# Log to stderr (unbuffered under systemd, unlike print to stdout) so
# AI failures are visible in `journalctl -u ticket-chat`.
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
logger = logging.getLogger('chat_backend')
os.environ["TOKENIZERS_PARALLELISM"] = "false"

# Initialize Flask
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50 MB upload cap
chatapi_bp = Blueprint('chatapi', __name__)
CORS(app, resources={
    r"/*": {
        "origins": ["http://localhost:5173", "http://43.228.124.29", "https://chat.elvificent.com", "https://elvificent.com"],
        "methods": ["GET", "POST", "OPTIONS", "DELETE"],
        "allow_headers": ["Content-Type", "Authorization", "Accept"],
        "supports_credentials": True
    }
})

# Constants
# JWT secret from environment only (/etc/ticket.env: JWT_SECRET, the same
# value Spring uses for app.jwt.secret). Never hardcode. If it is missing or
# too short, auth fails closed (503) instead of accepting forged tokens.
JWT_SECRET_KEY = os.environ.get("JWT_SECRET") or os.environ.get("JWT_SECRET_KEY") or ""
if len(JWT_SECRET_KEY) < 32:
    logger.error("JWT_SECRET is missing or shorter than 32 chars; authenticated endpoints will return 503")
JWT_EXPIRATION_MS = 604800000  # 7 days
PDF_DIR = os.path.abspath("./pdf_files")
CHROMA_DIR = os.path.abspath("./chroma_db")
LOCK_FILE = os.path.join(CHROMA_DIR, ".lock")
COLLECTION_NAME = "techcare_docs"
MAX_BATCH_SIZE = 5000  # Safe value below Chroma's limit of 5461

# Global State
vectorstore = None
qa_chain = None
embedding = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")

# DeepSeek via its OpenAI-compatible HTTP API.
# Key comes from the environment (/etc/ticket.env on the server), never code.
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
DEEPSEEK_API_BASE = os.environ.get("DEEPSEEK_API_BASE", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

def ask_deepseek(prompt):
    if not DEEPSEEK_API_KEY:
        logger.error("DeepSeek call skipped: DEEPSEEK_API_KEY is missing/empty in environment")
        return "Sorry, I'm having trouble connecting to the AI service."
    try:
        response = requests.post(
            f"{DEEPSEEK_API_BASE}/chat/completions",
            headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}"},
            json={
                "model": DEEPSEEK_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
            },
            timeout=60,
        )
    except requests.Timeout as e:
        logger.error("DeepSeek request timed out after 60s: %s: %s", type(e).__name__, e)
        return "Sorry, I'm having trouble connecting to the AI service."
    except requests.RequestException as e:
        logger.error("DeepSeek request failed (network/connection): %s: %s", type(e).__name__, e)
        return "Sorry, I'm having trouble connecting to the AI service."
    if response.status_code != 200:
        # Body snippet helps distinguish 401 (bad key) / 402 (no balance) /
        # 429 (rate limit); never log the key or request headers.
        logger.error(
            "DeepSeek HTTP %s (model=%s): %s",
            response.status_code, DEEPSEEK_MODEL, response.text[:500],
        )
        return "Sorry, I'm having trouble connecting to the AI service."
    try:
        return response.json()["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error(
            "DeepSeek response parse failed: %s: %s; body: %s",
            type(e).__name__, e, response.text[:500],
        )
        return "Sorry, I'm having trouble connecting to the AI service."

# --------------------------
# Core Utility Functions
# --------------------------

def setup_directories():
    """Ensure required directories exist"""
    os.makedirs(PDF_DIR, exist_ok=True)
    os.makedirs(CHROMA_DIR, exist_ok=True)
    if sys.platform != 'win32':
        os.chmod(PDF_DIR, 0o700)
        os.chmod(CHROMA_DIR, 0o700)

@contextmanager
def chroma_lock():
    """File-based lock for Chroma operations"""
    max_wait = 30
    start = time.time()
    
    while os.path.exists(LOCK_FILE):
        if time.time() - start > max_wait:
            raise TimeoutError("Could not acquire lock")
        time.sleep(1)
    
    try:
        with open(LOCK_FILE, 'w') as f:
            f.write(str(os.getpid()))
        yield
    finally:
        try:
            os.remove(LOCK_FILE)
        except:
            pass

def kill_processes_using_path(path):
    """Kill processes using files at given path"""
    abs_path = os.path.abspath(path)
    for proc in psutil.process_iter():
        try:
            # Check for open files
            for f in proc.open_files():
                if abs_path in os.path.abspath(f.path):
                    print(f"🔫 Killing process {proc.pid} ({proc.name()}) using {f.path}")
                    proc.kill()
                    time.sleep(0.5)
                    break # Process killed, move to next process
            # Additionally, check if the process's current working directory is inside the path
            if proc.cwd() and abs_path in os.path.abspath(proc.cwd()):
                print(f"🔫 Killing process {proc.pid} ({proc.name()}) with CWD in {abs_path}")
                proc.kill()
                time.sleep(0.5)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, FileNotFoundError) as e:
            # Catch more specific psutil exceptions
            print(f"  Skipping process {proc.pid} ({proc.name()}) due to: {e}")
            continue
        except Exception as e:
            print(f"  Unexpected error while checking process {proc.pid} ({proc.name()}): {e}")
            continue

def force_delete_directory(path):
    """Forcefully delete directory"""
    for attempt in range(3):
        try:
            if os.path.exists(path):
                kill_processes_using_path(path)
                shutil.rmtree(path, ignore_errors=True)
                return True
        except Exception as e:
            print(f"⚠️ Delete attempt {attempt+1} failed: {e}")
            time.sleep(2)
    return False

def cleanup_resources():
    """Clean up resources on shutdown"""
    global vectorstore
    if vectorstore is not None:
        try:
            print("🧹 Cleaning up Chroma resources...")
            _persist(vectorstore)
            client = getattr(vectorstore, '_client', None)
            if client is not None:
                for _method in ('persist', 'close'):
                    _fn = getattr(client, _method, None)
                    if callable(_fn):
                        try:
                            _fn()
                        except Exception:
                            pass
        except Exception as e:
            print(f"⚠️ Cleanup error: {e}")
        vectorstore = None
    gc.collect()

# --------------------------
# Chroma DB Functions (Updated with Batch Processing)
# --------------------------

def _persist(store):
    """Persist if the installed Chroma version needs it (newer auto-persists)."""
    persist = getattr(store, "persist", None)
    if callable(persist):
        try:
            persist()
        except Exception:
            pass

def _doc_count(store):
    """Document count across old/new Chroma APIs."""
    try:
        return store._collection.count()
    except Exception:
        pass
    try:
        return len(store.get().get("ids", []))
    except Exception:
        return 0

def _collection_names(store):
    try:
        cols = store._client.list_collections()
    except Exception:
        return []
    return [c if isinstance(c, str) else getattr(c, "name", str(c)) for c in cols]

def load_pdf_documents(file_path):
    """Load a PDF as langchain Documents via pypdf (no langchain-community)."""
    docs = []
    reader = PdfReader(file_path)
    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        if text.strip():
            docs.append(Document(page_content=text,
                                 metadata={"source": file_path, "page": i}))
    return docs

def initialize_chroma():
    """Initialize or load Chroma DB with proper persistence"""
    global vectorstore
    try:
        # Debug directory contents
        if os.path.exists(CHROMA_DIR):
            print(f"📁 Chroma directory contents: {os.listdir(CHROMA_DIR)}")
        # Try to load existing DB (check for chroma.sqlite3 or any subdirectory)
        has_sqlite = os.path.exists(os.path.join(CHROMA_DIR, "chroma.sqlite3"))
        has_collection_dir = any(os.path.isdir(os.path.join(CHROMA_DIR, f)) for f in os.listdir(CHROMA_DIR)) if os.path.exists(CHROMA_DIR) else False
        if os.path.exists(CHROMA_DIR) and (has_sqlite or has_collection_dir):
            print("🔄 Attempting to load existing Chroma DB...")
            vectorstore = Chroma(
                persist_directory=CHROMA_DIR,
                embedding_function=embedding,
                collection_name=COLLECTION_NAME
            )
            # Verify the collection exists
            if hasattr(vectorstore, '_client'):
                collections = _collection_names(vectorstore)
                print(f"📚 Available collections: {collections}")
                if COLLECTION_NAME not in collections:
                    print(f"⚠️ Collection '{COLLECTION_NAME}' not found")
                    return build_chroma_db()
            doc_count = _doc_count(vectorstore)
            print(f"✅ Loaded existing Chroma DB (Documents: {doc_count})")
            return True
        # If no DB exists, create a new one
        print("🆕 No existing Chroma DB found - creating new one...")
        return build_chroma_db()
    except Exception as e:
        print(f"❌ Chroma initialization failed: {e}")
        traceback.print_exc()
        return False

def build_chroma_db():
    """Build a fresh Chroma DB with proper batch processing"""
    global vectorstore # Add this line
    try:
        with chroma_lock():
            # Clear existing DB if it exists
            if os.path.exists(CHROMA_DIR):
                print("🧹 Cleaning existing Chroma DB...")
                if not force_delete_directory(CHROMA_DIR):
                    print("❌ Failed to clean existing DB")
                    return False
                os.makedirs(CHROMA_DIR, exist_ok=True)

            # Get all PDF files
            pdf_files = [os.path.join(PDF_DIR, f) for f in os.listdir(PDF_DIR) 
                        if f.endswith('.pdf')]
            if not pdf_files:
                print("❌ No PDF files found in directory")
                # If no PDFs, create an empty Chroma DB
                vectorstore = Chroma(
                    persist_directory=CHROMA_DIR,
                    embedding_function=embedding,
                    collection_name=COLLECTION_NAME
                )
                _persist(vectorstore)
                print("✅ Created empty Chroma DB as no PDF files were found.")
                return True

            # Process PDFs with progress reporting
            all_docs = []
            for file in pdf_files:
                try:
                    print(f"📄 Processing {os.path.basename(file)}...")
                    pages = load_pdf_documents(file)
                    splitter = RecursiveCharacterTextSplitter(
                        chunk_size=1000,
                        chunk_overlap=200,
                        separators=["\n\n", "\n", " ", ""]
                    )
                    chunks = splitter.split_documents(pages)
                    all_docs.extend(chunks)
                    print(f"   Added {len(chunks)} chunks (Total: {len(all_docs)})")
                except Exception as e:
                    print(f"❌ Failed to process {file}: {e}")
                    continue

            if not all_docs:
                print("❌ No documents processed from PDFs")
                # If no documents processed, create an empty Chroma DB
                vectorstore = Chroma(
                    persist_directory=CHROMA_DIR,
                    embedding_function=embedding,
                    collection_name=COLLECTION_NAME
                )
                _persist(vectorstore)
                print("✅ Created empty Chroma DB as no documents were processed from PDFs.")
                return True

            # Create new persistent DB with batch processing
            print("🏗️ Building Chroma DB in batches...")
            
            # Create initial empty collection
            vectorstore = Chroma(
                persist_directory=CHROMA_DIR,
                embedding_function=embedding,
                collection_name=COLLECTION_NAME
            )
            
            # Add documents in batches
            for i in range(0, len(all_docs), MAX_BATCH_SIZE):
                batch = all_docs[i:i + MAX_BATCH_SIZE]
                print(f"   Adding batch {i//MAX_BATCH_SIZE + 1} ({len(batch)} documents)")
                texts = [doc.page_content for doc in batch]
                metadatas = [doc.metadata for doc in batch]
                vectorstore.add_texts(texts=texts, metadatas=metadatas)
                time.sleep(1)  # Brief pause between batches
            
            # Explicit persist and verify
            print("💾 Persisting Chroma DB...")
            _persist(vectorstore)
            time.sleep(2)  # Allow time for persistence to complete
            
            # Verify
            doc_count = _doc_count(vectorstore)
            print(f"🔍 Verification: {doc_count} documents in DB")
            
            if doc_count != len(all_docs):
                print(f"❌ Document count mismatch: expected {len(all_docs)}, got {doc_count}")
                return False
                
            print(f"✅ Successfully built Chroma DB with {doc_count} documents")
            return True
            
    except Exception as e:
        print(f"❌ Build failed: {e}")
        traceback.print_exc()
        return False

# --------------------------
# Authentication (Original)
# --------------------------

def _decode_token():
    """Return (claims, error_response). Exactly one of the two is None."""
    if len(JWT_SECRET_KEY) < 32:
        return None, (jsonify({'message': 'Authentication is not configured'}), 503)
    auth_header = request.headers.get('Authorization', '')
    parts = auth_header.split()
    if len(parts) != 2 or parts[0].lower() != 'bearer':
        return None, (jsonify({'message': 'Token is missing'}), 401)
    try:
        # Spring (JJWT) signs with the raw secret bytes; algorithm follows
        # key length (HS512 for >=64-byte secrets). HMAC family only.
        claims = decode(parts[1], JWT_SECRET_KEY.encode('utf-8'),
                        algorithms=["HS512", "HS384", "HS256"])
    except ExpiredSignatureError:
        return None, (jsonify({'message': 'Token has expired'}), 401)
    except InvalidTokenError:
        return None, (jsonify({'message': 'Invalid token'}), 401)
    if not claims.get('sub'):
        return None, (jsonify({'message': 'Invalid token'}), 401)
    return claims, None

def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        claims, error = _decode_token()
        if error:
            return error
        return f(claims['sub'], *args, **kwargs)
    return decorated

def admin_required(f):
    """Like token_required, plus the JWT must carry ROLE_ADMIN
    (Spring puts authorities like ROLE_ADMIN in the 'authorities' claim)."""
    @wraps(f)
    def decorated(*args, **kwargs):
        claims, error = _decode_token()
        if error:
            return error
        authorities = claims.get('authorities') or claims.get('roles') or []
        if isinstance(authorities, str):
            authorities = [authorities]
        if not ({'ROLE_ADMIN', 'ADMIN'} & set(authorities)):
            return jsonify({'message': 'Admin access required'}), 403
        return f(claims['sub'], *args, **kwargs)
    return decorated

# --------------------------
# QA Chain Initialization (Original)
# --------------------------

# Add this near your other constants
TECHCARE_PROMPT_TEMPLATE = """You are a friendly Techcare support bot. Guidelines:
- Be polite and professional
- Use the context below to answer
- If unsure, offer to connect to a human

Relevant Context:
{context}

Conversation History:
{chat_history}

Question: {query}

Helpful Answer:"""

def initialize_qa_chain():
    """Return a callable query -> {result, source_documents}.

    Manual retrieval + prompt instead of langchain.chains.RetrievalQA
    (removed in langchain 1.x), so this works on old and new venvs.
    """
    retriever = vectorstore.as_retriever(
        search_type="mmr",
        search_kwargs={"k": 5, "fetch_k": 20}
    )
    template = """You are a TechCare support assistant. Answer questions directly and naturally.

Rules:
- Give concise, helpful answers
- Use plain language without markdown formatting
- Don't add commentary in parentheses
- Don't repeat instructions or guidelines in your response
- If you don't know something, say "I don't have that information" and offer to connect them to a human agent

Context: {context}

Question: {question}

Answer:"""

    def run_qa(payload):
        question = payload.get("query", "") if isinstance(payload, dict) else str(payload)
        if hasattr(retriever, "invoke"):  # new langchain
            docs = retriever.invoke(question)
        else:  # old langchain
            docs = retriever.get_relevant_documents(question)
        context = "\n\n".join(d.page_content for d in docs)
        prompt = template.format(context=context, question=question)
        return {"result": ask_deepseek(prompt), "source_documents": docs}

    return run_qa

# --------------------------
# API Endpoints (All Original Endpoints)
# --------------------------

@chatapi_bp.route('/query', methods=['POST'])
@token_required
def query(current_user_email):
    """Handle user queries with source documents"""
    data = request.get_json(silent=True) or {}
    query_text = data.get('query')

    if not query_text:
        return jsonify({"error": "Query is required"}), 400

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        # Get user ID
        cursor.execute("SELECT id FROM users WHERE email = %s", (current_user_email,))
        user_result = cursor.fetchone()
        if not user_result:
            return jsonify({"error": "User not found"}), 404
        user_id = user_result[0]

        # Get or create session
        cursor.execute(
            "SELECT id, history FROM sessions WHERE user_id = %s AND end_time IS NULL",
            (user_id,)
        )
        session = cursor.fetchone()

        if session:
            session_id, history_json = session
            chat_history = json.loads(history_json) if history_json else []
        else:
            cursor.execute(
                "INSERT INTO sessions (user_id, start_time, last_activity, title) VALUES (%s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, %s)",
                (user_id, query_text)
            )
            connection.commit()
            session_id = cursor.lastrowid
            chat_history = []

        # Add user message to history
        chat_history.append({
            "role": "user",
            "content": query_text,
            "timestamp": datetime.now().isoformat()
        })

        # Build conversation context
        conversation_context = "\n".join([
            f"{msg['role'].capitalize()}: {msg['content']}" 
            for msg in chat_history
        ])

        # Combine conversation history with the current query
        full_query = f"{conversation_context}\n\nCurrent Question: {query_text}"

        # Get response with source documents
        print(f"\n🔍 Query: {query_text}")
        try:
            # Pass only the query to the QA chain
            response = qa_chain({"query": full_query})
            
            answer = response["result"]
            sources = response.get("source_documents", [])
            
            print(f"📚 Retrieved {len(sources)} source chunks")
            for i, source in enumerate(sources):
                print(f"   Source {i+1}: {source.page_content[:200]}...")
                
        except Exception as e:
            logger.exception("QA chain error: %s: %s", type(e).__name__, e)
            answer = "I'm having trouble processing your request. Please try again."
            sources = []

        # Add bot response to history
        chat_history.append({
            "role": "assistant",
            "content": answer,
            "timestamp": datetime.now().isoformat()
        })

        # Update session
        cursor.execute(
            "UPDATE sessions SET history = %s, last_activity = CURRENT_TIMESTAMP WHERE id = %s",
            (json.dumps(chat_history), session_id)
        )
        connection.commit()

        return jsonify({
            "session_id": session_id,
            "answer": answer,
            "history": chat_history,
            "sources": [{
                "content": s.page_content[:500],
                "metadata": s.metadata
            } for s in sources]
        })

    except mysql.connector.Error as err:
        print(f"❌ Database error: {err}")
        return jsonify({"error": "Database error"}), 500
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        traceback.print_exc()
        return jsonify({"error": "Internal server error"}), 500
    finally:
        if 'connection' in locals() and connection.is_connected():
            cursor.close()
            connection.close()

@chatapi_bp.route('/debug_collection', methods=['GET'])
@admin_required
def debug_collection(current_user_email):
    """Inspect the Chroma collection"""
    if not vectorstore:
        return jsonify({"error": "Vectorstore not initialized"}), 400
        
    collection = getattr(vectorstore, '_collection', None)
    return jsonify({
        "count": _doc_count(vectorstore),
        "metadata": getattr(collection, 'metadata', None),
        "sample_ids": collection.get(limit=2)['ids'] if collection is not None else []
    })

@chatapi_bp.route('/debug_query', methods=['POST'])
@admin_required
def debug_query(current_user_email):
    """Test raw retrieval"""
    data = request.get_json(silent=True) or {}
    query = data.get('query')
    
    if not query or not vectorstore:
        return jsonify({"error": "Invalid request"}), 400
        
    try:
        docs = vectorstore.similarity_search(query, k=3)
        return jsonify({
            "results": [{
                "content": d.page_content[:500],
                "metadata": d.metadata
            } for d in docs]
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@chatapi_bp.route('/verify_persistence', methods=['GET'])
@admin_required
def verify_persistence(current_user_email):
    """Verify that Chroma DB is properly persisted"""
    if not vectorstore:
        return jsonify({"error": "Vectorstore not initialized"}), 400
    
    try:
        # Count documents in memory
        mem_count = _doc_count(vectorstore)
        
        # Create a new instance to verify disk persistence
        temp_store = Chroma(
            persist_directory=CHROMA_DIR,
            embedding_function=embedding,
            collection_name=COLLECTION_NAME
        )
        disk_count = _doc_count(temp_store)
        
        return jsonify({
            "memory_count": mem_count,
            "disk_count": disk_count,
            "consistent": mem_count == disk_count
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@chatapi_bp.route('/health', methods=['GET'])
def health_check():
    """System health check"""
    return jsonify({
        "chroma_initialized": vectorstore is not None,
        "documents_loaded": _doc_count(vectorstore) if vectorstore else 0,
        "disk_usage": f"{sum(f.stat().st_size for f in Path(CHROMA_DIR).glob('**/*') if f.is_file()) / (1024*1024):.2f} MB",
        "system_status": "healthy"
    })

# --------------------------
# Database Connection (Original)
# --------------------------

def _db_config():
    """DB settings from environment (/etc/ticket.env).

    DB_URL (Spring/JDBC form jdbc:mysql://host:port/db?... or mysql://...)
    provides defaults; DB_HOST/DB_PORT/DB_NAME/DB_USERNAME/DB_PASSWORD
    override. No credentials in code; missing ones fail loudly.
    """
    cfg = {"host": "127.0.0.1", "port": 3306, "database": None,
           "user": None, "password": None}
    db_url = os.environ.get("DB_URL", "").strip()
    if db_url:
        parsed = urlparse(db_url[5:] if db_url.startswith("jdbc:") else db_url)
        if parsed.hostname:
            cfg["host"] = parsed.hostname
        if parsed.port:
            cfg["port"] = parsed.port
        if parsed.path and parsed.path != "/":
            cfg["database"] = unquote(parsed.path.lstrip("/"))
        if parsed.username:
            cfg["user"] = unquote(parsed.username)
        if parsed.password:
            cfg["password"] = unquote(parsed.password)
    cfg["host"] = os.environ.get("DB_HOST") or cfg["host"]
    if os.environ.get("DB_PORT"):
        cfg["port"] = int(os.environ["DB_PORT"])
    cfg["database"] = os.environ.get("DB_NAME") or cfg["database"]
    cfg["user"] = (os.environ.get("DB_USERNAME")
                   or os.environ.get("DB_USER") or cfg["user"])
    cfg["password"] = os.environ.get("DB_PASSWORD") or cfg["password"]
    missing = [k for k in ("database", "user", "password") if not cfg[k]]
    if missing:
        raise RuntimeError(
            "Database not configured: missing " + ", ".join(missing) +
            " (set DB_URL/DB_NAME/DB_USERNAME/DB_PASSWORD in /etc/ticket.env)")
    return cfg

def get_db_connection():
    """Create a new database connection"""
    return mysql.connector.connect(connection_timeout=10, **_db_config())

# --------------------------
# Application Initialization
# --------------------------

def initialize_app():
    """Initialize all application components"""
    print("\n🚀 Initializing application...")
    setup_directories()
    
    if not initialize_chroma():
        print("❌ Failed to initialize Chroma DB")
        return False
    
    global qa_chain
    qa_chain = initialize_qa_chain()
    atexit.register(cleanup_resources)
    print("\n🏁 Application ready")
    return True

# --------------------------
# RAG File Management Endpoints
# --------------------------

@chatapi_bp.route('/rag/files', methods=['GET'])
@token_required
def list_rag_files(current_user_email):
    """Return list of PDF files"""
    files = [f for f in os.listdir(PDF_DIR) if f.lower().endswith('.pdf')]
    return jsonify(files)

ALLOWED_UPLOAD_EXTENSIONS = {'.pdf'}

def _safe_pdf_path(filename):
    """Sanitized path inside PDF_DIR, or None if the name is not a plain
    PDF filename. Blocks traversal (../), absolute paths and odd names."""
    safe_name = secure_filename(unquote(filename or ''))
    if not safe_name or os.path.splitext(safe_name)[1].lower() not in ALLOWED_UPLOAD_EXTENSIONS:
        return None, None
    base = Path(PDF_DIR).resolve()
    target = (base / safe_name).resolve()
    if target.parent != base:  # containment: must sit directly in PDF_DIR
        return None, None
    return safe_name, target

@chatapi_bp.route('/rag/files', methods=['POST'])
@admin_required
def upload_rag_file(current_user_email):
    if 'file' not in request.files:
        return jsonify({'error': 'No file part'}), 400
    file = request.files['file']
    if not file.filename:
        return jsonify({'error': 'No selected file'}), 400
    safe_name, saved_path = _safe_pdf_path(file.filename)
    if saved_path is None:
        return jsonify({'error': 'Only PDF files with a plain filename are allowed'}), 400
    header = file.stream.read(5)
    file.stream.seek(0)
    if header != b'%PDF-':
        return jsonify({'error': 'File is not a valid PDF'}), 400
    os.makedirs(PDF_DIR, exist_ok=True)
    file.save(str(saved_path))
    if sys.platform != 'win32':
        os.chmod(saved_path, 0o600)
    return jsonify({'message': 'File uploaded', 'filename': safe_name}), 201

@chatapi_bp.route('/rag/files/<path:filename>', methods=['DELETE'])
@admin_required
def delete_rag_file(current_user_email, filename):
    safe_name, target_path = _safe_pdf_path(filename)
    if target_path is None:
        return jsonify({'error': 'Invalid filename'}), 400
    if target_path.is_file():
        target_path.unlink()
        return jsonify({'message': 'Deleted'}), 200
    return jsonify({'error': 'File not found'}), 404

@chatapi_bp.route('/rag/restart', methods=['POST'])
@admin_required
def restart_rag(current_user_email):
    success = build_chroma_db()
    if success:
        return jsonify({'message': 'RAG restarted'}), 200
    return jsonify({'error': 'Failed to restart'}), 500

# Register the Blueprint
app.register_blueprint(chatapi_bp, url_prefix='/chatapi')

# --------------------------
# Main Execution
# --------------------------

if __name__ == '__main__':
    try:
        if initialize_app():
            port = int(os.environ.get('PORT', 5000))
            print(f"\n🌐 Server running on http://0.0.0.0:{port}")
            app.run(host='0.0.0.0', port=port)
        else:
            print("\n💥 Failed to initialize application")
            sys.exit(1)
    except KeyboardInterrupt:
        print("\n🛑 Server stopped")
    except Exception as e:
        print(f"\n💥 Fatal error: {e}")
        traceback.print_exc()
        sys.exit(1)