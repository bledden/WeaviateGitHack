#!/usr/bin/env python3
"""
Writer Ultimate Agent - Intelligent Task Automation
====================================================
Automates repetitive tasks with Writer AI, Weaviate, Scalekit & Vapi
"""

import asyncio
import json
import os
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from enum import Enum
import hashlib
import re
from collections import defaultdict

# Core dependencies
from fastapi import FastAPI, HTTPException, BackgroundTasks, UploadFile, File
from pydantic import BaseModel
import uvicorn

# Writer AI integration
from langchain_writer import ChatWriter
from writer import Writer, WriterError
from writer.tools import WriterTools

# Weaviate for content management
import weaviate
from weaviate.classes.config import Configure, DataType, Property

# Scalekit for team collaboration
from scalekit_sdk import Scalekit

# Vapi for voice automation
import vapi
from vapi import VapiClient

# Document processing
from docx import Document
from PyPDF2 import PdfReader
import pandas as pd
import markdown2
from bs4 import BeautifulSoup

# Automation tools
import schedule
from croniter import croniter
import pyautogui
import keyboard

# Email integration
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import imaplib
import email

# Calendar integration
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from datetime import datetime, timedelta


# ==================== Configuration ====================

@dataclass
class WriterConfig:
    """Configuration for Writer Agent"""
    # Writer API
    writer_api_key: str = os.getenv("WRITER_API_KEY", "")
    writer_org_id: str = os.getenv("WRITER_ORG_ID", "")

    # Weaviate
    weaviate_url: str = os.getenv("WEAVIATE_URL", "http://localhost:8080")
    weaviate_api_key: str = os.getenv("WEAVIATE_API_KEY", "")

    # Scalekit
    scalekit_domain: str = os.getenv("SCALEKIT_DOMAIN", "")
    scalekit_client_id: str = os.getenv("SCALEKIT_CLIENT_ID", "")
    scalekit_secret: str = os.getenv("SCALEKIT_SECRET", "")

    # Vapi
    vapi_api_key: str = os.getenv("VAPI_API_KEY", "")

    # Email
    smtp_server: str = os.getenv("SMTP_SERVER", "smtp.gmail.com")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    email_address: str = os.getenv("EMAIL_ADDRESS", "")
    email_password: str = os.getenv("EMAIL_PASSWORD", "")

    # Google Calendar
    google_calendar_id: str = os.getenv("GOOGLE_CALENDAR_ID", "primary")

config = WriterConfig()


# ==================== Models ====================

class TaskType(str, Enum):
    """Types of automatable tasks"""
    EMAIL_DRAFT = "email_draft"
    DOCUMENT_SUMMARY = "document_summary"
    MEETING_NOTES = "meeting_notes"
    CODE_REVIEW = "code_review"
    CONTENT_GENERATION = "content_generation"
    REPORT_CREATION = "report_creation"
    DATA_ANALYSIS = "data_analysis"
    TRANSLATION = "translation"
    PROOFREADING = "proofreading"
    RESEARCH = "research"
    SOCIAL_MEDIA = "social_media"
    CUSTOMER_RESPONSE = "customer_response"


@dataclass
class AutomationTask:
    """Automated task definition"""
    id: str
    name: str
    type: TaskType
    description: str
    schedule: Optional[str] = None  # Cron expression
    trigger: Optional[str] = None  # Event trigger
    input_source: str = ""
    output_destination: str = ""
    parameters: Dict[str, Any] = field(default_factory=dict)
    last_run: Optional[datetime] = None
    next_run: Optional[datetime] = None
    enabled: bool = True
    created_by: str = ""
    team_access: List[str] = field(default_factory=list)


class TaskRequest(BaseModel):
    """Request to create/execute task"""
    name: str
    type: TaskType
    description: str
    input_data: Optional[str] = None
    parameters: Dict[str, Any] = {}
    voice_input: bool = False
    schedule: Optional[str] = None


# ==================== Writer AI Integration ====================

