#!/usr/bin/env python3
"""
CodeGlide Slack Incident War Room MCP Server
=============================================
Unified incident management across Slack, GitHub, Notion with Weaviate, Scalekit & Vapi
"""

import asyncio
import json
import os
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from enum import Enum
import hashlib
import re

# Core dependencies
from fastapi import FastAPI, HTTPException, Depends, Header, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import uvicorn

# MCP Server Framework
from mcp import Server, Tool
from mcp.server import NotificationOptions, RequestContext
from mcp.server.models import InitializationOptions

# Slack Integration
from slack_sdk.web.async_client import AsyncWebClient
from slack_sdk.errors import SlackApiError
from slack_bolt.async_app import AsyncApp
from slack_bolt.adapter.fastapi.async_handler import AsyncSlackRequestHandler

# GitHub Integration
from github import Github, GithubException
from github.Issue import Issue as GitHubIssue

# Notion Integration
from notion_client import AsyncClient as NotionClient

# Weaviate for incident history
import weaviate
from weaviate.classes.config import Configure, DataType, Property

# Scalekit for SSO
from scalekit_sdk import Scalekit
from scalekit_sdk.domain import Domain

# Vapi for voice commands
import vapi
from vapi import VapiClient

# OpenAI for summaries
import openai
from langchain.chat_models import ChatOpenAI
from langchain.chains.summarize import load_summarize_chain
from langchain.text_splitter import RecursiveCharacterTextSplitter

# Data processing
import pandas as pd
from collections import defaultdict
import yaml


# ==================== Configuration ====================

@dataclass
class IncidentConfig:
    """Configuration for incident management"""
    # Slack
    slack_token: str = os.getenv("SLACK_BOT_TOKEN", "")
    slack_signing_secret: str = os.getenv("SLACK_SIGNING_SECRET", "")
    slack_app_token: str = os.getenv("SLACK_APP_TOKEN", "")

    # GitHub
    github_token: str = os.getenv("GITHUB_TOKEN", "")
    github_org: str = os.getenv("GITHUB_ORG", "")
    github_repo: str = os.getenv("GITHUB_REPO", "")

    # Notion
    notion_token: str = os.getenv("NOTION_TOKEN", "")
    notion_database_id: str = os.getenv("NOTION_DATABASE_ID", "")

    # Weaviate
    weaviate_url: str = os.getenv("WEAVIATE_URL", "http://localhost:8080")
    weaviate_api_key: str = os.getenv("WEAVIATE_API_KEY", "")

    # Scalekit
    scalekit_domain: str = os.getenv("SCALEKIT_DOMAIN", "")
    scalekit_client_id: str = os.getenv("SCALEKIT_CLIENT_ID", "")
    scalekit_secret: str = os.getenv("SCALEKIT_SECRET", "")

    # Vapi
    vapi_api_key: str = os.getenv("VAPI_API_KEY", "")
    vapi_assistant_id: str = os.getenv("VAPI_ASSISTANT_ID", "")

    # OpenAI
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")

config = IncidentConfig()


# ==================== Models ====================

class IncidentSeverity(str, Enum):
    """Incident severity levels"""
    SEV1 = "SEV1"  # Critical - All hands on deck
    SEV2 = "SEV2"  # Major - Significant impact
    SEV3 = "SEV3"  # Minor - Limited impact
    SEV4 = "SEV4"  # Low - Minimal impact


class IncidentStatus(str, Enum):
    """Incident lifecycle status"""
    DETECTED = "detected"
    INVESTIGATING = "investigating"
    IDENTIFIED = "identified"
    MONITORING = "monitoring"
    RESOLVED = "resolved"
    POST_MORTEM = "post_mortem"


