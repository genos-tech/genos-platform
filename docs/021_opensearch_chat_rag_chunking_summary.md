# RAG Design for Human-to-Human Chat Data Using OpenSearch

## 1. Key Concept: Index vs Document vs Chunk

In OpenSearch, do not create one index per message.

Use this model:

- **OpenSearch index**: a collection/table-like container.
- **OpenSearch document**: one searchable record inside an index.
- **RAG chunk**: the text unit that is embedded, indexed, retrieved, and passed to the LLM.

Recommended structure:

```text
Index: chat-rag-v1
  Document 1: chunk from conversation A
  Document 2: chunk from conversation A
  Document 3: chunk from group thread B
  Document 4: chunk from DM conversation C
```

Avoid:

```text
Index per message      ❌
Index per thread       ❌
Index per time window  ❌
```

A better approach is:

```text
One index, or a small number of indices:
  chat-rag-v1
  chat-rag-2026-05
  chat-rag-tenant-a-v1

One OpenSearch document per RAG chunk.
```

---

## 2. Chunking Strategy for Human-to-Human Chat

Since the chat is not user-agent support chat, there is no clean question-answer structure.

For human-to-human DM or group messages, chunk by conversation structure:

1. **Thread boundary**
2. **Topic boundary**
3. **Time gap**
4. **Token limit**

### Best default

```text
One chunk = one coherent conversation segment
```

For example:

```text
Ken: The Debezium connector stopped after the Postgres upgrade.
Mika: Did the replication slot disappear?
Ken: Slot exists, but offset is not advancing.
Ravi: Check whether wal_level is still logical.
Ken: It was reset to replica. That was the issue.
Mika: Then the fix is to set wal_level=logical and restart Postgres.
```

This should be stored as **one OpenSearch document**.

---

## 3. Recommended Chunk Size

A good starting point:

```text
Target chunk size: 200–700 tokens
```

For very short messages, combine several messages.

For long messages, a single message may be enough.

Avoid making every short message its own chunk, because messages such as these have weak semantic meaning by themselves:

```text
yes
same here
try again
that fixed it
which one?
```

---

## 4. Threaded Chat

If the chat system supports threads, use the thread as the main chunking boundary.

Example:

```text
Root message:
  Does anyone know why the CDC job failed last night?

Replies:
  Looks like the schema changed.
  The new column is nullable.
  I opened PR #123 to fix the parser.
```

This can be one chunk.

If the thread is long, split it into multiple chunks:

```text
thread_abc_chunk_001: root message + replies 1–10
thread_abc_chunk_002: root summary + replies 11–20
thread_abc_chunk_003: root summary + replies 21–30
```

For long threads, repeat a short root context in each chunk:

```text
Thread topic: CDC job failure caused by schema change.
Messages:
...
```

---

## 5. Non-Threaded DM or Group Chat

For normal chronological chat without threads, chunk by conversation, topic, and time gap.

Recommended first implementation:

```text
For each conversation:
  1. Sort messages by timestamp.
  2. Combine consecutive messages into a chunk.
  3. Start a new chunk when:
      - chunk reaches 400–700 tokens
      - time gap is greater than 30 minutes
      - topic appears to change
      - thread changes
```

Time windows can be used as a fallback, but should not be the main rule.

A fixed window such as “every 10 minutes” can split related discussions or mix unrelated topics.

---

## 6. Use Overlap Between Chunks

For non-threaded chat, use a small overlap to avoid losing context at boundaries.

Example:

```text
chunk 1: messages 1–12
chunk 2: messages 10–21
chunk 3: messages 19–30
```

Keep `message_ids` in each chunk so duplicate messages can be deduplicated later.

---

## 7. Recommended OpenSearch Document Structure

Each RAG chunk should be stored as one OpenSearch document.

Example:

```json
{
  "chunk_id": "gm_123_chunk_004",
  "conversation_id": "gm_123",
  "thread_id": null,
  "message_ids": ["msg_101", "msg_102", "msg_103"],
  "start_time": "2026-05-12T10:04:00Z",
  "end_time": "2026-05-12T10:17:00Z",
  "participants": ["ken", "mika", "ravi"],
  "chunk_text": "Ken: The Debezium connector stopped...\nMika: Did the replication slot disappear?...",
  "embedding": [0.01, -0.03, "..."],
  "source_type": "group_chat",
  "visibility": ["team_data_platform"]
}
```

Important metadata to store:

- `chunk_id`
- `conversation_id`
- `thread_id`
- `message_ids`
- `start_time`
- `end_time`
- `participants`
- `chunk_text`
- `embedding`
- access-control fields such as `tenant_id`, `team_id`, or `visibility`

---

## 8. Can OpenSearch Return Message IDs?

Yes.

OpenSearch can return message IDs if they are stored in the indexed document.

For example, if each chunk stores this field:

```json
{
  "message_ids": ["msg_101", "msg_102", "msg_103"]
}
```

Then search results can return:

```json
"_source": [
  "chunk_id",
  "conversation_id",
  "message_ids"
]
```

Example keyword search:

```json
GET chat-rag-v1/_search
{
  "_source": [
    "chunk_id",
    "conversation_id",
    "message_ids",
    "chunk_text"
  ],
  "query": {
    "match": {
      "chunk_text": "XXX"
    }
  },
  "size": 10
}
```

Example vector search:

```json
GET chat-rag-v1/_search
{
  "_source": [
    "chunk_id",
    "conversation_id",
    "message_ids"
  ],
  "query": {
    "knn": {
      "embedding": {
        "vector": [0.12, -0.44, "..."],
        "k": 10
      }
    }
  }
}
```

---

## 9. Important Caveat: Chunk-Level vs Exact Message-Level Results

If a chunk contains several messages, OpenSearch will return the matched chunk.

The `message_ids` field means:

```text
These are the messages inside the matched chunk.
```

It does not always mean:

```text
These exact individual messages matched the query.
```

Example:

```text
msg_101: unrelated
msg_102: related to XXX
msg_103: related to XXX
msg_104: unrelated
```

If these messages are in one chunk, the result may return:

```json
"message_ids": ["msg_101", "msg_102", "msg_103", "msg_104"]
```

That is correct at the chunk level, but not exact at the individual-message level.

---

## 10. If Exact Matching Message IDs Are Required

Use one of these approaches:

### Option A: Store raw messages separately

Use a separate raw message table or index:

```json
{
  "message_id": "msg_123",
  "conversation_id": "gm_123",
  "thread_id": "thread_789",
  "sender_id": "user_1",
  "timestamp": "2026-05-12T10:04:00Z",
  "text": "The Debezium connector stopped after the Postgres upgrade."
}
```

Then after retrieving a chunk, fetch the original messages by `message_id`.

### Option B: Use nested messages and `inner_hits`

Store each message as a nested object inside the chunk document.

This allows OpenSearch to return the specific nested messages that matched a keyword query.

Example mapping idea:

```json
{
  "mappings": {
    "properties": {
      "chunk_id": { "type": "keyword" },
      "conversation_id": { "type": "keyword" },
      "chunk_text": { "type": "text" },
      "embedding": {
        "type": "knn_vector",
        "dimension": 1536
      },
      "messages": {
        "type": "nested",
        "properties": {
          "message_id": { "type": "keyword" },
          "sender_id": { "type": "keyword" },
          "timestamp": { "type": "date" },
          "text": { "type": "text" }
        }
      }
    }
  }
}
```

Example query:

```json
GET chat-rag-v1/_search
{
  "_source": [
    "chunk_id",
    "conversation_id"
  ],
  "query": {
    "nested": {
      "path": "messages",
      "query": {
        "match": {
          "messages.text": "XXX"
        }
      },
      "inner_hits": {
        "_source": [
          "messages.message_id",
          "messages.sender_id",
          "messages.timestamp",
          "messages.text"
        ],
        "size": 5,
        "highlight": {
          "fields": {
            "messages.text": {}
          }
        }
      }
    }
  }
}
```

### Option C: Add a separate message-level vector index

This is useful if you need semantically matched individual messages, not just matched chunks.

However, message-level embeddings often perform poorly for short messages unless neighboring context is included.

---

## 11. Recommended Retrieval Flow

A practical RAG flow:

```text
1. User asks a question.
2. Embed the query.
3. Search the chunk-level OpenSearch index using vector or hybrid search.
4. Retrieve top chunks.
5. Read `message_ids` from each matched chunk.
6. Fetch original messages by `message_id`.
7. Optionally fetch neighboring messages using `conversation_id` and timestamp.
8. Deduplicate overlapping messages.
9. Send the final context to the LLM.
```

For chat data, hybrid search is often better than vector search alone because messages may contain:

- names
- URLs
- error codes
- ticket IDs
- PR numbers
- exact commands
- stack traces
- product names

---

## 12. Final Recommendation

Use this design first:

```text
OpenSearch index:
  chat-rag-v1

Storage:
  One OpenSearch document per RAG chunk.

Chunking:
  - If messages belong to a thread:
      chunk by thread or thread segment.
  - If messages are normal DM/group chat:
      chunk by conversation + topic + time gap.
  - Target 200–700 tokens.
  - Use small overlap.
  - Store `message_ids` in each chunk.

Message ID retrieval:
  - Return `message_ids` from the matched chunk.
  - If exact individual matched messages are needed, use nested messages with `inner_hits`,
    or maintain a separate message-level index/table.
```

In short:

```text
Do not create one index per message.
Do not create one index per time window.
Create one chunk per OpenSearch document.
For human chat, each chunk should be a thread or coherent conversation segment.
Store message_ids in each chunk so search results can trace back to the original messages.
```
