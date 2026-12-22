import type { NextRequest } from "next/server";
import {
  FORWARDED_REQUEST_HEADERS,
  FORWARDED_RESPONSE_HEADERS,
  apiBaseUrl,
  hasRequestBody,
  pickHeaders,
  upstreamUrl,
} from "@/lib/proxy";

export const dynamic = "force-dynamic";

type Context = { params: Promise<{ path: string[] }> };

async function forward(request: NextRequest, { params }: Context): Promise<Response> {
  const { path } = await params;
  const target = upstreamUrl(apiBaseUrl(), path, request.nextUrl.search);
  if (target === null) {
    return Response.json({ detail: "Not Found" }, { status: 404 });
  }

  const hasBody = hasRequestBody(request.method);
  // `duplex: "half"` is required by Node's fetch to stream a request body.
  const init: RequestInit & { duplex?: "half" } = {
    method: request.method,
    headers: pickHeaders(request.headers, FORWARDED_REQUEST_HEADERS),
    body: hasBody ? request.body : undefined,
    duplex: hasBody ? "half" : undefined,
    cache: "no-store",
    redirect: "manual",
    signal: request.signal,
  };

  let upstream: Response;
  try {
    upstream = await fetch(target, init);
  } catch {
    return Response.json({ detail: "The ORBITAL API is unreachable." }, { status: 502 });
  }
  // Stream the body through unchanged (needed for server-sent events later).
  return new Response(upstream.body, {
    status: upstream.status,
    headers: pickHeaders(upstream.headers, FORWARDED_RESPONSE_HEADERS),
  });
}

export { forward as DELETE, forward as GET, forward as PATCH, forward as POST, forward as PUT };