@dataclass
class Incident:
    """Incident data model"""
    id: str
    title: str
    description: str
    severity: IncidentSeverity
    status: IncidentStatus
    slack_channel_id: Optional[str] = None
    slack_channel_name: Optional[str] = None
    github_issue_number: Optional[int] = None
    github_issue_url: Optional[str] = None
    notion_page_id: Optional[str] = None
    notion_page_url: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    resolved_at: Optional[datetime] = None
    timeline: List[Dict[str, Any]] = field(default_factory=list)
    responders: List[str] = field(default_factory=list)
    summary: str = ""
    root_cause: str = ""
    action_items: List[str] = field(default_factory=list)
    voice_session_id: Optional[str] = None


class CreateIncidentRequest(BaseModel):
    """Request to create new incident"""
    title: str
    description: str
    severity: IncidentSeverity = IncidentSeverity.SEV3
    responders: List[str] = []
    use_voice: bool = False


class UpdateIncidentRequest(BaseModel):
    """Request to update incident"""
    incident_id: str
    status: Optional[IncidentStatus] = None
    update: str = ""
    escalate_to_github: bool = False
    generate_report: bool = False


# ==================== Incident Manager ====================

class IncidentManager:
    """Core incident management logic"""

    def __init__(self):
        self.incidents: Dict[str, Incident] = {}
        self.active_incidents: List[str] = []

    async def create_incident(self, request: CreateIncidentRequest) -> Incident:
        """Create new incident"""
        incident_id = f"INC-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}"

        incident = Incident(
            id=incident_id,
            title=request.title,
            description=request.description,
            severity=request.severity,
            status=IncidentStatus.DETECTED,
            responders=request.responders
        )

        # Add to timeline
        incident.timeline.append({
            "timestamp": datetime.utcnow().isoformat(),
            "event": "Incident created",
            "details": f"{request.title} - {request.description}",
            "user": "system"
        })

        self.incidents[incident_id] = incident
        self.active_incidents.append(incident_id)

        return incident

    async def update_incident(self, incident_id: str, status: IncidentStatus = None, update: str = "") -> Incident:
        """Update incident status and timeline"""
        if incident_id not in self.incidents:
            raise ValueError(f"Incident {incident_id} not found")

        incident = self.incidents[incident_id]

        if status:
            incident.status = status
            incident.updated_at = datetime.utcnow()

            if status == IncidentStatus.RESOLVED:
                incident.resolved_at = datetime.utcnow()
                self.active_incidents.remove(incident_id)

        if update:
            incident.timeline.append({
                "timestamp": datetime.utcnow().isoformat(),
                "event": f"Status: {status}" if status else "Update",
                "details": update,
                "user": "system"
            })

        return incident

    async def get_incident(self, incident_id: str) -> Optional[Incident]:
        """Get incident by ID"""
        return self.incidents.get(incident_id)

    async def get_active_incidents(self) -> List[Incident]:
        """Get all active incidents"""
        return [self.incidents[id] for id in self.active_incidents]


# ==================== Slack Integration ====================

