"""Tests for the YOUTUBE bio-cell (YouTube channel management).

Tests cover:
- OAuth token loading
- API client initialization
- Video upload flow (mocked HTTP)
- Metadata update
- Analytics parsing
- Shorts crop parameters
- Scheduled publishing queue
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest

from elara.bio.youtube import (
    AnalyticsData,
    PrivacyStatus,
    ScheduledVideo,
    UploadStatus,
    UploadProgress,
    VideoMetadata,
    YouTubeAPIError,
    YouTubeCell,
    YouTubeOrganelle,
)
from elara.bio.cell import CellKind


# ============================================================
# Fixtures
# ============================================================

TOKEN_DATA = {
    "access_token": "ya29.test_access_token",
    "expires_in": 3599,
    "scope": (
        "https://www.googleapis.com/auth/youtube "
        "https://www.googleapis.com/auth/youtube.upload "
        "https://www.googleapis.com/auth/youtube.readonly "
        "https://www.googleapis.com/auth/yt-analytics.readonly"
    ),
    "token_type": "Bearer",
    "refresh_token": "1//test_refresh_token",
}

EXPIRED_TOKEN_DATA = {
    "access_token": "ya29.expired",
    "expires_in": -3600,  # Expired
    "scope": "youtube",
    "token_type": "Bearer",
    "refresh_token": "1//test_refresh",
}


@pytest.fixture
def token_file():
    """Create a temporary token file."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(TOKEN_DATA, f)
        yield f.name
    try:
        os.unlink(f.name)
    except OSError:
        pass


@pytest.fixture
def expired_token_file():
    """Create a temporary expired token file."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(EXPIRED_TOKEN_DATA, f)
        yield f.name
    try:
        os.unlink(f.name)
    except OSError:
        pass


@pytest.fixture
def cell(tmp_path):
    """Create a YouTubeCell with a valid token file."""
    token_file = tmp_path / "tokens.json"
    token_file.write_text(json.dumps(TOKEN_DATA))
    return YouTubeCell(
        id="yt_1",
        name="Test YouTube",
        tokens_path=token_file,
    )


@pytest.fixture
def cell_no_tokens():
    """Create a YouTubeCell without tokens."""
    return YouTubeCell(
        id="yt_2",
        name="No Tokens",
        tokens_path="/nonexistent/tokens.json",
    )


@pytest.fixture
def mock_http_response():
    """Create a mock HTTP response."""
    response = MagicMock()
    response.status = 200
    response.read.return_value = json.dumps({"id": "video_123", "status": "uploaded"}).encode()
    response.getresponse.return_value = response
    return response


# ============================================================
# Token Loading Tests
# ============================================================

class TestTokenLoading:
    """Tests for OAuth token loading."""
    
    def test_load_tokens_success(self, cell):
        """Test loading valid tokens from cell's own token path."""
        result = cell.youtube.load_tokens(str(cell.youtube.tokens_path))
        assert result["status"] == "success"
        assert "youtube" in result.get("scope", "")
        assert result["expires_in"] == 3599
    
    def test_load_tokens_no_path(self, cell_no_tokens):
        """Test loading tokens without path."""
        result = cell_no_tokens.youtube.load_tokens()
        assert result["status"] == "error"
        assert "not found" in result.get("error", "").lower()
    
    def test_load_tokens_invalid_json(self, tmp_path, cell):
        """Test loading invalid JSON token file."""
        bad_file = tmp_path / "bad_tokens.json"
        bad_file.write_text("not valid json")
        result = cell.youtube.load_tokens(str(bad_file))
        assert result["status"] == "error"
    
    def test_load_tokens_stores_in_memory(self, cell):
        """Test that loaded tokens are stored in the organelle."""
        result = cell.youtube.load_tokens(str(cell.youtube.tokens_path))
        assert result["status"] == "success"
        assert cell.youtube._tokens is not None
        assert cell.youtube._tokens["access_token"] == TOKEN_DATA["access_token"]
    
    def test_token_expiry_calculated(self, cell):
        """Test token expiry is calculated with buffer."""
        cell.youtube.load_tokens(str(cell.youtube.tokens_path))
        buffer_sec = 60
        expected_expiry = time.time() + TOKEN_DATA["expires_in"] - buffer_sec
        assert abs(cell.youtube._token_expiry - expected_expiry) < 2


