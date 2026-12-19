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

function normalizeAnswer(val) {
  return String(val ?? "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/[.،,;:]+$/g, "");
}

function evaluateAnswer(chosenOption, rawKey) {
  if (rawKey === null || rawKey === undefined || String(rawKey).trim() === "") {
    return "pending";
  }
  let keyVal = rawKey;
  try {
    const parsed = JSON.parse(rawKey);
    if (parsed && typeof parsed === "object") {
      keyVal = parsed.answer ?? parsed.correctAnswer ?? parsed.value ?? parsed.key ?? "";
    }
  } catch (_) {}
  const key = normalizeAnswer(keyVal);
  const chosen = normalizeAnswer(chosenOption);
  if (!key || key === "need_search" || !chosen) return "pending";
  if (key === chosen) return "correct";
  const letters = ["a", "b", "c", "d", "e", "f"];
  const idx = letters.indexOf(key.replace(/^(option|answer)\s+/, ""));
  if (idx >= 0 && chosen.startsWith(`${letters[idx]})`)) return "correct";
  return "wrong";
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

    if (request.method === "POST" && url.pathname === "/session-submit") {
      const body = await request.json().catch(() => null);
      if (!body || !body.uid || !Array.isArray(body.answers) || body.answers.length === 0) {
        return jsonResponse({ ok: false, error: "Invalid session payload" }, 400);
      }

      const sessionId = body.sessionId || `sess_${Date.now()}`;
      const results = [];
      let correctCount = 0;
      let wrongCount = 0;
      let pendingCount = 0;

      for (const item of body.answers) {
        if (!item || !item.questionId) continue;
        const rawKey = await env.Quiz_app.get(`key:${item.questionId}`);
        const verdict = evaluateAnswer(item.chosenOption, rawKey);
        if (verdict === "correct") correctCount += 1;
        else if (verdict === "wrong") wrongCount += 1;
        else pendingCount += 1;

        const record = {
          sessionId,
          uid: body.uid,
          name: body.name || "Player",
          questionId: item.questionId,
          chosenOption: item.chosenOption || "",
          timed: Boolean(item.timed),
          verdict,
          timestamp: Number(item.timestamp || Date.now())
        };
        const subKey = item.submissionId || `${sessionId}_${item.questionId}`;
        await env.Quiz_app.put(`sub:${subKey}`, JSON.stringify(record));
        results.push({ questionId: item.questionId, verdict });
      }

      await env.Quiz_app.put(
        `session:${body.uid}:${sessionId}`,
        JSON.stringify({
          sessionId,
          uid: body.uid,
          correctCount,
          wrongCount,
          pendingCount,
          total: results.length,
          timestamp: Date.now()
        })
      );

      return jsonResponse({
        ok: true,
        sessionId,
        total: results.length,
        correctCount,
        wrongCount,
        pendingCount,
        results
      });
    }

    return jsonResponse({ ok: false, error: "Not found" }, 404);
  }
};
