#!/usr/bin/env python3
"""
Complete Knowledge Base Pipeline - Convert and Ingest to Milvus
================================================================

This script combines two functionalities:
1. Convert knowledge base text files to JSON format
2. Ingest JSON documents into Milvus with dynamic filtering support

Works with knowledge base documents in markdown format and converts them
into JSON documents that are then ingested into Milvus for semantic search.

Features:
- Parse knowledge base text files with markdown structure
- Convert to JSON format with title, body, questions, and metadata
- Ingest into Milvus with WatsonX.ai embeddings
- Support dynamic filtering on ANY metadata field
- Compatible with WatsonX Orchestrate knowledge base integration

Requirements:
    pip install pymilvus ibm-watsonx-ai numpy python-dotenv

Usage:
    # Full pipeline: convert and ingest
    python pipeline_ingestion.py --input-file data/produto_conta.txt --ingest
    
    # Only convert to JSON
    python pipeline_ingestion.py --input-file data/produto_conta.txt --output output.json
    
    # Only ingest existing JSON
    python pipeline_ingestion.py --ingest --json-file output.json
    
    # Search with filters (testing)
    python pipeline_ingestion.py --search "Como abrir conta?" --filter publico=pf
    
    # Show collection stats
    python pipeline_ingestion.py --stats

Examples:
    # Convert and ingest conta knowledge base
    python pipeline_ingestion.py --input-file pipelines/data/produto_conta_24032026.txt --ingest --collection-name bb_conta_knowledge
    
    # Convert and ingest PIX knowledge base
    python pipeline_ingestion.py --input-file pipelines/data/produto_pix_25032026.txt --ingest --collection-name bb_pix_knowledge
    
    # Search with multiple filters
    python pipeline_ingestion.py --search "Como enviar PIX?" --filter tema=pix --filter publico=pf --collection-name bb_pix_knowledge
"""

import argparse
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from dotenv import load_dotenv
from ibm_watsonx_ai import Credentials
from ibm_watsonx_ai.foundation_models import Embeddings
from pymilvus import (
    Collection,
    CollectionSchema,
    DataType,
    FieldSchema,
    connections,
    utility,
)

# Configure logging
logger = logging.getLogger(__name__)

# Load .env from the pipelines directory
_script_dir = os.path.dirname(os.path.abspath(__file__))
_pipelines_dir = os.path.dirname(_script_dir)
_env_path = os.path.join(_pipelines_dir, '.env')
load_dotenv(_env_path)


# ============================================================================
# PART 1: Knowledge Base Text to JSON Conversion
# ============================================================================

def parse_yaml_metadata(yaml_text: str) -> Dict[str, Any]:
    """
    Parse simple YAML metadata without requiring PyYAML library.
    
    Args:
        yaml_text: YAML formatted text
        
    Returns:
        Dictionary with parsed metadata
    """
    metadata = {}
    lines = yaml_text.strip().split('\n')
    
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#'):
            continue
            
        # Handle key: value pairs
        if ':' in line:
            key, value = line.split(':', 1)
            key = key.strip()
            value = value.strip()
            
            # Remove quotes
            if value.startswith("'") and value.endswith("'"):
                value = value[1:-1]
            elif value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
            
            # Handle lists [item1, item2]
            if value.startswith('[') and value.endswith(']'):
                value = value[1:-1]
                items = [item.strip().strip("'\"") for item in value.split(',')]
                metadata[key] = items
            # Handle empty values
            elif not value or value == '[]':
                metadata[key] = []
            else:
                metadata[key] = value
    
    return metadata


