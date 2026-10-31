"""Deterministic README projection from PIPELINE only; standard library, no IO hooks."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re

START = "<!-- pipeline-diagram:start -->"
END = "<!-- pipeline-diagram:end -->"
ROOT = Path(__file__).resolve().parents[1]
SAFE = re.compile(r"[^\s\"\[\]<>|,:+]+\Z")


def definition(path):
    raw = Path(path).read_bytes()
    if not 0 < len(raw) <= 3000:
        raise ValueError("pipeline_byte_limit")
    text = raw.decode("utf-8")
    stations, section, views, edges, bridges = {}, None, [], [], []
    for row in text.splitlines():
        if row == "## 命名对照":
            if section == "命名对照":
                raise ValueError("duplicate_naming_table")
            section = "命名对照"; continue
        if section == "命名对照":
            if not row.strip():
                continue
            if row.startswith("|") and row.endswith("|"):
                columns = row.strip("|").split("|")
                if len(columns) == 3 and all(part.strip() for part in columns):
                    continue
                raise ValueError("naming_table_row")
            if row.startswith("<!-- edges ") and edges:
                raise ValueError("duplicate_edge_block")
            if row.startswith("<!-- bridges ") and bridges:
                raise ValueError("duplicate_bridge_block")
            raise ValueError("unexpected_content_after_naming_table")
        if row in ("## 生产", "## 管理"):
            section = row[3:]
        if row.startswith("| `"):
            cols = [part.strip() for part in row.strip("|").split("|")]
            key = re.fullmatch(r"`([a-z][a-z0-9_]*)` (.+)", cols[0])
            if section is None or len(cols) != 6 or not key or not all(cols):
                raise ValueError("station_table")
            if key[1] in stations:
                raise ValueError("duplicate_station")
            stations[key[1]] = section
        elif row.lstrip().startswith("|") and row not in (
                "| 工位键/展示名 | 负责者 | 输入 | 输出 | 完成标准 | 状态来源 |",
                "|---|---|---|---|---|---|"):
            raise ValueError("noncanonical_station_table_row")
        match = re.fullmatch(r"<!-- views (生产|管理) (.+) -->", row)
        if match:
            for item in match[2].split(","):
                parts = item.split(":")
                if len(parts) != 3:
                    raise ValueError("view_syntax")
                key, label, refs = parts
                if not re.fullmatch(r"[pm][1-9][0-9]*", key) or not SAFE.fullmatch(label):
                    raise ValueError("view_syntax")
                members = []
                for member in refs.split("+"):
                    pair = member.split("/")
                    if len(pair) > 2 or not all(re.fullmatch(r"[a-z][a-z0-9_]*", p) for p in pair):
                        raise ValueError("view_member")
                    members.append((pair[0], pair[1] if len(pair) == 2 else None))
                views.append({"id": key, "name": label, "line": match[1], "members": members})
        match = re.fullmatch(r"<!-- edges (.+) -->", row)
        if match:
            if edges:
                raise ValueError("duplicate_edge_block")
            for item in match[1].split(","):
                edge = re.fullmatch(r"([pm][1-9][0-9]*)>([pm][1-9][0-9]*)(?::(.+))?", item)
                if not edge or edge[3] and not SAFE.fullmatch(edge[3]):
                    raise ValueError("edge_syntax")
                edges.append((edge[1], edge[2], edge[3]))
        match = re.fullmatch(r"<!-- bridges (.+) -->", row)
        if match:
            if bridges:
                raise ValueError("duplicate_bridge_block")
            bridges = match[1].split(",")
    if [sum(line == name for line in stations.values()) for name in ("生产", "管理")] != [6, 7]:
        raise ValueError("machine_count")
    if [sum(view["line"] == name for view in views) for name in ("生产", "管理")] != [7, 5]:
        raise ValueError("display_count")
    by_id = {view["id"]: view for view in views}
    if len(by_id) != len(views):
        raise ValueError("duplicate_view")
    # Conditional cross-line paths are defined once in PIPELINE. They do not
    # assert that every station is affected by a particular release.
    if bridges != ["p*>m1:首断点", "m4>p*:受影响复验"]:
        raise ValueError("required_cross_line_mapping")
    production = [view["id"] for view in views if view["line"] == "生产"]
    edges.extend((key, "m1", "首断点") for key in production)
    edges.extend(("m4", key, "受影响复验") for key in production)
    usage = {}
    for view in views:
        for station, facet in view["members"]:
            if stations.get(station) != view["line"]:
                raise ValueError("unknown_or_wrong_line_member")
            usage.setdefault(station, []).append(facet)
    if set(usage) != set(stations):
        raise ValueError("unmapped_machine")
    if any(len(facets) > 1 and (None in facets or len(set(facets)) != len(facets))
           for facets in usage.values()):
        raise ValueError("ambiguous_machine_facets")
    if len(set((a, b) for a, b, _ in edges)) != len(edges):
        raise ValueError("duplicate_edge")
    if any(a not in by_id or b not in by_id for a, b, _ in edges):
        raise ValueError("unknown_edge_node")
    pairs = {(a, b) for a, b, _ in edges}
    if not {("p3", "p1", "淘汰"), ("p7", "p1", "反馈"),
            ("p7", "p6", "独立运行")} <= set(edges):
        raise ValueError("missing_required_feedback_edge")
    for line in ("生产", "管理"):
        ordered = [view["id"] for view in views if view["line"] == line]
        if any(pair not in pairs for pair in zip(ordered, ordered[1:])):
            raise ValueError("missing_forward_edge")
        if "## " + line not in text.splitlines():
            raise ValueError("link_anchor")
    return raw, stations, views, edges


def affected_views(path, station_ids):
    """Map an original change's actual 13-ID impact set; absent stays UNKNOWN."""
    _, stations, views, _ = definition(path)
    if station_ids is None:
        return None
    if (type(station_ids) is not list or any(type(key) is not str for key in station_ids)
            or len(set(station_ids)) != len(station_ids) or not set(station_ids) <= set(stations)):
        raise ValueError("invalid_affected_station_ids")
    return [view["id"] for view in views if any(key in station_ids for key, _ in view["members"])]


