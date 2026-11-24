"""Judge consensus policy for text cells; per-judge outputs remain diagnostic."""


def consensus_verdict(results, *, truncated=False):
    values = list(results.values())
    if truncated or not values:
        return "unresolved"
    if any(v.get("error_message") or v.get("input_was_truncated") for v in values):
        return "unresolved"
    verdicts = [v.get("verdict") for v in values]
    if not all(verdict in {"correct", "incorrect"} for verdict in verdicts):
        return "unresolved"
    if len(values) == 1:
        return verdicts[0]
    identities = [
        str(v.get("resolved_model_id") or v.get("configured_model_id") or "").strip()
        for v in values
    ]
    if not all(identities) or len(set(identities)) != len(values):
        return "unresolved"
    return verdicts[0] if len(set(verdicts)) == 1 else "unresolved"
