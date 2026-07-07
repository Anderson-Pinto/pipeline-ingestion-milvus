#!/bin/bash

# IBM Cloud Code Engine Deployment Script
# This script automates the deployment of the Milvus Knowledge Base application to IBM Cloud Code Engine

set -e

echo "=========================================="
echo "IBM Cloud Code Engine Deployment"
echo "=========================================="
echo ""

# Configuration
PROJECT_NAME="milvus-kb-project"
APP_NAME="milvus-kb-app"
REGISTRY_NAMESPACE="milvus-kb"
IMAGE_NAME="milvus-knowledge-base"
IMAGE_TAG="latest"
REGION="us-south"

# Check if IBM Cloud CLI is installed
if ! command -v ibmcloud &> /dev/null; then
    echo "❌ IBM Cloud CLI is not installed."
    echo "Please install it from: https://cloud.ibm.com/docs/cli"
    exit 1
fi

echo "✓ IBM Cloud CLI found"
echo ""

# Check if Code Engine plugin is installed
if ! ibmcloud plugin list | grep -q "code-engine"; then
    echo "Installing Code Engine plugin..."
    ibmcloud plugin install code-engine -f
    echo "✓ Code Engine plugin installed"
else
    echo "✓ Code Engine plugin already installed"
fi
echo ""

# Login check
echo "Checking IBM Cloud login status..."
if ! ibmcloud target &> /dev/null; then
    echo "Please login to IBM Cloud:"
    ibmcloud login
fi

echo "✓ Logged in to IBM Cloud"
echo ""

# Set target region
echo "Setting target region to ${REGION}..."
ibmcloud target -r ${REGION}
echo "✓ Region set to ${REGION}"
echo ""

# Create or select Code Engine project
echo "Setting up Code Engine project..."
if ibmcloud ce project list | grep -q "${PROJECT_NAME}"; then
    echo "Project ${PROJECT_NAME} already exists, selecting it..."
    ibmcloud ce project select --name ${PROJECT_NAME}
else
    echo "Creating new project ${PROJECT_NAME}..."
    ibmcloud ce project create --name ${PROJECT_NAME}
fi
echo "✓ Project ${PROJECT_NAME} ready"
echo ""

# Create secrets if they don't exist
echo "Setting up secrets..."

# Prompt for credentials if not set as environment variables
if [ -z "$WATSONX_APIKEY" ]; then
    read -sp "Enter WatsonX API Key: " WATSONX_APIKEY
    echo ""
fi

if [ -z "$WATSONX_PROJECT_ID" ]; then
    read -p "Enter WatsonX Project ID: " WATSONX_PROJECT_ID
fi

if [ -z "$MILVUS_HOST" ]; then
    read -p "Enter Milvus Host: " MILVUS_HOST
fi

if [ -z "$MILVUS_PORT" ]; then
    read -p "Enter Milvus Port (default: 32262): " MILVUS_PORT
    MILVUS_PORT=${MILVUS_PORT:-32262}
fi

if [ -z "$MILVUS_USER" ]; then
    read -p "Enter Milvus User: " MILVUS_USER
fi

if [ -z "$MILVUS_PASSWORD" ]; then
    read -sp "Enter Milvus Password: " MILVUS_PASSWORD
    echo ""
fi

# Create WatsonX credentials secret
echo "Creating watsonx credentials secret..."
if ibmcloud ce secret get --name watsonx-credentials &> /dev/null; then
    echo "Secret watsonx-credentials exists, updating..."
    ibmcloud ce secret update --name watsonx-credentials \
        --from-literal WATSONX_APIKEY="${WATSONX_APIKEY}" \
        --from-literal WATSONX_PROJECT_ID="${WATSONX_PROJECT_ID}"
else
    echo "Creating new secret watsonx-credentials..."
    ibmcloud ce secret create --name watsonx-credentials \
        --from-literal WATSONX_APIKEY="${WATSONX_APIKEY}" \
        --from-literal WATSONX_PROJECT_ID="${WATSONX_PROJECT_ID}"
fi
echo "✓ WatsonX credentials configured"

# Create Milvus credentials secret
echo "Creating Milvus credentials secret..."
if ibmcloud ce secret get --name milvus-credentials &> /dev/null; then
    echo "Secret milvus-credentials exists, updating..."
    ibmcloud ce secret update --name milvus-credentials \
        --from-literal MILVUS_HOST="${MILVUS_HOST}" \
        --from-literal MILVUS_PORT="${MILVUS_PORT}" \
        --from-literal MILVUS_USER="${MILVUS_USER}" \
        --from-literal MILVUS_PASSWORD="${MILVUS_PASSWORD}"