# ============================================================
# API Client Initialization Tests
# ============================================================

class TestAPIClientInit:
    """Tests for YouTubeAPI/YouTubeOrganelle initialization."""
    
    def test_organelle_creation(self):
        """Test YouTubeOrganelle is created with defaults."""
        org = YouTubeOrganelle()
        assert org.kind == "youtube"
        assert org._tokens == {}
        assert org._token_expiry == 0.0
    
    def test_organelle_with_tokens_path(self, token_file):
        """Test YouTubeOrganelle accepts token path."""
        org = YouTubeOrganelle(tokens_path=token_file)
        assert org.tokens_path == Path(token_file)
    
    def test_organelle_with_workspace(self, tmp_path):
        """Test YouTubeOrganelle accepts workspace path."""
        org = YouTubeOrganelle(workspace=tmp_path)
        assert org.workspace == tmp_path.resolve()
    
    def test_cell_initializes_organelle(self, cell):
        """Test YouTubeCell creates organelle on init."""
        assert cell.youtube is not None
        assert isinstance(cell.youtube, YouTubeOrganelle)
    
    def test_cell_kind_is_creator(self, cell):
        """Test cell kind is set to CREATOR."""
        assert cell.kind == CellKind.CREATOR.value
    
    def test_cell_organelle_id_format(self, cell):
        """Test organelle ID is derived from cell ID."""
        assert cell.youtube.id.startswith(f"youtube_{cell.id[:8]}")
    
    def test_cell_capabilities_include_youtube(self):
        """Test CREATOR cell has YouTube capabilities."""
        # Check via cell.py mapping
        from elara.bio.cell import get_capabilities_for_cell_kind
        caps = get_capabilities_for_cell_kind(CellKind.CREATOR)
        assert "youtube" in caps
        assert "analytics" in caps
        assert "video_upload" in caps
        assert "content_management" in caps


# ============================================================
# Upload Flow Tests
# ============================================================

class TestUploadFlow:
    """Tests for video upload flow with mocked HTTP."""
    
    def test_upload_video_file_not_found(self, cell):
        """Test upload fails for missing file."""
        result = cell.upload_video("/nonexistent/video.mp4")
        assert result["status"] == "error"
        assert "not found" in result.get("error", "").lower()
    
    def test_upload_video_success(self, cell, token_file, tmp_path):
        """Test successful video upload."""
        # Create fake video file
        video = tmp_path / "video.mp4"
        video.write_bytes(b"fake video content")
        
        # Mock _http_request to simulate upload success
        with patch.object(cell.youtube, "_http_request") as mock_req:
            # First call: initiate resumable upload (returns 200 with truthy body)
            # Second call: direct upload (returns 201 with video ID)
            mock_req.side_effect = [
                (200, {"uploadUrl": "https://example.com"}, None),  # Initiate
                (201, {"id": "uploaded_vid_123", "status": "uploaded"}, None),  # Direct upload
            ]
            
            result = cell.upload_video(
                str(video),
                title="Test Video",
                description="Description",
                tags=["test"],
            )
            
            assert result["status"] == "success"
            assert result["video_id"] == "uploaded_vid_123"
            assert result["title"] == "Test Video"
    
    def test_upload_video_failure(self, cell, tmp_path):
        """Test upload failure handling."""
        video = tmp_path / "video.mp4"
        video.write_bytes(b"fake content")
        
        with patch.object(cell.youtube, "_http_request", return_value=(500, None, "Server error")):
            result = cell.upload_video(str(video), title="Fail Video")
            assert result["status"] == "error"
    
    def test_upload_adds_to_history(self, cell, tmp_path):
        """Test upload adds to history."""
        video = tmp_path / "video.mp4"
        video.write_bytes(b"fake content")
        
        with patch.object(cell.youtube, "_http_request", return_value=(201, {"id": "vid_1"}, None)):
            cell.upload_video(str(video), title="History Test")
        
        assert len(cell.upload_history) == 1
        assert cell.upload_history[0]["video_id"] == "vid_1"
        assert cell.upload_history[0]["title"] == "History Test"
    
    def test_upload_short_calls_crop(self, cell, tmp_path):
        """Test upload_short calls crop function."""
        video = tmp_path / "video.mp4"
        video.write_bytes(b"fake content")
        
        with patch.object(cell.youtube, "upload_video", return_value={"status": "success", "video_id": "short_1"}):
            with patch.object(cell, "_crop_to_shorts_format", return_value=video) as mock_crop:
                result = cell.upload_short(str(video), title="Short", crop_to_vertical=True)
                assert result["status"] == "success"
                mock_crop.assert_called_once()
    
    def test_upload_no_organelle(self, cell_no_tokens, tmp_path):
        """Test upload fails without organelle."""
        video = tmp_path / "video.mp4"
        video.write_bytes(b"fake content")
        result = cell_no_tokens.upload_video(str(video))
        assert result["status"] == "error"