class SlackIntegration:
    """Handles Slack operations for incidents"""

    def __init__(self):
        self.client = AsyncWebClient(token=config.slack_token)
        self.app = AsyncApp(
            token=config.slack_token,
            signing_secret=config.slack_signing_secret
        )
        self._setup_handlers()

    def _setup_handlers(self):
        """Setup Slack event handlers"""

        @self.app.command("/incident")
        async def handle_incident_command(ack, command, say):
            """Handle /incident slash command"""
            await ack()

            # Parse command
            args = command["text"].split()
            if not args:
                await say("Usage: /incident create|status|resolve <details>")
                return

            action = args[0].lower()

            if action == "create":
                title = " ".join(args[1:]) or "New Incident"
                # Would trigger incident creation flow
                await say(f"Creating incident: {title}")

            elif action == "status":
                # Show active incidents
                await say("Active incidents: ...")

            elif action == "resolve":
                incident_id = args[1] if len(args) > 1 else None
                if incident_id:
                    await say(f"Resolving incident {incident_id}")

    async def create_incident_channel(self, incident: Incident) -> Dict[str, Any]:
        """Create dedicated Slack channel for incident"""
        try:
            # Create channel
            channel_name = f"incident-{incident.severity.lower()}-{incident.id.lower()}"
            channel_name = re.sub(r'[^a-z0-9-]', '', channel_name)[:21]  # Slack limit

            response = await self.client.conversations_create(
                name=channel_name,
                is_private=False
            )

            channel_id = response["channel"]["id"]

            # Set topic
            await self.client.conversations_setTopic(
                channel=channel_id,
                topic=f"{incident.severity} | {incident.title} | Status: {incident.status}"
            )

            # Post initial message
            await self.post_incident_summary(channel_id, incident)

            # Invite responders
            if incident.responders:
                user_ids = await self._resolve_user_ids(incident.responders)
                if user_ids:
                    await self.client.conversations_invite(
                        channel=channel_id,
                        users=",".join(user_ids)
                    )

            return {
                "channel_id": channel_id,
                "channel_name": channel_name
            }

        except SlackApiError as e:
            print(f"Slack API error: {e}")
            raise

    async def post_incident_summary(self, channel_id: str, incident: Incident):
        """Post incident summary to channel"""
        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"🚨 {incident.severity} Incident: {incident.title}"
                }
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*ID:* {incident.id}"},
                    {"type": "mrkdwn", "text": f"*Status:* {incident.status.value}"},
                    {"type": "mrkdwn", "text": f"*Created:* {incident.created_at.strftime('%Y-%m-%d %H:%M UTC')}"},
                    {"type": "mrkdwn", "text": f"*Severity:* {incident.severity}"}
                ]
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Description:*\n{incident.description}"
                }
            },
            {
                "type": "divider"
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": "*Timeline:*"
                }
            }
        ]

        # Add timeline events
        for event in incident.timeline[-5:]:  # Last 5 events
            blocks.append({
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"• {event['timestamp']}: *{event['event']}* - {event['details']}"
                    }
                ]
            })

        # Add actions
        blocks.append({
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "📝 Update Status"},
                    "action_id": "update_status",
                    "value": incident.id
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "🔗 Escalate to GitHub"},
                    "action_id": "escalate_github",
                    "value": incident.id,
                    "style": "primary"
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "📄 Generate Report"},
                    "action_id": "generate_report",
                    "value": incident.id
                }
            ]
        })

        await self.client.chat_postMessage(
            channel=channel_id,
            blocks=blocks,
            text=f"Incident {incident.id} Summary"
        )

    async def _resolve_user_ids(self, usernames: List[str]) -> List[str]:
        """Resolve usernames to Slack user IDs"""
        user_ids = []

        for username in usernames:
            try:
                response = await self.client.users_lookupByEmail(email=username)
                user_ids.append(response["user"]["id"])
            except:
                # Try as direct user ID
                user_ids.append(username)

        return user_ids

    async def post_update(self, channel_id: str, update: str, user: str = "System"):
        """Post update to incident channel"""
        await self.client.chat_postMessage(
            channel=channel_id,
            text=update,
            username=user,
            icon_emoji=":information_source:"
        )


# ==================== GitHub Integration ====================