class WriterAgent:
    """Core Writer AI agent for task automation"""

    def __init__(self):
        # Initialize Writer
        self.writer = Writer(api_key=config.writer_api_key)
        self.chat_writer = ChatWriter(
            model="palmyra-x5",
            temperature=0.7,
            max_tokens=2000,
            api_key=config.writer_api_key
        )
        self.tools = WriterTools()

    async def process_email_draft(self, context: Dict[str, Any]) -> str:
        """Generate professional email draft"""
        prompt = f"""
        Write a professional email based on:
        To: {context.get('recipient', 'recipient')}
        Subject: {context.get('subject', 'subject')}
        Context: {context.get('context', '')}
        Tone: {context.get('tone', 'professional')}

        Include proper greeting, body, and signature.
        """

        messages = [
            ("system", "You are an expert business communication specialist."),
            ("human", prompt)
        ]

        response = await self.chat_writer.ainvoke(messages)
        return response.content

    async def summarize_document(self, document: str, style: str = "executive") -> str:
        """Summarize long documents"""
        style_prompts = {
            "executive": "Provide a concise executive summary focusing on key decisions and actions.",
            "technical": "Provide a technical summary with implementation details.",
            "bullet": "Provide a bullet-point summary of main points."
        }

        messages = [
            ("system", f"You are an expert at document analysis. {style_prompts.get(style, style_prompts['executive'])}"),
            ("human", f"Summarize this document:\n\n{document[:5000]}")  # Truncate for context
        ]

        response = await self.chat_writer.ainvoke(messages)
        return response.content

    async def generate_meeting_notes(self, transcript: str, attendees: List[str]) -> Dict[str, Any]:
        """Convert meeting transcript to structured notes"""
        prompt = f"""
        Convert this meeting transcript into structured notes:

        Attendees: {', '.join(attendees)}
        Transcript: {transcript}

        Format:
        1. Key Discussion Points
        2. Decisions Made
        3. Action Items (with owners)
        4. Next Steps
        """

        messages = [
            ("system", "You are an expert meeting facilitator and note-taker."),
            ("human", prompt)
        ]

        response = await self.chat_writer.ainvoke(messages)

        # Parse structured response
        notes = {
            "raw_notes": response.content,
            "attendees": attendees,
            "date": datetime.utcnow().isoformat(),
            "action_items": self._extract_action_items(response.content)
        }

        return notes

    async def review_code(self, code: str, language: str = "python") -> Dict[str, Any]:
        """Provide code review with suggestions"""
        messages = [
            ("system", f"You are an expert {language} developer performing code review."),
            ("human", f"""Review this {language} code for:
            1. Bugs and errors
            2. Performance issues
            3. Security vulnerabilities
            4. Best practices
            5. Suggestions for improvement

            Code:
            ```{language}
            {code}
            ```""")
        ]

        response = await self.chat_writer.ainvoke(messages)

        return {
            "review": response.content,
            "language": language,
            "timestamp": datetime.utcnow().isoformat()
        }

    async def generate_content(self, topic: str, content_type: str, length: int = 500) -> str:
        """Generate various content types"""
        content_prompts = {
            "blog": "Write an engaging blog post",
            "social": "Create social media content with hashtags",
            "newsletter": "Write a newsletter section",
            "documentation": "Write technical documentation",
            "marketing": "Create marketing copy"
        }

        messages = [
            ("system", f"You are a content creation expert."),
            ("human", f"""{content_prompts.get(content_type, 'Create content')} about:
            Topic: {topic}
            Length: approximately {length} words
            Include relevant examples and actionable insights.""")
        ]

        response = await self.chat_writer.ainvoke(messages)
        return response.content

    async def create_report(self, data: Dict[str, Any], template: str = "standard") -> str:
        """Generate formatted reports from data"""
        # Convert data to readable format
        data_summary = json.dumps(data, indent=2)[:2000]  # Truncate

        messages = [
            ("system", "You are an expert report writer and data analyst."),
            ("human", f"""Create a professional report from this data:

            {data_summary}

            Format as a {template} report with:
            1. Executive Summary
            2. Key Findings
            3. Data Analysis
            4. Recommendations
            5. Conclusion""")
        ]

        response = await self.chat_writer.ainvoke(messages)
        return response.content

    async def translate_text(self, text: str, target_language: str, preserve_formatting: bool = True) -> str:
        """Translate text while preserving tone and formatting"""
        messages = [
            ("system", f"You are an expert translator. Translate to {target_language} while preserving tone and meaning."),
            ("human", f"""Translate the following text to {target_language}:

            {text}

            {"Preserve all formatting, line breaks, and structure." if preserve_formatting else ""}""")
        ]

        response = await self.chat_writer.ainvoke(messages)
        return response.content

    async def proofread_document(self, document: str) -> Dict[str, Any]:
        """Proofread and suggest improvements"""
        messages = [
            ("system", "You are an expert editor and proofreader."),
            ("human", f"""Proofread this document and provide:
            1. Grammar and spelling corrections
            2. Style improvements
            3. Clarity enhancements
            4. Overall feedback

            Document:
            {document[:3000]}""")
        ]

        response = await self.chat_writer.ainvoke(messages)

        return {
            "corrections": response.content,
            "word_count": len(document.split()),
            "readability_score": self._calculate_readability(document)
        }

    def _extract_action_items(self, text: str) -> List[str]:
        """Extract action items from text"""
        lines = text.split('\n')
        action_items = []

        for line in lines:
            if any(keyword in line.lower() for keyword in ['action:', 'todo:', 'task:', '[ ]']):
                action_items.append(line.strip())

        return action_items

    def _calculate_readability(self, text: str) -> float:
        """Calculate simple readability score"""
        sentences = len(re.split('[.!?]', text))
        words = len(text.split())
        if sentences == 0:
            return 0

        avg_words_per_sentence = words / sentences
        # Simple readability formula
        return max(0, min(100, 100 - (avg_words_per_sentence - 15) * 2))