# ============================================================
# Metadata Update Tests
# ============================================================

class TestMetadataUpdate:
    """Tests for metadata management."""
    
    def test_metadata_update_success(self, cell):
        """Test successful metadata update."""
        with patch.object(cell.youtube, "_http_request", return_value=(200, {"id": "vid_1"}, None)):
            result = cell.update_video_metadata(
                "vid_1",
                title="New Title",
                description="New Desc",
                tags=["new", "tags"],
            )
            assert result["status"] == "success"
    
    def test_metadata_update_no_organelle(self, cell_no_tokens):
        """Test metadata update fails without organelle."""
        result = cell_no_tokens.update_video_metadata("vid_1", title="Test")
        assert result["status"] == "error"
    
    def test_metadata_update_api_failure(self, cell):
        """Test metadata update handles API failure."""
        with patch.object(cell.youtube, "_http_request", return_value=(500, None, "Server error")):
            result = cell.update_video_metadata("vid_1", title="Test")
            assert result["status"] == "error"
    
    def test_set_thumbnail_success(self, cell, tmp_path):
        """Test setting thumbnail."""
        thumb = tmp_path / "thumb.jpg"
        thumb.write_bytes(b"fake jpeg")
        
        with patch.object(cell.youtube, "_http_request", return_value=(200, {"id": "vid_1"}, None)):
            result = cell.set_thumbnail("vid_1", str(thumb))
            assert result["status"] == "success"
    
    def test_set_thumbnail_not_found(self, cell):
        """Test setting thumbnail for missing file."""
        result = cell.set_thumbnail("vid_1", "/nonexistent/thumb.jpg")
        assert result["status"] == "error"
        assert "not found" in result.get("error", "").lower()


# ============================================================
# Analytics Parsing Tests
# ============================================================