def machine_topology(text):
    """Read the compact machine view without changing station consumers."""
    blocks=re.findall(r"^<!-- topology (.+) -->$",text,re.M)
    if len(blocks)!=1:raise ValueError("machine_topology_block")
    nodes={"mini","hub","hermes","owner","main"};edges=[]
    for item in blocks[0].split(","):
        m=re.fullmatch(r"([a-z]+)([>~])([a-z]+):(.+)",item)
        if not m or m[1] not in nodes or m[3] not in nodes or not SAFE.fullmatch(m[4]):
            raise ValueError("machine_topology_edge")
        a,style,b,label=m.groups()
        if (a=="main")!=(style=="~"):raise ValueError("engineering_dashed_only")
        edges.append((a,style,b,label))
    if len(set(edges))!=len(edges):raise ValueError("duplicate_machine_edge")
    routes=[(a,style,b) for a,style,b,_ in edges]
    expected=[("mini",">","hub")]*3+[("hub",">","hermes"),("hermes",">","owner"),
      ("main","~","mini"),("main","~","hub")]
    if sorted(routes)!=sorted(expected):raise ValueError("machine_transport_routes")
    return edges


def render(path):
    raw, _, views, edges = definition(path)
    output = [START, "", "[唯一工位源](PIPELINE.md) · SHA256 `" + hashlib.sha256(raw).hexdigest() + "`。",
              "图示7生产/5管理展示组；status_v1仍为13条原机器记录。图存在不证明运行。",
              "跨线边为首断点上报与条件复验；实际影响取原change/receipt的工位ID，未列UNKNOWN。", "", "```mermaid", "flowchart LR"]
    machine_edges=machine_topology(raw.decode("utf-8"))
    output.extend(('  mini["Mac mini：研究与签名"]','  hub["Hub：独立行情、执行与风控"]',
      '  hermes["Hermes：巡查与日报"]','  owner["Owner"]','  main["Main：工程与串行集成"]'))
    for first,style,second,label in machine_edges:
        arrow=" -.->|" if style=="~" else " -->|"
        output.append("  "+first+arrow+label+"| "+second)
    output.extend(("```", "", "```mermaid", "flowchart LR"))
    for line, group in (("生产", "production"), ("管理", "management")):
        output.append('  subgraph ' + group + '["' + line + '"]')
        for view in views:
            if view["line"] == line:
                output.append('    ' + view["id"] + '["' + view["name"] + '"]')
        output.append("  end")
    for first, second, label in edges:
        arrow = " -->|" + label + "| " if label else " --> "
        output.append("  " + first + arrow + second)
    for view in views:
        members = "+".join(key + ("/" + facet if facet else "") for key, facet in view["members"])
        output.append('  click ' + view["id"] + ' "PIPELINE.md#' + view["line"] + '" "' + members + '"')
    output.extend(("```", "", END))
    return "\n".join(output)


def replace_block(text, generated):
    if text.count(START) != 1 or text.count(END) != 1:
        raise ValueError("readme_markers")
    before, rest = text.split(START)
    middle, after = rest.split(END)
    return before + generated + after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline", type=Path, default=ROOT / "PIPELINE.md")
    parser.add_argument("--readme", type=Path, default=ROOT / "README.md")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true", help="Default: fail if managed fragment differs")
    args = parser.parse_args()
    if args.write and args.check:
        parser.error("choose --write or --check")
    try:
        old = args.readme.read_text(encoding="utf-8")
        new = replace_block(old, render(args.pipeline))
        if args.write:
            args.readme.write_text(new, encoding="utf-8")
        elif old != new:
            parser.exit(1, "README pipeline fragment differs; run tools/pipeline_diagram.py --write\n")
    except (ValueError, OSError, UnicodeError) as error:
        parser.exit(2, str(error) + "\n")


if __name__ == "__main__":
    main()
