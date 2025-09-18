#!/usr/bin/env python3
"""
CodeGlide + Weaviate Issue Triage Assistant MCP Server
======================================================
Advanced MCP server with Weaviate vector search, Scalekit auth, and Vapi voice
"""

import asyncio
import json
import os
from datetime import datetime
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
import hashlib

# Core dependencies
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel
import uvicorn

# Weaviate vector database
import weaviate
from weaviate.classes.config import Configure, DataType, Property
from weaviate.classes.query import MetadataQuery

# MCP server framework (CodeGlide)
from mcp import Server, Tool, Resource
from mcp.server import NotificationOptions, RequestContext
from mcp.server.models import InitializationOptions
from mcp.types import TextContent, ImageContent, EmbeddedResource

# Scalekit for authentication
from scalekit_sdk import Scalekit, ScalekitError
from scalekit_sdk.domain import Domain
from scalekit_sdk.organization import Organization

# Vapi for voice AI
import vapi
from vapi import VapiClient, VoiceAssistant

# LLM for summarization
import openai
from langchain.embeddings import OpenAIEmbeddings
from langchain.text_splitter import RecursiveCharacterTextSplitter

# Data processing
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np


# ==================== Configuration ====================

@dataclass
class ServerConfig:
    """Configuration for the MCP server"""
    weaviate_url: str = os.getenv("WEAVIATE_URL", "http://localhost:8080")
    weaviate_api_key: str = os.getenv("WEAVIATE_API_KEY", "")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    scalekit_domain: str = os.getenv("SCALEKIT_DOMAIN", "")
    scalekit_client_id: str = os.getenv("SCALEKIT_CLIENT_ID", "")
    scalekit_secret: str = os.getenv("SCALEKIT_SECRET", "")
    vapi_api_key: str = os.getenv("VAPI_API_KEY", "")
    vapi_phone_number: str = os.getenv("VAPI_PHONE_NUMBER", "")

config = ServerConfig()


# ==================== Models ====================

class Issue(BaseModel):
    """GitHub Issue model"""
    id: str
    title: str
    description: str
    labels: List[str] = []
    comments: List[str] = []
    created_at: datetime
    updated_at: datetime
    priority: Optional[int] = None
    similarity_score: Optional[float] = None
    embedding: Optional[List[float]] = None


class SimilarityRequest(BaseModel):
    """Request for finding similar issues"""
    title: str
    description: str
    threshold: float = 0.7
    limit: int = 10
    use_voice: bool = False


class SummarizeRequest(BaseModel):
    """Request for summarizing issues"""
    issue_ids: List[str]
    max_length: int = 500
    style: str = "executive"  # executive, technical, brief


class PriorityRequest(BaseModel):
    """Request for priority hints"""
    issues: List[str]
    keywords: List[str] = ["urgent", "critical", "blocker", "security"]
    weights: Dict[str, float] = {}


# ==================== Weaviate Integration ====================