def parse_chunk(chunk_text: str) -> Dict[str, Any] | None:
    """
    Parse a single chunk and extract all fields.
    
    Args:
        chunk_text: Text content of a single chunk
        
    Returns:
        Dictionary with parsed chunk data or None if parsing fails
    """
    # Extract Chunk ID and title
    title_match = re.search(r'^#\s+Chunk ID\s+(.+)$', chunk_text, re.MULTILINE)
    if not title_match:
        return None
    
    title = title_match.group(1).strip()
    
    # Extract metadata fields (Assunto, Tema, Subtema, Ação/intenção)
    assunto_match = re.search(r'^Assunto:\s*(.+)$', chunk_text, re.MULTILINE)
    tema_match = re.search(r'^Tema:\s*(.+)$', chunk_text, re.MULTILINE)
    subtema_match = re.search(r'^Subtema:\s*(.+)$', chunk_text, re.MULTILINE)
    acao_match = re.search(r'^Ação/intenção:\s*(.+)$', chunk_text, re.MULTILINE)
    
    # Extract Conteúdo Principal
    conteudo_match = re.search(
        r'##\s+Conteúdo Principal:\s*\n(.*?)(?=\n###\s+(?:Regras|Exceções|Como o usuário pode perguntar):|####\s+Metadados:|\Z)',
        chunk_text,
        re.DOTALL
    )
    conteudo_principal = conteudo_match.group(1).strip() if conteudo_match else ""
    
    # Extract Regras (optional section)
    regras_match = re.search(
        r'###\s+Regras:\s*\n(.*?)(?=\n###\s+(?:Exceções|Como o usuário pode perguntar):|####\s+Metadados:|\Z)',
        chunk_text,
        re.DOTALL
    )
    regras = regras_match.group(1).strip() if regras_match else ""
    
    # Extract Exceções (optional section)
    excecoes_match = re.search(
        r'###\s+Exceções:\s*\n(.*?)(?=\n###\s+Como o usuário pode perguntar:|####\s+Metadados:|\Z)',
        chunk_text,
        re.DOTALL
    )
    excecoes = excecoes_match.group(1).strip() if excecoes_match else ""
    
    # Extract Como o usuário pode perguntar
    perguntas_match = re.search(
        r'###\s+Como o usuário pode perguntar:\s*\n(.*?)(?=\n####\s+Metadados:|\Z)',
        chunk_text,
        re.DOTALL
    )
    perguntas = perguntas_match.group(1).strip() if perguntas_match else ""
    perguntas_list = [p.strip() for p in perguntas.split('\n') if p.strip()]
    
    # Extract YAML metadata
    yaml_match = re.search(
        r'####\s+Metadados:\s*\n```yaml\s*\n(.*?)\n```',
        chunk_text,
        re.DOTALL
    )
    
    yaml_metadata = {}
    if yaml_match:
        yaml_metadata = parse_yaml_metadata(yaml_match.group(1))
    
    # Build body content
    body_parts = []
    
    if conteudo_principal:
        body_parts.append(f"## Conteúdo Principal:\n\n{conteudo_principal}")
    
    if regras:
        body_parts.append(f"### Regras:\n\n{regras}")
    
    if excecoes:
        body_parts.append(f"### Exceções:\n\n{excecoes}")
    
    body = "\n\n".join(body_parts)
    
    # Build the final document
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
    """
    Parse a knowledge base text file and convert it to a list of JSON documents.
    
    Args:
        file_path: Path to the knowledge base text file
        
    Returns:
        List of dictionaries representing each chunk as a JSON document
    """
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Split by chunk ID pattern to get all chunks including the first one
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


def save_json_documents(documents: List[Dict[str, Any]], output_path: str, pretty: bool = True):
    """
    Save the list of documents to a JSON file.
    
    Args:
        documents: List of document dictionaries
        output_path: Path to save the JSON file
        pretty: If True, format JSON with indentation
    """
    with open(output_path, 'w', encoding='utf-8') as f:
        if pretty:
            json.dump(documents, f, ensure_ascii=False, indent=2)
        else:
            json.dump(documents, f, ensure_ascii=False)
    
    print(f"✓ Successfully saved {len(documents)} documents to {output_path}")


# ============================================================================
# PART 2: Milvus Ingestion with Dynamic Filtering
# ============================================================================

