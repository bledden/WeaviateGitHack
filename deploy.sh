#!/bin/bash

# GitHack Hackathon Deployment Script
# ====================================

set -e

echo "🚀 GitHack Solutions Deployment"
echo "==============================="

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

# Check prerequisites
check_prerequisites() {
    echo "Checking prerequisites..."

    if ! command -v docker &> /dev/null; then
        echo -e "${RED}Docker is not installed${NC}"
        exit 1
    fi
    echo -e "${GREEN}✓${NC} Docker found"

    if ! command -v docker-compose &> /dev/null; then
        if ! docker compose version &> /dev/null; then
            echo -e "${RED}Docker Compose is not installed${NC}"
            exit 1
        fi
        COMPOSE_CMD="docker compose"
    else
        COMPOSE_CMD="docker-compose"
    fi
    echo -e "${GREEN}✓${NC} Docker Compose found"

    if [ ! -f .env ]; then
        echo -e "${YELLOW}Creating .env from template...${NC}"
        cp .env.template .env
        echo -e "${YELLOW}⚠ Please edit .env file with your API keys${NC}"
        read -p "Press enter after adding your API keys..."
    fi
}

# Create Dockerfiles
create_dockerfiles() {
    echo "Creating Dockerfiles..."

    # Challenge 1 Dockerfile
    cat > challenge1_weaviate_triage/Dockerfile << 'EOF'
FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y gcc g++ && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "mcp_server.py"]
EOF

    # Challenge 2 Dockerfile
    cat > challenge2_incident_warroom/Dockerfile << 'EOF'
FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y gcc g++ git && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "incident_mcp_server.py"]
EOF

    # Challenge 3 Dockerfile
    cat > challenge3_writer_agent/Dockerfile << 'EOF'
FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y gcc g++ && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "ultimate_writer_agent.py"]
EOF

    echo -e "${GREEN}✓${NC} Dockerfiles created"
}

# Create requirements files
create_requirements() {
    echo "Creating requirements files..."

    # Challenge 2 requirements
    cat > challenge2_incident_warroom/requirements.txt << 'EOF'
fastapi==0.109.0
uvicorn[standard]==0.27.0
pydantic==2.5.3
python-dotenv==1.0.0
mcp==0.1.0
slack-sdk==3.26.2
slack-bolt==1.18.0
PyGithub==2.1.1
notion-client==2.2.1
weaviate-client==4.4.4
scalekit-sdk==0.2.0
vapi-python==0.1.0
openai==1.10.0
langchain==0.1.5
langchain-openai==0.0.5
pandas==2.1.4
pyyaml==6.0.1
EOF

    # Challenge 3 requirements
    cat > challenge3_writer_agent/requirements.txt << 'EOF'
fastapi==0.109.0
uvicorn[standard]==0.27.0
pydantic==2.5.3
python-dotenv==1.0.0
langchain-writer==0.1.0
writer-sdk==0.2.0
weaviate-client==4.4.4
scalekit-sdk==0.2.0
vapi-python==0.1.0
python-docx==1.1.0
PyPDF2==3.0.1
pandas==2.1.4
markdown2==2.4.12
beautifulsoup4==4.12.3
schedule==1.2.0
croniter==2.0.1
pyautogui==0.9.54
keyboard==0.13.5
google-api-python-client==2.114.0
google-auth-httplib2==0.2.0
google-auth-oauthlib==1.2.0
EOF

    echo -e "${GREEN}✓${NC} Requirements files created"
}

# Start services
start_services() {
    echo "Starting services..."

    # Pull images
    echo "Pulling Docker images..."
    $COMPOSE_CMD pull

    # Build custom images
    echo "Building custom images..."
    $COMPOSE_CMD build

    # Start services
    echo "Starting containers..."
    $COMPOSE_CMD up -d

    # Wait for services
    echo "Waiting for services to be ready..."
    sleep 10

    # Check health
    echo "Checking service health..."

    services=("8000" "8001" "8002" "8080" "3000")
    names=("Issue Triage" "Incident War Room" "Writer Agent" "Weaviate" "Grafana")

    for i in "${!services[@]}"; do
        if curl -s -o /dev/null -w "%{http_code}" http://localhost:${services[$i]}/health 2>/dev/null | grep -q "200\|404"; then
            echo -e "${GREEN}✓${NC} ${names[$i]} is running on port ${services[$i]}"
        else
            echo -e "${YELLOW}⚠${NC} ${names[$i]} may still be starting on port ${services[$i]}"
        fi
    done
}

# Import sample data
import_sample_data() {
    echo "Importing sample data..."

    # Create sample issues CSV
    cat > sample_issues.csv << 'EOF'
number,title,body,labels,created_at,updated_at
1,"Login fails with 2FA","Users cannot login when 2FA is enabled","bug,auth","2024-01-15","2024-01-16"
2,"API rate limiting needed","Add rate limiting to prevent abuse","enhancement,security","2024-01-14","2024-01-14"
3,"Memory leak in worker","Background worker consumes increasing memory","bug,performance","2024-01-13","2024-01-15"
4,"Update documentation","Docs are outdated for v2.0","documentation","2024-01-12","2024-01-12"
5,"Database connection timeout","Connections timeout under load","bug,database","2024-01-11","2024-01-16"
EOF

    echo -e "${GREEN}✓${NC} Sample data created"
}

# Display summary
show_summary() {
    echo ""
    echo "======================================="
    echo -e "${GREEN}✅ Deployment Complete!${NC}"
    echo "======================================="
    echo ""
    echo "🎯 Access your solutions:"
    echo ""
    echo "Challenge 1 - Issue Triage Assistant:"
    echo "  URL: http://localhost:8000"
    echo "  API Docs: http://localhost:8000/docs"
    echo ""
    echo "Challenge 2 - Incident War Room:"
    echo "  URL: http://localhost:8001"
    echo "  API Docs: http://localhost:8001/docs"
    echo ""
    echo "Challenge 3 - Writer Ultimate Agent:"
    echo "  URL: http://localhost:8002"
    echo "  API Docs: http://localhost:8002/docs"
    echo ""
    echo "📊 Monitoring:"
    echo "  Weaviate: http://localhost:8080"
    echo "  Grafana: http://localhost:3000 (admin/admin)"
    echo ""
    echo "🔧 Useful Commands:"
    echo "  View logs: $COMPOSE_CMD logs -f [service-name]"
    echo "  Stop all: $COMPOSE_CMD down"
    echo "  Restart: $COMPOSE_CMD restart [service-name]"
    echo ""
    echo "📝 Next Steps:"
    echo "1. Test voice commands with Vapi"
    echo "2. Import your GitHub issues dataset"
    echo "3. Configure Slack workspace for incidents"
    echo "4. Set up Writer API agent"
    echo ""
    echo "🏆 Ready for hackathon demo!"
}

# Main execution
main() {
    check_prerequisites
    create_dockerfiles
    create_requirements
    start_services
    import_sample_data
    show_summary
}

# Handle errors
trap 'echo -e "${RED}Deployment failed. Check the errors above.${NC}"' ERR

# Run main
main