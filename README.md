# Milvus Knowledge Base Web Application

A Flask-based web application for managing Milvus knowledge base ingestion and document search, built with IBM Carbon Design System.

## Features

- **Settings Configuration**: Edit environment variables through a modal interface
- **Data Ingestion**: Upload TXT files, convert to JSON, and ingest into Milvus collections
- **Document Search**: Search documents with dynamic filtering and metadata-based queries
- **IBM Carbon Design**: Modern, accessible UI using IBM's design system
- **Docker Support**: Containerized deployment for local and cloud environments
- **IBM Cloud Code Engine**: Ready for deployment on IBM Cloud

## Architecture

The application consists of:
- **Backend**: Flask REST API with Milvus and WatsonX.ai integration
- **Frontend**: IBM Carbon Design System components
- **Database**: Milvus vector database for semantic search
- **Embeddings**: IBM WatsonX.ai Granite embedding model

## Prerequisites

- Python 3.11+
- Docker (for containerized deployment)
- IBM Cloud account (for Code Engine deployment)
- Access to:
  - IBM WatsonX.ai (API key and project ID)
  - Milvus database instance
  - (Optional) OpenSearch instance

## Installation

### Local Development

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd Pipeline\ Ingestion
   ```

2. **Create virtual environment**
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**
   
   Edit the `.env` file with your credentials:
   ```env
   WATSONX_APIKEY=your_api_key
   WATSONX_PROJECT_ID=your_project_id
   WATSONX_URL=https://us-south.ml.cloud.ibm.com
   
   MILVUS_HOST=your_milvus_host
   MILVUS_PORT=32262
   MILVUS_USER=your_username
   MILVUS_PASSWORD=your_password
   
   OPENSEARCH_HOST=your_opensearch_host
   OPENSEARCH_PORT=9200
   OPENSEARCH_USER=your_username
   OPENSEARCH_PASSWORD=your_password
   
   EMBEDDING_MODEL=ibm/granite-embedding-278m-multilingual
   ```

5. **Run the application**
   ```bash
   python app.py
   ```

6. **Access the application**
   
   Open your browser and navigate to: `http://localhost:8080`

## Docker Deployment

### Build Docker Image

```bash
docker build -t milvus-knowledge-base:latest .
```

### Run Docker Container

```bash
docker run -d \
  --name milvus-kb-app \
  -p 8080:8080 \
  -e WATSONX_APIKEY=your_api_key \
  -e WATSONX_PROJECT_ID=your_project_id \
  -e WATSONX_URL=https://us-south.ml.cloud.ibm.com \
  -e MILVUS_HOST=your_milvus_host \
  -e MILVUS_PORT=32262 \
  -e MILVUS_USER=your_username \
  -e MILVUS_PASSWORD=your_password \
  -e EMBEDDING_MODEL=ibm/granite-embedding-278m-multilingual \
  milvus-knowledge-base:latest
```

### Using Docker Compose

Create a `docker-compose.yml` file:

```yaml
version: '3.8'

services:
  app:
    build: .
    ports:
      - "8080:8080"
    environment:
      - WATSONX_APIKEY=${WATSONX_APIKEY}
      - WATSONX_PROJECT_ID=${WATSONX_PROJECT_ID}
      - WATSONX_URL=${WATSONX_URL}
      - MILVUS_HOST=${MILVUS_HOST}
      - MILVUS_PORT=${MILVUS_PORT}
      - MILVUS_USER=${MILVUS_USER}
      - MILVUS_PASSWORD=${MILVUS_PASSWORD}
      - EMBEDDING_MODEL=${EMBEDDING_MODEL}
    restart: unless-stopped
```

Run with:
```bash
docker-compose up -d
```

## IBM Cloud Code Engine Deployment

### Prerequisites

1. Install IBM Cloud CLI:
   ```bash
   curl -fsSL https://clis.cloud.ibm.com/install/linux | sh
   ```

2. Install Code Engine plugin:
   ```bash
   ibmcloud plugin install code-engine
   ```

3. Login to IBM Cloud:
   ```bash
   ibmcloud login
   ibmcloud target -r us-south -g Default
   ```

### Deployment Steps

1. **Create a Code Engine project**
   ```bash
   ibmcloud ce project create --name milvus-kb-project
   ibmcloud ce project select --name milvus-kb-project
   ```

2. **Create secrets for credentials**
   ```bash
   # WatsonX credentials
   ibmcloud ce secret create --name watsonx-credentials \
     --from-literal apikey=YOUR_API_KEY \
     --from-literal project_id=YOUR_PROJECT_ID
   
   # Milvus credentials
   ibmcloud ce secret create --name milvus-credentials \
     --from-literal host=YOUR_MILVUS_HOST \
     --from-literal port=32262 \
     --from-literal user=YOUR_USERNAME \
     --from-literal password=YOUR_PASSWORD
   
   # OpenSearch credentials (optional)
   ibmcloud ce secret create --name opensearch-credentials \
     --from-literal host=YOUR_OPENSEARCH_HOST \
     --from-literal port=9200 \
     --from-literal user=YOUR_USERNAME \
     --from-literal password=YOUR_PASSWORD
   ```

3. **Build and push container image**
   ```bash
   # Login to IBM Cloud Container Registry
   ibmcloud cr login
   
   # Create namespace (if not exists)
   ibmcloud cr namespace-add milvus-kb
   
   # Build and push image
   docker build -t us.icr.io/milvus-kb/milvus-knowledge-base:latest .
   docker push us.icr.io/milvus-kb/milvus-knowledge-base:latest
   ```