class MilvusKnowledgeBaseRAG:
    """RAG system for knowledge base ingestion with dynamic filtering support.
    
    This implementation supports filtering on ANY metadata field during inference,
    compatible with WatsonX Orchestrate dynamic knowledge bases.
    """

    def __init__(
        self,
        collection_name: str = "bb_knowledge",
        host: Optional[str] = None,
        port: Optional[int] = None,
        user: Optional[str] = None,
        password: Optional[str] = None,
        watsonx_url: Optional[str] = None,
        watsonx_apikey: Optional[str] = None,
        watsonx_project_id: Optional[str] = None,
        embedding_model: Optional[str] = None,
    ):
        """
        Initialize the Milvus RAG system with WatsonX.ai embeddings.

        Args:
            collection_name: Name of the Milvus collection
            host: Milvus server host
            port: Milvus server port
            user: Milvus username (optional)
            password: Milvus password (optional)
            watsonx_url: WatsonX.ai API URL
            watsonx_apikey: WatsonX.ai API key
            watsonx_project_id: WatsonX.ai project ID
            embedding_model: WatsonX.ai embedding model ID
        """
        self.collection_name = collection_name

        # Get credentials from args or environment variables
        host = host or os.environ.get("MILVUS_HOST")
        port = port or int(os.environ.get("MILVUS_PORT", "32262"))
        user = user or os.environ.get("MILVUS_USER")
        password = password or os.environ.get("MILVUS_PASSWORD")
        watsonx_url = watsonx_url or os.environ.get("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")
        apikey = watsonx_apikey or os.environ.get("WATSONX_APIKEY")
        project_id = watsonx_project_id or os.environ.get("WATSONX_PROJECT_ID")
        embedding_model = embedding_model or os.environ.get("EMBEDDING_MODEL", "ibm/granite-embedding-278m-multilingual")

        # Validate required credentials
        if not host:
            raise ValueError("Milvus host not provided. Set MILVUS_HOST env var or pass host parameter")
        if not apikey:
            raise ValueError(
                "WatsonX API key not provided. Set WATSONX_APIKEY env var or pass watsonx_apikey parameter"
            )
        if not project_id:
            raise ValueError(
                "WatsonX project ID not provided. Set WATSONX_PROJECT_ID env var or pass watsonx_project_id parameter"
            )

        # Initialize WatsonX.ai embedding model
        logger.info(f"Initializing WatsonX.ai embedding model: {embedding_model}")
        print(f"Initializing WatsonX.ai embedding model: {embedding_model}")
        credentials = Credentials(url=watsonx_url, api_key=apikey)

        self.model = Embeddings(
            model_id=embedding_model,
            credentials=credentials,
            project_id=project_id,
        )

        # Set embedding dimension based on model
        self.embedding_dim = 768 if "278m" in embedding_model else 384
        print(f"Embedding dimension: {self.embedding_dim}")

        # Connect to Milvus
        logger.info(f"Connecting to Milvus at {host}:{port}")
        print(f"Connecting to Milvus at {host}:{port}")
        
        # Detect if this is a cloud instance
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
            logger.info("Using user/password authentication for Milvus connection")
        
        if is_cloud:
            logger.info("Cloud Milvus instance detected, using secure connection")
            print("Using secure connection for cloud Milvus instance")
        
        connections.connect(alias="default", **connection_args)
        logger.info("Connected to Milvus successfully")
        print("Connected to Milvus successfully")

        self.collection = None

    def create_collection(self, drop_existing: bool = False):
        """
        Create Milvus collection with schema supporting dynamic filtering.
        
        Schema includes:
        - 'title': Document title
        - 'body': Document body/answer
        - 'questions': JSON array of questions
        - 'embedding': Vector embeddings
        - 'metadata_json': Complete metadata as JSON (supports dynamic filtering)

        Args:
            drop_existing: If True, drop existing collection before creating
        """
        collection_exists = utility.has_collection(self.collection_name)

        if drop_existing and collection_exists:
            logger.info(f"Dropping existing collection: {self.collection_name}")
            print(f"Dropping existing collection: {self.collection_name}")
            utility.drop_collection(self.collection_name)

        if utility.has_collection(self.collection_name):
            logger.info(f"Collection {self.collection_name} already exists, loading it")
            print(f"Collection {self.collection_name} already exists")
            self.collection = Collection(self.collection_name)
            return

        # Define collection schema with fully dynamic filtering support via JSON
        logger.info("Defining collection schema with dynamic JSON filtering...")
        
        # Primary key field (auto-generated)
        id_field = FieldSchema(
            name="id",
            dtype=DataType.INT64,
            is_primary=True,
            auto_id=True,
            description="Primary key"
        )
        
        # Title field - document title
        title_field = FieldSchema(
            name="title",
            dtype=DataType.VARCHAR,
            max_length=500,
            description="Document title"
        )
        
        # Body field - document body/answer
        body_field = FieldSchema(
            name="body",
            dtype=DataType.VARCHAR,
            max_length=10000,
            description="Document body/answer content"
        )
        
        # Questions field - JSON array of questions
        questions_field = FieldSchema(
            name="questions",
            dtype=DataType.VARCHAR,
            max_length=2000,
            description="JSON array of related questions"
        )
        
        # Embedding field - vector embeddings
        embedding_field = FieldSchema(
            name="embedding",
            dtype=DataType.FLOAT_VECTOR,
            dim=self.embedding_dim,
            description="Vector embeddings for semantic search"
        )
        
        # Metadata JSON field - DYNAMIC FILTERING
        metadata_json_field = FieldSchema(
            name="metadata_json",
            dtype=DataType.JSON,
            description="Complete metadata as JSON - supports dynamic filtering on any field"
        )

        # Create schema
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
        print(f"Creating collection: {self.collection_name}")

        try:
            self.collection = Collection(
                name=self.collection_name,
                schema=schema,
                using="default"
            )
            logger.info(f"Collection {self.collection_name} created successfully")
            print(f"Collection {self.collection_name} created successfully")

            # Create index for vector field
            logger.info("Creating vector index...")
            print("Creating vector index for semantic search...")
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
            print("Vector index created successfully")
            print("\n✓ Collection ready for dynamic filtering on ANY metadata field via JSON")

        except Exception as e:
            logger.error(f"Failed to create collection: {e}", exc_info=True)
            raise

    def ingest_data(
        self,
        json_file: str,
        batch_size: int = 100,
    ):
        """
        Ingest documents from JSON file.

        Args:
            json_file: Path to JSON file containing documents
            batch_size: Number of documents to insert per batch
        """
        logger.info(f"Loading data from: {json_file}")
        print(f"Loading data from: {json_file}")

        if not os.path.exists(json_file):
            logger.error(f"File not found: {json_file}")
            print(f"ERROR - File not found: {json_file}")
            print(f"Current working directory: {os.getcwd()}")
            print(f"Absolute path would be: {os.path.abspath(json_file)}")
            return

        # Load JSON data
        with open(json_file, "r", encoding="utf-8") as f:
            documents = json.load(f)

        logger.info(f"Found {len(documents)} documents to ingest")
        print(f"Found {len(documents)} documents to ingest")

        # Prepare data for insertion
        titles = []
        bodies = []
        questions_list = []
        embeddings_list = []
        metadata_list = []

        print("Processing documents and generating embeddings...")
        for idx, doc in enumerate(documents, 1):
            try:
                title = doc.get("title", "")
                body = doc.get("body", "")
                questions = doc.get("questions", [])
                metadata = doc.get("metadata", {})

                if not title or not body:
                    logger.warning(f"Document {idx} missing title or body, skipping...")
                    continue

                # Create searchable text combining title, body, and questions
                searchable_text = f"{title}\n\n{body}\n\n" + "\n".join(questions)

                logger.debug(f"Generating embedding for document {idx}: {title[:50]}...")
                
                # Generate embedding
                embedding_response = self.model.embed_documents(texts=[searchable_text])
                
                # Extract embedding from response
                if isinstance(embedding_response, dict):
                    embedding = np.array(embedding_response["results"][0]["embedding"])
                elif isinstance(embedding_response, list):
                    embedding = np.array(embedding_response[0])
                else:
                    raise ValueError(f"Unexpected embedding response type: {type(embedding_response)}")

                # Store data
                titles.append(title)
                bodies.append(body)
                questions_list.append(json.dumps(questions, ensure_ascii=False))
                embeddings_list.append(embedding.tolist())
                metadata_list.append(json.dumps(metadata, ensure_ascii=False))

                if idx % 10 == 0:
                    print(f"Processed {idx}/{len(documents)} documents...")

            except Exception as e:
                logger.error(f"Error processing document {idx}: {e}", exc_info=True)
                print(f"Error processing document {idx}: {e}")
                continue

        # Insert data in batches
        if titles:
            logger.info(f"Preparing to insert {len(titles)} documents")
            print(f"\nInserting {len(titles)} documents into Milvus...")

            try:
                # Load collection before insertion
                self.collection.load()
                
                # Insert in batches
                for i in range(0, len(titles), batch_size):
                    batch_end = min(i + batch_size, len(titles))
                    logger.debug(f"Inserting batch {i//batch_size + 1}: items {i} to {batch_end}")
                    
                    batch_data = [
                        titles[i:batch_end],
                        bodies[i:batch_end],
                        questions_list[i:batch_end],
                        embeddings_list[i:batch_end],
                        metadata_list[i:batch_end],
                    ]
                    
                    self.collection.insert(batch_data)
                    
                    if (i + batch_size) % 100 == 0:
                        print(f"Inserted {min(i + batch_size, len(titles))}/{len(titles)} documents...")

                # Flush to ensure data is persisted
                self.collection.flush()
                logger.info("Data insertion completed and flushed")
                print(f"\n✓ Successfully inserted {len(titles)} documents")
                print("\n📝 Collection ready for use with dynamic JSON filtering")

            except Exception as e:
                logger.error(f"Data insertion failed: {e}", exc_info=True)
                raise
        else:
            logger.warning("No documents to insert")
            print("No documents to insert")

    def search(
        self,
        query: str,
        top_k: int = 3,
        filter_dict: Optional[Dict[str, str]] = None
    ) -> List[Dict[str, Any]]:
        """
        Search for documents with optional dynamic filtering on any metadata field.

        Args:
            query: Search query
            top_k: Number of results to return
            filter_dict: Dictionary of metadata fields to filter by

        Returns:
            List of matching documents with scores
        """
        logger.info(f"Search: query='{query}', filters={filter_dict}, top_k={top_k}")

        # Generate query embedding
        logger.debug(f"Generating embedding for query: {query}")
        try:
            embedding_response = self.model.embed_documents(texts=[query])
            
            if isinstance(embedding_response, dict):
                query_embedding = np.array(embedding_response["results"][0]["embedding"])
            elif isinstance(embedding_response, list):
                query_embedding = np.array(embedding_response[0])
            else:
                raise ValueError(f"Unexpected embedding response type: {type(embedding_response)}")

            query_embedding = np.asarray(query_embedding).flatten()
        except Exception as e:
            logger.error(f"Failed to generate query embedding: {e}", exc_info=True)
            raise

        # Load collection
        if self.collection is None:
            self.collection = Collection(self.collection_name)
        
        self.collection.load()

        # Build filter expression using JSON field access
        filter_expr = None
        if filter_dict:
            filter_parts = []
            for key, value in filter_dict.items():
                filter_part = f'(ARRAY_CONTAINS(metadata_json["{key}"], "{value}") or metadata_json["{key}"] == "{value}")'
                filter_parts.append(filter_part)
            
            if len(filter_parts) > 1:
                filter_expr = ' and '.join(filter_parts)
            else:
                filter_expr = filter_parts[0]
            
            logger.info(f"Applying filter: {filter_expr}")
            print(f"Applying JSON filter: {filter_expr}")

        # Define search parameters
        search_params = {
            "metric_type": "COSINE",
            "params": {"nprobe": 10}
        }

        # Execute search
        logger.debug(f"Executing search with top_k={top_k}")
        try:
            results = self.collection.search(
                data=[query_embedding.tolist()],
                anns_field="embedding",
                param=search_params,
                limit=top_k,
                expr=filter_expr,
                output_fields=["title", "body", "questions", "metadata_json"]
            )
            logger.info(f"Search returned {len(results[0])} results")
        except Exception as e:
            logger.error(f"Search failed: {e}", exc_info=True)
            raise

        # Format results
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

    def get_collection_stats(self) -> Dict[str, Any]:
        """Get statistics about the collection."""
        if not utility.has_collection(self.collection_name):
            return {"exists": False}

        try:
            collection = Collection(self.collection_name)
            collection.load()
            
            num_entities = collection.num_entities
            
            return {
                "exists": True,
                "name": self.collection_name,
                "num_documents": num_entities,
                "embedding_dimension": self.embedding_dim,
                "supports_filtering": True,
                "filter_type": "dynamic_json",
                "filterable_fields": "ANY metadata field"
            }
        except Exception as e:
            logger.error(f"Failed to get collection stats: {e}", exc_info=True)
            raise

    def disconnect(self):
        """Disconnect from Milvus."""
        logger.info("Disconnecting from Milvus...")
        connections.disconnect(alias="default")
        logger.info("Disconnected from Milvus")