# ==================== Weaviate Content Manager ====================

class WeaviateContentManager:
    """Manage generated content in Weaviate"""

    def __init__(self):
        self.client = None
        self.collection_name = "WriterContent"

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
        """Create content collection"""
        try:
            collections = self.client.collections.list_all()
            if self.collection_name in [c.name for c in collections]:
                self.collection = self.client.collections.get(self.collection_name)
                return

            self.collection = self.client.collections.create(
                name=self.collection_name,
                properties=[
                    Property(name="content_id", data_type=DataType.TEXT),
                    Property(name="type", data_type=DataType.TEXT),
                    Property(name="title", data_type=DataType.TEXT),
                    Property(name="content", data_type=DataType.TEXT),
                    Property(name="metadata", data_type=DataType.TEXT),
                    Property(name="created_at", data_type=DataType.DATE),
                    Property(name="created_by", data_type=DataType.TEXT),
                    Property(name="tags", data_type=DataType.TEXT_ARRAY),
                ],
                vectorizer_config=Configure.Vectorizer.text2vec_openai(),
                generative_config=Configure.Generative.openai()
            )

        except Exception as e:
            print(f"Collection creation error: {e}")

    async def store_content(self, content_type: str, title: str, content: str, metadata: Dict = {}, tags: List[str] = []) -> str:
        """Store generated content"""
        try:
            content_id = hashlib.md5(f"{title}{datetime.utcnow()}".encode()).hexdigest()

            self.collection.data.insert(
                properties={
                    "content_id": content_id,
                    "type": content_type,
                    "title": title,
                    "content": content,
                    "metadata": json.dumps(metadata),
                    "created_at": datetime.utcnow().isoformat(),
                    "created_by": metadata.get("user", "system"),
                    "tags": tags
                }
            )

            return content_id

        except Exception as e:
            print(f"Failed to store content: {e}")
            return ""

    async def search_content(self, query: str, content_type: str = None, limit: int = 10) -> List[Dict]:
        """Search stored content"""
        try:
            where_filter = None
            if content_type:
                where_filter = {
                    "path": ["type"],
                    "operator": "Equal",
                    "valueText": content_type
                }

            response = self.collection.query.hybrid(
                query=query,
                where=where_filter,
                limit=limit,
                return_metadata=["score"]
            )

            results = []
            for obj in response.objects:
                results.append({
                    "id": obj.properties["content_id"],
                    "type": obj.properties["type"],
                    "title": obj.properties["title"],
                    "content": obj.properties["content"][:200] + "...",
                    "created_at": obj.properties["created_at"],
                    "score": obj.metadata.score
                })

            return results

        except Exception as e:
            print(f"Search error: {e}")
            return []


