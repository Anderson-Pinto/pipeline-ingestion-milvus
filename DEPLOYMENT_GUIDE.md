# Milvus Knowledge Base - Deployment Guide

## Quick Start

### Local Development (Easiest)

**Linux/Mac:**
```bash
./run_local.sh
```

**Windows:**
```cmd
run_local.bat
```

**Manual:**
```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Access at: http://localhost:8080

### Docker (Recommended for Testing)

```bash
# Using Docker Compose
docker-compose up -d

# Or using Docker directly
docker build -t milvus-kb:latest .
docker run -p 8080:8080 --env-file .env milvus-kb:latest
```

### IBM Cloud Code Engine (Production)

**Automated:**
```bash
./deploy_code_engine.sh
```

**Manual Steps:**
```bash
# 1. Login to IBM Cloud
ibmcloud login
ibmcloud target -r us-south

# 2. Create project
ibmcloud ce project create --name milvus-kb-project
ibmcloud ce project select --name milvus-kb-project

# 3. Create secrets
ibmcloud ce secret create --name watsonx-credentials \
  --from-literal apikey=YOUR_KEY \
  --from-literal project_id=YOUR_PROJECT_ID

ibmcloud ce secret create --name milvus-credentials \
  --from-literal host=YOUR_HOST \
  --from-literal port=32262 \
  --from-literal user=YOUR_USER \
  --from-literal password=YOUR_PASSWORD

# 4. Build and push image
ibmcloud cr login
ibmcloud cr namespace-add milvus-kb
docker build -t us.icr.io/milvus-kb/milvus-knowledge-base:latest .
docker push us.icr.io/milvus-kb/milvus-knowledge-base:latest

# 5. Deploy application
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
  --env WATSONX_URL=https://us-south.ml.cloud.ibm.com \
  --env EMBEDDING_MODEL=ibm/granite-embedding-278m-multilingual

# 6. Get application URL
ibmcloud ce application get --name milvus-kb-app
```

## Application Features

### 1. Settings Configuration
- Click gear icon (⚙️) in top-right corner
- Edit all environment variables
- Changes saved to .env file
- Requires application restart to take effect

### 2. Data Ingestion
- **Collection Name**: Specify target Milvus collection
- **File Upload**: Upload TXT files (max 50MB)
- **Delete Option**: Checkbox to drop existing collection
- **Process**: Automatic conversion to JSON → Embedding generation → Milvus ingestion

### 3. Document Search
- **Collection Selection**: Dropdown of available collections
- **Search Query**: Natural language search
- **Top-K Results**: Number of documents to return (1-20)
- **Dynamic Filters**: Add multiple key-value filter pairs
- **Results Display**: Grid layout with scores, titles, content, and metadata

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        Web Browser                          │
│                  (IBM Carbon Design UI)                     │
└────────────────────────┬────────────────────────────────────┘
                         │
                         │ HTTP/HTTPS
                         │
┌────────────────────────▼────────────────────────────────────┐
│                    Flask Application                        │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  API Endpoints                                       │  │
│  │  - /api/settings (GET/POST)                         │  │
│  │  - /api/collections (GET)                           │  │
│  │  - /api/ingest (POST)                               │  │
│  │  - /api/search (POST)                               │  │
│  └──────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  Business Logic                                      │  │
│  │  - Text to JSON conversion                          │  │
│  │  - Embedding generation                             │  │
│  │  - Milvus operations                                │  │
│  └──────────────────────────────────────────────────────┘  │
└────────────┬──────────────────────────┬─────────────────────┘
             │                          │
             │                          │
    ┌────────▼────────┐        ┌───────▼────────┐
    │  WatsonX.ai     │        │     Milvus     │
    │  (Embeddings)   │        │  (Vector DB)   │
    └─────────────────┘        └────────────────┘
```

## File Structure

```
Pipeline Ingestion/
├── app.py                      # Main Flask application
├── pipeline_ingestion.py       # Original CLI script
├── templates/
│   └── index.html             # UI with IBM Carbon Design
├── requirements.txt           # Python dependencies
├── .env                       # Environment variables (not in git)
├── Dockerfile                 # Container definition
├── .dockerignore             # Docker ignore rules
├── docker-compose.yml        # Docker Compose configuration
├── deploy-code-engine.yaml   # Code Engine deployment config
├── deploy_code_engine.sh     # Automated deployment script
├── run_local.sh              # Local development script (Linux/Mac)
├── run_local.bat             # Local development script (Windows)
├── .gitignore                # Git ignore rules
├── README.md                 # Main documentation
└── DEPLOYMENT_GUIDE.md       # This file
```

