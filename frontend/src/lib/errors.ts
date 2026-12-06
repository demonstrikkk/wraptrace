import { ApiError } from "../api/client";

/** Human-readable, non-leaking description of a failed client call. */
export function describeApiError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 0) return error.detail;
    return `${error.status} · ${error.detail}`;
  }
  if (error instanceof Error) return error.message;
  return "Something went wrong";
}
