import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { RunSnapshot } from "../../types/api";
import { ChatConversation, type ChatConversationProps } from "./ChatConversation";

function snapshot(status: string): RunSnapshot {
  return {
    run_id: "WT-1",
    status,
    run_mode: "fixture",
    layer_modes: null,
    created_at: null,
    finished_at: null,
    error: null,
    approval_request: null,
    approval_decision: null,
    final_report: null,
    persisted: true,
  };
}

function renderConversation(overrides: Partial<ChatConversationProps>) {
  const props: ChatConversationProps = {
    runId: "WT-1",
    prompt: "throughput regression",
    snapshot: snapshot("completed"),
    events: [],
    stream: { state: "idle" },
    loading: false,
    error: null,
    malformedCount: 0,
    decisionNotice: null,
    demo: false,
    chatMessages: [],
    onReload: vi.fn(),
    onApprove: vi.fn(),
    onReject: vi.fn(),
    ...overrides,
  };
  return render(
    <MemoryRouter>
      <ChatConversation {...props} />
    </MemoryRouter>,
  );
}

describe("ChatConversation event log", () => {
  it("labels a terminal run with no open stream as archived, not idle", () => {
    renderConversation({ snapshot: snapshot("completed"), stream: { state: "idle" } });
    expect(screen.getByText("Event log archived")).toBeInTheDocument();
    expect(screen.queryByText("Event stream idle")).toBeNull();
    expect(
      screen.getByText(/did not return an archived event log/),
    ).toBeInTheDocument();
  });

  it("still calls a quiet non-terminal run idle", () => {
    renderConversation({ snapshot: snapshot("running"), stream: { state: "idle" } });
    expect(screen.getByText("Event stream idle")).toBeInTheDocument();
    expect(screen.queryByText("Event log archived")).toBeNull();
  });

  it("reports a closed stream as unavailable rather than archived", () => {
    renderConversation({
      snapshot: snapshot("completed"),
      stream: { state: "unavailable", detail: "Event stream closed" },
    });
    expect(screen.getByText("Event stream unavailable")).toBeInTheDocument();
    expect(screen.getByText("Event stream closed")).toBeInTheDocument();
  });
});