class TestAnalyticsParsing:
    """Tests for analytics fetching and parsing."""
    
    def test_fetch_analytics_success(self, cell):
        """Test fetching analytics returns parsed data."""
        fake_response = {
            "kind": "youtubeAnalytics#resultTable",
            "columnHeaders": [
                {"name": "views", "columnType": "METRIC", "dataType": "INTEGER"},
                {"name": "estimatedMinutesWatched", "columnType": "METRIC", "dataType": "INTEGER"},
                {"name": "subscribersGained", "columnType": "METRIC", "dataType": "INTEGER"},
            ],
            "rows": [[1000, 5000, 50]],
        }
        
        with patch.object(cell.youtube, "_http_request", return_value=(200, fake_response, None)):
            result = cell.fetch_analytics("video_123", days=7)
            assert result["status"] == "success"
            assert "data" in result
    
    def test_fetch_channel_analytics(self, cell):
        """Test fetching channel-level analytics."""
        fake_response = {
            "rows": [[5000, 25000, 100, 10, 50.0, 10000, 1000, 100]],
        }
        
        with patch.object(cell.youtube, "_http_request", return_value=(200, fake_response, None)):
            result = cell.get_channel_analytics(days=28)
            assert result["status"] == "success"
    
    def test_analytics_no_organelle(self, cell_no_tokens):
        """Test analytics fails without organelle."""
        result = cell_no_tokens.fetch_analytics("video_123")
        assert result["status"] == "error"
    
    def test_analytics_api_failure(self, cell):
        """Test analytics handles API failure."""
        with patch.object(cell.youtube, "_http_request", return_value=(500, None, "API Error")):
            result = cell.fetch_analytics("video_123")
            assert result["status"] == "error"


# ============================================================
# Shorts Pipeline Tests
# ============================================================

class TestShortsPipeline:
    """Tests for Shorts pipeline."""
    
    def test_crop_command_format(self, cell, tmp_path):
        """Test Shorts crop uses correct ffmpeg parameters."""
        video = tmp_path / "wide.mp4"
        video.write_bytes(b"fake content")
        
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            result_path = cell._crop_to_shorts_format(video)
            
            # Verify ffmpeg was called
            assert mock_run.called
            cmd = mock_run.call_args[0][0]
            assert cmd[0] == "ffmpeg"
            assert "-i" in cmd
            # Check crop filter and 1080x1920 resolution are present in command parts
            assert any("crop" in part for part in cmd)
            assert any("1080:1920" in part for part in cmd)
            assert "libx264" in cmd
    
    def test_crop_output_path(self, cell, tmp_path):
        """Test Shorts crop output path."""
        video = tmp_path / "input.mp4"
        video.write_bytes(b"fake content")
        
        with patch("subprocess.run", return_value=MagicMock(returncode=0)):
            result_path = cell._crop_to_shorts_format(video)
            assert result_path.name == "shorts_input.mp4"
            assert result_path.parent == video.parent
    
    def test_crop_ffmpeg_failure(self, cell, tmp_path):
        """Test Shorts crop handles ffmpeg failure."""
        video = tmp_path / "input.mp4"
        video.write_bytes(b"fake content")
        
        with patch("subprocess.run", side_effect=FileNotFoundError("ffmpeg not found")):
            with pytest.raises(YouTubeAPIError, match="ffmpeg not found"):
                cell._crop_to_shorts_format(video)
    
    def test_upload_short_adds_hashtag(self, cell, tmp_path):
        """Test upload_short adds #Shorts tag."""
        video = tmp_path / "video.mp4"
        video.write_bytes(b"fake content")
        # Also create the "cropped" output file so upload_video doesn't bail out
        (tmp_path / "shorts_video.mp4").write_bytes(b"fake content")
        
        with patch.object(cell.youtube, "upload_video", return_value={"status": "success", "video_id": "short_1"}) as mock_upload:
            with patch("subprocess.run", return_value=MagicMock(returncode=0)):
                cell.upload_short(str(video), title="Short", tags=["test"])
            
            # Check #Shorts was added
            assert mock_upload.called
            call_args = mock_upload.call_args
            # upload_video receives (video_path, metadata_dict) as positional args
            metadata = call_args[0][1] if len(call_args[0]) > 1 else {}
            tags = metadata.get("snippet", {}).get("tags", [])
            assert "#Shorts" in tags


# ============================================================
# Schedule Queue Tests
# ============================================================

