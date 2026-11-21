# ELARA Memory Guide

> **ELARA** — Personal AI Operating Layer  
> Complete guide to ELARA's layered memory system: working, episodic, semantic, and user-approved memories.

---

## Overview

ELARA uses a **layered memory architecture** that separates different types of knowledge:

| Layer | Type | Purpose |
|-------|------|---------|
| **Working Memory** | Short-term | In-context conversation state |
| **Episodic Memory** | Event-based | What happened, when, and how |
| **Semantic Memory** | Knowledge-based | Facts, relationships, concepts |
| **User-Approved Memory** | Curated | Memories explicitly approved by the user |

The layers are unified through `LayeredMemory`, which provides consistent access across all types.

---

## Memory Architecture

```
LayeredMemory (unified access)
├── WorkingMemory       (short-term, session-scoped)
├── EpisodicMemory      (event log)
├── SemanticMemory      (knowledge graph)
└── UserApprovedMemory  (user-curated)
```

### Memory Profile

Each user has a **Memory Profile** managed by `MemoryProfileService`. The profile includes:
- User preferences and settings
- Memory consent status
- Retention policies

### Memory Store

The `MemoryStore` handles persistence:
- Loads and saves memory layers
- Persists to `ELARA_MEMORY_PATH` (default: `data/memories.json`)
- Supports query intent recognition

---

## Working Memory

**Working Memory** holds short-term, in-context data for the current session.

**Features:**
- Session-scoped (cleared between sessions)
- Maximum 50 turns (configurable)
- Used for conversation state and immediate context

**Operations:**
- Add entries
- Retrieve current context
- Clear entries

### Dashboard: Memory Panel

View **Working Memory** in the Memory panel:
1. Open Command Center: `http://127.0.0.1:8000/ui/`
2. Navigate to **Memory** (shortcut `4`)
3. Click **Working Memory** tab
4. View entries and statistics

---

## Episodic Memory

**Episodic Memory** stores event-based records with timestamps and kinds.

**Event kinds:**
- `task_created` — Task was created
- `task_completed` — Task finished
- `agent_action` — Agent performed an action
- `tool_use` — Tool was used
- `user_interaction` — User interacted

**Features:**
- Filter by kind
- Filter by text query
- Timestamped events
- Episode retrieval

### Dashboard: Memory Panel

1. Open Command Center
2. Navigate to **Memory** (shortcut `4`)
3. Click **Episodic Memory** tab
4. Filter by kind: task_created, task_completed, agent_action, tool_use, user_interaction
5. Search events by text

---

## Semantic Memory

**Semantic Memory** stores searchable knowledge with relationships.

**Features:**
- Full-text search
- Query by concept
- Relationship storage
- Semantic search via embedding

### Dashboard: Memory Panel

1. Open Command Center
2. Navigate to **Memory** (shortcut `4`)
3. Click **Semantic Memory** tab
4. Enter query in search bar
5. Click **Search** to find related knowledge

---

## User-Approved Memory

**User-Approved Memory** contains memories explicitly approved by the user.

**Purpose:**
- Respect user privacy
- Store only consented information
- Enable personalization safely

### Dashboard: Memory Panel

1. Open Command Center
2. Navigate to **Memory** (shortcut `4`)
3. Click **User Approved** tab
4. View approved memories

---

## LayeredMemory (Unified Access)

`LayeredMemory` provides a unified interface to all memory layers:

```python
from elara.memory import LayeredMemory

memory = LayeredMemory()

# Add to any layer
memory.add_to_working("Hello")
memory.add_to_episodic(event)
memory.add_to_semantic(knowledge)

# Query across all layers
results = memory.recall("search term")
```

### Operations

| Operation | Description |
|-----------|-------------|
| `add_to_working` | Add to short-term memory |
| `add_to_episodic` | Record an event |
| `add_to_semantic` | Store knowledge |
| `recall` | Search across all layers |
| `consolidate` | Merge layers |

---

## Memory Consolidation

Consolidation merges memory layers to optimize storage and retrieval.

### Run Consolidation

```bash
elara onboard --reconfigure  # or via dashboard
```

### Dashboard: Memory Panel

1. Open Command Center
2. Navigate to **Memory** (shortcut `4`)
3. Click **Consolidate** button
4. Wait for completion

---

## Memory Queries

### Query by Intent

Memory uses `QueryIntent` to understand what the user is asking:
- Fact retrieval
- Event lookup
- Relationship search

### Semantic Search

Use `MemoryRetriever` for semantic queries:
```python
from elara.memory.retriever import MemoryRetriever

retriever = MemoryRetriever()
results = retriever.search(query="what did I ask about yesterday")
```

---

## Memory Security