class GitHubIntegration:
    """Handles GitHub operations for incidents"""

    def __init__(self):
        self.github = Github(config.github_token)
        self.org = self.github.get_organization(config.github_org) if config.github_org else None
        self.repo = self.github.get_repo(f"{config.github_org}/{config.github_repo}") if config.github_repo else None

    async def create_incident_issue(self, incident: Incident) -> Dict[str, Any]:
        """Create GitHub issue for incident"""
        try:
            # Generate issue body
            body = f"""## Incident Details

**ID:** {incident.id}
**Severity:** {incident.severity}
**Status:** {incident.status.value}
**Created:** {incident.created_at.strftime('%Y-%m-%d %H:%M UTC')}

### Description
{incident.description}

### Timeline
"""
            for event in incident.timeline:
                body += f"- **{event['timestamp']}** - {event['event']}: {event['details']}\n"

            body += f"""

### Responders
{', '.join(incident.responders) if incident.responders else 'None assigned'}

### Slack Channel
[#{incident.slack_channel_name}](https://slack.com/app_redirect?channel={incident.slack_channel_id})

### Summary
{incident.summary if incident.summary else 'Pending...'}

### Action Items
{chr(10).join(['- [ ] ' + item for item in incident.action_items]) if incident.action_items else '- [ ] TBD'}

---
*This issue was automatically created by the Incident War Room system*
"""

            # Create issue
            issue = self.repo.create_issue(
                title=f"[{incident.severity}] {incident.title}",
                body=body,
                labels=["incident", incident.severity.lower(), "automated"]
            )

            return {
                "issue_number": issue.number,
                "issue_url": issue.html_url,
                "issue_id": issue.id
            }

        except GithubException as e:
            print(f"GitHub error: {e}")
            raise

    async def update_incident_issue(self, issue_number: int, incident: Incident):
        """Update existing GitHub issue"""
        try:
            issue = self.repo.get_issue(issue_number)

            # Update body with latest info
            body = issue.body
            # Add new timeline events
            body += f"\n\n### Update - {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}\n"
            body += f"**Status:** {incident.status.value}\n"

            if incident.summary:
                body += f"\n**Latest Summary:** {incident.summary}\n"

            issue.edit(body=body)

            # Update labels if status changed
            if incident.status == IncidentStatus.RESOLVED:
                issue.add_to_labels("resolved")
                issue.create_comment("✅ Incident has been resolved")

        except GithubException as e:
            print(f"GitHub update error: {e}")


# ==================== Notion Integration ====================

