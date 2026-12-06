import type { ComponentType } from "react";
import type { ArtifactEnvelope } from "../types/api";
import { FindingCard } from "../components/artifacts/FindingCard";
import { ExecutionCard } from "../components/artifacts/ExecutionCard";
import { CodeDiffCard } from "../components/artifacts/CodeDiffCard";
import { VerificationSummaryCard } from "../components/artifacts/VerificationSummaryCard";
import { ApprovalCard } from "../components/artifacts/ApprovalCard";
import { TelemetryCard } from "../components/artifacts/TelemetryCard";
import { BenchmarkCard } from "../components/artifacts/BenchmarkCard";

export interface ArtifactCardProps {
  envelope: ArtifactEnvelope;
  onSelect?: () => void;
  interrupted?: boolean;
}

type CardComponent = ComponentType<ArtifactCardProps>;

const REGISTRY: Record<string, Record<number, CardComponent>> = {
  finding: { 1: FindingCard },
  execution: { 1: ExecutionCard },
  code_diff: { 1: CodeDiffCard },
  verification_summary: { 1: VerificationSummaryCard },
  approval: { 1: ApprovalCard },
  gpu_telemetry: { 1: TelemetryCard },
  benchmark: { 1: BenchmarkCard },
};

/**
 * Total lookup: returns the hand-written card for a known Artifact_Type and
 * `schema_version`, or `null` when there is no renderer (unknown type or
 * unsupported schema version). The caller falls back to GenericArtifactCard.
 *
 * Validates: Requirements 11.5, 22.1
 */
export function resolveArtifactCard(type: string, schemaVersion: number): CardComponent | null {
  const byVersion = REGISTRY[type];
  if (!byVersion) return null;
  return byVersion[schemaVersion] ?? null;
}
