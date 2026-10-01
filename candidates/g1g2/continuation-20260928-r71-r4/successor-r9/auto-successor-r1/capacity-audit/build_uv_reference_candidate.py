"""Materialize a small source-pinned diff, never deploy it or run maintenance.

Default stdout is a unified diff. Tests compile the same candidate in memory.
"""
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUB_PATHS = {
    'semantic': '10_scripts/semantic_edges.py',
    'maintenance': '09_configs/hermes/scripts/maintenance_retention_v2.py',
}


def original(name):
    row = json.loads((HERE / 'qualification-localization-r1.json').read_text())['source_map'][name]
    raw = Path(row['local_path']).read_bytes()
    if hashlib.sha256(raw).hexdigest() != row['sha256']:
        raise ValueError('original_source_drift:' + name)
    return raw.decode('utf-8')


def once(source, before, after):
    if source.count(before) != 1:
        raise ValueError('candidate_anchor_not_unique:' + before[:80])
    return source.replace(before, after, 1)


def candidate(name):
    source = original(name)
    if name == 'maintenance':
        source = once(source, 'def prepare_target(target: dict[str, Any])',
                      'def prepare_target(target: dict[str, Any], *, semantic_trust=None)')
        source = once(source, '    proof = prove_before_mutate(\n        path,\n        operation=item["kind"],\n',
                      '    from uv_reference_fields import maintenance_options\n'
                      '    options = maintenance_options(item, semantic_trust)\n'
                      '    proof = prove_before_mutate(\n        path,\n        operation=item["kind"],\n')
        source = once(source, '        declared_role=item.get("key", "retention_target"),\n',
                      '        declared_role=item.get("key", "retention_target"),\n        **options,\n')
        source = once(source, 'def execute_prepared(item: dict[str, Any])',
                      'def execute_prepared(item: dict[str, Any], *, semantic_trust=None)')
        source = once(source, '\n    revalidation = revalidate_before_mutate(proof, root=ROOT)\n',
                      '\n    from uv_reference_fields import maintenance_options\n'
                      '    options = maintenance_options(item, semantic_trust)\n'
                      '    revalidation = revalidate_before_mutate(proof, root=ROOT, **options)\n')
        return source
    if name != 'semantic':
        raise ValueError('unsupported_candidate_module')
    source = once(source, 'from pathlib import Path\n',
                  'from pathlib import Path\nimport uv_reference_fields as fields\n')
    source = once(source, '        if (entry.get("mode") != MODE\n',
                  '        field_mode = entry.get("mode") == fields.MODE\n'
                  '        if field_mode:\n'
                  '            application = entry["application_reader"]\n'
                  '            if (Path(application["path"]).suffix != ".py"\n'
                  '                    or entry.get("reader_contract") != fields.CONTRACT\n'
                  '                    or not entry.get("reviewed_modes")\n'
                  '                    or not isinstance(entry.get("reviewed_callsite"), str)\n'
                  '                    or not entry["reviewed_callsite"].strip()\n'
                  '                    or Path(reader["path"]).suffix not in {".py", ".json"}\n'
                  '                    or Path(data["path"]).suffix != ".json"):\n'
                  '                raise ValueError("unsupported_field_reader_contract")\n'
                  '            read(application["path"], application["sha256"], api.MAX_CONTROL_TEXT_BYTES)\n'
                  '            evidence = entry["behavior_evidence"]\n'
                  '            fields.validate_behavior(entry, _json(read(evidence["path"], evidence["sha256"], api.MAX_CONTROL_TEXT_BYTES)))\n'
                  '        elif (entry.get("mode") != MODE\n')
    source = once(source, '        _audit_only(value)\n',
                  '        if field_mode:\n'
                  '            fields.field_view(value, entry.get("fields"), mutations)\n'
                  '        else:\n'
                  '            _audit_only(value)\n')
    source = once(source, '    return rules, binding\n',
                  '    binding["field_engine_sha256"] = api._sha256_file(Path(fields.__file__))\n'
                  '    required[str(Path(fields.__file__).resolve())] = binding["field_engine_sha256"]\n'
                  '    return rules, binding\n')
    source = once(source, '    edges = []\n', '    edges = []\n    edge_keys = set()\n')
    start = source.index('        terminal = bool(kind == "referenced_by"')
    end = source.index('\n    try:\n        while pending:', start)
    source = source[:start] + '''        qualified = bool(kind == "referenced_by" and rule
                         and records[source]["sha256"] == rule["reader"]["sha256"])
        strength = rule["mode"] if qualified else "CONTROL"
        edge = {"source": source, "target": key, "kind": strength, "origin": origin}
        edge_key = (source, key, strength, origin)
        if edge_key not in edge_keys:
            if len(edges) >= MAX_EDGES:
                raise ValueError("semantic_graph_edge_budget")
            edge_keys.add(edge_key)
            edges.append(edge)
        requested = {x["pointer"]: x for x in rule["fields"]} if strength == fields.MODE else None
        previous = records.get(key)
        if previous is not None:
            if origin not in previous["origins"]:
                previous["origins"].append(origin)
            old_strength = previous["strength"]
            if old_strength == "CONTROL" or strength == MODE:
                return
            if old_strength == fields.MODE and strength == fields.MODE:
                requested = {p: x for p, x in requested.items() if p in previous["field_masks"]}
                if requested == previous["field_masks"]:
                    return
            if strength == fields.MODE and not requested:
                strength = "CONTROL"
            origins = previous["origins"]
            del records[key]
        else:
            origins = [origin]
        if strength == MODE:
            records[key] = {"path": Path(key), "sha256": rule["data"]["sha256"],
                            "text": "", "origin": origin, "origins": origins, "strength": MODE}
            return
        api._add_file(records, path, unknowns, origin)
        if key not in records:
            return
        record = records[key]
        record.update(strength=strength, origins=origins)
        if strength == fields.MODE:
            if record["sha256"] != rule["data"]["sha256"]:
                record["strength"] = "CONTROL"
                unknowns.append({"origin": key, "reason": "field_data_changed_after_pin"})
            else:
                record["text"] = fields.field_view(_json(record["text"].encode("utf-8")),
                                                   list(requested.values()), binding["allowed_mutations"])
                record["field_masks"] = requested
        # A later stronger incoming edge must re-expand previously masked fields.
        expanded.discard(key)
        pending.append(key)
''' + source[end:]
    return source


def unified_diff():
    parts = []
    for name, target in HUB_PATHS.items():
        parts.extend(difflib.unified_diff(original(name).splitlines(True), candidate(name).splitlines(True),
                                          fromfile='a/' + target, tofile='b/' + target))
    helper = (HERE / 'uv_reference_fields.py').read_text()
    parts.extend(difflib.unified_diff([], helper.splitlines(True), fromfile='/dev/null',
                                    tofile='b/10_scripts/uv_reference_fields.py'))
    return ''.join(parts)


if __name__ == '__main__':
    print(unified_diff(), end='')
