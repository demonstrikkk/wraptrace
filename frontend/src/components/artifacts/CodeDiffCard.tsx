import { Link } from "react-router-dom";
import type { ArtifactEnvelope } from "../../types/api";
import { ArtifactFrame } from "./ArtifactFrame";
import { DiffViewer } from "../report/DiffViewer";
import { na } from "./format";

/**
 * Renders a `code_diff` Artifact as a unified diff (text rendering only,
 * via the existing DiffViewer). Falls back to a note + link when only
 * `diff_ref` is present.
 *
 * Validates: Requirements 13.1, 20.4
 */
export function CodeDiffCard({
  envelope,
  onSelect,
  interrupted = false,
}: {
  envelope: ArtifactEnvelope;
  onSelect?: () => void;
  interrupted?: boolean;
}) {
  const payload = envelope.payload;
  const candidateId = typeof payload.candidate_id === "string" ? payload.candidate_id : undefined;
  const files = Array.isArray(payload.files) ? payload.files : [];
  const diff = typeof payload.diff === "string" ? payload.diff : undefined;
  const diffRef = typeof payload.diff_ref === "string" ? payload.diff_ref : undefined;
  const lifecycleState = typeof payload.lifecycle_state === "string" ? payload.lifecycle_state : undefined;
  const rationale = typeof payload.rationale === "string" ? payload.rationale : undefined;

  const patchHref = candidateId ? `/patches/${encodeURIComponent(candidateId)}` : "/patches";

  return (
    <ArtifactFrame
      title={<span className="mono">{na(candidateId)}</span>}
      status={envelope.status}
      interrupted={interrupted}
      provenance={envelope.provenance}
      onSelect={onSelect}
    >
      <div className="space-y-2 text-xs text-ivory-400">
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
          <dt className="text-ivory-600">Lifecycle state</dt>
          <dd className="mono text-ivory-300">{na(lifecycleState)}</dd>
        </dl>
        {rationale ? <p className="leading-relaxed text-ivory-300">{rationale}</p> : null}
        {files.length > 0 ? (
          <div>
            <span className="label-caps">Files</span>
            <ul className="mt-1 space-y-0.5">
              {files.map((file) => (
                <li key={String(file)} className="mono truncate text-[11px] text-ivory-300">
                  {String(file)}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {diff ? (
          <DiffViewer diff={diff} />
        ) : diffRef ? (
          <div className="space-y-1.5 rounded-xs border border-graphite-700 bg-graphite-950 p-2">
            <p className="mono text-[11px] text-ivory-400">{diffRef}</p>
            <p className="text-[11px] text-ivory-500">
              Diff stored separately; open the patch page to inspect it.
            </p>
            <Link
              to={patchHref}
              className="inline-flex items-center text-[11px] font-medium text-brass-200 hover:text-brass-100"
            >
              Open patch page
            </Link>
          </div>
        ) : (
          <p className="text-[11px] text-ivory-500">not available</p>
        )}
      </div>
    </ArtifactFrame>
  );
}
