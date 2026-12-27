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
    return new Response("PepeLord is switching hosts. Refresh in a minute.", {
      status: 503,
      headers: { "content-type": "text/plain" },
    });
  },
};