- Memory files are stored in `~/.elara/`
- Access controlled by OS file permissions
- Audit log records memory access events
- User-approved memories require explicit consent

---

## Roman Urdu Version / رومن اردو ورژن

### سامان کی تفصیل

ELARA **لیرہ میموری ارقھیٹیکچر** استعمال کرتی ہے جو مخصوص قسم کے علم کے درمیان الگ الگ ہے:

| لیرہ | قسم | مقصد |
|-------|------|-------|
| **ویریگ میموری** | شیرمال | ان کنیکٹ مکالمہ کی حالت |
| **ایپی سوڈک میموری** | ایونٹ بیسڈ | کیا ہوا، جب، اور کیسے |
| **سیمیٹک میموری** | علم بیسڈ | فیکٹس، تعلقات، مفہوم |
| **صارف کی تجویز کردہ میموری** | میری | میموری جس سے صارف نے صراحتا تو ضامن لیا ہو |

لیریوز کا unify `LayeredMemory` سے ہوتا ہے جو تمام قسمیں کے درمیان مستقل رسائی فراہم کرتی ہے۔

---

## میموری کی ساخت

```
LayeredMemory (مکمل رسائی)
├── WorkingMemory       (شیرمال، سیشن کے حصے میں)
├── EpisodicMemory      (ایونٹ لاگ)
├── SemanticMemory      (جانتے گری ف帝国)
└── UserApprovedMemory  (صارف کی ترجیحی)
```

### میموری پروفائل

ہر صارف کا ایک **میموری پروفائل** ہے جو `MemoryProfileService` کے ذریعے مینج ہوتا ہے۔ہرم میں:
- صارف کی ترجیحیں اور تنظیمات
- میموری کی سبتمبر کی حیثیت
- ریتینئیون پالیسیاں

### میموری اسٹور

`MemoryStore` کی اسٹوریج کا کام ہے:
- میموری لیریوز لوڈ اور بچاتی ہیں
- `ELARA_MEMORY_PATH` پر مستقل ہوتی ہے (ڈیفالٹ: `data/memories.json`)
- کیوئی انٹنٹ کی تعریف کو تسلیم کرتا ہے

---

## ویریگ میموری

**ویریگ میموری** میں درحال سیشن کے لیے شیرمال، ان کانیکٹ ڈیٹا ہے۔

**فیچرز:**
- سیشن کے حصے میں (سیشنز کے درمیان صاف کر دیا جاتا ہے)
- زیادہ سے زیادہ 50 ٹرنز (کنفیگر کیا گیا ہے)
- مکالمہ کی حالت اور فوری سیٹ کنٹیکسٹ کے لیے استعمال ہوتا ہے

**آپریشنز:**
- ایڈریس لانجڈ کریں
- موجودہ سیٹ کنٹیکسٹ حاصل کریں
- لانجڈ کریں

---

## ایپی سوڈک میموری

**ایپی سوڈک میموری** ٹیمز کا ذریعہ رکھتی ہے جو ٹائم اسٹیمپز اور کمرس کے ساتھ بچاتی ہیں۔

**ایونٹ کی اقسام:**
- `task_created` — ٹاسک بنایا گیا
- `task_completed` — ٹاسک مکمل ہو گیا
- `agent_action` — ایجنٹ نے ایڈ کیا
- `tool_use` — ٹول استعمال ہوا
- `user_interaction` — صارف نے تعامل کیا

**فیچرز:**
- کمرس کے لحاظ سے فیلٹر کرنا
- ٹیکسٹ کوئری کے لحاظ سے فیلٹر کرنا
- ٹائم اسٹیمپڈ ایونٹس
- ایپساڈ ریٹریورل

---

## سیمیٹک میموری

**سیمیٹک میموری** تلاش کے قابل علم کو بچاتی ہے جو تعلقات کے ساتھ ہے۔

**فیچرز:**
- مکمل متن کی تلاش
- مفہوم کے لحاظ سے کوئی بھی
- تعلقات کی آrazyگی
- ایم بیڈنگ کے ذریعے سیمیٹک تلاش

---

## صارف کی تجویز کردہ میموری

**صارف کی تجویز کردہ میموری** میموری کو بچاتی ہے جو صارف نے صراحتا توضیح لیا ہے۔

**مقصد:**
- صارف کی حفاظت کو تدبير دینا
- صرف منصوبہ بند معلومات بچانے
- ذمہ دارān个人化 کو بھلائے

---

## LayeredMemory (مکمل رسائی)

`LayeredMemory` تمام میموری لیریوز کے لیے ایک مکمل انٹرفیس فراہم کرتا ہے:

```python
from elara.memory import LayeredMemory

memory = LayeredMemory()

# کوئی بھی لیرہ میں ڈھالو
memory.add_to_working("Hello")
memory.add_to_episodic(event)
memory.add_to_semantic(knowledge)

# تمام لیریوز کے درمیان کوئی بھی پوچھو
results = memory.recall("search term")
```

### آپریشنز

| آپریشن | وضاحت |
|-----------|-------------|
| `add_to_working` | شیرمال میموری میں ڈھالو |
| `add_to_episodic` | ایک ایونٹ کا ریکارڈ کریں |
| `add_to_semantic` | علم محفوظ کریں |
| `recall` | تمام لیریوز کے درمیان تلاش کریں |
| `consolidate` | لیریوز کو میل کروائیں |

---

## میموری کی کنسلڈیشن

کنسلڈیشن میموری لیریوز کو میل کرتی ہے تاکہ اسٹوریجز کوoptimize کر سکے اور ریٹریورل کو بہتر کرو سکے۔

### کنسلڈیشن لانچ کریں

```bash
elara onboard --reconfigure  # یا ڈیش بورڈ کے ذریعے
```

### ڈیش بورڈ: میموری پینل

1. کمانڈ سینٹر کھولیں
2. **میموری** پر جائیں (شارٹ کٹ: `4`)
3. **کنسلڈیشن** بٹن پر کلک کریں
4. مکمل ہونے کا انتظار کریں

---

## میموری کی کوئی بھی پوچھ

### کیوئی بھی انٹنٹ کے لحاظ سے

میموری `QueryIntent` کے ذریعے استعمال کرتی ہے کہ صارف کیا پوچھ رہا ہے:
- فیکٹ کی حاصل کاری
- ایونٹ لکھائی
- تعلقات کی تلاش

### سیمیٹک تلاش

سیمیٹک کوئی بھی کے لیے `MemoryRetriever` استعمال کریں:
```python
from elara.memory.retriever import MemoryRetriever

retriever = MemoryRetriever()
results = retriever.search(query="what did I ask about yesterday")
```

---

## میموری کی سیکیورٹی

- میموری فائلز `~/.elara/` میں بچی جاتی ہیں
- رسائی کو OS فائل کے پرمیشنز دے کر کنٹرول کیا جاتا ہے
- آڈٹ لاگ میموری کے ایونٹس کو لاگ کرتا ہے
- صارف کی تجویز کردہ میموری کے لیے واضح ضامن کی ضرورت ہے

---

## Roman Urdu Version / رومن اردو ورژن

### میموری کی تفصیل

ELARA **لیرہ میموری ارقھیٹیکچر** استعمال کرتی ہے جو مخصوص قسم کے علم کے درمیان الگ الگ ہے:

| لیرہ | قسم | مقصد |
|-------|------|-------|
| **ویریگ میموری** | شیرمال | ان کنیکٹ مکالمہ کی حالت |
| **ایپی سوڈک میموری** | ایونٹ بیسڈ | کیا ہوا، جب، اور کیسے |
| **سیمیٹک میموری** | علم بیسڈ | فیکٹس، تعلقات، مفہوم |
| **صارف کی تجویز کردہ میموری** | میری | میموری جس سے صارف نے صراحتا توضیح لیا ہو |

لیریوز کا unify `LayeredMemory` سے ہوتا ہے جو تمام قسمیں کے درمیان مستقل رسائی فراہم کرتی ہے۔

---

## میموری کی ساخت

```
LayeredMemory (مکمل رسائی)
├── WorkingMemory       (شیرمال، سیشن کے حصے میں)
├── EpisodicMemory      (ایونٹ لاگ)
├── SemanticMemory      (جانتے گری ف帝国)
└── UserApprovedMemory  (صارف کی ترجیحی)
```

### میموری پروفائل

ہر صارف کا ایک **میموری پروفائل** ہے جو `MemoryProfileService` کے ذریعے مینج ہوتا ہے۔ہرم میں:
- صارف کی ترجیحیں اور تنظیمات
- میموری کی سبتمبر کی حیثیت
- ریتینئیون پالیسیاں

### میموری اسٹور

`MemoryStore` کی اسٹوریج کا کام ہے:
- میموری لیریوز لوڈ اور بچاتی ہیں
- `ELARA_MEMORY_PATH` پر مستقل ہوتی ہے (ڈیفالٹ: `data/memories.json`)
- کیوئی انٹنٹ کی تعریف کو تسلیم کرتا ہے

---

## ویریگ میموری

**ویریگ میموری** میں درحال سیشن کے لیے شیرمال، ان کانیکٹ ڈیٹا ہے۔

