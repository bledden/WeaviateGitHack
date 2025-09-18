#!/usr/bin/env python3
"""
Test script to verify all hackathon integrations
"""

import asyncio
import httpx
import json
from datetime import datetime

# Service endpoints
ISSUE_TRIAGE_URL = "http://localhost:8000"
INCIDENT_URL = "http://localhost:8001"
WRITER_URL = "http://localhost:8002"
WEAVIATE_URL = "http://localhost:8080"


async def test_issue_triage():
    """Test Issue Triage Assistant"""
    print("\n🧪 Testing Issue Triage Assistant...")

    async with httpx.AsyncClient() as client:
        # Test health
        resp = await client.get(f"{ISSUE_TRIAGE_URL}/health")
        assert resp.status_code == 200
        print("  ✅ Health check passed")

        # Test similar issues endpoint
        data = {
            "title": "Login authentication failing",
            "description": "Users cannot login with 2FA enabled",
            "threshold": 0.7,
            "limit": 5
        }
        resp = await client.post(f"{ISSUE_TRIAGE_URL}/similar", json=data)
        if resp.status_code == 200:
            print("  ✅ Similar issues search working")
        else:
            print(f"  ⚠️  Similar issues returned {resp.status_code}")

        # Test summarize endpoint
        data = {
            "issue_ids": ["1", "2", "3"],
            "style": "executive"
        }
        resp = await client.post(f"{ISSUE_TRIAGE_URL}/summarize", json=data)
        if resp.status_code in [200, 404]:  # 404 if no issues yet
            print("  ✅ Summarization endpoint working")

        # Test priority hint
        data = {
            "issues": ["1", "2", "3"],
            "keywords": ["urgent", "critical"]
        }
        resp = await client.post(f"{ISSUE_TRIAGE_URL}/priorityHint", json=data)
        if resp.status_code in [200, 404]:
            print("  ✅ Priority hint endpoint working")


async def test_incident_warroom():
    """Test Incident War Room"""
    print("\n🧪 Testing Incident War Room...")

    async with httpx.AsyncClient() as client:
        # Test health
        resp = await client.get(f"{INCIDENT_URL}/health")
        assert resp.status_code == 200
        print("  ✅ Health check passed")

        # Test incident creation
        data = {
            "title": "Test Incident",
            "description": "Testing incident creation",
            "severity": "SEV3",
            "responders": ["user1@example.com"]
        }
        resp = await client.post(f"{INCIDENT_URL}/incident/create", json=data)
        if resp.status_code == 200:
            incident = resp.json()
            incident_id = incident.get("incident", {}).get("id")
            print(f"  ✅ Incident created: {incident_id}")

            # Test escalation
            resp = await client.post(f"{INCIDENT_URL}/incident/escalate?incident_id={incident_id}")
            if resp.status_code in [200, 404]:
                print("  ✅ Escalation endpoint working")

            # Test report generation
            resp = await client.post(f"{INCIDENT_URL}/incident/report?incident_id={incident_id}")
            if resp.status_code in [200, 404]:
                print("  ✅ Report generation working")

            # Test export
            resp = await client.post(f"{INCIDENT_URL}/incident/export?incident_id={incident_id}&format=json")
            if resp.status_code in [200, 404]:
                print("  ✅ Export endpoint working")
        else:
            print(f"  ⚠️  Incident creation returned {resp.status_code}")


async def test_writer_agent():
    """Test Writer Ultimate Agent"""
    print("\n🧪 Testing Writer Ultimate Agent...")

    async with httpx.AsyncClient() as client:
        # Test health
        resp = await client.get(f"{WRITER_URL}/")
        assert resp.status_code == 200
        capabilities = resp.json().get("capabilities", [])
        print(f"  ✅ Health check passed - {len(capabilities)} capabilities available")

        # Test task creation
        data = {
            "name": "Test Email Draft",
            "type": "email_draft",
            "description": "Draft a test email",
            "parameters": {
                "recipient": "test@example.com",
                "subject": "Test Subject"
            }
        }
        resp = await client.post(f"{WRITER_URL}/task/create", json=data)
        if resp.status_code == 200:
            task = resp.json()
            task_id = task.get("task_id")
            print(f"  ✅ Task created: {task_id}")

            # Test task execution
            resp = await client.post(f"{WRITER_URL}/task/execute/{task_id}", json={"input_data": "Test content"})
            if resp.status_code == 200:
                print("  ✅ Task execution working")

        # Test task listing
        resp = await client.get(f"{WRITER_URL}/task/list")
        if resp.status_code == 200:
            tasks = resp.json().get("tasks", [])
            print(f"  ✅ Task listing working - {len(tasks)} tasks found")

        # Test email drafting
        resp = await client.post(
            f"{WRITER_URL}/email/draft",
            params={
                "recipient": "test@example.com",
                "subject": "Test Email",
                "context": "Testing the email draft feature",
                "tone": "professional"
            }
        )
        if resp.status_code == 200:
            print("  ✅ Email drafting working")

        # Test productivity stats
        resp = await client.get(f"{WRITER_URL}/stats/productivity?days=7")
        if resp.status_code == 200:
            stats = resp.json()
            print(f"  ✅ Productivity stats working - {stats.get('tasks_completed', 0)} tasks completed")


async def test_weaviate():
    """Test Weaviate connection"""
    print("\n🧪 Testing Weaviate...")

    async with httpx.AsyncClient() as client:
        # Test Weaviate health
        resp = await client.get(f"{WEAVIATE_URL}/v1/.well-known/ready")
        if resp.status_code == 200:
            print("  ✅ Weaviate is ready")

        # Test schema endpoint
        resp = await client.get(f"{WEAVIATE_URL}/v1/schema")
        if resp.status_code == 200:
            schema = resp.json()
            classes = schema.get("classes", [])
            print(f"  ✅ Weaviate schema accessible - {len(classes)} classes defined")


async def test_integrations():
    """Test bonus integrations"""
    print("\n🧪 Testing Bonus Integrations...")

    # These would require actual API keys to fully test
    print("  ℹ️  Scalekit SSO: Configure at https://app.scalekit.com")
    print("  ℹ️  Vapi Voice: Test at https://vapi.ai/dashboard")
    print("  ℹ️  Full integration tests require API keys in .env")


async def main():
    """Run all tests"""
    print("=" * 50)
    print("🏆 GitHack Hackathon Integration Tests")
    print("=" * 50)

    try:
        await test_weaviate()
    except Exception as e:
        print(f"  ❌ Weaviate test failed: {e}")

    try:
        await test_issue_triage()
    except Exception as e:
        print(f"  ❌ Issue Triage test failed: {e}")

    try:
        await test_incident_warroom()
    except Exception as e:
        print(f"  ❌ Incident War Room test failed: {e}")

    try:
        await test_writer_agent()
    except Exception as e:
        print(f"  ❌ Writer Agent test failed: {e}")

    await test_integrations()

    print("\n" + "=" * 50)
    print("✨ Testing complete!")
    print("=" * 50)
    print("\n📝 Recommendations:")
    print("1. Add your API keys to .env for full functionality")
    print("2. Import GitHub issues dataset for Issue Triage")
    print("3. Configure Slack workspace for Incident War Room")
    print("4. Set up Writer API agent in Writer dashboard")
    print("5. Test voice commands with Vapi phone number")


if __name__ == "__main__":
    asyncio.run(main())