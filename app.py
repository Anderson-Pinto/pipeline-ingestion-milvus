#!/usr/bin/env python3
"""
Milvus Knowledge Base Web Application
======================================

Flask web application for managing Milvus knowledge base ingestion and search.
Uses IBM Carbon Design System for UI components.

Features:
- Settings configuration via modal popup
- File ingestion with collection management
- Document search with dynamic filtering
- IBM Carbon Design System UI
- Docker and IBM Cloud Code Engine deployment support

Requirements:
    pip install flask pymilvus ibm-watsonx-ai numpy python-dotenv werkzeug
"""

import json
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from dotenv import load_dotenv, set_key
from flask import Flask, jsonify, render_template, request, send_from_directory
from ibm_watsonx_ai.foundation_models import Embeddings
from pymilvus import Collection, CollectionSchema, DataType, FieldSchema, connections, utility
from werkzeug.utils import secure_filename

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Initialize Flask app
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB max file size
app.config['UPLOAD_FOLDER'] = tempfile.gettempdir()
app.config['ALLOWED_EXTENSIONS'] = {'txt'}


def allowed_file(filename):
    """Check if file extension is allowed."""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']


# ============================================================================
# Text to JSON Conversion Functions
# ============================================================================

def parse_yaml_metadata(yaml_text: str) -> Dict[str, Any]:
    """Parse simple YAML metadata without requiring PyYAML library."""
    metadata = {}
    lines = yaml_text.strip().split('\n')
    
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#'):
            continue
            
        if ':' in line:
            key, value = line.split(':', 1)
            key = key.strip()
            value = value.strip()
            
            if value.startswith("'") and value.endswith("'"):
                value = value[1:-1]
            elif value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
            
            if value.startswith('[') and value.endswith(']'):
                value = value[1:-1]
                items = [item.strip().strip("'\"") for item in value.split(',')]
                metadata[key] = items
            elif not value or value == '[]':
                metadata[key] = []
            else:
                metadata[key] = value
    
    return metadata


def parse_chunk(chunk_text: str) -> Dict[str, Any] | None:
    """Parse a single chunk and extract all fields."""
    title_match = re.search(r'^#\s+Chunk ID\s+(.+)$', chunk_text, re.MULTILINE)
    if not title_match:
        return None
    
    title = title_match.group(1).strip()
    
    assunto_match = re.search(r'^Assunto:\s*(.+)$', chunk_text, re.MULTILINE)
    tema_match = re.search(r'^Tema:\s*(.+)$', chunk_text, re.MULTILINE)
    subtema_match = re.search(r'^Subtema:\s*(.+)$', chunk_text, re.MULTILINE)
    acao_match = re.search(r'^Ação/intenção:\s*(.+)$', chunk_text, re.MULTILINE)
    
    conteudo_match = re.search(
        r'##\s+Conteúdo Principal:\s*\n(.*?)(?=\n###\s+(?:Regras|Exceções|Como o usuário pode perguntar):|####\s+Metadados:|\Z)',
        chunk_text,
        re.DOTALL
    )
    conteudo_principal = conteudo_match.group(1).strip() if conteudo_match else ""
    
    regras_match = re.search(
        r'###\s+Regras:\s*\n(.*?)(?=\n###\s+(?:Exceções|Como o usuário pode perguntar):|####\s+Metadados:|\Z)',
        chunk_text,
        re.DOTALL
    )
    regras = regras_match.group(1).strip() if regras_match else ""
    
    excecoes_match = re.search(
        r'###\s+Exceções:\s*\n(.*?)(?=\n###\s+Como o usuário pode perguntar:|####\s+Metadados:|\Z)',
        chunk_text,
        re.DOTALL
    )
    excecoes = excecoes_match.group(1).strip() if excecoes_match else ""
    
    perguntas_match = re.search(
        r'###\s+Como o usuário pode perguntar:\s*\n(.*?)(?=\n####\s+Metadados:|\Z)',
        chunk_text,
        re.DOTALL
    )
    perguntas = perguntas_match.group(1).strip() if perguntas_match else ""
    perguntas_list = [p.strip() for p in perguntas.split('\n') if p.strip()]
    
    yaml_match = re.search(
        r'####\s+Metadados:\s*\n```yaml\s*\n(.*?)\n```',
        chunk_text,
        re.DOTALL
    )
    
    yaml_metadata = {}
    if yaml_match:
        yaml_metadata = parse_yaml_metadata(yaml_match.group(1))
    
    body_parts = []
    if conteudo_principal:
        body_parts.append(f"## Conteúdo Principal:\n\n{conteudo_principal}")
    if regras:
        body_parts.append(f"### Regras:\n\n{regras}")
    if excecoes:
        body_parts.append(f"### Exceções:\n\n{excecoes}")
    
    body = "\n\n".join(body_parts)
    
    document = {
        "title": title,
        "body": body,
        "questions": perguntas_list,
        "metadata": {
            "assunto": assunto_match.group(1).strip() if assunto_match else "",
            "tema": tema_match.group(1).strip() if tema_match else "",
            "subtema": subtema_match.group(1).strip() if subtema_match else "",
            "acao_intencao": acao_match.group(1).strip() if acao_match else "",
            **yaml_metadata
        }
    }
    
    return document