**فیچرز:**
- سیشن کے حصے میں (سیشنز کے درمیان صاف کر دیا جاتا ہے)
- زیادہ سے زیادہ 50 ٹرنز (کنفیگر کیا گیا ہے)
- مکالمہ کی حالت اور فوری سیٹ کنٹیکسٹ کے لیے استعمال ہوتا ہے

**آپریشنز:**
- ایڈریس لانجڈ کریں
- موجودہ سیٹ کنٹیکسٹ حاصل کریں
- لانجڈ کریں

---

## ایپی سوڈک میموری

**ایپی سوڈک میموری** ٹیمز کا ذریعہ رکھتی ہے جو ٹائم اسٹیمپز اور کمرس کے ساتھ بچاتی ہیں۔

**ایونٹ کی اقسام:**
- `task_created` — ٹاسک بنایا گیا
- `task_completed` — ٹاسک مکمل ہو گیا
- `agent_action` — ایجنٹ نے ایڈ کیا
- `tool_use` — ٹول استعمال ہوا
- `user_interaction` — صارف نے تعامل کیا

**فیچرز:**
- کمرس کے لحاظ سے فیلٹر کرنا
- ٹیکسٹ کوئری کے لحاظ سے فیلٹر کرنا
- ٹائم اسٹیمپڈ ایونٹس
- ایپساڈ ریٹیریورل

---

## سیمیٹک میموری

**سیمیٹک میموری** تلاش کے قابل علم کو بچاتی ہے جو تعلقات کے ساتھ ہے۔

**فیچرز:**
- مکمل متن کی تلاش
- مفہوم کے لحاظ سے کوئی بھی
- تعلقات کی آrazyگی
- ایم بیڈنگ کے ذریعے سیمیٹک تلاش

---

## صارف کی تجویز کردہ میموری

**صارف کی تجویز کردہ میموری** میموری کو بچاتی ہے جو صارف نے صراحا توضیح لیا ہے۔

**مقصد:**
- صارف کی حفاظت کو تدبير دینا
- صرف منصوبہ بند معلومات بچانے
- ذمہ دارān个人化 کو بھلائے

---

## LayeredMemory (مکمل رسائی)

`LayeredMemory` تمام میموری لیریوز کے لیے ایک مکمل انٹرفیس فراہم کرتا ہے:

```python
from elara.memory import LayeredMemory

memory = LayeredMemory()

# کوئی بھی لیرہ میں ڈھالو
memory.add_to_working("Hello")
memory.add_to_episodic(event)
memory.add_to_semantic(knowledge)

# تمام لیریوز کے درمیان کوئی بھی پوچھو
results = memory.recall("search term")
```

### آپریشنز

| آپریشن | وضاحت |
|-----------|-------------|
| `add_to_working` | شیرمال میموری میں ڈھالو |
| `add_to_episodic` | ایک ایونٹ کا ریکارڈ کریں |
| `add_to_semantic` | علم محفوظ کریں |
| `recall` | تمام لیریوز کے درمیان تلاش کریں |
| `consolidate` | لیریوز کو میل کروائیں |

---

## میموری کی کنسلڈیشن

کنسلڈیشن میموری لیریوز کو میل کرتی ہے تاکہ اسٹوریجز کوoptimize کر سکے اور ریٹیریورل کو بہتر کرو سکے۔

### کنسلڈیشن لانچ کریں

```bash
elara onboard --reconfigure  # یا ڈیش بورڈ کے ذریعے
```

### ڈیش بورڈ: میموری پینل

1. کمانڈ سینٹر کھولیں
2. **میموری** پر جائیں (شارٹ کٹ: `4`)
3. **کنسلڈیشن** بٹن پر کلک کریں
4. مکمل ہونے کا انتظار کریں

---

## میموری کی کوئی بھی پوچھ

### کیوئی بھی انٹنٹ کے لحاظ سے

میموری `QueryIntent` کے ذریعے استعمال کرتی ہے کہ صارف کیا پوچھ رہا ہے:
- فیکٹ کی حاصل کاری
- ایونٹ لکھائی
- تعلقات کی تلاش

### سیمیٹک تلاش

سیمیٹک کوئی بھی کے لیے `MemoryRetriever` استعمال کریں:
```python
from elara.memory.retriever import MemoryRetriever

retriever = MemoryRetriever()
results = retriever.search(query="what did I ask about yesterday")
```

---

## میموری کی سیکیورٹی

- میموری فائلز `~/.elara/` میں بچی جاتی ہیں
- رسائی کو OS فائل کے پرمیشنز دے کر کنٹرول کیا جاتا ہے
- آڈٹ لاگ میموری کے ایونٹس کو لاگ کرتا ہے
- صارف کی تجویز کردہ میموری کے لیے واضح ضامن کی ضرورت ہے

---

## Roman Urdu Version / رومن اردو ورژن