## Environment Variables

Required variables in `.env`:

```env
# WatsonX.ai Configuration
WATSONX_APIKEY=your_api_key
WATSONX_PROJECT_ID=your_project_id
WATSONX_URL=https://us-south.ml.cloud.ibm.com

# Milvus Configuration
MILVUS_HOST=your_milvus_host
MILVUS_PORT=32262
MILVUS_USER=your_username
MILVUS_PASSWORD=your_password

# OpenSearch Configuration (Optional)
OPENSEARCH_HOST=your_opensearch_host
OPENSEARCH_PORT=9200
OPENSEARCH_USER=your_username
OPENSEARCH_PASSWORD=your_password

# Model Configuration
EMBEDDING_MODEL=ibm/granite-embedding-278m-multilingual
```

## Troubleshooting

### Port Already in Use
```bash
# Find process using port 8080
lsof -i :8080  # Mac/Linux
netstat -ano | findstr :8080  # Windows

# Kill the process or change PORT in .env
export PORT=8081
```

### Docker Build Fails
```bash
# Clear Docker cache
docker system prune -a

# Rebuild without cache
docker build --no-cache -t milvus-kb:latest .
```

### Connection to Milvus Fails
- Verify MILVUS_HOST and MILVUS_PORT
- Check network connectivity
- Ensure credentials are correct
- For cloud instances, verify secure connection settings

### WatsonX.ai Authentication Fails
- Verify WATSONX_APIKEY is valid
- Check WATSONX_PROJECT_ID is correct
- Ensure API key has proper permissions

### File Upload Fails
- Check file size (max 50MB)
- Verify file is UTF-8 encoded
- Ensure file format matches expected structure

## Performance Tuning

### For Large Datasets

**Increase batch size in app.py:**
```python
rag.ingest_data(documents, batch_size=200)  # Default: 100
```

**Increase gunicorn workers:**
```bash
gunicorn --workers 4 --threads 8 --timeout 300 app:app
```

**Allocate more memory (Code Engine):**
```bash
ibmcloud ce application update --name milvus-kb-app --memory 4G
```

### For High Traffic

**Scale up replicas:**
```bash
ibmcloud ce application update --name milvus-kb-app --max-scale 10
```

**Enable auto-scaling:**
```bash
ibmcloud ce application update --name milvus-kb-app \
  --min-scale 2 \
  --max-scale 10 \
  --concurrency 100
```

## Monitoring

### Local Development
```bash
# View application logs
tail -f app.log

# Monitor resource usage
docker stats milvus-knowledge-base
```

### IBM Cloud Code Engine
```bash
# View logs
ibmcloud ce application logs --name milvus-kb-app --follow

# View metrics
ibmcloud ce application get --name milvus-kb-app

# View events
ibmcloud ce application events --name milvus-kb-app
```

## Security Best Practices

1. **Never commit .env file** - Already in .gitignore
2. **Use secrets management** - Code Engine secrets for production
3. **Enable HTTPS** - Automatic in Code Engine
4. **Rotate credentials regularly** - Update secrets periodically
5. **Limit file upload size** - Already set to 50MB
6. **Validate input** - Application validates file types and sizes
7. **Use environment-specific configs** - Separate dev/prod credentials

## Backup and Recovery

### Backup Milvus Collections
```python
# Use Milvus backup tools or export data
from pymilvus import Collection
collection = Collection("bb_knowledge")
# Export logic here
```

### Backup Environment Configuration
```bash
# Backup .env file
cp .env .env.backup.$(date +%Y%m%d)
```

## Support and Maintenance

### Update Application
```bash
# Pull latest changes
git pull

# Rebuild and redeploy
docker-compose down
docker-compose up -d --build

# Or for Code Engine
./deploy_code_engine.sh
```

### View Application Status
```bash
# Local
curl http://localhost:8080/health

# Code Engine
curl https://your-app-url.appdomain.cloud/health
```

## Additional Resources

- [IBM Carbon Design System](https://carbondesignsystem.com/)
- [IBM WatsonX.ai Documentation](https://www.ibm.com/docs/en/watsonx-as-a-service)
- [Milvus Documentation](https://milvus.io/docs)
- [IBM Cloud Code Engine Documentation](https://cloud.ibm.com/docs/codeengine)
- [Flask Documentation](https://flask.palletsprojects.com/)

## License

[Your License Here]

## Contact

For support and questions:
- Create an issue in the repository
- Contact: [Your Contact Information]