class WeaviateManager:
    """Manages Weaviate vector database operations"""

    def __init__(self):
        self.client = None
        self.collection_name = "GitHubIssues"
        self.embedder = OpenAIEmbeddings(openai_api_key=config.openai_api_key)

    async def connect(self):
        """Connect to Weaviate instance"""
        try:
            if config.weaviate_api_key:
                auth_config = weaviate.auth.AuthApiKey(api_key=config.weaviate_api_key)
                self.client = weaviate.connect_to_wcs(
                    cluster_url=config.weaviate_url,
                    auth_credentials=auth_config
                )
            else:
                self.client = weaviate.connect_to_local()

            # Create collection if not exists
            await self._create_collection()
            return True

        except Exception as e:
            print(f"Failed to connect to Weaviate: {e}")
            return False

    async def _create_collection(self):
        """Create Weaviate collection for issues"""
        try:
            # Check if collection exists
            collections = self.client.collections.list_all()
            if self.collection_name in [c.name for c in collections]:
                self.collection = self.client.collections.get(self.collection_name)
                return

            # Create new collection with hybrid search
            self.collection = self.client.collections.create(
                name=self.collection_name,
                properties=[
                    Property(name="issue_id", data_type=DataType.TEXT),
                    Property(name="title", data_type=DataType.TEXT),
                    Property(name="description", data_type=DataType.TEXT),
                    Property(name="labels", data_type=DataType.TEXT_ARRAY),
                    Property(name="comments", data_type=DataType.TEXT_ARRAY),
                    Property(name="priority", data_type=DataType.INT),
                    Property(name="created_at", data_type=DataType.DATE),
                    Property(name="updated_at", data_type=DataType.DATE),
                ],
                vectorizer_config=Configure.Vectorizer.text2vec_openai(),
                generative_config=Configure.Generative.openai(),
                inverted_index_config=Configure.inverted_index(
                    bm25_b=0.75,
                    bm25_k1=1.2
                )
            )
            print(f"Created Weaviate collection: {self.collection_name}")

        except Exception as e:
            print(f"Error creating collection: {e}")

    async def ingest_issue(self, issue: Issue):
        """Ingest a single issue into Weaviate"""
        try:
            # Generate embedding
            text = f"{issue.title} {issue.description} {' '.join(issue.comments)}"
            embedding = await self.embedder.aembed_query(text)

            # Store in Weaviate
            self.collection.data.insert(
                properties={
                    "issue_id": issue.id,
                    "title": issue.title,
                    "description": issue.description,
                    "labels": issue.labels,
                    "comments": issue.comments,
                    "priority": issue.priority or 3,
                    "created_at": issue.created_at.isoformat(),
                    "updated_at": issue.updated_at.isoformat(),
                },
                vector=embedding
            )
            return True

        except Exception as e:
            print(f"Failed to ingest issue {issue.id}: {e}")
            return False

    async def find_similar(self, title: str, description: str, threshold: float = 0.7, limit: int = 10) -> List[Issue]:
        """Find similar issues using hybrid search"""
        try:
            # Create query text
            query_text = f"{title} {description}"

            # Hybrid search combining vector and keyword
            response = self.collection.query.hybrid(
                query=query_text,
                alpha=0.75,  # 75% vector, 25% keyword
                limit=limit,
                return_metadata=MetadataQuery(distance=True, score=True)
            )

            # Convert to Issue objects
            similar_issues = []
            for obj in response.objects:
                if obj.metadata.score and obj.metadata.score >= threshold:
                    issue = Issue(
                        id=obj.properties["issue_id"],
                        title=obj.properties["title"],
                        description=obj.properties["description"],
                        labels=obj.properties["labels"],
                        comments=obj.properties["comments"],
                        created_at=datetime.fromisoformat(obj.properties["created_at"]),
                        updated_at=datetime.fromisoformat(obj.properties["updated_at"]),
                        priority=obj.properties["priority"],
                        similarity_score=obj.metadata.score
                    )
                    similar_issues.append(issue)

            return similar_issues

        except Exception as e:
            print(f"Error finding similar issues: {e}")
            return []

    async def get_issues_by_ids(self, issue_ids: List[str]) -> List[Issue]:
        """Retrieve specific issues by IDs"""
        try:
            issues = []
            for issue_id in issue_ids:
                response = self.collection.query.fetch_objects(
                    where={"path": ["issue_id"], "operator": "Equal", "valueText": issue_id},
                    limit=1
                )

                if response.objects:
                    obj = response.objects[0]
                    issue = Issue(
                        id=obj.properties["issue_id"],
                        title=obj.properties["title"],
                        description=obj.properties["description"],
                        labels=obj.properties["labels"],
                        comments=obj.properties["comments"],
                        created_at=datetime.fromisoformat(obj.properties["created_at"]),
                        updated_at=datetime.fromisoformat(obj.properties["updated_at"]),
                        priority=obj.properties["priority"]
                    )
                    issues.append(issue)

            return issues

        except Exception as e:
            print(f"Error fetching issues: {e}")
            return []


# ==================== Scalekit Authentication ====================

class ScalekitAuth:
    """Handles Scalekit authentication and authorization"""

    def __init__(self):
        self.client = Scalekit(
            domain=config.scalekit_domain,
            client_id=config.scalekit_client_id,
            client_secret=config.scalekit_secret
        )
        self.oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

    async def verify_token(self, token: str) -> Dict[str, Any]:
        """Verify Scalekit JWT token"""
        try:
            # Verify token with Scalekit
            user_info = self.client.verify_token(token)

            # Check organization permissions
            org = self.client.get_organization(user_info["organization_id"])

            return {
                "user_id": user_info["sub"],
                "email": user_info["email"],
                "organization": org.name,
                "permissions": user_info.get("permissions", []),
                "authenticated": True
            }

        except ScalekitError as e:
            raise HTTPException(status_code=401, detail=f"Authentication failed: {e}")

    async def check_permission(self, user_info: Dict, permission: str) -> bool:
        """Check if user has specific permission"""
        return permission in user_info.get("permissions", [])

    async def create_sso_url(self, organization_id: str) -> str:
        """Create SSO URL for organization"""
        try:
            sso_url = self.client.create_authorization_url(
                organization_id=organization_id,
                redirect_uri=f"http://localhost:8000/callback"
            )
            return sso_url
        except Exception as e:
            print(f"Failed to create SSO URL: {e}")
            return ""