# ==================== Vapi Voice Automation ====================

class VapiVoiceAutomation:
    """Voice-controlled task automation"""

    def __init__(self):
        self.client = VapiClient(api_key=config.vapi_api_key)
        self.assistant = None

    async def initialize(self):
        """Initialize voice assistant"""
        try:
            self.assistant = await self.client.assistants.create(
                name="Writer Task Assistant",
                voice="alloy",
                model="gpt-4",
                system_prompt="""You are a productivity assistant that helps automate writing tasks.
                You can draft emails, summarize documents, create reports, and handle various content tasks.
                Be efficient and professional. Confirm task details before execution.""",
                tools=[
                    {
                        "type": "function",
                        "function": {
                            "name": "create_task",
                            "description": "Create an automation task",
                            "parameters": {
                                "type": "object",
                                "properties": {
                                    "task_type": {"type": "string"},
                                    "description": {"type": "string"},
                                    "parameters": {"type": "object"}
                                }
                            }
                        }
                    },
                    {
                        "type": "function",
                        "function": {
                            "name": "execute_task",
                            "description": "Execute a specific task",
                            "parameters": {
                                "type": "object",
                                "properties": {
                                    "task_id": {"type": "string"},
                                    "input_data": {"type": "string"}
                                }
                            }
                        }
                    }
                ]
            )
            return True

        except Exception as e:
            print(f"Vapi initialization error: {e}")
            return False

    async def process_voice_command(self, audio_data: bytes) -> Dict[str, Any]:
        """Process voice command for task automation"""
        try:
            # Transcribe audio
            transcript = await self.client.transcribe(audio_data)

            # Process with assistant
            response = await self.assistant.process(transcript.text)

            # Extract intent
            intent = self._extract_intent(transcript.text)

            return {
                "transcript": transcript.text,
                "intent": intent,
                "response": response.text,
                "confidence": transcript.confidence
            }

        except Exception as e:
            print(f"Voice processing error: {e}")
            return {"error": str(e)}

    def _extract_intent(self, text: str) -> Tuple[str, Dict]:
        """Extract intent and parameters from voice command"""
        text_lower = text.lower()

        # Email intents
        if "email" in text_lower or "draft" in text_lower:
            return "email_draft", {"type": "email"}

        # Document intents
        elif "summarize" in text_lower or "summary" in text_lower:
            return "document_summary", {"type": "summary"}

        # Meeting intents
        elif "meeting" in text_lower or "notes" in text_lower:
            return "meeting_notes", {"type": "meeting"}

        # Report intents
        elif "report" in text_lower:
            return "report_creation", {"type": "report"}

        # Content generation
        elif "write" in text_lower or "create" in text_lower:
            return "content_generation", {"type": "content"}

        else:
            return "unknown", {}


# ==================== Task Scheduler ====================