class NotionIntegration:
    """Handles Notion operations for incidents"""

    def __init__(self):
        self.client = NotionClient(auth=config.notion_token)
        self.database_id = config.notion_database_id

    async def create_incident_report(self, incident: Incident) -> Dict[str, Any]:
        """Create comprehensive Notion report page"""
        try:
            # Create page in database
            page = await self.client.pages.create(
                parent={"database_id": self.database_id},
                properties={
                    "Title": {
                        "title": [
                            {
                                "text": {
                                    "content": f"[{incident.severity}] {incident.title}"
                                }
                            }
                        ]
                    },
                    "Status": {
                        "select": {
                            "name": incident.status.value.replace("_", " ").title()
                        }
                    },
                    "Severity": {
                        "select": {
                            "name": incident.severity
                        }
                    },
                    "Created": {
                        "date": {
                            "start": incident.created_at.isoformat()
                        }
                    },
                    "Resolved": {
                        "date": {
                            "start": incident.resolved_at.isoformat() if incident.resolved_at else None
                        }
                    }
                },
                children=[
                    {
                        "object": "block",
                        "type": "heading_1",
                        "heading_1": {
                            "rich_text": [{"text": {"content": "Executive Summary"}}]
                        }
                    },
                    {
                        "object": "block",
                        "type": "paragraph",
                        "paragraph": {
                            "rich_text": [
                                {
                                    "text": {
                                        "content": incident.summary or "Summary pending..."
                                    }
                                }
                            ]
                        }
                    },
                    {
                        "object": "block",
                        "type": "heading_2",
                        "heading_2": {
                            "rich_text": [{"text": {"content": "Incident Details"}}]
                        }
                    },
                    {
                        "object": "block",
                        "type": "bulleted_list_item",
                        "bulleted_list_item": {
                            "rich_text": [
                                {"text": {"content": f"ID: {incident.id}"}}
                            ]
                        }
                    },
                    {
                        "object": "block",
                        "type": "bulleted_list_item",
                        "bulleted_list_item": {
                            "rich_text": [
                                {"text": {"content": f"Duration: {self._calculate_duration(incident)}"}}
                            ]
                        }
                    },
                    {
                        "object": "block",
                        "type": "heading_2",
                        "heading_2": {
                            "rich_text": [{"text": {"content": "Timeline"}}]
                        }
                    }
                ]
            )

            # Add timeline as table
            timeline_blocks = []
            for event in incident.timeline:
                timeline_blocks.append({
                    "object": "block",
                    "type": "bulleted_list_item",
                    "bulleted_list_item": {
                        "rich_text": [
                            {
                                "text": {
                                    "content": f"{event['timestamp']} - {event['event']}: {event['details']}"
                                }
                            }
                        ]
                    }
                })

            # Add more sections
            additional_blocks = [
                {
                    "object": "block",
                    "type": "heading_2",
                    "heading_2": {
                        "rich_text": [{"text": {"content": "Root Cause Analysis"}}]
                    }
                },
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {
                        "rich_text": [
                            {
                                "text": {
                                    "content": incident.root_cause or "Analysis pending..."
                                }
                            }
                        ]
                    }
                },
                {
                    "object": "block",
                    "type": "heading_2",
                    "heading_2": {
                        "rich_text": [{"text": {"content": "Action Items"}}]
                    }
                }
            ]

            # Add action items as checklist
            for item in incident.action_items:
                additional_blocks.append({
                    "object": "block",
                    "type": "to_do",
                    "to_do": {
                        "rich_text": [{"text": {"content": item}}],
                        "checked": False
                    }
                })

            # Append all blocks
            await self.client.blocks.children.append(
                block_id=page["id"],
                children=timeline_blocks + additional_blocks
            )

            return {
                "page_id": page["id"],
                "page_url": page["url"]
            }

        except Exception as e:
            print(f"Notion error: {e}")
            raise

    def _calculate_duration(self, incident: Incident) -> str:
        """Calculate incident duration"""
        if incident.resolved_at:
            duration = incident.resolved_at - incident.created_at
        else:
            duration = datetime.utcnow() - incident.created_at

        hours = int(duration.total_seconds() // 3600)
        minutes = int((duration.total_seconds() % 3600) // 60)

        return f"{hours}h {minutes}m"


# ==================== Weaviate Integration ====================

class WeaviateIncidentStore:
    """Store and search incident history in Weaviate"""

    def __init__(self):
        self.client = None
        self.collection_name = "Incidents"

    async def connect(self):
        """Connect to Weaviate"""
        try:
            if config.weaviate_api_key:
                auth_config = weaviate.auth.AuthApiKey(api_key=config.weaviate_api_key)
                self.client = weaviate.connect_to_wcs(
                    cluster_url=config.weaviate_url,
                    auth_credentials=auth_config
                )
            else:
                self.client = weaviate.connect_to_local()

            await self._create_collection()
            return True

        except Exception as e:
            print(f"Weaviate connection error: {e}")
            return False

    async def _create_collection(self):
        """Create incidents collection"""
        try:
            collections = self.client.collections.list_all()
            if self.collection_name in [c.name for c in collections]:
                self.collection = self.client.collections.get(self.collection_name)
                return

            self.collection = self.client.collections.create(
                name=self.collection_name,
                properties=[
                    Property(name="incident_id", data_type=DataType.TEXT),
                    Property(name="title", data_type=DataType.TEXT),
                    Property(name="description", data_type=DataType.TEXT),
                    Property(name="severity", data_type=DataType.TEXT),
                    Property(name="status", data_type=DataType.TEXT),
                    Property(name="summary", data_type=DataType.TEXT),
                    Property(name="root_cause", data_type=DataType.TEXT),
                    Property(name="created_at", data_type=DataType.DATE),
                    Property(name="resolved_at", data_type=DataType.DATE),
                    Property(name="duration_minutes", data_type=DataType.INT),
                ],
                vectorizer_config=Configure.Vectorizer.text2vec_openai(),
                generative_config=Configure.Generative.openai()
            )

        except Exception as e:
            print(f"Collection creation error: {e}")

    async def store_incident(self, incident: Incident):
        """Store incident for historical reference"""
        try:
            duration = 0
            if incident.resolved_at:
                duration = int((incident.resolved_at - incident.created_at).total_seconds() / 60)

            self.collection.data.insert(
                properties={
                    "incident_id": incident.id,
                    "title": incident.title,
                    "description": incident.description,
                    "severity": incident.severity,
                    "status": incident.status.value,
                    "summary": incident.summary,
                    "root_cause": incident.root_cause,
                    "created_at": incident.created_at.isoformat(),
                    "resolved_at": incident.resolved_at.isoformat() if incident.resolved_at else None,
                    "duration_minutes": duration
                }
            )
            return True

        except Exception as e:
            print(f"Failed to store incident: {e}")
            return False

    async def find_similar_incidents(self, description: str, limit: int = 5) -> List[Dict]:
        """Find similar past incidents"""
        try:
            response = self.collection.query.hybrid(
                query=description,
                alpha=0.75,
                limit=limit,
                return_metadata=["score"]
            )

            similar = []
            for obj in response.objects:
                similar.append({
                    "id": obj.properties["incident_id"],
                    "title": obj.properties["title"],
                    "severity": obj.properties["severity"],
                    "root_cause": obj.properties["root_cause"],
                    "similarity": obj.metadata.score
                })

            return similar

        except Exception as e:
            print(f"Search error: {e}")
            return []


# ==================== Vapi Voice Integration ====================

class VapiIncidentVoice:
    """Voice control for incident management"""

    def __init__(self):
        self.client = VapiClient(api_key=config.vapi_api_key)
        self.assistant = None

    async def initialize(self):
        """Initialize voice assistant"""
        try:
            self.assistant = await self.client.assistants.create(
                name="Incident Commander",
                voice="mark",  # Professional male voice
                model="gpt-4",
                system_prompt="""You are an incident commander helping manage technical incidents.
                You can create incidents, update status, escalate to GitHub, and generate reports.
                Be concise and professional. Confirm critical actions.""",
                tools=[
                    {
                        "type": "function",
                        "function": {
                            "name": "create_incident",
                            "description": "Create a new incident",
                            "parameters": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "severity": {"type": "string", "enum": ["SEV1", "SEV2", "SEV3", "SEV4"]},
                                    "description": {"type": "string"}
                                }
                            }
                        }
                    },
                    {
                        "type": "function",
                        "function": {
                            "name": "update_status",
                            "description": "Update incident status",
                            "parameters": {
                                "type": "object",
                                "properties": {
                                    "incident_id": {"type": "string"},
                                    "status": {"type": "string"},
                                    "notes": {"type": "string"}
                                }
                            }
                        }
                    }
                ]
            )
            return True

        except Exception as e:
            print(f"Vapi init error: {e}")
            return False

    async def start_voice_session(self) -> str:
        """Start voice session for incident management"""
        try:
            session = await self.client.sessions.create(
                assistant_id=self.assistant.id,
                webhook_url="http://localhost:8001/vapi/incident-webhook"
            )
            return session.id

        except Exception as e:
            print(f"Voice session error: {e}")
            return ""