# ==================== Vapi Voice Integration ====================

class VapiVoiceHandler:
    """Handles Vapi voice AI integration"""

    def __init__(self):
        self.client = VapiClient(api_key=config.vapi_api_key)
        self.assistant = None

    async def initialize_assistant(self):
        """Initialize Vapi voice assistant"""
        try:
            self.assistant = await self.client.assistants.create(
                name="Issue Triage Voice Assistant",
                voice="emma",
                model="gpt-4",
                system_prompt="""You are an intelligent issue triage assistant.
                Help users find similar issues, summarize problems, and prioritize work.
                Be concise and professional.""",
                tools=[
                    {
                        "type": "function",
                        "function": {
                            "name": "find_similar_issues",
                            "description": "Find similar issues in the database",
                            "parameters": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "description": {"type": "string"}
                                }
                            }
                        }
                    }
                ]
            )
            return True

        except Exception as e:
            print(f"Failed to initialize Vapi assistant: {e}")
            return False

    async def process_voice_command(self, audio_data: bytes) -> Dict[str, Any]:
        """Process voice command and return structured data"""
        try:
            # Transcribe audio
            transcript = await self.client.transcribe(audio_data)

            # Process with assistant
            response = await self.assistant.process(transcript.text)

            # Extract intent and parameters
            intent = self._extract_intent(response.text)

            return {
                "transcript": transcript.text,
                "intent": intent,
                "response": response.text,
                "confidence": transcript.confidence
            }

        except Exception as e:
            print(f"Voice processing error: {e}")
            return {"error": str(e)}

    def _extract_intent(self, text: str) -> str:
        """Extract intent from voice command"""
        text_lower = text.lower()

        if "similar" in text_lower or "like" in text_lower:
            return "find_similar"
        elif "summarize" in text_lower or "summary" in text_lower:
            return "summarize"
        elif "priority" in text_lower or "urgent" in text_lower:
            return "prioritize"
        else:
            return "unknown"

    async def create_voice_session(self, phone_number: str = None) -> str:
        """Create a voice session for phone calls"""
        try:
            session = await self.client.sessions.create(
                assistant_id=self.assistant.id,
                phone_number=phone_number or config.vapi_phone_number,
                webhook_url="http://localhost:8000/vapi/webhook"
            )
            return session.id

        except Exception as e:
            print(f"Failed to create voice session: {e}")
            return ""


# ==================== MCP Server Implementation ====================

