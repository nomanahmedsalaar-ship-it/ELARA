📁 PHASE 3 — EVENT TRIGGERS

## Objective
Create a trigger registry and dispatch system that creates tasks from events.

## Architecture Decisions (LOCKED)
1. Trigger registry with validation
2. Trigger types: memory, health, file
3. Cooldown and rate limiting per trigger
4. Duplicate suppression per event
5. Loop protection (trigger → task → event → trigger detection)
6. Trigger metadata for audit trail
7. Triggers create tasks via TaskService (never bypass Task Engine)

## Files to Create/Modify
- src/elara/tasks/triggers.py (NEW)
- src/elara/tasks/repository.py (MODIFY — add triggers/events tables)
- tests/tasks/test_task_triggers.py (NEW)

## Implementation Steps

### Step 1: Add trigger tables to repository.py
- triggers table: id, type, name, config_json, enabled, cooldown_seconds,
  rate_limit_per_minute, created_at, updated_at
- trigger_events table: id, trigger_id, event_data_json, created_at,
  suppressed (bool), reason
- CRUD operations for triggers
- Event logging with duplicate detection

### Step 2: TriggerRegistry class
- register(trigger_config): validate + store trigger
- unregister(trigger_id): remove trigger
- enable/disable trigger
- get_triggers(): list all or by type
- validate_trigger_config(type, config): type-specific validation

### Step 3: Trigger dispatch
- dispatch_event(trigger_type, event_data): find matching triggers
- for each matching trigger:
  * check cooldown (last fired time + cooldown > now → skip)
  * check rate limit (count in window > limit → skip)
  * check duplicate (same event_hash in window → skip)
  * check loop protection (is this event result of a task from same trigger? → skip)
  * create task via TaskService
  * log event with suppress flag if skipped
  * update last_fired_at

### Step 4: Trigger types
- MemoryTrigger: fires when memory with matching pattern/event_type saved
  * config: pattern (substring or regex), event_type filter
- HealthTrigger: fires when monitored component reports failure
  * config: component_name, failure_type filter
- FileTrigger: fires when watched file changes
  * config: file_pattern (glob), change_type filter (modified, created, deleted)

### Step 5: Validation
- validate_trigger_id format (alphanumeric + dashes)
- validate cooldown (positive integer, <= 86400)
- validate rate_limit (positive integer, <= 1000)
- validate config per trigger type
- reject duplicate trigger names

### Step 6: Cooldown and rate limiting
- cooldown: per-trigger minimum seconds between firings
- rate_limit: max firings per minute per trigger
- Use sliding window: count events in last 60 seconds

### Step 7: Duplicate suppression
- Hash event_data to detect duplicate events
- Suppress if same hash fired within cooldown window
- Log suppressed events with reason

### Step 8: Loop protection
- Track trigger → task → event chains
- If a task created by trigger T fires an event that would re-trigger T:
  * detect via event metadata (source_trigger_id)
  * suppress recursive triggers
- Max chain depth: 3 (trigger → task → event → trigger → task → event)

## Tests Required
- test_trigger_crud: register, unregister, enable/disable, list
- test_trigger_validation: valid/invalid configs, duplicate names
- test_memory_trigger: fires on matching memory event, filtered by pattern/type
- test_health_trigger: fires on component failure
- test_file_trigger: fires on file change
- test_cooldown: blocks rapid re-firing, resets after cooldown
- test_rate_limit: blocks when limit exceeded, resets after window
- test_duplicate_suppression: same event suppressed
- test_loop_protection: recursive trigger suppressed
- test_trigger_event_logging: all events logged with metadata

## Integration Point
- Triggers call task_service.create_task() to create tasks
- Tasks are normal Task objects, executed by TaskWorker (Phase 4)
- Triggers do NOT directly execute tools
- Event data stored in trigger_events table for audit

## Security Considerations
- Trigger config is user-provided — validate strictly
- Event data must be sanitized (no executable content)
- Loop protection prevents DoS via infinite trigger chains
- Rate limiting prevents resource exhaustion
- No SQL injection via parameterized queries

## What NOT to Change
- Existing execution pipeline
- Existing tool definitions
- Existing C3 approval flow
- Memory system internals (only read memory events, don't modify)

## Cron/Polling Note
- Triggers are event-driven, not polling-based
- MemoryTrigger hooks into memory write path
- HealthTrigger hooks into health monitoring
- FileTrigger uses file system watching (polling or inotify)
