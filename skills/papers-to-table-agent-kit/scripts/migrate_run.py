"""Copy a legacy run into a new data-only workspace; never modify the source."""
import argparse
from pathlib import Path
from path_policy import validate_tree, stage_inputs, mappings, contained
from review_package_common import read_json, write_json, read_jsonl, write_jsonl
from build_review_package import build_review_package


def migrate(source, destination, approved, identifiers=None):
    identifiers=identifiers or {}
    from _security import safe_id
    for new in identifiers.values(): safe_id(new)
    if len(set(identifiers.values()))!=len(identifiers): raise ValueError("Replacement IDs must be unique")
    source = validate_tree(source)
    destination = Path(destination).absolute()
    if destination.exists(): raise ValueError("Migration destination must not exist")
    from path_policy import no_links
    no_links(destination)
    payload = read_json(source / "extraction/review_input.json")
    # Only contained paths from the source get automatic approval.
    from path_policy import resources
    approved = dict(approved)
    missing = []
    for key, owner, field in resources(payload):
        if key not in approved:
            try: approved[key] = contained(source, owner[field])
            except ValueError: missing.append(key)
    if missing: raise ValueError("Approve external inputs with --input RESOURCE_ID=PATH: " + ", ".join(missing))
    if destination.resolve().is_relative_to(source): raise ValueError("Destination must be outside the source run")
    def rewrite(value,key=''):
        if isinstance(value,dict):return {k:rewrite(v,k) for k,v in value.items()}
        if isinstance(value,list):return [rewrite(v,key) for v in value]
        if isinstance(value,str) and key in {'run_id','pdf_id','proposal_id','evidence_id','proposal_ids','evidence_ids'}:
            return safe_id(identifiers.get(value,value))
        return value
    payload=rewrite(payload)
    approved={('pdf:'+identifiers.get(k[4:],k[4:]) if k.startswith('pdf:') else k):v for k,v in approved.items()}
    destination.mkdir(parents=True)
    marker=destination/'.migration-incomplete';marker.write_text('Incomplete migration',encoding='utf-8')
    staged = stage_inputs(destination, payload, approved)
    write_json(destination / "extraction/review_input.json", staged)
    result = build_review_package(destination, with_review=True)
    decisions = source / "human_review/decisions.jsonl"
    if decisions.is_file():
        rows = read_jsonl(decisions)
        valid = {p["proposal_id"] for p in read_jsonl(destination / "extraction/proposals.jsonl")}
        if any(identifiers.get(row.get("proposal_id"),row.get("proposal_id")) not in valid for row in rows): raise ValueError("Legacy decisions do not match migrated proposals")
        # Migration preserves provenance without granting fresh acceptance.
        write_jsonl(destination / "human_review/legacy_decisions.jsonl", rows)
    write_json(destination / "extraction/migration.json", {"source":str(source), "preserved_decisions":decisions.is_file(), "identifier_map":identifiers})
    marker.unlink()
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--input", action="append", default=[])
    parser.add_argument("--id", action="append", default=[])
    args = parser.parse_args()
    print(migrate(args.run, args.destination, mappings(args.input), {k:str(v) for k,v in mappings(args.id).items()}))