class TestScheduleQueue:
    """Tests for scheduled publishing queue."""
    
    def test_schedule_video_adds_to_queue(self, cell, tmp_path):
        """Test scheduling a video adds it to queue."""
        video = tmp_path / "video.mp4"
        video.write_bytes(b"fake content")
        publish_time = datetime.now() + timedelta(days=1)
        
        with patch.object(cell.youtube, "upload_video", return_value={"status": "success", "video_id": "sched_1"}):
            with patch.object(cell.youtube, "update_metadata", return_value={"status": "success"}):
                result = cell.schedule_video(str(video), publish_time, title="Scheduled")
                assert result["status"] == "success"
                assert len(cell.scheduled_queue) == 1
    
    def test_process_queue_no_ready_videos(self, cell):
        """Test queue processing with no ready videos."""
        cell.scheduled_queue.clear()
        results = cell.process_schedule_queue()
        assert results == []
    
    def test_process_queue_publishes_ready(self, cell, tmp_path):
        """Test queue publishes videos past their scheduled time."""
        video = tmp_path / "video.mp4"
        video.write_bytes(b"fake content")
        
        past_time = datetime.now() - timedelta(hours=1)
        
        with patch.object(cell.youtube, "upload_video", return_value={"status": "success", "video_id": "ready_vid"}):
            with patch.object(cell.youtube, "update_metadata", return_value={"status": "success"}) as mock_update:
                cell.schedule_video(str(video), past_time, title="Ready Now")
                results = cell.process_schedule_queue()
                
                assert len(results) == 1
                assert results[0]["status"] == "success"
                assert len(cell.scheduled_queue) == 0
                # update_metadata is called in schedule_video (private) + process_schedule_queue (public)
                assert mock_update.call_count == 2
    
    def test_get_scheduled_videos(self, cell, tmp_path):
        """Test getting scheduled videos list."""
        video = tmp_path / "video.mp4"
        video.write_bytes(b"fake content")
        publish_time = datetime.now() + timedelta(days=1)
        
        with patch.object(cell.youtube, "upload_video", return_value={"status": "success", "video_id": "sched_1"}):
            with patch.object(cell.youtube, "update_metadata", return_value={"status": "success"}):
                cell.schedule_video(str(video), publish_time, title="Scheduled")
                scheduled = cell.get_scheduled_videos()
                assert len(scheduled) == 1
                assert scheduled[0]["video_id"] == "sched_1"
                assert scheduled[0]["title"] == "Scheduled"


# ============================================================
# Utility Class Tests
# ============================================================

class TestUtilityClasses:
    """Tests for utility dataclasses."""
    
    def test_video_metadata_to_dict(self):
        """Test VideoMetadata conversion to API dict."""
        meta = VideoMetadata(
            title="Test",
            description="Desc",
            tags=["tag1", "tag2"],
            privacy_status=PrivacyStatus.PRIVATE,
        )
        result = meta.to_dict()
        assert result["snippet"]["title"] == "Test"
        assert result["status"]["privacyStatus"] == "private"
    
    def test_upload_progress_percent(self):
        """Test UploadProgress percent calculation."""
        progress = UploadProgress(video_id="v1", bytes_uploaded=50, total_bytes=100)
        assert progress.percent_complete == 50.0
    
    def test_upload_progress_zero(self):
        """Test UploadProgress with zero bytes."""
        progress = UploadProgress(video_id="v1")
        assert progress.percent_complete == 0.0
    
    def test_privacy_status_values(self):
        """Test PrivacyStatus enum values."""
        assert PrivacyStatus.PUBLIC.value == "public"
        assert PrivacyStatus.PRIVATE.value == "private"
        assert PrivacyStatus.UNLISTED.value == "unlisted"
    
    def test_upload_status_values(self):
        """Test UploadStatus enum values."""
        assert UploadStatus.PENDING.value == "pending"
        assert UploadStatus.UPLOADING.value == "uploading"
        assert UploadStatus.PUBLISHED.value == "published"


# ============================================================
# SEO / Optimization Tests
# ============================================================