class TaskScheduler:
    """Schedule and execute automated tasks"""

    def __init__(self, writer_agent: WriterAgent, content_manager: WeaviateContentManager):
        self.writer = writer_agent
        self.content_manager = content_manager
        self.tasks: Dict[str, AutomationTask] = {}
        self.running = False

    async def add_task(self, task: AutomationTask):
        """Add task to scheduler"""
        self.tasks[task.id] = task

        if task.schedule:
            # Calculate next run time
            cron = croniter(task.schedule, datetime.utcnow())
            task.next_run = cron.get_next(datetime)

    async def execute_task(self, task_id: str, input_data: str = None) -> Dict[str, Any]:
        """Execute a specific task"""
        if task_id not in self.tasks:
            return {"error": "Task not found"}

        task = self.tasks[task_id]
        result = {"task_id": task_id, "status": "started"}

        try:
            # Execute based on task type
            if task.type == TaskType.EMAIL_DRAFT:
                content = await self.writer.process_email_draft(task.parameters)
                result["output"] = content

            elif task.type == TaskType.DOCUMENT_SUMMARY:
                content = await self.writer.summarize_document(
                    input_data or task.parameters.get("document", ""),
                    task.parameters.get("style", "executive")
                )
                result["output"] = content

            elif task.type == TaskType.MEETING_NOTES:
                notes = await self.writer.generate_meeting_notes(
                    input_data or task.parameters.get("transcript", ""),
                    task.parameters.get("attendees", [])
                )
                result["output"] = notes

            elif task.type == TaskType.CODE_REVIEW:
                review = await self.writer.review_code(
                    input_data or task.parameters.get("code", ""),
                    task.parameters.get("language", "python")
                )
                result["output"] = review

            elif task.type == TaskType.CONTENT_GENERATION:
                content = await self.writer.generate_content(
                    task.parameters.get("topic", ""),
                    task.parameters.get("content_type", "blog"),
                    task.parameters.get("length", 500)
                )
                result["output"] = content

            elif task.type == TaskType.REPORT_CREATION:
                report = await self.writer.create_report(
                    task.parameters.get("data", {}),
                    task.parameters.get("template", "standard")
                )
                result["output"] = report

            elif task.type == TaskType.TRANSLATION:
                translation = await self.writer.translate_text(
                    input_data or task.parameters.get("text", ""),
                    task.parameters.get("target_language", "Spanish")
                )
                result["output"] = translation

            elif task.type == TaskType.PROOFREADING:
                corrections = await self.writer.proofread_document(
                    input_data or task.parameters.get("document", "")
                )
                result["output"] = corrections

            # Store result in Weaviate
            if "output" in result:
                content_id = await self.content_manager.store_content(
                    content_type=task.type,
                    title=task.name,
                    content=str(result["output"]),
                    metadata={"task_id": task_id},
                    tags=task.parameters.get("tags", [])
                )
                result["content_id"] = content_id

            # Update task
            task.last_run = datetime.utcnow()
            if task.schedule:
                cron = croniter(task.schedule, task.last_run)
                task.next_run = cron.get_next(datetime)

            result["status"] = "completed"

        except Exception as e:
            result["status"] = "failed"
            result["error"] = str(e)

        return result

    async def run_scheduler(self):
        """Run the task scheduler"""
        self.running = True

        while self.running:
            now = datetime.utcnow()

            for task_id, task in self.tasks.items():
                if task.enabled and task.next_run and task.next_run <= now:
                    # Execute scheduled task
                    result = await self.execute_task(task_id)
                    print(f"Executed scheduled task {task_id}: {result['status']}")

            await asyncio.sleep(60)  # Check every minute


# ==================== Main Application ====================