# ==================== Main MCP Server ====================

class IncidentWarRoomServer:
    """Main incident war room MCP server"""

    def __init__(self):
        self.app = FastAPI(title="Incident War Room MCP Server")
        self.server = Server("incident-warroom")

        # Initialize components
        self.incident_manager = IncidentManager()
        self.slack = SlackIntegration()
        self.github = GitHubIntegration()
        self.notion = NotionIntegration()
        self.weaviate = WeaviateIncidentStore()
        self.voice = VapiIncidentVoice()
        self.scalekit = Scalekit(
            domain=config.scalekit_domain,
            client_id=config.scalekit_client_id,
            client_secret=config.scalekit_secret
        )

        # OpenAI for summaries
        openai.api_key = config.openai_api_key
        self.llm = ChatOpenAI(temperature=0.3, model="gpt-4")

        self._setup_routes()

    def _setup_routes(self):
        """Setup FastAPI routes"""

        @self.app.on_event("startup")
        async def startup():
            """Initialize services"""
            await self.weaviate.connect()
            await self.voice.initialize()
            print("Incident War Room Server initialized")

        @self.app.post("/incident/create")
        async def create_incident(request: CreateIncidentRequest):
            """Create new incident with full orchestration"""

            # Create incident
            incident = await self.incident_manager.create_incident(request)

            # Create Slack channel
            slack_result = await self.slack.create_incident_channel(incident)
            incident.slack_channel_id = slack_result["channel_id"]
            incident.slack_channel_name = slack_result["channel_name"]

            # Start voice session if requested
            if request.use_voice:
                incident.voice_session_id = await self.voice.start_voice_session()

            # Check for similar past incidents
            similar = await self.weaviate.find_similar_incidents(
                request.description,
                limit=3
            )

            return {
                "incident": incident,
                "slack_channel": slack_result,
                "similar_incidents": similar,
                "voice_session": incident.voice_session_id
            }

        @self.app.post("/incident/escalate")
        async def escalate_to_github(incident_id: str):
            """Escalate incident to GitHub"""

            incident = await self.incident_manager.get_incident(incident_id)
            if not incident:
                raise HTTPException(status_code=404, detail="Incident not found")

            # Generate summary first
            summary = await self._generate_summary(incident)
            incident.summary = summary

            # Create GitHub issue
            github_result = await self.github.create_incident_issue(incident)
            incident.github_issue_number = github_result["issue_number"]
            incident.github_issue_url = github_result["issue_url"]

            # Update Slack
            if incident.slack_channel_id:
                await self.slack.post_update(
                    incident.slack_channel_id,
                    f"📈 Escalated to GitHub: {github_result['issue_url']}"
                )

            # Update status
            await self.incident_manager.update_incident(
                incident_id,
                IncidentStatus.IDENTIFIED,
                "Escalated to GitHub for tracking"
            )

            return {
                "incident_id": incident_id,
                "github_issue": github_result
            }

        @self.app.post("/incident/report")
        async def generate_report(incident_id: str):
            """Generate comprehensive Notion report"""

            incident = await self.incident_manager.get_incident(incident_id)
            if not incident:
                raise HTTPException(status_code=404, detail="Incident not found")

            # Generate executive summary if not exists
            if not incident.summary:
                incident.summary = await self._generate_summary(incident)

            # Analyze for root cause
            incident.root_cause = await self._analyze_root_cause(incident)

            # Generate action items
            incident.action_items = await self._generate_action_items(incident)

            # Create Notion page
            notion_result = await self.notion.create_incident_report(incident)
            incident.notion_page_id = notion_result["page_id"]
            incident.notion_page_url = notion_result["page_url"]

            # Store in Weaviate for future reference
            await self.weaviate.store_incident(incident)

            # Post back to Slack
            if incident.slack_channel_id:
                await self.slack.post_update(
                    incident.slack_channel_id,
                    f"📊 Report generated: {notion_result['page_url']}"
                )

            return {
                "incident_id": incident_id,
                "report_url": notion_result["page_url"],
                "summary": incident.summary,
                "root_cause": incident.root_cause,
                "action_items": incident.action_items
            }

        @self.app.post("/incident/export")
        async def export_incident(incident_id: str, format: str = "markdown"):
            """Export incident as markdown/JSON"""

            incident = await self.incident_manager.get_incident(incident_id)
            if not incident:
                raise HTTPException(status_code=404, detail="Incident not found")

            if format == "json":
                return incident.__dict__

            # Generate markdown
            markdown = f"""# Incident Report: {incident.title}

## Details
- **ID**: {incident.id}
- **Severity**: {incident.severity}
- **Status**: {incident.status.value}
- **Created**: {incident.created_at}
- **Resolved**: {incident.resolved_at or 'Ongoing'}

## Description
{incident.description}

## Timeline
"""
            for event in incident.timeline:
                markdown += f"- {event['timestamp']}: **{event['event']}** - {event['details']}\n"

            markdown += f"""

## Summary
{incident.summary}

## Root Cause
{incident.root_cause}

## Action Items
"""
            for item in incident.action_items:
                markdown += f"- [ ] {item}\n"

            markdown += f"""

## References
- Slack Channel: #{incident.slack_channel_name}
- GitHub Issue: {incident.github_issue_url or 'N/A'}
- Notion Report: {incident.notion_page_url or 'N/A'}
"""

            return {
                "format": "markdown",
                "content": markdown
            }

        @self.app.websocket("/ws/incident/{incident_id}")
        async def incident_websocket(websocket: WebSocket, incident_id: str):
            """Real-time incident updates via WebSocket"""
            await websocket.accept()

            try:
                while True:
                    # Send incident updates
                    incident = await self.incident_manager.get_incident(incident_id)
                    if incident:
                        await websocket.send_json({
                            "type": "update",
                            "incident": incident.__dict__,
                            "timestamp": datetime.utcnow().isoformat()
                        })

                    await asyncio.sleep(5)  # Update every 5 seconds

            except WebSocketDisconnect:
                pass

    async def _generate_summary(self, incident: Incident) -> str:
        """Generate incident summary using LLM"""
        timeline_text = "\n".join([
            f"{e['timestamp']}: {e['event']} - {e['details']}"
            for e in incident.timeline
        ])

        prompt = f"""Generate an executive summary for this incident:

Title: {incident.title}
Description: {incident.description}
Severity: {incident.severity}
Timeline:
{timeline_text}

Provide a concise 2-3 paragraph summary suitable for executives."""

        response = await openai.ChatCompletion.acreate(
            model="gpt-4",
            messages=[
                {"role": "system", "content": "You are an incident response expert."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=300
        )

        return response.choices[0].message.content

    async def _analyze_root_cause(self, incident: Incident) -> str:
        """Analyze root cause from timeline"""
        timeline_text = "\n".join([
            f"{e['timestamp']}: {e['event']} - {e['details']}"
            for e in incident.timeline
        ])

        prompt = f"""Analyze the root cause of this incident:

{incident.description}

Timeline:
{timeline_text}

Identify the most likely root cause based on the timeline and provide a brief explanation."""

        response = await openai.ChatCompletion.acreate(
            model="gpt-4",
            messages=[
                {"role": "system", "content": "You are a senior SRE performing root cause analysis."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=200
        )

        return response.choices[0].message.content

    async def _generate_action_items(self, incident: Incident) -> List[str]:
        """Generate action items from incident"""
        prompt = f"""Based on this incident, generate 3-5 specific action items to prevent recurrence:

Incident: {incident.title}
Root Cause: {incident.root_cause}

Provide actionable items as a bullet list."""

        response = await openai.ChatCompletion.acreate(
            model="gpt-4",
            messages=[
                {"role": "system", "content": "You are an incident response expert focused on prevention."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=200
        )

        # Parse bullet points
        items = []
        for line in response.choices[0].message.content.split("\n"):
            if line.strip().startswith(("- ", "• ", "* ")):
                items.append(line.strip()[2:])

        return items

    async def run(self, port: int = 8001):
        """Run the server"""
        config = uvicorn.Config(
            app=self.app,
            host="0.0.0.0",
            port=port,
            log_level="info"
        )
        server = uvicorn.Server(config)
        await server.serve()


# ==================== Main Entry Point ====================

async def main():
    """Main entry point"""
    print("=" * 60)
    print("Slack Incident War Room MCP Server")
    print("Unified incident management across Slack, GitHub & Notion")
    print("Enhanced with Weaviate, Scalekit SSO & Vapi Voice")
    print("=" * 60)

    server = IncidentWarRoomServer()

    print("\nStarting server on http://localhost:8001")
    print("\nEndpoints:")
    print("  POST /incident/create - Create new incident")
    print("  POST /incident/escalate - Escalate to GitHub")
    print("  POST /incident/report - Generate Notion report")
    print("  POST /incident/export - Export as markdown/JSON")
    print("  WS /ws/incident/{id} - Real-time updates")

    await server.run()


if __name__ == "__main__":
    asyncio.run(main())