4. **Deploy application**
   ```bash
   ibmcloud ce application create \
     --name milvus-kb-app \
     --image us.icr.io/milvus-kb/milvus-knowledge-base:latest \
     --port 8080 \
     --min-scale 1 \
     --max-scale 5 \
     --cpu 1 \
     --memory 2G \
     --env-from-secret watsonx-credentials \
     --env-from-secret milvus-credentials \
     --env-from-secret opensearch-credentials \
     --env WATSONX_URL=https://us-south.ml.cloud.ibm.com \
     --env EMBEDDING_MODEL=ibm/granite-embedding-278m-multilingual
   ```

5. **Get application URL**
   ```bash
   ibmcloud ce application get --name milvus-kb-app
   ```

### Update Deployment

```bash
# Update with new image
ibmcloud ce application update \
  --name milvus-kb-app \
  --image us.icr.io/milvus-kb/milvus-knowledge-base:latest
```

## Usage

### Data Ingestion

1. Navigate to the **Data Ingestion** tab
2. Enter a collection name (e.g., `bb_knowledge`)
3. Upload a TXT file containing knowledge base documents
4. Optionally check "Delete collection if it already exists"
5. Click **Ingest Data**

The application will:
- Convert the TXT file to JSON format
- Generate embeddings using WatsonX.ai
- Ingest documents into Milvus

### Document Search

1. Navigate to the **Document Search** tab
2. Select a collection from the dropdown
3. Enter your search query
4. Set the maximum number of results
5. (Optional) Add filters using key-value pairs
6. Click **Search**

Results will be displayed in a grid with:
- Relevance score
- Document title
- Document body (preview)
- Metadata fields

### Settings Configuration

1. Click the gear icon in the top-right corner
2. Edit environment variables as needed
3. Click **Save**

Note: Changes to settings require application restart to take effect.

## API Endpoints

### GET `/`
Main application interface

### GET `/api/settings`
Get current environment settings

### POST `/api/settings`
Update environment settings

**Request Body:**
```json
{
  "WATSONX_APIKEY": "new_api_key",
  "MILVUS_HOST": "new_host",
  ...
}
```

### GET `/api/collections`
List all Milvus collections

**Response:**
```json
{
  "collections": ["collection1", "collection2"]
}
```

### POST `/api/ingest`
Ingest data from uploaded file

**Form Data:**
- `file`: TXT file to ingest
- `collection_name`: Target collection name
- `drop_existing`: Boolean to drop existing collection

**Response:**
```json
{
  "success": true,
  "message": "Successfully ingested 50 documents",
  "num_documents": 50
}
```

### POST `/api/search`
Search documents in collection

**Request Body:**
```json
{
  "collection_name": "bb_knowledge",
  "query": "Como abrir conta?",
  "top_k": 5,
  "filters": [
    {"key": "tema", "value": "conta"},
    {"key": "publico", "value": "pf"}
  ]
}
```

**Response:**
```json
{
  "success": true,
  "results": [
    {
      "score": 0.9234,
      "title": "Document Title",
      "body": "Document content...",
      "questions": ["Question 1", "Question 2"],
      "metadata": {"tema": "conta", "publico": "pf"}
    }
  ],
  "num_results": 5
}
```

### GET `/health`
Health check endpoint

**Response:**
```json
{
  "status": "healthy"
}
```

## File Structure

```
Pipeline Ingestion/
├── app.py                      # Flask application
├── pipeline_ingestion.py       # Original CLI script
├── templates/
│   └── index.html             # Main UI template
├── requirements.txt           # Python dependencies
├── Dockerfile                 # Docker configuration
├── .dockerignore             # Docker ignore rules
├── deploy-code-engine.yaml   # Code Engine deployment config
├── .env                      # Environment variables
└── README.md                 # This file
```

## Troubleshooting

### Connection Issues

**Problem**: Cannot connect to Milvus
- Verify `MILVUS_HOST` and `MILVUS_PORT` are correct
- Check network connectivity
- Ensure credentials are valid

**Problem**: WatsonX.ai authentication fails
- Verify `WATSONX_APIKEY` is valid
- Check `WATSONX_PROJECT_ID` is correct
- Ensure API key has proper permissions

### Ingestion Issues

**Problem**: File upload fails
- Check file size (max 50MB)
- Ensure file is in TXT format
- Verify file encoding is UTF-8

**Problem**: Embedding generation fails
- Check WatsonX.ai credentials
- Verify embedding model is available
- Check network connectivity

### Search Issues

**Problem**: No results returned
- Verify collection exists and has data
- Check search query syntax
- Review filter criteria

## Performance Optimization

### For Large Datasets

1. **Batch Size**: Adjust batch size in ingestion (default: 100)
2. **Workers**: Increase gunicorn workers for production
3. **Memory**: Allocate more memory for large collections
4. **Indexing**: Ensure proper Milvus indexing

### Production Settings

```bash
# Increase workers and threads
gunicorn --bind 0.0.0.0:8080 \
  --workers 4 \
  --threads 8 \
  --timeout 300 \
  --worker-class gthread \
  app:app
```

## Security Considerations

1. **Environment Variables**: Never commit `.env` file to version control
2. **API Keys**: Use secrets management in production
3. **HTTPS**: Always use HTTPS in production
4. **Authentication**: Consider adding authentication layer
5. **Input Validation**: Application validates file types and sizes

## License

[Your License Here]

## Support

For issues and questions:
- Create an issue in the repository
- Contact: [Your Contact Information]

## Contributing

Contributions are welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Submit a pull request

## Acknowledgments

- IBM Carbon Design System
- IBM WatsonX.ai
- Milvus Vector Database
- Flask Framework