class UltimateWriterApp:
    """Main Writer automation application"""

    def __init__(self):
        self.app = FastAPI(title="Writer Ultimate Agent")

        # Initialize components
        self.writer_agent = WriterAgent()
        self.content_manager = WeaviateContentManager()
        self.voice = VapiVoiceAutomation()
        self.scheduler = TaskScheduler(self.writer_agent, self.content_manager)

        # Scalekit for team features
        self.scalekit = Scalekit(
            domain=config.scalekit_domain,
            client_id=config.scalekit_client_id,
            client_secret=config.scalekit_secret
        )

        self._setup_routes()

    def _setup_routes(self):
        """Setup API routes"""

        @self.app.on_event("startup")
        async def startup():
            """Initialize services"""
            await self.content_manager.connect()
            await self.voice.initialize()

            # Start scheduler in background
            asyncio.create_task(self.scheduler.run_scheduler())

            print("Writer Ultimate Agent initialized")

        @self.app.get("/")
        async def root():
            """Health check"""
            return {
                "service": "Writer Ultimate Agent",
                "status": "running",
                "capabilities": [task.value for task in TaskType]
            }

        @self.app.post("/task/create")
        async def create_task(request: TaskRequest):
            """Create new automation task"""

            # Process voice input if requested
            if request.voice_input:
                # Would handle voice input here
                pass

            # Create task
            task_id = hashlib.md5(f"{request.name}{datetime.utcnow()}".encode()).hexdigest()[:12]

            task = AutomationTask(
                id=task_id,
                name=request.name,
                type=request.type,
                description=request.description,
                schedule=request.schedule,
                parameters=request.parameters
            )

            await self.scheduler.add_task(task)

            return {
                "task_id": task_id,
                "name": task.name,
                "type": task.type,
                "schedule": task.schedule,
                "next_run": task.next_run.isoformat() if task.next_run else None
            }

        @self.app.post("/task/execute/{task_id}")
        async def execute_task(task_id: str, input_data: str = None):
            """Execute a specific task"""
            result = await self.scheduler.execute_task(task_id, input_data)
            return result

        @self.app.get("/task/list")
        async def list_tasks():
            """List all automation tasks"""
            return {
                "tasks": [
                    {
                        "id": task.id,
                        "name": task.name,
                        "type": task.type,
                        "enabled": task.enabled,
                        "last_run": task.last_run.isoformat() if task.last_run else None,
                        "next_run": task.next_run.isoformat() if task.next_run else None
                    }
                    for task in self.scheduler.tasks.values()
                ]
            }

        @self.app.post("/content/search")
        async def search_content(query: str, content_type: str = None):
            """Search generated content"""
            results = await self.content_manager.search_content(
                query=query,
                content_type=content_type
            )
            return {"query": query, "results": results}

        @self.app.post("/voice/command")
        async def voice_command(audio_file: UploadFile = File(...)):
            """Process voice command"""
            audio_data = await audio_file.read()
            result = await self.voice.process_voice_command(audio_data)

            # Execute based on intent
            if result.get("intent") == "email_draft":
                # Create email draft task
                pass

            return result

        # Specific task endpoints for direct access

        @self.app.post("/email/draft")
        async def draft_email(
            recipient: str,
            subject: str,
            context: str,
            tone: str = "professional"
        ):
            """Generate email draft"""
            content = await self.writer_agent.process_email_draft({
                "recipient": recipient,
                "subject": subject,
                "context": context,
                "tone": tone
            })

            # Store in Weaviate
            content_id = await self.content_manager.store_content(
                content_type="email",
                title=subject,
                content=content,
                tags=["email", tone]
            )

            return {
                "content_id": content_id,
                "email": content
            }

        @self.app.post("/document/summarize")
        async def summarize_document(
            file: UploadFile = File(...),
            style: str = "executive"
        ):
            """Summarize uploaded document"""
            content = await file.read()
            text = content.decode('utf-8', errors='ignore')

            summary = await self.writer_agent.summarize_document(text, style)

            return {
                "filename": file.filename,
                "summary": summary,
                "word_count": len(text.split())
            }

        @self.app.post("/meeting/transcribe")
        async def transcribe_meeting(
            audio_file: UploadFile = File(...),
            attendees: List[str] = []
        ):
            """Transcribe and create meeting notes"""
            # Would integrate with speech-to-text service
            # For demo, assume we have transcript
            transcript = "Sample meeting transcript..."

            notes = await self.writer_agent.generate_meeting_notes(
                transcript=transcript,
                attendees=attendees
            )

            # Store notes
            content_id = await self.content_manager.store_content(
                content_type="meeting_notes",
                title=f"Meeting - {datetime.utcnow().strftime('%Y-%m-%d')}",
                content=json.dumps(notes),
                tags=["meeting", "notes"]
            )

            return {
                "content_id": content_id,
                "notes": notes
            }

        @self.app.post("/report/generate")
        async def generate_report(
            data: Dict[str, Any],
            template: str = "standard"
        ):
            """Generate report from data"""
            report = await self.writer_agent.create_report(data, template)

            # Store report
            content_id = await self.content_manager.store_content(
                content_type="report",
                title=f"Report - {datetime.utcnow().strftime('%Y-%m-%d')}",
                content=report,
                tags=["report", template]
            )

            return {
                "content_id": content_id,
                "report": report
            }

        @self.app.get("/stats/productivity")
        async def productivity_stats(days: int = 7):
            """Get productivity statistics"""
            cutoff_date = datetime.utcnow() - timedelta(days=days)

            stats = {
                "period": f"Last {days} days",
                "tasks_completed": 0,
                "time_saved_hours": 0,
                "content_generated": 0,
                "by_type": defaultdict(int)
            }

            for task in self.scheduler.tasks.values():
                if task.last_run and task.last_run >= cutoff_date:
                    stats["tasks_completed"] += 1
                    stats["by_type"][task.type] += 1

            # Estimate time saved (5 minutes per automated task)
            stats["time_saved_hours"] = round(stats["tasks_completed"] * 5 / 60, 1)

            return stats

    async def run(self, port: int = 8002):
        """Run the application"""
        config = uvicorn.Config(
            app=self.app,
            host="0.0.0.0",
            port=port,
            log_level="info"
        )
        server = uvicorn.Server(config)
        await server.serve()


