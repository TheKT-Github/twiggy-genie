import test from "node:test";
import assert from "node:assert/strict";
import { parseSseFrame, streamPostSse } from "../src/api/sse.js";

test("parseSseFrame handles multiline data and CRLF", () => {
  const frame =
    "event: message\r\n" +
    'data: {"reply":"hello",\r\n' +
    'data: "conversation_id":"CONV-1"}';
  const parsed = parseSseFrame(frame);
  assert.equal(parsed.event, "message");
  assert.deepEqual(parsed.data, { reply: "hello", conversation_id: "CONV-1" });
});

test("streamPostSse parses split chunks, multiple frames per chunk, CRLF/LF, and error events", async () => {
  const encoder = new TextEncoder();
  const chunks = [
    encoder.encode('event: tool_start\r\ndata: {"tool_name":"search_'),
    encoder.encode('restaurants","arguments":{"city":"Bengaluru"}}\r\n\r\nevent: tool_result\n'),
    encoder.encode('data: {"tool_name":"search_restaurants","status":"success","duration_ms":12}\n\n'),
    encoder.encode('event: message\ndata: {"conversation_id":"CONV-42","reply":"Found 3 places."}\n\n'),
    encoder.encode('event: error\ndata: {"status_code":504,"detail":"Timeout"}\n\n'),
    encoder.encode('event: done\ndata: {"conversation_id":"CONV-42"}\n\n'),
  ];

  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    let idx = 0;
    const stream = new ReadableStream({
      pull(controller) {
        if (idx < chunks.length) {
          controller.enqueue(chunks[idx++]);
        } else {
          controller.close();
        }
      },
    });
    return new Response(stream, {
      status: 200,
      headers: { "content-type": "text/event-stream" },
    });
  };

  try {
    const received = [];
    await streamPostSse(
      "/api/agent/chat",
      { message: "hi", stream: true },
      {
        token: "test-token",
        onEvent: (ev) => received.push(ev),
      }
    );

    assert.deepEqual(
      received.map((e) => e.event),
      ["tool_start", "tool_result", "message", "error", "done"]
    );
    assert.equal(received[0].data.tool_name, "search_restaurants");
    assert.equal(received[1].data.status, "success");
    assert.equal(received[2].data.conversation_id, "CONV-42");
    assert.equal(received[3].data.status_code, 504);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("parseSseFrame handles malformed JSON and unknown events safely", () => {
  const malformed = parseSseFrame("event: custom_ping\ndata: {not-valid-json");
  assert.equal(malformed.event, "custom_ping");
  assert.equal(malformed.data, "{not-valid-json");
});

test("streamPostSse handles stream ending without done event and AbortController cancellation", async () => {
  const encoder = new TextEncoder();
  const originalFetch = globalThis.fetch;

  // 1. Stream ending without done
  globalThis.fetch = async () => {
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode('event: message\ndata: {"reply":"partial"}\n\n'));
        controller.close();
      },
    });
    return new Response(stream, {
      status: 200,
      headers: { "content-type": "text/event-stream" },
    });
  };

  try {
    const events = [];
    await streamPostSse("/api/agent/chat", { message: "hi", stream: true }, {
      token: "t",
      onEvent: (ev) => events.push(ev),
    });
    assert.equal(events.length, 1);
    assert.equal(events[0].event, "message");

    // 2. AbortController cancellation
    const controller = new AbortController();
    globalThis.fetch = async (_url, opts) => {
      assert.equal(opts.signal, controller.signal);
      controller.abort();
      const err = new Error("Aborted");
      err.name = "AbortError";
      throw err;
    };

    await assert.rejects(
      () =>
        streamPostSse(
          "/api/agent/chat",
          { message: "hi", stream: true },
          { token: "t", signal: controller.signal }
        ),
      { name: "AbortError" }
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});