# ============================================================================
# MAIN CLI
# ============================================================================

def main():
    """Main function for CLI usage."""
    parser = argparse.ArgumentParser(
        description="Complete Knowledge Base Pipeline - Convert and Ingest to Milvus"
    )
    
    # Input/Output options
    parser.add_argument(
        "--input-file",
        type=str,
        help="Path to input knowledge base text file (for conversion)",
    )
    parser.add_argument(
        "-o", "--output",
        type=str,
        help="Path to output JSON file (default: same as input file with .json extension)",
    )
    parser.add_argument(
        "--json-file",
        type=str,
        help="Path to JSON file for ingestion (if already converted)",
    )
    
    # Actions
    parser.add_argument(
        "--ingest",
        action="store_true",
        help="Ingest data into Milvus (converts first if --input-file provided)",
    )
    parser.add_argument(
        "--search",
        type=str,
        help="Search query (for testing)",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Show collection statistics",
    )
    
    # Milvus options
    parser.add_argument(
        "--collection-name",
        type=str,
        default="bb_knowledge",
        help="Milvus collection name (default: bb_knowledge)",
    )
    parser.add_argument(
        "--drop-existing",
        action="store_true",
        help="Drop existing collection before ingesting",
    )
    
    # Search options
    parser.add_argument(
        "--filter",
        type=str,
        action="append",
        help="Filter by metadata field (format: key=value). Can be used multiple times.",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=3,
        help="Number of results to return (default: 3)",
    )
    
    # Other options
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Save JSON in compact format (no indentation)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging",
    )

    args = parser.parse_args()

    # Configure logging
    if args.debug:
        logging.basicConfig(
            level=logging.DEBUG,
            format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        )
    else:
        logging.basicConfig(
            level=logging.INFO,
            format="%(levelname)s - %(message)s",
        )

    # ========================================================================
    # STEP 1: Convert text to JSON (if input file provided)
    # ========================================================================
    json_file_to_use = args.json_file
    
    if args.input_file:
        print(f"\n=== Step 1: Converting knowledge base to JSON ===")
        print(f"Input file: {args.input_file}")
        
        if not os.path.exists(args.input_file):
            print(f"❌ Error: Input file not found: {args.input_file}")
            return
        
        try:
            documents = parse_knowledge_base(args.input_file)
            print(f"✓ Parsed {len(documents)} documents from knowledge base")
            
            # Determine output file path
            if args.output:
                output_file = args.output
            else:
                # Generate output filename: same as input but with .json extension
                input_path = Path(args.input_file)
                output_file = str(input_path.with_suffix('.json'))
            
            print(f"Output file: {output_file}")
            
            # Save to JSON
            save_json_documents(documents, output_file, pretty=not args.compact)
            json_file_to_use = output_file
            
        except Exception as e:
            import traceback
            print(f"❌ Error during conversion: {e}")
            traceback.print_exc()
            return
    
    # ========================================================================
    # STEP 2: Ingest into Milvus (if --ingest flag provided)
    # ========================================================================
    if args.ingest:
        if not json_file_to_use:
            print("❌ Error: No JSON file specified. Use --input-file or --json-file")
            return
        
        print(f"\n=== Step 2: Ingesting into Milvus ===")
        
        try:
            rag = MilvusKnowledgeBaseRAG(collection_name=args.collection_name)
            rag.create_collection(drop_existing=args.drop_existing)
            rag.ingest_data(json_file=json_file_to_use)
            print("\n✓ Pipeline completed successfully")
            rag.disconnect()
        except Exception as e:
            print(f"\n❌ Error during ingestion: {e}")
        return
    
    # ========================================================================
    # Other operations (search, stats)
    # ========================================================================
    if args.search or args.stats:
        try:
            rag = MilvusKnowledgeBaseRAG(collection_name=args.collection_name)
        except Exception as e:
            print(f"\n❌ Error initializing system: {e}")
            return
        
        try:
            # Show stats
            if args.stats:
                stats = rag.get_collection_stats()
                print("\n=== Collection Statistics ===")
                print(json.dumps(stats, indent=2, ensure_ascii=False))
                return
            
            # Search
            if args.search:
                print(f"\n=== Searching: '{args.search}' ===")
                
                # Parse filters
                filter_dict = None
                if args.filter:
                    filter_dict = {}
                    for f in args.filter:
                        if '=' in f:
                            key, value = f.split('=', 1)
                            filter_dict[key.strip()] = value.strip()
                    print(f"Filters: {filter_dict}")
                print()
                
                results = rag.search(
                    query=args.search,
                    top_k=args.top_k,
                    filter_dict=filter_dict
                )
                
                if not results:
                    print("No results found")
                    return
                
                for idx, result in enumerate(results, 1):
                    print(f"\n--- Result {idx} (Score: {result['score']:.4f}) ---")
                    print(f"Title: {result['title']}")
                    
                    metadata = result.get('metadata', {})
                    if isinstance(metadata, str):
                        metadata = json.loads(metadata)
                    
                    print(f"Metadata: {json.dumps(metadata, ensure_ascii=False, indent=2)}")
                    print(f"\nBody:\n{result['body'][:200]}...")
                    print(f"\nQuestions: {', '.join(result['questions'][:2])}")
                    print("-" * 60)
        
        finally:
            rag.disconnect()
        return
    
    # If no action specified, show help
    if not args.input_file:
        parser.print_help()


if __name__ == "__main__":
    main()

# Made with Bob