import type { Client, Status, Results, Places } from "./api";

const base = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(
  /\/$/,
  "",
);
const messages: Record<number, string> = {
  404: "Search expired or backend restarted.",
  422: "Check the location and ride settings.",
  429: "Request limit reached. Please try again later.",
  500: "Server error. Please try again later.",
};
async function send<T>(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const timeout = AbortSignal.timeout(15000);
  let response: Response;
  try {
    response = await fetch(base + path, {
      method,
      signal: signal ? AbortSignal.any([timeout, signal]) : timeout,
      ...(body
        ? {
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }
        : {}),
    });
  } catch {
    throw Error(
      timeout.aborted
        ? "Backend request timed out."
        : "Cannot reach the local backend. Check that it is running.",
    );
  }
  if (!response.ok)
    throw Error(
      messages[response.status] ?? "Service unavailable. Try again later.",
    );
  try {
    return await response.json();
  } catch {
    throw Error("Incomplete response from the backend.");
  }
}
function waitForPoll(signal: AbortSignal) {
  return new Promise<void>((resolve) => {
    const finish = () => {
      clearTimeout(timer);
      signal.removeEventListener("abort", finish);
      resolve();
    };
    const timer = setTimeout(finish, 1000);
    signal.addEventListener("abort", finish, { once: true });
  });
}
export const liveClient: Client = {
  lookup: (query) => send<Places>("/geocode", "POST", { query }),
  async search(query, progress, signal) {
    // Never retry submission. Even if cancellation was requested, wait for the ID.
    let status = await send<Status>("/searches", "POST", query);
    const path = "/searches/" + encodeURIComponent(status.id);
    let sent = false;
    while (["queued", "running", "cancelling"].includes(status.status)) {
      progress(status);
      if (!signal.aborted || sent) await waitForPoll(signal);
      if (signal.aborted && !sent) {
        sent = true;
        try {
          status = await send<Status>(path, "DELETE");
        } catch {
          throw Error(
            "Cancellation unconfirmed. The job may still be running.",
          );
        }
        continue;
      }
      try {
        status = await send<Status>(
          path,
          "GET",
          undefined,
          sent ? undefined : signal,
        );
      } catch (e) {
        if (signal.aborted && !sent) continue;
        // Stop an unattended job if the connection still allows it.
        if (!sent) await send(path, "DELETE").catch(() => {});
        throw e;
      }
    }
    return send<Results>(path + "/results");
  },
};

export async function address([longitude, latitude]: number[]) {
  const result = await send<Places>("/reverse", "POST", {
    longitude,
    latitude,
  });
  return result.places[0]?.label || "No nearby address found.";
}