def parse_knowledge_base(file_path: str) -> List[Dict[str, Any]]:
    """Parse a knowledge base text file and convert it to a list of JSON documents."""
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    chunks = re.split(r'(?=\n# Chunk ID)', content)
    json_documents = []
    
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk or chunk.startswith('BASE DE CONHECIMENTO'):
            continue
            
        doc = parse_chunk(chunk)
        if doc:
            json_documents.append(doc)
    
    return json_documents


# ============================================================================
# Milvus RAG Class
# ============================================================================

class MilvusKnowledgeBaseRAG:
    """RAG system for knowledge base ingestion with dynamic filtering support."""

    def __init__(self, collection_name: str = "bb_knowledge"):
        """Initialize the Milvus RAG system with WatsonX.ai embeddings."""
        self.collection_name = collection_name

        # Get credentials from environment variables
        host = os.environ.get("MILVUS_HOST")
        port = int(os.environ.get("MILVUS_PORT", "32262"))
        user = os.environ.get("MILVUS_USER")
        password = os.environ.get("MILVUS_PASSWORD")
        watsonx_url = os.environ.get("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")
        apikey = os.environ.get("WATSONX_APIKEY")
        project_id = os.environ.get("WATSONX_PROJECT_ID")
        embedding_model = os.environ.get("EMBEDDING_MODEL", "ibm/granite-embedding-278m-multilingual")

        # Validate required credentials
        if not host:
            raise ValueError("Milvus host not provided. Set MILVUS_HOST env var")
        if not apikey:
            raise ValueError("WatsonX API key not provided. Set WATSONX_APIKEY env var")
        if not project_id:
            raise ValueError("WatsonX project ID not provided. Set WATSONX_PROJECT_ID env var")

        # Initialize WatsonX.ai embedding model
        logger.info(f"Initializing WatsonX.ai embedding model: {embedding_model}")
        credentials = {
            "url": watsonx_url,
            "apikey": apikey
        }

        self.model = Embeddings(
            model_id=embedding_model,
            credentials=credentials,
            project_id=project_id,
        )

        # Set embedding dimension based on model
        self.embedding_dim = 768 if "278m" in embedding_model else 384

        # Connect to Milvus
        logger.info(f"Connecting to Milvus at {host}:{port}")
        
        is_cloud = "appdomain.cloud" in host or "zillizcloud.com" in host or "cloud" in host.lower()
        
        connection_args = {
            "host": host,
            "port": port,
            "secure": is_cloud,
            "timeout": 30,
        }
        
        if user and password:
            connection_args["user"] = user
            connection_args["password"] = password
        
        connections.connect(alias="default", **connection_args)
        logger.info("Connected to Milvus successfully")

        self.collection = None

    def create_collection(self, drop_existing: bool = False):
        """Create Milvus collection with schema supporting dynamic filtering."""
        collection_exists = utility.has_collection(self.collection_name)

        if drop_existing and collection_exists:
            logger.info(f"Dropping existing collection: {self.collection_name}")
            utility.drop_collection(self.collection_name)

        if utility.has_collection(self.collection_name):
            logger.info(f"Collection {self.collection_name} already exists, loading it")
            self.collection = Collection(self.collection_name)
            return

        logger.info("Defining collection schema with dynamic JSON filtering...")
        
        id_field = FieldSchema(
            name="id",
            dtype=DataType.INT64,
            is_primary=True,
            auto_id=True,
            description="Primary key"
        )
        
        title_field = FieldSchema(
            name="title",
            dtype=DataType.VARCHAR,
            max_length=500,
            description="Document title"
        )
        
        body_field = FieldSchema(
            name="body",
            dtype=DataType.VARCHAR,
            max_length=10000,
            description="Document body/answer content"
        )
        
        questions_field = FieldSchema(
            name="questions",
            dtype=DataType.VARCHAR,
            max_length=2000,
            description="JSON array of related questions"
        )
        
        embedding_field = FieldSchema(
            name="embedding",
            dtype=DataType.FLOAT_VECTOR,
            dim=self.embedding_dim,
            description="Vector embeddings for semantic search"
        )
        
        metadata_json_field = FieldSchema(
            name="metadata_json",
            dtype=DataType.JSON,
            description="Complete metadata as JSON - supports dynamic filtering on any field"
        )

        schema = CollectionSchema(
            fields=[
                id_field,
                title_field,
                body_field,
                questions_field,
                embedding_field,
                metadata_json_field
            ],
            description="Knowledge Base - Fully dynamic metadata filtering via JSON"
        )

        logger.info(f"Creating collection: {self.collection_name}")

        self.collection = Collection(
            name=self.collection_name,
            schema=schema,
            using="default"
        )
        logger.info(f"Collection {self.collection_name} created successfully")

        logger.info("Creating vector index...")
        index_params = {
            "metric_type": "COSINE",
            "index_type": "IVF_FLAT",
            "params": {"nlist": 128}
        }
        self.collection.create_index(
            field_name="embedding",
            index_params=index_params
        )
        logger.info("Vector index created successfully")

    def ingest_data(self, documents: List[Dict[str, Any]], batch_size: int = 100):
        """Ingest documents into Milvus."""
        logger.info(f"Found {len(documents)} documents to ingest")

        titles = []
        bodies = []
        questions_list = []
        embeddings_list = []
        metadata_list = []

        for idx, doc in enumerate(documents, 1):
            try:
                title = doc.get("title", "")
                body = doc.get("body", "")
                questions = doc.get("questions", [])
                metadata = doc.get("metadata", {})

                if not title or not body:
                    logger.warning(f"Document {idx} missing title or body, skipping...")
                    continue

                searchable_text = f"{title}\n\n{body}\n\n" + "\n".join(questions)
                
                embedding_response = self.model.embed_documents(texts=[searchable_text])
                
                if isinstance(embedding_response, dict):
                    embedding = np.array(embedding_response["results"][0]["embedding"])
                elif isinstance(embedding_response, list):
                    embedding = np.array(embedding_response[0])
                else:
                    raise ValueError(f"Unexpected embedding response type: {type(embedding_response)}")

                titles.append(title)
                bodies.append(body)
                questions_list.append(json.dumps(questions, ensure_ascii=False))
                embeddings_list.append(embedding.tolist())
                # Store metadata as a dict object, not a JSON string, for proper JSON field filtering
                metadata_list.append(metadata)

            except Exception as e:
                logger.error(f"Error processing document {idx}: {e}")
                continue

        if titles:
            logger.info(f"Preparing to insert {len(titles)} documents")

            self.collection.load()
            
            for i in range(0, len(titles), batch_size):
                batch_end = min(i + batch_size, len(titles))
                
                batch_data = [
                    titles[i:batch_end],
                    bodies[i:batch_end],
                    questions_list[i:batch_end],
                    embeddings_list[i:batch_end],
                    metadata_list[i:batch_end],
                ]
                
                self.collection.insert(batch_data)

            self.collection.flush()
            logger.info("Data insertion completed and flushed")
            return len(titles)
        else:
            logger.warning("No documents to insert")
            return 0

    def search(
        self,
        query: str,
        top_k: int = 3,
        filter_dict: Optional[Dict[str, str]] = None
    ) -> List[Dict[str, Any]]:
        """Search for documents with optional dynamic filtering."""
        logger.info(f"Search: query='{query}', filters={filter_dict}, top_k={top_k}")

        embedding_response = self.model.embed_documents(texts=[query])
        
        if isinstance(embedding_response, dict):
            query_embedding = np.array(embedding_response["results"][0]["embedding"])
        elif isinstance(embedding_response, list):
            query_embedding = np.array(embedding_response[0])
        else:
            raise ValueError(f"Unexpected embedding response type: {type(embedding_response)}")

        query_embedding = np.asarray(query_embedding).flatten()

        if self.collection is None:
            self.collection = Collection(self.collection_name)
        
        self.collection.load()

        filter_expr = None
        if filter_dict:
            filter_parts = []
            for key, value in filter_dict.items():
                # Escape double quotes in the value to prevent syntax errors
                escaped_value = value.replace('"', '\\"')
                
                # Support both scalar values and array values
                # Try both equality (for scalar) and array containment (for arrays)
                # Using OR to match either case: scalar match OR array contains
                filter_part = f'(metadata_json["{key}"] == "{escaped_value}" || ARRAY_CONTAINS(metadata_json["{key}"], "{escaped_value}"))'
                filter_parts.append(filter_part)
            
            if len(filter_parts) > 1:
                filter_expr = ' && '.join(filter_parts)
            else:
                filter_expr = filter_parts[0]
            
            logger.info(f"Applying filter: {filter_expr}")

        search_params = {
            "metric_type": "COSINE",
            "params": {"nprobe": 10}
        }

        results = self.collection.search(
            data=[query_embedding.tolist()],
            anns_field="embedding",
            param=search_params,
            limit=top_k,
            expr=filter_expr,
            output_fields=["title", "body", "questions", "metadata_json"]
        )

        formatted_results = []
        for hit in results[0]:
            metadata_json = hit.entity.get("metadata_json")
            result = {
                "score": float(hit.score),
                "title": hit.entity.get("title"),
                "body": hit.entity.get("body"),
                "questions": json.loads(hit.entity.get("questions")),
                "metadata": metadata_json,
            }
            formatted_results.append(result)

        return formatted_results

    def list_collections(self) -> List[str]:
        """List all collections in Milvus."""
        return utility.list_collections()

    def disconnect(self):
        """Disconnect from Milvus."""
        connections.disconnect(alias="default")


