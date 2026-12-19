export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "GET" && url.pathname === "/health") {
      return new Response(JSON.stringify({ ok: true, worker: "gill92" }), {
        headers: { "content-type": "application/json; charset=utf-8" },
      });
    }

    if (request.method === "GET" && url.pathname === "/kv") {
      const key = url.searchParams.get("key");
      if (!key) {
        return new Response("Missing key", { status: 400 });
      }
      const value = await env.Quiz_app.get(key);
      return new Response(JSON.stringify({ key, value }), {
        headers: { "content-type": "application/json; charset=utf-8" },
      });
    }

    return new Response("Not Found", { status: 404 });
  },
};
