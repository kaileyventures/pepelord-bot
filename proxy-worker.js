const HOSTS = [
  "https://pepelord-admin.sillydev.app",
  "https://pepelord-backup.go.altare.global",
];

export default {
  async fetch(request) {
    const url = new URL(request.url);
    const body = ["GET", "HEAD"].includes(request.method)
      ? undefined
      : await request.clone().arrayBuffer();
    for (const host of HOSTS) {
      try {
        const res = await fetch(host + url.pathname + url.search, {
          method: request.method,
          headers: request.headers,
          body,
          redirect: "manual",
        });
        if (res.status < 500) return res;
      } catch {}
    }
    return new Response(
      "<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>" +
      "<title>Pepe Lord</title><body style='margin:0;background:#111521;color:#edf1f5;" +
      "font-family:system-ui;display:grid;place-items:center;min-height:100vh'>" +
      "<div style='text-align:center;padding:24px'><div style='font-size:20px;" +
      "font-weight:700'>Switching hosts</div><p style='color:#98a3b3'>" +
      "This page opens itself when the other host is up.</p></div>" +
      "<script>setTimeout(()=>location.reload(),3000)</script>",
      { status: 503, headers: { "content-type": "text/html; charset=utf-8" } }
    );
  },
};