# ============================================================================
# Flask Routes
# ============================================================================

@app.route('/')
def index():
    """Render the main page."""
    return render_template('index.html')


@app.route('/api/settings', methods=['GET'])
def get_settings():
    """Get current .env settings."""
    try:
        settings = {
            'WATSONX_APIKEY': os.environ.get('WATSONX_APIKEY', ''),
            'WATSONX_PROJECT_ID': os.environ.get('WATSONX_PROJECT_ID', ''),
            'WATSONX_URL': os.environ.get('WATSONX_URL', ''),
            'MILVUS_HOST': os.environ.get('MILVUS_HOST', ''),
            'MILVUS_PORT': os.environ.get('MILVUS_PORT', ''),
            'MILVUS_USER': os.environ.get('MILVUS_USER', ''),
            'MILVUS_PASSWORD': os.environ.get('MILVUS_PASSWORD', ''),
            'OPENSEARCH_HOST': os.environ.get('OPENSEARCH_HOST', ''),
            'OPENSEARCH_PORT': os.environ.get('OPENSEARCH_PORT', ''),
            'OPENSEARCH_USER': os.environ.get('OPENSEARCH_USER', ''),
            'OPENSEARCH_PASSWORD': os.environ.get('OPENSEARCH_PASSWORD', ''),
            'EMBEDDING_MODEL': os.environ.get('EMBEDDING_MODEL', ''),
        }
        return jsonify(settings)
    except Exception as e:
        logger.error(f"Error getting settings: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/settings', methods=['POST'])
def update_settings():
    """Update .env settings."""
    try:
        data = request.json
        env_file = '.env'
        
        for key, value in data.items():
            os.environ[key] = value
            set_key(env_file, key, value)
        
        return jsonify({'success': True, 'message': 'Settings updated successfully'})
    except Exception as e:
        logger.error(f"Error updating settings: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/collections', methods=['GET'])
def list_collections():
    """List all Milvus collections."""
    try:
        rag = MilvusKnowledgeBaseRAG()
        collections = rag.list_collections()
        rag.disconnect()
        return jsonify({'collections': collections})
    except Exception as e:
        logger.error(f"Error listing collections: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/ingest', methods=['POST'])
def ingest_data():
    """Ingest data from uploaded TXT file."""
    try:
        # Check if file is present
        if 'file' not in request.files:
            return jsonify({'error': 'No file provided'}), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400
        
        if not allowed_file(file.filename):
            return jsonify({'error': 'Invalid file type. Only TXT files are allowed'}), 400
        
        # Get form data
        collection_name = request.form.get('collection_name', 'bb_knowledge')
        drop_existing = request.form.get('drop_existing', 'false').lower() == 'true'
        
        # Save uploaded file
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        
        # Convert TXT to JSON
        logger.info(f"Converting {filename} to JSON...")
        documents = parse_knowledge_base(filepath)
        logger.info(f"Parsed {len(documents)} documents")
        
        # Ingest into Milvus
        logger.info(f"Ingesting into collection: {collection_name}")
        rag = MilvusKnowledgeBaseRAG(collection_name=collection_name)
        rag.create_collection(drop_existing=drop_existing)
        num_ingested = rag.ingest_data(documents)
        rag.disconnect()
        
        # Clean up temp file
        os.remove(filepath)
        
        return jsonify({
            'success': True,
            'message': f'Successfully ingested {num_ingested} documents into {collection_name}',
            'num_documents': num_ingested
        })
    
    except Exception as e:
        logger.error(f"Error during ingestion: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/api/search', methods=['POST'])
def search_documents():
    """Search documents in Milvus collection."""
    try:
        data = request.json
        
        collection_name = data.get('collection_name')
        query = data.get('query')
        top_k = int(data.get('top_k', 3))
        filters = data.get('filters', [])
        
        if not collection_name:
            return jsonify({'error': 'Collection name is required'}), 400
        
        if not query:
            return jsonify({'error': 'Search query is required'}), 400
        
        # Convert filters list to dictionary
        filter_dict = {}
        for f in filters:
            key = f.get('key', '').strip()
            value = f.get('value', '').strip()
            if key and value:
                filter_dict[key] = value
        
        # Perform search
        rag = MilvusKnowledgeBaseRAG(collection_name=collection_name)
        results = rag.search(query=query, top_k=top_k, filter_dict=filter_dict if filter_dict else None)
        rag.disconnect()
        
        return jsonify({
            'success': True,
            'results': results,
            'num_results': len(results)
        })
    
    except Exception as e:
        logger.error(f"Error during search: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/health')
def health():
    """Health check endpoint."""
    return jsonify({'status': 'healthy'})


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8080))
    app.run(host='0.0.0.0', port=port, debug=False)

# Made with Bob