else
    echo "Creating new secret milvus-credentials..."
    ibmcloud ce secret create --name milvus-credentials \
        --from-literal MILVUS_HOST="${MILVUS_HOST}" \
        --from-literal MILVUS_PORT="${MILVUS_PORT}" \
        --from-literal MILVUS_USER="${MILVUS_USER}" \
        --from-literal MILVUS_PASSWORD="${MILVUS_PASSWORD}"
fi
echo "✓ Milvus credentials configured"
echo ""

# Create registry access secret for Code Engine to pull images
echo "Creating registry access secret..."

# Check if registry secret exists
if ibmcloud ce registry get --name icr-secret &> /dev/null; then
    echo "Registry secret icr-secret already exists"
else
    echo "Creating new registry access secret..."
    echo "This requires an IBM Cloud API key with Container Registry access."
    
    # Check if API key already exists
    if ibmcloud iam api-keys | grep -q "ce-registry-key"; then
        echo "API key ce-registry-key already exists, deleting old one..."
        ibmcloud iam api-key-delete ce-registry-key -f
    fi
    
    # Create new API key
    echo "Creating new API key for registry access..."
    API_KEY_JSON=$(ibmcloud iam api-key-create ce-registry-key -d "API key for Code Engine registry access" --output json)
    REGISTRY_API_KEY=$(echo "$API_KEY_JSON" | grep -o '"apikey":"[^"]*' | cut -d'"' -f4)
    
    if [ -z "$REGISTRY_API_KEY" ]; then
        echo "❌ Failed to create API key"
        exit 1
    fi
    
    # Create registry secret
    ibmcloud ce registry create --name icr-secret \
        --server us.icr.io \
        --username iamapikey \
        --password "$REGISTRY_API_KEY"
    
    echo "✓ Registry access configured with new API key"
fi
echo ""

# Build and push container image
echo "=========================================="
echo "Building and Pushing Container Image"
echo "=========================================="
echo ""

# Login to IBM Cloud Container Registry
echo "Logging in to IBM Cloud Container Registry..."
ibmcloud cr login

# Create namespace if it doesn't exist
echo "Setting up container registry namespace..."
ibmcloud cr namespace-add ${REGISTRY_NAMESPACE} 2>/dev/null || echo "Namespace already exists"
echo "✓ Registry namespace ready"
echo ""

# Build image
FULL_IMAGE_NAME="us.icr.io/${REGISTRY_NAMESPACE}/${IMAGE_NAME}:${IMAGE_TAG}"
echo "Building Docker image: ${FULL_IMAGE_NAME}"
docker build -t ${FULL_IMAGE_NAME} .
echo "✓ Image built successfully"
echo ""

# Push image
echo "Pushing image to registry..."
docker push ${FULL_IMAGE_NAME}
echo "✓ Image pushed successfully"
echo ""

# Deploy or update application
echo "=========================================="
echo "Deploying Application"
echo "=========================================="
echo ""

if ibmcloud ce application get --name ${APP_NAME} &> /dev/null; then
    echo "Application ${APP_NAME} exists, updating..."
    ibmcloud ce application update \
        --name ${APP_NAME} \
        --image ${FULL_IMAGE_NAME}
else
    echo "Creating new application ${APP_NAME}..."
    ibmcloud ce application create \
        --name ${APP_NAME} \
        --image ${FULL_IMAGE_NAME} \
        --registry-secret icr-secret \
        --port 8080 \
        --min-scale 1 \
        --max-scale 5 \
        --cpu 1 \
        --memory 2G \
        --env-from-secret watsonx-credentials \
        --env-from-secret milvus-credentials \
        --env WATSONX_URL=https://us-south.ml.cloud.ibm.com \
        --env EMBEDDING_MODEL=ibm/granite-embedding-278m-multilingual
fi

echo "✓ Application deployed successfully"
echo ""

# Get application URL
echo "=========================================="
echo "Deployment Complete!"
echo "=========================================="
echo ""
APP_URL=$(ibmcloud ce application get --name ${APP_NAME} --output json | grep -o '"url":"[^"]*' | cut -d'"' -f4)
echo "Application URL: ${APP_URL}"
echo ""
echo "You can access your application at the URL above."
echo "To view logs: ibmcloud ce application logs --name ${APP_NAME}"
echo "To view details: ibmcloud ce application get --name ${APP_NAME}"
echo ""

# Made with Bob
