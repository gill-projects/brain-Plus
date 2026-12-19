const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Authorization"
};

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...CORS_HEADERS
    }
  });
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    const url = new URL(request.url);

    if (request.method === "GET" && url.pathname === "/health") {
      return jsonResponse({ ok: true, worker: "gill92" });
    }

    if (request.method === "GET" && url.pathname === "/kv") {
      const key = (url.searchParams.get("key") || "").trim();
      if (!key) {
        return jsonResponse({ ok: false, error: "Missing key" }, 400);
      }
      const value = await env.Quiz_app.get(key);
      return jsonResponse({ ok: true, key, value });
    }

    if (request.method === "POST" && url.pathname === "/submit") {
      const body = await request.json().catch(() => null);
      if (!body || !body.submissionId || !body.questionId || !body.uid) {
        return jsonResponse({ ok: false, error: "Invalid payload" }, 400);
      }
      await env.Quiz_app.put(`sub:${body.submissionId}`, JSON.stringify(body));
      const answerKey = await env.Quiz_app.get(`key:${body.questionId}`);
      return jsonResponse({
        ok: true,
        submissionId: body.submissionId,
        hasAnswerKey: Boolean(answerKey)
      });
    }

    return jsonResponse({ ok: false, error: "Not found" }, 404);
  }
};