# ==================== Daily Task Examples ====================

class DailyAutomations:
    """Pre-configured daily automation tasks"""

    @staticmethod
    def get_daily_tasks() -> List[AutomationTask]:
        """Get common daily automation tasks"""
        return [
            AutomationTask(
                id="daily_emails",
                name="Draft Daily Email Responses",
                type=TaskType.EMAIL_DRAFT,
                description="Draft responses to common email types",
                schedule="0 9 * * *",  # 9 AM daily
                parameters={
                    "tone": "professional",
                    "auto_categorize": True
                }
            ),
            AutomationTask(
                id="meeting_summary",
                name="Summarize Meeting Notes",
                type=TaskType.MEETING_NOTES,
                description="Process and summarize meeting recordings",
                schedule="0 17 * * *",  # 5 PM daily
                parameters={
                    "send_to_attendees": True,
                    "create_action_items": True
                }
            ),
            AutomationTask(
                id="daily_report",
                name="Generate Daily Report",
                type=TaskType.REPORT_CREATION,
                description="Create daily productivity report",
                schedule="0 18 * * *",  # 6 PM daily
                parameters={
                    "template": "daily_summary",
                    "include_metrics": True
                }
            ),
            AutomationTask(
                id="content_creation",
                name="Social Media Content",
                type=TaskType.SOCIAL_MEDIA,
                description="Generate social media posts",
                schedule="0 10 * * *",  # 10 AM daily
                parameters={
                    "platforms": ["twitter", "linkedin"],
                    "topics": ["productivity", "ai", "automation"]
                }
            ),
            AutomationTask(
                id="document_review",
                name="Review Pending Documents",
                type=TaskType.PROOFREADING,
                description="Proofread and improve queued documents",
                schedule="0 14 * * *",  # 2 PM daily
                parameters={
                    "check_grammar": True,
                    "improve_clarity": True
                }
            )
        ]


# ==================== Main Entry Point ====================

async def main():
    """Main entry point"""
    print("=" * 60)
    print("Writer Ultimate Agent")
    print("Automate Your Daily Writing Tasks with AI")
    print("Powered by Writer, Weaviate, Scalekit & Vapi")
    print("=" * 60)

    app = UltimateWriterApp()

    # Add default daily tasks
    daily_tasks = DailyAutomations.get_daily_tasks()
    for task in daily_tasks:
        await app.scheduler.add_task(task)
        print(f"Added automation: {task.name}")

    print("\nStarting Writer Agent on http://localhost:8002")
    print("\nCapabilities:")
    print("  ✍️  Email drafting and responses")
    print("  📝 Document summarization")
    print("  🎤 Meeting transcription and notes")
    print("  💻 Code review and documentation")
    print("  📊 Report generation")
    print("  🌐 Multi-language translation")
    print("  ✅ Proofreading and editing")
    print("  🔊 Voice-controlled automation")

    print("\nTime-saving potential: 2-3 hours daily")

    await app.run()


if __name__ == "__main__":
    asyncio.run(main())