class IssueTriageMCPServer:
    """Main MCP server for issue triage"""

    def __init__(self):
        self.server = Server("issue-triage-assistant")
        self.weaviate = WeaviateManager()
        self.auth = ScalekitAuth()
        self.voice = VapiVoiceHandler()
        self.app = FastAPI(title="Issue Triage MCP Server")

        # Setup routes
        self._setup_routes()

    def _setup_routes(self):
        """Setup FastAPI routes"""

        @self.app.on_event("startup")
        async def startup():
            """Initialize services on startup"""
            await self.weaviate.connect()
            await self.voice.initialize_assistant()
            print("Issue Triage MCP Server started successfully")

        @self.app.get("/health")
        async def health():
            return {"status": "healthy", "service": "issue-triage"}

        # ============ MCP Endpoints ============

        @self.app.post("/similar")
        async def find_similar_issues(
            request: SimilarityRequest,
            authorization: str = Header(None)
        ):
            """Find similar issues using Weaviate hybrid search"""

            # Authenticate if token provided
            user_info = None
            if authorization:
                token = authorization.replace("Bearer ", "")
                user_info = await self.auth.verify_token(token)

            # Process voice input if requested
            if request.use_voice:
                voice_result = await self.voice.process_voice_command(
                    f"Find issues similar to {request.title}"
                )

                if voice_result.get("intent") != "find_similar":
                    return {"error": "Could not understand voice command"}

            # Find similar issues
            similar = await self.weaviate.find_similar(
                title=request.title,
                description=request.description,
                threshold=request.threshold,
                limit=request.limit
            )

            # Format response
            return {
                "query": {
                    "title": request.title,
                    "description": request.description
                },
                "similar_issues": [
                    {
                        "id": issue.id,
                        "title": issue.title,
                        "description": issue.description[:200] + "...",
                        "labels": issue.labels,
                        "priority": issue.priority,
                        "similarity_score": issue.similarity_score,
                        "created_at": issue.created_at.isoformat()
                    }
                    for issue in similar
                ],
                "total_found": len(similar),
                "authenticated": user_info is not None
            }

        @self.app.post("/summarize")
        async def summarize_issues(
            request: SummarizeRequest,
            authorization: str = Header(None)
        ):
            """Generate LLM-assisted summary for group of issues"""

            # Authenticate
            user_info = None
            if authorization:
                token = authorization.replace("Bearer ", "")
                user_info = await self.auth.verify_token(token)

                # Check permission
                if not await self.auth.check_permission(user_info, "read:issues"):
                    raise HTTPException(status_code=403, detail="Insufficient permissions")

            # Fetch issues
            issues = await self.weaviate.get_issues_by_ids(request.issue_ids)

            if not issues:
                return {"error": "No issues found"}

            # Prepare text for summarization
            combined_text = "\n\n".join([
                f"Issue #{issue.id}: {issue.title}\n{issue.description}\n" +
                f"Labels: {', '.join(issue.labels)}\n" +
                f"Comments: {' '.join(issue.comments[:3])}"
                for issue in issues
            ])

            # Generate summary using OpenAI
            openai.api_key = config.openai_api_key

            style_prompts = {
                "executive": "Provide a high-level executive summary focusing on business impact and key decisions needed.",
                "technical": "Provide a technical summary focusing on implementation details and technical challenges.",
                "brief": "Provide a brief 2-3 sentence summary of the main points."
            }

            prompt = f"{style_prompts.get(request.style, style_prompts['brief'])}\n\nIssues to summarize:\n{combined_text}"

            response = await openai.ChatCompletion.acreate(
                model="gpt-4",
                messages=[
                    {"role": "system", "content": "You are an expert at summarizing GitHub issues."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=request.max_length,
                temperature=0.3
            )

            summary = response.choices[0].message.content

            # Extract key themes using TF-IDF
            vectorizer = TfidfVectorizer(max_features=10, stop_words='english')
            tfidf_matrix = vectorizer.fit_transform([issue.description for issue in issues])
            feature_names = vectorizer.get_feature_names_out()

            # Get top keywords
            scores = tfidf_matrix.sum(axis=0).A1
            top_indices = scores.argsort()[-5:][::-1]
            key_themes = [feature_names[i] for i in top_indices]

            return {
                "summary": summary,
                "style": request.style,
                "issues_count": len(issues),
                "key_themes": key_themes,
                "issues_analyzed": [
                    {"id": issue.id, "title": issue.title}
                    for issue in issues
                ],
                "generated_at": datetime.utcnow().isoformat()
            }

        @self.app.post("/priorityHint")
        async def priority_hint(
            request: PriorityRequest,
            authorization: str = Header(None)
        ):
            """Generate priority hints based on similarity and keywords"""

            # Fetch issues
            issues = await self.weaviate.get_issues_by_ids(request.issues)

            if not issues:
                return {"error": "No issues found"}

            # Calculate priority scores
            priority_scores = []

            for issue in issues:
                score = 0.0

                # Check for priority keywords
                text = f"{issue.title} {issue.description} {' '.join(issue.labels)}".lower()

                for keyword in request.keywords:
                    if keyword.lower() in text:
                        weight = request.weights.get(keyword, 1.0)
                        score += weight * 10

                # Factor in age (older issues get slight boost)
                age_days = (datetime.utcnow() - issue.created_at).days
                score += min(age_days / 30, 3)  # Cap at 3 points for age

                # Factor in comment count (more discussion = higher priority)
                score += min(len(issue.comments) * 2, 10)  # Cap at 10 points

                # Factor in existing priority if set
                if issue.priority:
                    score += (5 - issue.priority) * 3  # Higher priority (lower number) = more points

                priority_scores.append({
                    "issue_id": issue.id,
                    "title": issue.title,
                    "score": round(score, 2),
                    "factors": {
                        "keyword_matches": [k for k in request.keywords if k.lower() in text],
                        "age_days": age_days,
                        "comment_count": len(issue.comments),
                        "base_priority": issue.priority
                    }
                })

            # Sort by score
            priority_scores.sort(key=lambda x: x["score"], reverse=True)

            # Assign suggested priorities
            for i, item in enumerate(priority_scores):
                if i < len(priority_scores) * 0.2:  # Top 20%
                    item["suggested_priority"] = "P0 - Critical"
                elif i < len(priority_scores) * 0.4:  # Next 20%
                    item["suggested_priority"] = "P1 - High"
                elif i < len(priority_scores) * 0.7:  # Next 30%
                    item["suggested_priority"] = "P2 - Medium"
                else:  # Bottom 30%
                    item["suggested_priority"] = "P3 - Low"

            return {
                "prioritized_issues": priority_scores,
                "total_issues": len(issues),
                "keywords_used": request.keywords,
                "weights_applied": request.weights,
                "recommendation": f"Focus on the top {min(3, len(priority_scores))} issues first"
            }

        # ============ Voice Endpoints ============

        @self.app.post("/voice/start")
        async def start_voice_session():
            """Start a voice session for issue triage"""
            session_id = await self.voice.create_voice_session()

            if session_id:
                return {
                    "session_id": session_id,
                    "phone_number": config.vapi_phone_number,
                    "instructions": "Call the number to start voice triage"
                }
            else:
                raise HTTPException(status_code=500, detail="Failed to create voice session")

        @self.app.post("/vapi/webhook")
        async def vapi_webhook(data: Dict[str, Any]):
            """Handle Vapi webhooks"""
            event_type = data.get("type")

            if event_type == "function_call":
                function_name = data.get("function", {}).get("name")
                parameters = data.get("function", {}).get("parameters", {})

                if function_name == "find_similar_issues":
                    similar = await self.weaviate.find_similar(
                        title=parameters.get("title", ""),
                        description=parameters.get("description", "")
                    )

                    return {
                        "response": f"Found {len(similar)} similar issues",
                        "data": [issue.title for issue in similar[:3]]
                    }

            return {"status": "processed"}

        # ============ Data Ingestion ============

        @self.app.post("/ingest")
        async def ingest_issues(
            file: bytes,
            source: str = "github",
            authorization: str = Header(None)
        ):
            """Ingest issues from dataset"""

            # Require authentication for ingestion
            if not authorization:
                raise HTTPException(status_code=401, detail="Authentication required")

            token = authorization.replace("Bearer ", "")
            user_info = await self.auth.verify_token(token)

            if not await self.auth.check_permission(user_info, "write:issues"):
                raise HTTPException(status_code=403, detail="Insufficient permissions")

            try:
                # Parse CSV/JSON data
                import io
                df = pd.read_csv(io.BytesIO(file))

                ingested_count = 0
                failed_count = 0

                for _, row in df.iterrows():
                    issue = Issue(
                        id=str(row.get("number", hashlib.md5(row["title"].encode()).hexdigest())),
                        title=row["title"],
                        description=row.get("body", ""),
                        labels=row.get("labels", "").split(",") if row.get("labels") else [],
                        comments=[],  # Would need separate API call for comments
                        created_at=pd.to_datetime(row.get("created_at", datetime.utcnow())),
                        updated_at=pd.to_datetime(row.get("updated_at", datetime.utcnow())),
                        priority=None
                    )

                    success = await self.weaviate.ingest_issue(issue)
                    if success:
                        ingested_count += 1
                    else:
                        failed_count += 1

                return {
                    "source": source,
                    "total_processed": len(df),
                    "ingested": ingested_count,
                    "failed": failed_count,
                    "user": user_info["email"]
                }

            except Exception as e:
                raise HTTPException(status_code=400, detail=f"Failed to ingest data: {e}")

    async def run(self, port: int = 8000):
        """Run the MCP server"""
        config_uvicorn = uvicorn.Config(
            app=self.app,
            host="0.0.0.0",
            port=port,
            log_level="info"
        )
        server = uvicorn.Server(config_uvicorn)
        await server.serve()


# ==================== Main Entry Point ====================

async def main():
    """Main entry point"""
    print("=" * 60)
    print("CodeGlide + Weaviate Issue Triage Assistant")
    print("With Scalekit Auth & Vapi Voice AI")
    print("=" * 60)

    # Check environment variables
    required_vars = ["OPENAI_API_KEY"]
    missing = [var for var in required_vars if not os.getenv(var)]

    if missing:
        print(f"Warning: Missing environment variables: {missing}")
        print("Some features may not work properly")

    # Create and run server
    server = IssueTriageMCPServer()

    print(f"\nStarting MCP server on http://localhost:8000")
    print("\nAvailable endpoints:")
    print("  POST /similar - Find similar issues")
    print("  POST /summarize - Summarize group of issues")
    print("  POST /priorityHint - Get priority recommendations")
    print("  POST /voice/start - Start voice session")
    print("  POST /ingest - Ingest issue dataset")
    print("\nAPI Documentation: http://localhost:8000/docs")
    print("\nPress Ctrl+C to stop")

    await server.run()


if __name__ == "__main__":
    asyncio.run(main())