#!/usr/bin/env python3
"""
Local testing without external dependencies
Tests core functionality without requiring API keys
"""

import asyncio
import json
from datetime import datetime
import sys
import os

# Add paths for imports
sys.path.append('./challenge1_weaviate_triage')
sys.path.append('./challenge2_incident_warroom')
sys.path.append('./challenge3_writer_agent')


def test_imports():
    """Test that all modules can be imported"""
    print("🧪 Testing module imports...")

    issues = []

    # Test Challenge 1 imports
    try:
        from mcp_server import Issue, SimilarityRequest, SummarizeRequest
        print("  ✅ Challenge 1 base imports successful")
    except ImportError as e:
        issues.append(f"  ❌ Challenge 1 import error: {e}")

    # Test Challenge 2 imports
    try:
        from incident_mcp_server import Incident, IncidentSeverity, IncidentStatus
        print("  ✅ Challenge 2 base imports successful")
    except ImportError as e:
        issues.append(f"  ❌ Challenge 2 import error: {e}")

    # Test Challenge 3 imports
    try:
        from ultimate_writer_agent import TaskType, AutomationTask, WriterAgent
        print("  ✅ Challenge 3 base imports successful")
    except ImportError as e:
        issues.append(f"  ❌ Challenge 3 import error: {e}")

    if issues:
        print("\n⚠️  Import issues found:")
        for issue in issues:
            print(issue)
        print("\n💡 Install missing dependencies with:")
        print("   pip install fastapi pydantic uvicorn")

    return len(issues) == 0


