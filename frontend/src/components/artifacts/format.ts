/**
 * Shared formatting helper for artifact cards.
 *
 * Validates: Requirements 12.6
 */
export function na(value: unknown): string {
  if (value === null || value === undefined) return "not available";
  if (typeof value === "string" && value.trim().length === 0) return "not available";
  return String(value);
}