class TestSEO:
    """Tests for SEO optimization features."""
    
    def test_seo_suggestions(self, cell):
        """Test generating SEO suggestions."""
        result = cell.generate_seo_suggestions("python programming", target_audience="beginners")
        assert result["status"] == "success"
        assert "suggestions" in result
        assert len(result["suggestions"]["title_suggestions"]) >= 3
    
    def test_seo_title_optimization(self, cell):
        """Test title optimization."""
        result = cell.optimize_title("Learn Python", include_year=True, max_length=60)
        assert "original" in result
        assert "optimized" in result
        assert "202" in result["optimized"]  # Contains year
        assert result["length"] <= 60
        assert result["within_limit"] is True
    
    def test_seo_title_truncation(self, cell):
        """Test title truncation when too long."""
        long_title = "A" * 100
        result = cell.optimize_title(long_title, include_year=False, max_length=50)
        assert result["length"] <= 50


# ============================================================
# Health Check Tests
# ============================================================

class TestHealthCheck:
    """Tests for cell health monitoring."""
    
    def test_health_check(self, cell):
        """Test health check returns status info."""
        health = cell.health_check()
        assert health["cell_id"] == cell.id
        assert "state" in health
        assert "tokens_loaded" in health
    
    def test_get_upload_history(self, cell, tmp_path):
        """Test getting upload history."""
        cell.upload_history.clear()
        cell.upload_history.append({"video_id": "v1", "title": "Test"})
        history = cell.get_upload_history(limit=5)
        assert len(history) == 1
        assert history[0]["video_id"] == "v1"


# ============================================================
# Error Handling Tests
# ============================================================

class TestErrorHandling:
    """Tests for error handling."""
    
    def test_api_error_exception(self):
        """Test YouTubeAPIError can be raised."""
        with pytest.raises(YouTubeAPIError):
            raise YouTubeAPIError("Test error")
    
    def test_upload_no_tokens_path(self):
        """Test upload without tokens path."""
        cell = YouTubeCell(id="no_tokens")
        result = cell.upload_video("/nonexistent/video.mp4")
        assert result["status"] == "error"
    
    def test_metadata_update_no_tokens_path(self):
        """Test metadata update without tokens path."""
        cell = YouTubeCell(id="no_tokens")
        result = cell.update_video_metadata("vid_1", title="Test")
        assert result["status"] == "error"
    
    def test_fetch_analytics_no_tokens_path(self):
        """Test analytics fetch without tokens path."""
        cell = YouTubeCell(id="no_tokens")
        result = cell.fetch_analytics("video_123")
        assert result["status"] == "error"


# ============================================================
# Integration Tests
# ============================================================

class TestIntegration:
    """Integration tests for YouTubeCell workflows."""
    
    def test_full_upload_workflow(self, cell, tmp_path):
        """Test complete upload workflow with mocked API."""
        video = tmp_path / "video.mp4"
        video.write_bytes(b"fake video data")
        
        with patch.object(cell.youtube, "_http_request", return_value=(201, {"id": "final_vid"}, None)):
            # Upload
            upload_result = cell.upload_video(str(video), title="Final Video")
            assert upload_result["status"] == "success"
            
            # Update metadata
            update_result = cell.update_video_metadata("final_vid", title="Updated Title")
            assert update_result["status"] == "success"
            
            # Check history
            assert len(cell.upload_history) == 1
            assert cell.upload_history[0]["video_id"] == "final_vid"
    
    def test_cell_lifecycle(self, cell):
        """Test cell goes through lifecycle states."""
        assert cell.state.value == "birth"
        cell.activate()
        assert cell.state.value == "active"
        cell.dormancy()
        assert cell.state.value == "dormant"
        cell.activate()
        assert cell.state.value == "active"
    
    def test_cell_health(self, cell):
        """Test cell health calculation."""
        cell.activate()
        # New cell with organelle should have health between 0 and 100
        health = cell.health()
        assert 0 <= health <= 100