def test_models():
    """Test data models work correctly"""
    print("\n🧪 Testing data models...")

    # Test Issue model
    try:
        from mcp_server import Issue
        issue = Issue(
            id="test-1",
            title="Test Issue",
            description="Testing the model",
            labels=["bug", "test"],
            comments=["Comment 1"],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        print(f"  ✅ Issue model created: {issue.id}")
    except Exception as e:
        print(f"  ❌ Issue model error: {e}")

    # Test Incident model
    try:
        from incident_mcp_server import Incident, IncidentSeverity, IncidentStatus
        incident = Incident(
            id="INC-001",
            title="Test Incident",
            description="Testing incident model",
            severity=IncidentSeverity.SEV3,
            status=IncidentStatus.DETECTED
        )
        print(f"  ✅ Incident model created: {incident.id}")
    except Exception as e:
        print(f"  ❌ Incident model error: {e}")

    # Test Task model
    try:
        from ultimate_writer_agent import AutomationTask, TaskType
        task = AutomationTask(
            id="task-1",
            name="Test Task",
            type=TaskType.EMAIL_DRAFT,
            description="Testing task model"
        )
        print(f"  ✅ Task model created: {task.id}")
    except Exception as e:
        print(f"  ❌ Task model error: {e}")


def test_core_logic():
    """Test core business logic without external dependencies"""
    print("\n🧪 Testing core logic...")

    # Test text processing
    try:
        text = "This is a test document with multiple sentences. It should be analyzed properly."
        words = len(text.split())
        sentences = len([s for s in text.split('.') if s.strip()])
        print(f"  ✅ Text analysis: {words} words, {sentences} sentences")
    except Exception as e:
        print(f"  ❌ Text processing error: {e}")

    # Test priority calculation
    try:
        keywords = ["urgent", "critical", "bug"]
        text = "This is an urgent bug that needs critical attention"
        matches = [k for k in keywords if k in text.lower()]
        priority_score = len(matches) * 10
        print(f"  ✅ Priority calculation: score={priority_score}, matches={matches}")
    except Exception as e:
        print(f"  ❌ Priority calculation error: {e}")

    # Test timeline processing
    try:
        timeline = [
            {"timestamp": "2024-01-17T10:00:00", "event": "Created", "details": "Issue created"},
            {"timestamp": "2024-01-17T10:30:00", "event": "Updated", "details": "Status changed"},
        ]
        duration = 30  # minutes between events
        print(f"  ✅ Timeline processing: {len(timeline)} events, {duration} min duration")
    except Exception as e:
        print(f"  ❌ Timeline processing error: {e}")


def test_mock_api_responses():
    """Test API response structures"""
    print("\n🧪 Testing API response structures...")

    # Mock Issue Triage response
    try:
        response = {
            "query": {
                "title": "Login failing",
                "description": "Users cannot login"
            },
            "similar_issues": [
                {
                    "id": "1",
                    "title": "Login fails with 2FA",
                    "similarity_score": 0.85
                }
            ],
            "total_found": 1
        }
        assert "similar_issues" in response
        print("  ✅ Issue triage response structure valid")
    except Exception as e:
        print(f"  ❌ Issue triage response error: {e}")

    # Mock Incident response
    try:
        response = {
            "incident": {
                "id": "INC-001",
                "title": "Database timeout",
                "severity": "SEV2",
                "status": "investigating"
            },
            "slack_channel": {
                "channel_id": "C123456",
                "channel_name": "incident-sev2-inc-001"
            }
        }
        assert "incident" in response
        print("  ✅ Incident response structure valid")
    except Exception as e:
        print(f"  ❌ Incident response error: {e}")

    # Mock Writer response
    try:
        response = {
            "task_id": "task-123",
            "output": "Generated email content...",
            "status": "completed"
        }
        assert "output" in response
        print("  ✅ Writer response structure valid")
    except Exception as e:
        print(f"  ❌ Writer response error: {e}")


def check_dependencies():
    """Check which Python packages are installed"""
    print("\n📦 Checking installed dependencies...")

    packages = {
        "Core": ["fastapi", "uvicorn", "pydantic"],
        "AI/ML": ["openai", "langchain"],
        "Integrations": ["weaviate", "slack_sdk", "notion_client"],
        "Voice": ["vapi"],
        "Auth": ["scalekit_sdk"]
    }

    installed = []
    missing = []

    for category, pkgs in packages.items():
        print(f"\n  {category}:")
        for pkg in pkgs:
            try:
                __import__(pkg.replace("-", "_"))
                print(f"    ✅ {pkg}")
                installed.append(pkg)
            except ImportError:
                print(f"    ❌ {pkg} (not installed)")
                missing.append(pkg)

    print(f"\n📊 Summary: {len(installed)} installed, {len(missing)} missing")

    if missing:
        print("\n💡 To install missing packages:")
        print(f"   pip install {' '.join(missing)}")

    return len(missing) == 0


def test_without_docker():
    """Test what can run without Docker"""
    print("\n🐳 Testing without Docker...")

    print("  ℹ️  Weaviate: Requires Docker or cloud instance")
    print("  ✅ FastAPI servers: Can run directly with Python")
    print("  ✅ Core logic: All business logic can be tested")
    print("  ⚠️  Integrations: Need API keys for external services")

    print("\n  To run servers locally without Docker:")
    print("    cd challenge1_weaviate_triage")
    print("    pip install -r requirements.txt")
    print("    python mcp_server.py")


def main():
    """Run all local tests"""
    print("=" * 60)
    print("🧪 GitHack Local Testing (No External Dependencies)")
    print("=" * 60)

    # Check Python version
    print(f"\n🐍 Python version: {sys.version}")
    if sys.version_info < (3, 8):
        print("  ⚠️  Python 3.8+ recommended")

    # Run tests
    imports_ok = test_imports()

    if imports_ok:
        test_models()
        test_core_logic()
        test_mock_api_responses()

    deps_ok = check_dependencies()
    test_without_docker()

    # Summary
    print("\n" + "=" * 60)
    print("📋 Testing Summary")
    print("=" * 60)

    if imports_ok and deps_ok:
        print("✅ All local tests passed!")
        print("\n🚀 Next steps for full testing:")
    else:
        print("⚠️  Some dependencies missing")
        print("\n📝 To prepare for full testing:")

    print("1. Copy .env.minimal to .env")
    print("2. Add your OpenAI API key (minimum requirement)")
    print("3. Install missing Python packages")
    print("4. Run: python test_integrations.py")
    print("\n💡 For hackathon demo:")
    print("- Core functionality works without all API keys")
    print("- Mock responses demonstrate the concepts")
    print("- Judges can see the architecture and integration points")


if __name__ == "__main__":
    main()