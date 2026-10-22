"""Versioned conservative correctness policy; per-judge outputs remain diagnostic."""
SCORING_POLICY_VERSION = "two-distinct-judges-v2"

def consensus_verdict(results, *, truncated=False):
    values = list(results.values())
    if truncated or len(values) != 2:
        return "unresolved"
    identities = [str(v.get("resolved_model_id") or v.get("configured_model_id") or "").strip() for v in values]
    if not all(identities) or len(set(identities)) != 2:
        return "unresolved"
    if any(v.get("error_message") or v.get("input_was_truncated") for v in values):
        return "unresolved"
    verdicts = [v.get("verdict") for v in values]
    return verdicts[0] if verdicts[0] in {"correct", "incorrect"} and verdicts[0] == verdicts[1] else "unresolved"
